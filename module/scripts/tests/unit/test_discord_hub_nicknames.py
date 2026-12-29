import asyncio

from discord_hub_test_support import (
    BOT_NAME,
    CLAUDE_HOLDER,
    CODEX_HOLDER,
    FakeConnection,
    HubFixture,
)
from hub.hub_operations import HubOperations
from hub.seat_liveness import bots_with_lost_holders
from hub.seat_release import release_seat


def setup(tmp_path, connection):
    fixture = HubFixture(tmp_path)
    operations = HubOperations(
        fixture.store, fixture.queue, {BOT_NAME: connection}, lambda bot: None
    )
    return fixture, operations


def take(operations, holder, **extra):
    request = {"verb": "take", "bot": BOT_NAME, "holder": holder.to_dict(), **extra}
    return asyncio.run(operations.handle(request))


def test_take_with_a_name_sets_it_and_stores_the_old_one(tmp_path):
    connection = FakeConnection(guilds=(1, 2), nicknames={1: "Old"})
    fixture, operations = setup(tmp_path, connection)
    answer = take(operations, CLAUDE_HOLDER, name="Scout")
    assert answer["ok"]
    assert connection.nicknames == {1: "Scout", 2: "Scout"}
    assert fixture.store.seat_of(BOT_NAME).previous_nicknames == {"1": "Old", "2": None}


def test_free_restores_the_old_nickname(tmp_path):
    connection = FakeConnection(guilds=(1,), nicknames={1: "Old"})
    fixture, operations = setup(tmp_path, connection)
    take(operations, CLAUDE_HOLDER, name="Scout")
    asyncio.run(operations.handle({"verb": "free", "bot": BOT_NAME}))
    assert connection.nicknames == {1: "Old"}
    assert fixture.store.seat_of(BOT_NAME) is None


def test_give_restores_then_hands_over(tmp_path):
    connection = FakeConnection(guilds=(1,), nicknames={1: "Old"})
    fixture, operations = setup(tmp_path, connection)
    take(operations, CLAUDE_HOLDER, name="Scout")
    asyncio.run(
        operations.handle(
            {"verb": "give", "bot": BOT_NAME, "holder": CODEX_HOLDER.to_dict()}
        )
    )
    assert connection.nicknames == {1: "Old"}
    assert fixture.store.seat_of(BOT_NAME).holder == CODEX_HOLDER
    assert fixture.store.seat_of(BOT_NAME).answer == "me"


def test_a_lost_holder_restores_the_nickname(tmp_path):
    connection = FakeConnection(guilds=(1,), nicknames={1: "Old"})
    fixture, operations = setup(tmp_path, connection)
    take(operations, CLAUDE_HOLDER, name="Scout")
    bots_with_lost_holders(fixture.store, {BOT_NAME: False})
    for bot in bots_with_lost_holders(fixture.store, {BOT_NAME: False}):
        asyncio.run(release_seat(fixture.store, connection, bot))
    assert connection.nicknames == {1: "Old"}


def test_a_refusal_is_reported_and_the_take_still_happens(tmp_path):
    connection = FakeConnection(guilds=(1, 2), refuse_guilds=(1,))
    fixture, operations = setup(tmp_path, connection)
    answer = take(operations, CLAUDE_HOLDER, name="Scout")
    assert answer["ok"]
    assert len(answer["result"]["nickname_refusals"]) == 1
    assert fixture.store.seat_of(BOT_NAME).holder == CLAUDE_HOLDER
    assert connection.nicknames == {2: "Scout"}


def test_taking_again_keeps_the_first_old_nickname(tmp_path):
    connection = FakeConnection(guilds=(1,), nicknames={1: "Old"})
    fixture, operations = setup(tmp_path, connection)
    take(operations, CLAUDE_HOLDER, name="One")
    take(operations, CLAUDE_HOLDER, name="Two")
    assert fixture.store.seat_of(BOT_NAME).previous_nicknames == {"1": "Old"}
    asyncio.run(operations.handle({"verb": "free", "bot": BOT_NAME}))
    assert connection.nicknames == {1: "Old"}


def test_a_second_session_cannot_take_a_held_bot(tmp_path):
    fixture, operations = setup(tmp_path, FakeConnection())
    take(operations, CLAUDE_HOLDER)
    answer = take(operations, CODEX_HOLDER)
    assert not answer["ok"]
    assert fixture.store.seat_of(BOT_NAME).holder == CLAUDE_HOLDER
