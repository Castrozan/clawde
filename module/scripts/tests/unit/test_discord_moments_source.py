import json
import types

from discord_moments_test_support import (
    BOT_USER,
    CHANNEL,
    FRIEND,
    GUILD,
    OTHER_FRIEND,
    StubChannel,
    VOICE_CHANNEL,
    StubMember,
    World,
    snowflake_at,
)
from moments.moment import moment_envelope

MINUTE = 60


def reaction_payload(world, user_id=OTHER_FRIEND, age_seconds=60, author=BOT_USER):
    return types.SimpleNamespace(
        guild_id=GUILD,
        channel_id=CHANNEL,
        message_id=snowflake_at(world.clock() - age_seconds),
        user_id=user_id,
        emoji="🔥",
        member=None,
        message_author_id=author,
    )


def human_message(world, author, message_id=10, reference=None, channel=None):
    return types.SimpleNamespace(
        id=message_id,
        guild=world.guild,
        channel=channel or world.text,
        author=author,
        reference=reference,
    )


def test_a_reaction_to_a_fresh_message_of_the_bot_starts_a_moment(tmp_path):
    world = World(tmp_path, ["reaction"])
    payload = reaction_payload(world)
    world.run(world.source.on_raw_reaction_add(payload))
    assert world.kinds_started() == ["reaction"]
    envelope = json.loads(moment_envelope(world.client.moments[0]))
    assert envelope["source"] == "moment"
    assert envelope["kind"] == "reaction"
    assert envelope["chat_id"] == str(CHANNEL)
    assert envelope["guild_id"] == str(GUILD)
    assert envelope["message_id"] == str(payload.message_id)
    assert envelope["people"] == [
        {"user_id": str(OTHER_FRIEND), "name": "second friend"}
    ]
    assert envelope["is_dm"] is False


def test_a_reaction_to_an_old_message_only_moves_energy(tmp_path):
    world = World(tmp_path, ["reaction"])
    world.energy.spend(GUILD, 4)
    world.run(
        world.source.on_raw_reaction_add(
            reaction_payload(world, age_seconds=11 * MINUTE)
        )
    )
    assert world.kinds_started() == []
    assert world.energy.level(GUILD) == 8


def test_a_reaction_to_somebody_elses_message_is_ignored(tmp_path):
    world = World(tmp_path, ["reaction"])
    world.energy.spend(GUILD, 4)
    world.run(world.source.on_raw_reaction_add(reaction_payload(world, author=FRIEND)))
    assert world.kinds_started() == []
    assert world.energy.level(GUILD) == 6


def test_the_reaction_of_the_bot_itself_is_ignored(tmp_path):
    world = World(tmp_path, ["reaction"])
    world.run(
        world.source.on_raw_reaction_add(reaction_payload(world, user_id=BOT_USER))
    )
    assert world.kinds_started() == []


def test_the_author_is_read_from_the_message_when_the_event_does_not_carry_it(tmp_path):
    world = World(tmp_path, ["reaction"])
    payload = reaction_payload(world)
    del payload.message_author_id
    world.text.fetched[payload.message_id] = types.SimpleNamespace(
        author=types.SimpleNamespace(id=BOT_USER)
    )
    world.run(world.source.on_raw_reaction_add(payload))
    assert world.kinds_started() == ["reaction"]


def test_a_reaction_in_a_direct_message_is_ignored(tmp_path):
    world = World(tmp_path, ["reaction"])
    payload = reaction_payload(world)
    payload.guild_id = None
    world.run(world.source.on_raw_reaction_add(payload))
    assert world.kinds_started() == []


def test_a_tired_server_does_not_start_a_reaction_moment(tmp_path):
    world = World(tmp_path, ["reaction"], energy={"wake_threshold": 5})
    world.energy.spend(GUILD, 9)
    world.run(world.source.on_raw_reaction_add(reaction_payload(world)))
    assert world.kinds_started() == []


def test_a_muted_bridge_does_not_start_a_reaction_moment(tmp_path):
    world = World(tmp_path, ["reaction"])
    world.mute.set_muted(True)
    world.run(world.source.on_raw_reaction_add(reaction_payload(world)))
    assert world.kinds_started() == []


def test_only_the_events_of_the_kinds_that_are_on_are_listened_to(tmp_path):
    world = World(tmp_path, ["reaction", "event_start"])
    world.source.register_events()
    registered = {name for name in vars(world.client) if name.startswith("on_")}
    assert registered == {"on_raw_reaction_add", "on_scheduled_event_update"}


def in_voice(world, *members):
    world.voice.members = list(members)


