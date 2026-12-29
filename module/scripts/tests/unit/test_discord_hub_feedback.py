import asyncio

from discord_hub_test_support import (
    BOT_NAME,
    BOT_USER_ID,
    CLAUDE_HOLDER,
    OWNER_ID,
    STRANGER_ID,
    HubFixture,
    make_message,
)
from hub.event_reports import EventReport
from hub.hub_errors import HubError
from hub.typing_indicators import TypingIndicators


def test_typing_starts_in_the_channel_once_a_message_is_delivered(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    asyncio.run(fixture.receive(make_message(1, channel_id=5)))
    assert fixture.typing.started == [(BOT_NAME, 5)]


def test_typing_does_not_start_for_a_message_that_could_not_be_delivered(tmp_path):
    from hub.command_runner import CommandResult

    fixture = HubFixture(tmp_path)
    fixture.runner.result = CommandResult(1, "", "gone")
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    asyncio.run(fixture.receive(make_message(1)))
    assert fixture.typing.started == []


def test_typing_does_not_start_for_an_event(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {}, events=("members",))
    report = EventReport(
        "members", "joined the server", OWNER_ID, "lucas", False, 0, "x", 1
    )
    asyncio.run(fixture.events.on_event(BOT_NAME, BOT_USER_ID, report))
    assert len(fixture.runner.calls) == 1
    assert fixture.typing.started == []


def test_typing_stops_when_the_bot_posts_in_that_channel(tmp_path):
    fixture = HubFixture(tmp_path)
    own = make_message(2, author_id=BOT_USER_ID, author_is_bot=True, channel_id=5)
    asyncio.run(fixture.receive(own))
    assert fixture.typing.stopped == [(BOT_NAME, 5)]


def test_typing_pulses_until_stopped():
    pulses = []

    async def scenario():
        async def pulse(bot, channel_id):
            pulses.append((bot, channel_id))

        indicators = TypingIndicators(pulse, pulse_seconds=0.01, limit_seconds=5)
        indicators.start("alpha", 5)
        await asyncio.sleep(0.05)
        indicators.stop("alpha", 5)
        count = len(pulses)
        await asyncio.sleep(0.05)
        return count

    count = asyncio.run(scenario())
    assert count >= 2
    assert len(pulses) == count


def test_typing_ends_by_itself_after_the_limit():
    pulses = []

    async def scenario():
        async def pulse(bot, channel_id):
            pulses.append(1)

        indicators = TypingIndicators(pulse, pulse_seconds=0.01, limit_seconds=0.05)
        indicators.start("alpha", 5)
        await asyncio.sleep(0.2)
        settled = len(pulses)
        await asyncio.sleep(0.05)
        return settled

    assert asyncio.run(scenario()) == len(pulses)


def test_typing_gives_up_when_discord_refuses():
    pulses = []

    async def scenario():
        async def pulse(bot, channel_id):
            pulses.append(1)
            raise HubError("403")

        indicators = TypingIndicators(pulse, pulse_seconds=0.01, limit_seconds=5)
        indicators.start("alpha", 5)
        await asyncio.sleep(0.1)

    asyncio.run(scenario())
    assert len(pulses) == 1


def test_a_message_from_the_audience_with_no_holder_gets_a_sleeping_reaction_and_waits(
    tmp_path,
):
    fixture = HubFixture(tmp_path)
    asyncio.run(fixture.receive(make_message(1, channel_id=5)))
    assert fixture.asleep == [(BOT_NAME, 5, 1)]
    assert [m.message_id for m in fixture.queue.pending(BOT_NAME)] == [1]


def test_no_sleeping_reaction_for_someone_outside_the_audience(tmp_path):
    fixture = HubFixture(tmp_path)
    asyncio.run(fixture.receive(make_message(1, author_id=STRANGER_ID)))
    assert fixture.asleep == []


def test_no_sleeping_reaction_when_somebody_holds_the_bot(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    asyncio.run(fixture.receive(make_message(1)))
    assert fixture.asleep == []


def test_a_refused_sleeping_reaction_does_not_lose_the_message(tmp_path):
    fixture = HubFixture(tmp_path)

    async def refusing(bot, channel_id, message_id):
        raise HubError("missing permissions")

    fixture.intake.mark_asleep = refusing
    asyncio.run(fixture.receive(make_message(1)))
    assert [m.message_id for m in fixture.queue.pending(BOT_NAME)] == [1]
