import asyncio

import pytest
from discord_hub_test_support import (
    BOT_NAME,
    CLAUDE_HOLDER,
    OWNER_ID,
    STRANGER_ID,
    HubFixture,
    make_message,
)
from hub.answer_audience import audience_allows, normalize_answer
from hub.hub_errors import HubError
from hub.message_queue import DELIVERED, SKIPPED


def test_me_admits_only_the_owner():
    assert audience_allows("me", OWNER_ID, OWNER_ID)
    assert not audience_allows("me", OWNER_ID, STRANGER_ID)


def test_everyone_admits_anyone():
    assert audience_allows("everyone", OWNER_ID, STRANGER_ID)


def test_a_list_admits_exactly_its_ids():
    answer = normalize_answer("7, 8 9")
    assert answer == "7,8,9"
    assert audience_allows(answer, OWNER_ID, 8)
    assert not audience_allows(answer, OWNER_ID, OWNER_ID)


def test_nonsense_answers_are_refused():
    with pytest.raises(HubError):
        normalize_answer("somebody")


def test_a_message_from_outside_the_audience_is_skipped_not_delivered(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    asyncio.run(fixture.receive(make_message(1, author_id=STRANGER_ID)))
    asyncio.run(fixture.receive(make_message(2, author_id=OWNER_ID)))
    assert [
        m.message_id for m in fixture.queue.messages_in_state(BOT_NAME, SKIPPED)
    ] == [1]
    assert [
        m.message_id for m in fixture.queue.messages_in_state(BOT_NAME, DELIVERED)
    ] == [2]
    assert len(fixture.runner.calls) == 1


def test_everyone_delivers_a_stranger(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "everyone", {})
    asyncio.run(fixture.receive(make_message(1, author_id=STRANGER_ID)))
    assert len(fixture.runner.calls) == 1


def test_bot_authors_are_judged_like_people(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    asyncio.run(
        fixture.receive(make_message(1, author_id=STRANGER_ID, author_is_bot=True))
    )
    assert len(fixture.queue.messages_in_state(BOT_NAME, SKIPPED)) == 1
