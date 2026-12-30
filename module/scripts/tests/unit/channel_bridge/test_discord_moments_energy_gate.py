import asyncio
import types

import pytest

from .discord_bridge_test_support import (
    RecordingChannel,
    StubMessage,
    build_client,
)
from discord_moments_test_support import (
    BOT_USER,
    FRIEND,
    GUILD,
    OTHER_FRIEND,
    OWNER,
    Clock,
    options_for,
)
from moments.energy import Energy
from moments.engine import MomentEngine
from moments.moment import Moment
from moments.moment_store import MomentStore
from moments.mute import Mute


ANSWER = 'printf \'{"action":"reply","text":"said"}\' > "$CLAWDE_CHANNEL_REPLY_FILE"'
SILENCE = 'printf \'{"action":"silence","text":""}\' > "$CLAWDE_CHANNEL_REPLY_FILE"'


def client_with_moments(tmp_path, command=ANSWER):
    client, _ = build_client(tmp_path, command)
    client.user = types.SimpleNamespace(id=BOT_USER, display_name="Monster Bot")
    clock = Clock()
    options = options_for(["whim"])
    store = MomentStore(str(tmp_path / "moments"))
    energy = Energy(store, options.moments.energy, clock)
    client.mute = Mute(store, OWNER, clock)
    client.moment_engine = MomentEngine(options, store, energy, client.mute, clock)
    return client, clock


def line_from(channel, author_identifier=FRIEND, mentioning_bot=False, reference=None):
    message = StubMessage(channel, clean_content="hello")
    own_member = types.SimpleNamespace(display_name="Bot safado")
    message.guild = types.SimpleNamespace(id=GUILD, me=own_member)
    message.author = types.SimpleNamespace(id=author_identifier, bot=False)
    message.mentions = [types.SimpleNamespace(id=BOT_USER)] if mentioning_bot else []
    message.reference = reference
    return message


def answer(client, message):
    asyncio.run(client.on_message(message))


def level(client):
    return client.moment_engine.energy.level(GUILD)


def test_an_unaddressed_line_starts_a_turn_at_full_energy_and_costs_energy(tmp_path):
    client, _ = client_with_moments(tmp_path)
    channel = RecordingChannel()
    answer(client, line_from(channel))
    assert [content for content, _ in channel.sent] == ["said"]
    assert level(client) == 8


def test_an_unaddressed_line_starts_no_turn_below_the_wake_threshold(tmp_path):
    client, _ = client_with_moments(tmp_path)
    client.moment_engine.energy.spend(GUILD, 9)
    channel = RecordingChannel()
    message = line_from(channel)
    answer(client, message)
    assert channel.sent == []
    assert level(client) == 1
    assert client.ledger.unfinished_messages() == []


def test_an_unaddressed_line_of_the_owner_starts_a_turn_at_zero_energy(tmp_path):
    client, _ = client_with_moments(tmp_path)
    client.moment_engine.energy.spend(GUILD, 10)
    channel = RecordingChannel()

    answer(client, line_from(channel, author_identifier=int(OWNER)))

    assert [content for content, _ in channel.sent] == ["said"]
    assert level(client) == 0


def test_a_mention_starts_a_turn_at_zero_energy_and_costs_nothing(tmp_path):
    client, _ = client_with_moments(tmp_path)
    client.moment_engine.energy.spend(GUILD, 10)
    channel = RecordingChannel()
    answer(client, line_from(channel, mentioning_bot=True))
    assert [content for content, _ in channel.sent] == ["said"]
    assert level(client) == 0


def test_a_reply_to_the_bot_is_direct_talk(tmp_path):
    client, _ = client_with_moments(tmp_path)
    client.moment_engine.energy.spend(GUILD, 10)
    channel = RecordingChannel()
    reference = types.SimpleNamespace(
        resolved=types.SimpleNamespace(author=types.SimpleNamespace(id=BOT_USER)),
        message_id=1,
    )
    answer(client, line_from(channel, reference=reference))
    assert len(channel.sent) == 1
    assert level(client) == 0