def test_two_people_in_voice_for_the_hold_start_a_gathering_in_its_text_chat(tmp_path):
    world = World(tmp_path, ["voice_gathering"])
    in_voice(world, world.friend, world.other_friend)
    world.run(
        world.source.on_voice_state_update(
            world.friend,
            types.SimpleNamespace(channel=None),
            types.SimpleNamespace(channel=world.voice),
        )
    )
    world.clock.advance(119)
    world.run(world.source.tick)
    assert world.kinds_started() == []
    world.clock.advance(2)
    world.run(world.source.tick)
    assert world.kinds_started() == ["voice_gathering"]
    moment = world.client.moments[0]
    assert moment.channel_id == VOICE_CHANNEL
    assert dict(moment.ids) == {"voice_channel_id": VOICE_CHANNEL}
    assert [person.user_id for person in moment.people] == [FRIEND, OTHER_FRIEND]


def test_a_bot_in_voice_does_not_count_as_a_person(tmp_path):
    world = World(tmp_path, ["voice_gathering"])
    robot = StubMember(9001, "a robot", bot=True)
    in_voice(world, world.friend, robot)
    world.run(
        world.source.on_voice_state_update(
            world.friend,
            types.SimpleNamespace(channel=None),
            types.SimpleNamespace(channel=world.voice),
        )
    )
    world.clock.advance(600)
    world.run(world.source.tick)
    assert world.kinds_started() == []


def lively_chat(world):
    for position in range(15):
        world.run(
            lambda: world.source.note_message(
                human_message(world, world.friend, position), False
            )
        )
        world.clock.advance(30)


def test_a_lively_channel_that_goes_quiet_starts_a_lull(tmp_path):
    world = World(tmp_path, ["lull"])
    lively_chat(world)
    world.clock.advance(10 * MINUTE)
    world.run(world.source.tick)
    assert world.kinds_started() == ["lull"]
    moment = world.client.moments[0]
    assert moment.channel_id == CHANNEL
    assert [person.user_id for person in moment.people] == [FRIEND]


def test_a_lull_is_not_started_by_a_tired_server(tmp_path):
    world = World(tmp_path, ["lull"])
    world.energy.spend(GUILD, 9)
    lively_chat(world)
    world.clock.advance(10 * MINUTE)
    world.run(world.source.tick)
    assert world.kinds_started() == []


def test_a_whim_starts_in_the_channel_where_someone_wrote_last(tmp_path):
    world = World(tmp_path, ["whim"])
    world.run(world.source.tick)
    world.run(
        lambda: world.source.note_message(human_message(world, world.friend), False)
    )
    world.clock.advance(46 * MINUTE)
    world.run(
        lambda: world.source.note_message(human_message(world, world.friend, 11), False)
    )
    world.run(world.source.tick)
    assert world.kinds_started() == ["whim"]
    moment = world.client.moments[0]
    assert moment.channel_id == CHANNEL
    assert moment.people[0].user_id == FRIEND
    assert world.store.whim_plan(GUILD)[2] == 1


def test_a_whim_waits_when_nobody_wrote_in_the_last_hour(tmp_path):
    world = World(tmp_path, ["whim"])
    world.run(world.source.tick)
    world.run(
        lambda: world.source.note_message(human_message(world, world.friend), False)
    )
    world.clock.advance(75 * MINUTE)
    world.run(world.source.tick)
    assert world.kinds_started() == []
    assert world.store.whim_plan(GUILD)[2] == 0
    assert world.store.whim_plan(GUILD)[0] > world.clock.now


def test_a_whim_does_not_fire_while_muted_or_tired(tmp_path):
    world = World(tmp_path, ["whim"])
    world.run(world.source.tick)
    world.mute.set_muted(True)
    world.run(
        lambda: world.source.note_message(human_message(world, world.friend), False)
    )
    world.clock.advance(46 * MINUTE)
    world.run(world.source.tick)
    assert world.kinds_started() == []


def test_a_scheduled_event_that_begins_starts_a_moment(tmp_path):
    world = World(tmp_path, ["event_start"])

    def event(status):
        return types.SimpleNamespace(
            status=types.SimpleNamespace(name=status),
            guild=world.guild,
            channel=world.voice,
            creator=world.friend,
            name="game night",
            id=444,
        )

    world.run(
        world.source.on_scheduled_event_update(event("scheduled"), event("scheduled"))
    )
    assert world.kinds_started() == []
    world.run(
        world.source.on_scheduled_event_update(event("scheduled"), event("active"))
    )
    assert world.kinds_started() == ["event_start"]
    moment = world.client.moments[0]
    assert moment.channel_id == VOICE_CHANNEL
    assert dict(moment.ids) == {"event_id": 444}
    world.run(world.source.on_scheduled_event_update(event("active"), event("active")))
    assert world.kinds_started() == ["event_start"]


