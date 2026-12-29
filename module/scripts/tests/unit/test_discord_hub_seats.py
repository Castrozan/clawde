import asyncio

from discord_hub_test_support import (
    BOT_NAME,
    CLAUDE_HOLDER,
    CODEX_HOLDER,
    OWNER_ID,
    STRANGER_ID,
    HubFixture,
    make_message,
)
from hub.command_runner import CommandResult
from hub.message_queue import DELIVERED, PENDING, SKIPPED
from hub.seat_liveness import bots_with_lost_holders, listed_holders
from hub.seat_store import SeatStore


def test_a_seat_keeps_holder_answer_and_age(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    seat = fixture.store.seat_of(BOT_NAME)
    assert seat.holder == CLAUDE_HOLDER
    assert seat.answer == "me"
    assert seat.since > 0
    assert SeatStore(fixture.store.database_path).all_seats() == [seat]


def test_a_holder_missing_twice_in_a_row_loses_its_seat(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    assert bots_with_lost_holders(fixture.store, {BOT_NAME: False}) == []
    assert bots_with_lost_holders(fixture.store, {BOT_NAME: False}) == [BOT_NAME]


def test_a_sighting_between_misses_resets_the_count(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    bots_with_lost_holders(fixture.store, {BOT_NAME: False})
    bots_with_lost_holders(fixture.store, {BOT_NAME: True})
    assert bots_with_lost_holders(fixture.store, {BOT_NAME: False}) == []


def test_an_unreadable_listing_is_not_a_miss(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    for _ in range(5):
        assert bots_with_lost_holders(fixture.store, {BOT_NAME: None}) == []


def test_listing_marks_only_the_holders_pane_as_present(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    listing = (
        '{"worker": {"harness": "claude", "paneId": "block:one", "name": "worker"}}'
    )
    present = listed_holders(
        fixture.store.all_seats(),
        lambda argv, timeout, input_text=None: CommandResult(0, listing, ""),
        "chise",
    )
    assert present == {BOT_NAME: True}
    absent = listed_holders(
        fixture.store.all_seats(),
        lambda argv, timeout, input_text=None: CommandResult(0, "{}", ""),
        "chise",
    )
    assert absent == {BOT_NAME: False}


def test_opencode_holder_is_present_only_when_the_api_returns_its_session(tmp_path):
    from discord_hub_test_support import OPENCODE_HOLDER

    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, OPENCODE_HOLDER, "me", {})
    found = CommandResult(0, '{"id": "ses_abc"}', "")
    missing = CommandResult(0, '{"error": "not found"}', "")
    seats = fixture.store.all_seats()
    assert listed_holders(seats, lambda *_a, **_k: found, "chise") == {BOT_NAME: True}
    assert listed_holders(seats, lambda *_a, **_k: missing, "chise") == {
        BOT_NAME: False
    }


def test_messages_wait_for_the_next_holder_after_a_seat_is_lost(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    fixture.store.free(BOT_NAME)
    asyncio.run(fixture.receive(make_message(1)))
    assert [message.message_id for message in fixture.queue.pending(BOT_NAME)] == [1]
    assert fixture.runner.calls == []
    fixture.store.take(BOT_NAME, CODEX_HOLDER, "me", {})
    asyncio.run(fixture.delivery.deliver(BOT_NAME))
    assert fixture.runner.calls[0][0][:5] == [
        "a2a",
        "send",
        "--sender",
        "discord-hub",
        "block:two",
    ]
    assert fixture.queue.pending(BOT_NAME) == []
    assert [
        m.message_id for m in fixture.queue.messages_in_state(BOT_NAME, DELIVERED)
    ] == [1]


def test_a_stranger_without_a_seat_is_recorded_as_skipped(tmp_path):
    fixture = HubFixture(tmp_path)
    asyncio.run(fixture.receive(make_message(2, author_id=STRANGER_ID)))
    assert fixture.queue.pending(BOT_NAME) == []
    assert len(fixture.queue.messages_in_state(BOT_NAME, SKIPPED)) == 1


def test_messages_not_addressed_to_the_bot_are_ignored(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "everyone", {})
    asyncio.run(fixture.receive(make_message(3, mentions_bot=False)))
    assert fixture.queue.pending(BOT_NAME) == []
    assert fixture.queue.messages_in_state(BOT_NAME, SKIPPED) == []
    assert OWNER_ID and PENDING