def test_a_direct_message_is_direct_talk(tmp_path):
    client, _ = client_with_moments(tmp_path)
    client.moment_engine.energy.spend(GUILD, 10)
    channel = RecordingChannel()
    client.access_document_reader = lambda: {"allowFrom": [str(FRIEND)]}
    message = line_from(channel)
    message.guild = None
    answer(client, message)
    assert len(channel.sent) == 1


def test_an_exchange_continues_without_a_mention_at_low_energy(tmp_path):
    client, clock = client_with_moments(tmp_path)
    channel = RecordingChannel()
    answer(client, line_from(channel))
    client.moment_engine.energy.spend(GUILD, 10)
    answer(client, line_from(channel))
    assert len(channel.sent) == 2
    assert level(client) == 0


def test_an_exchange_is_with_one_person_and_ends_after_its_minutes(tmp_path):
    client, clock = client_with_moments(tmp_path)
    channel = RecordingChannel()
    answer(client, line_from(channel))
    client.moment_engine.energy.spend(GUILD, 10)
    answer(client, line_from(channel, author_identifier=OTHER_FRIEND))
    assert len(channel.sent) == 1
    clock.advance(5 * 60 + 1)
    answer(client, line_from(channel))
    assert len(channel.sent) == 1


def test_a_silent_turn_costs_nothing(tmp_path):
    client, _ = client_with_moments(tmp_path, SILENCE)
    channel = RecordingChannel()
    answer(client, line_from(channel))
    assert channel.sent == []
    assert level(client) == 10


def test_the_answer_to_an_uninvited_line_is_tracked_as_ignored_when_nobody_replies(
    tmp_path,
):
    client, clock = client_with_moments(tmp_path)
    channel = RecordingChannel()
    answer(client, line_from(channel))
    clock.advance(31 * 60)
    assert client.moment_engine.settle_ignored_posts() == 1


def test_an_answer_to_direct_talk_is_not_tracked(tmp_path):
    client, clock = client_with_moments(tmp_path)
    channel = RecordingChannel()
    answer(client, line_from(channel, mentioning_bot=True))
    clock.advance(31 * 60)
    assert client.moment_engine.settle_ignored_posts() == 0


@pytest.mark.parametrize(
    "words", ["Mónster, rola um d20", "ô bot safado, vem cá", "cadê o monster bot?"]
)
def test_calling_the_bot_by_name_is_direct_talk(tmp_path, words):
    client, _ = client_with_moments(tmp_path)
    client.moment_engine.energy.spend(GUILD, 10)
    channel = RecordingChannel()
    message = line_from(channel)
    message.clean_content = words
    answer(client, message)
    assert len(channel.sent) == 1
    assert level(client) == 0


def test_a_word_that_only_contains_the_name_is_not_direct_talk(tmp_path):
    client, _ = client_with_moments(tmp_path)
    client.moment_engine.energy.spend(GUILD, 10)
    channel = RecordingChannel()
    message = line_from(channel)
    message.clean_content = "que monstera linda"
    answer(client, message)
    assert channel.sent == []


@pytest.mark.parametrize(("kind", "answers"), [("whim", 1), ("lull", 0)])
def test_only_a_whim_waits_for_a_busy_conversation(tmp_path, kind, answers):
    client, _ = client_with_moments(tmp_path)
    channel = RecordingChannel()
    client.get_channel = lambda _: channel
    moment = Moment(kind, GUILD, "guild", channel.id, "lounge", (), "")

    async def moment_during_a_turn():
        async with client.conversations.in_channel(str(channel.id)).lock:
            answering = asyncio.create_task(client.answer_moment(moment))
            await asyncio.sleep(0)
        await answering

    asyncio.run(moment_during_a_turn())
    assert len(channel.sent) == answers