def test_someone_joining_the_server_starts_an_arrival_in_its_greeting_channel(tmp_path):
    world = World(tmp_path, ["arrival"])
    world.guild.system_channel = world.text
    newcomer = StubMember(8100, "the newcomer")
    newcomer.guild = world.guild
    world.run(world.source.on_member_join(newcomer))
    assert world.kinds_started() == ["arrival"]
    assert world.client.moments[0].channel_id == CHANNEL
    assert world.client.moments[0].people[0].name == "the newcomer"


def test_a_greeting_goes_to_the_most_recently_active_channel_without_a_system_channel(
    tmp_path,
):
    world = World(tmp_path, ["arrival"])
    quiet = StubChannel(6003, world.guild)
    world.guild.text_channels.append(quiet)
    world.engine.store.note_guild_activity(GUILD, 6003, FRIEND, world.clock())
    newcomer = StubMember(8100, "the newcomer")
    newcomer.guild = world.guild
    world.run(world.source.on_member_join(newcomer))
    assert world.client.moments[0].channel_id == 6003


def test_a_greeting_without_any_activity_goes_to_the_first_writable_channel(tmp_path):
    world = World(tmp_path, ["arrival"])
    world.text.permissions_for = lambda _: types.SimpleNamespace(send_messages=True)
    world.guild.me = object()
    newcomer = StubMember(8100, "the newcomer")
    newcomer.guild = world.guild
    world.run(world.source.on_member_join(newcomer))
    assert world.client.moments[0].channel_id == CHANNEL


def test_a_second_reaction_to_the_same_message_starts_no_second_turn(tmp_path):
    world = World(tmp_path, ["reaction"], energy={"maximum": 100})
    world.run(world.source.on_raw_reaction_add(reaction_payload(world)))
    world.run(
        world.source.on_raw_reaction_add(
            reaction_payload(world, user_id=OTHER_FRIEND + 1)
        )
    )
    assert world.kinds_started() == ["reaction"]


def test_a_bot_joining_the_server_starts_nothing(tmp_path):
    world = World(tmp_path, ["arrival"])
    world.guild.system_channel = world.text
    robot = StubMember(8101, "a robot", bot=True)
    robot.guild = world.guild
    world.run(world.source.on_member_join(robot))
    assert world.kinds_started() == []


def test_writing_again_after_two_weeks_starts_an_arrival(tmp_path):
    world = World(tmp_path, ["arrival"])
    world.run(
        lambda: world.source.note_message(human_message(world, world.friend), False)
    )
    world.clock.advance(15 * 86400)
    world.run(
        lambda: world.source.note_message(human_message(world, world.friend, 11), False)
    )
    assert world.kinds_started() == ["arrival"]
    assert dict(world.client.moments[0].ids) == {"message_id": 11}


def test_writing_again_to_the_bot_is_left_to_the_message_turn(tmp_path):
    world = World(tmp_path, ["arrival"])
    world.run(
        lambda: world.source.note_message(human_message(world, world.friend), False)
    )
    world.clock.advance(15 * 86400)
    world.run(
        lambda: world.source.note_message(human_message(world, world.friend, 11), True)
    )
    assert world.kinds_started() == []


def test_a_reply_to_a_post_of_a_moment_gives_energy_back(tmp_path):
    world = World(tmp_path, ["lull"])
    world.engine.note_spoken(GUILD, CHANNEL, 900)
    reply = human_message(
        world, world.friend, reference=types.SimpleNamespace(message_id=900)
    )
    world.run(lambda: world.source.note_message(reply, False))
    assert world.energy.level(GUILD) == 10


def test_a_failure_in_the_clock_is_reported_and_the_loop_survives(tmp_path):
    world = World(tmp_path, ["whim"])
    world.engine.settle_ignored_posts = lambda: 1 / 0
    ticks = []

    async def scenario():
        import asyncio

        import moments.moment_source as module

        original = module.CLOCK_TICK_SECONDS
        module.CLOCK_TICK_SECONDS = 0.01
        task = asyncio.ensure_future(world.source.run_clock())
        await asyncio.sleep(0.1)
        task.cancel()
        module.CLOCK_TICK_SECONDS = original
        ticks.append(len(world.client.failures))

    import asyncio

    asyncio.run(scenario())
    assert ticks[0] >= 2
