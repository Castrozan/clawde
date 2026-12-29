import asyncio
import types

import pytest
from discord_hub_test_support import (
    BOT_NAME,
    BOT_USER_ID,
    CLAUDE_HOLDER,
    OWNER_ID,
    STRANGER_ID,
    FakeConnection,
    HubFixture,
    make_message,
)
from hub.event_reports import (
    member_report,
    member_update_report,
    reaction_report,
    scheduled_report,
    voice_report,
)
from hub.hub_errors import HubError
from hub.hub_operations import HubOperations
from hub.message_queue import DELIVERED, PENDING, SKIPPED
from hub.seat_settings import normalize_events, normalize_hear


class Person:
    def __init__(self, identifier=OWNER_ID, is_bot=False, name="lucas"):
        self.id = identifier
        self.bot = is_bot
        self.name = name
        self.guild = types.SimpleNamespace(id=77)
        self.nick = None
        self.roles = []

    def __str__(self):
        return self.name


def voice_channel(identifier=9, name="lounge"):
    return types.SimpleNamespace(id=identifier, name=name)


def voice_state(channel):
    return types.SimpleNamespace(channel=channel)


def setup(tmp_path):
    fixture = HubFixture(tmp_path)
    operations = HubOperations(
        fixture.store, fixture.queue, {BOT_NAME: FakeConnection()}, lambda bot: None
    )
    return fixture, operations


def take(operations, **extra):
    request = {
        "verb": "take",
        "bot": BOT_NAME,
        "holder": CLAUDE_HOLDER.to_dict(),
        **extra,
    }
    return asyncio.run(operations.handle(request))


def test_hearing_defaults_to_mentions_and_is_stored_on_the_seat(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations)
    assert fixture.store.seat_of(BOT_NAME).hear == "mentions"
    take(operations, hear="all")
    assert fixture.store.seat_of(BOT_NAME).hear == "all"


def test_a_seat_that_hears_all_gets_unaddressed_messages(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations, hear="all")
    asyncio.run(fixture.receive(make_message(1, mentions_bot=False)))
    assert [
        m.message_id for m in fixture.queue.messages_in_state(BOT_NAME, DELIVERED)
    ] == [1]


def test_hearing_all_still_filters_by_who_the_seat_answers(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations, hear="all")
    asyncio.run(
        fixture.receive(make_message(1, author_id=STRANGER_ID, mentions_bot=False))
    )
    assert [
        m.message_id for m in fixture.queue.messages_in_state(BOT_NAME, SKIPPED)
    ] == [1]
    assert fixture.runner.calls == []


def test_a_seat_that_hears_mentions_ignores_unaddressed_messages(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations, hear="mentions")
    asyncio.run(fixture.receive(make_message(1, mentions_bot=False)))
    assert fixture.runner.calls == []


def test_hear_and_event_values_are_checked():
    assert normalize_hear("ALL") == "all"
    assert normalize_events("members, voice") == ("voice", "members")
    assert normalize_events("none") == ()
    with pytest.raises(HubError):
        normalize_hear("sometimes")
    with pytest.raises(HubError):
        normalize_events("voice,dancing")


def test_events_are_none_by_default_and_stored_when_asked(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations)
    assert fixture.store.seat_of(BOT_NAME).events == ()
    take(operations, events="voice,reactions")
    assert fixture.store.seat_of(BOT_NAME).events == ("voice", "reactions")
    take(operations, events="none")
    assert fixture.store.seat_of(BOT_NAME).events == ()


def test_a_voice_join_becomes_a_short_text_naming_what_who_where_and_ids(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations, events="voice")
    report = voice_report(Person(), voice_state(None), voice_state(voice_channel()))
    asyncio.run(fixture.events.on_event(BOT_NAME, BOT_USER_ID, report))
    text = fixture.runner.calls[0][0][-1]
    for expected in (
        "voice",
        "joined voice channel lounge",
        "lucas",
        "9",
        "77",
        str(OWNER_ID),
    ):
        assert expected in text


def test_voice_changes_inside_one_channel_are_not_events():
    channel = voice_channel()
    assert voice_report(Person(), voice_state(channel), voice_state(channel)) is None


def test_events_of_a_kind_the_seat_did_not_ask_for_are_not_delivered(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations, events="members")
    report = voice_report(Person(), voice_state(None), voice_state(voice_channel()))
    asyncio.run(fixture.events.on_event(BOT_NAME, BOT_USER_ID, report))
    assert fixture.runner.calls == []


def test_events_follow_the_audience_using_the_person_who_caused_them(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations, events="voice")
    stranger = Person(STRANGER_ID, name="stranger")
    report = voice_report(stranger, voice_state(None), voice_state(voice_channel()))
    asyncio.run(fixture.events.on_event(BOT_NAME, BOT_USER_ID, report))
    assert fixture.runner.calls == []
    take(operations, answer="everyone")
    asyncio.run(fixture.events.on_event(BOT_NAME, BOT_USER_ID, report))
    assert len(fixture.runner.calls) == 1


def test_the_bots_own_actions_are_never_delivered(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations, events="voice", answer="everyone")
    own = Person(BOT_USER_ID, is_bot=True, name="alpha")
    report = voice_report(own, voice_state(None), voice_state(voice_channel()))
    asyncio.run(fixture.events.on_event(BOT_NAME, BOT_USER_ID, report))
    assert fixture.runner.calls == []


def test_events_without_a_holder_are_dropped(tmp_path):
    fixture = HubFixture(tmp_path)
    report = voice_report(Person(), voice_state(None), voice_state(voice_channel()))
    asyncio.run(fixture.events.on_event(BOT_NAME, BOT_USER_ID, report))
    assert fixture.queue.pending(BOT_NAME) == []


def test_an_event_waits_for_the_next_holder_like_a_message(tmp_path):
    fixture, operations = setup(tmp_path)
    take(operations, events="voice")
    fixture.runner.result = type(fixture.runner.result)(1, "", "no pane")
    report = voice_report(Person(), voice_state(None), voice_state(voice_channel()))
    asyncio.run(fixture.events.on_event(BOT_NAME, BOT_USER_ID, report))
    assert len(fixture.queue.messages_in_state(BOT_NAME, PENDING)) == 1


def test_reaction_member_and_scheduled_reports_name_what_who_and_ids():
    payload = types.SimpleNamespace(
        user_id=5, channel_id=6, message_id=7, guild_id=8, emoji="👍"
    )
    reaction = reaction_report(payload, True, "lucas", False, "general")
    assert "added reaction 👍 on message 7" in reaction.describe()
    assert (reaction.actor_id, reaction.channel_id) == (5, 6)
    joined = member_report("joined", Person(name="newcomer"))
    assert "joined the server" in joined.describe()
    before, after = Person(), Person()
    after.nick = "Boss"
    assert "nickname" in member_update_report(before, after).describe()
    assert member_update_report(before, Person()) is None
    event = types.SimpleNamespace(
        id=3,
        name="game night",
        channel=voice_channel(),
        creator_id=OWNER_ID,
        creator=Person(),
        guild=types.SimpleNamespace(id=77),
    )
    created = scheduled_report("created", event)
    assert created.actor_id == OWNER_ID
    assert "game night" in created.describe()
    joined_event = scheduled_report("joined", event, Person(12, name="guest"))
    assert joined_event.actor_id == 12
