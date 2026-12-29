import asyncio

from discord_hub_test_support import (
    BOT_NAME,
    CLAUDE_HOLDER,
    OWNER_ID,
    HubFixture,
    make_message,
)
from hub.message_queue import DELIVERED, SKIPPED

OTHER_BOT_ID = 300


def seated_fixture(tmp_path, limit):
    fixture = HubFixture(tmp_path, limit=limit)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "everyone", {})
    return fixture


def bot_message(message_id):
    return make_message(message_id, author_id=OTHER_BOT_ID, author_is_bot=True)


def test_delivery_pauses_after_the_limit_of_replies_in_a_row(tmp_path):
    fixture = seated_fixture(tmp_path, 3)
    for message_id in range(1, 6):
        asyncio.run(fixture.receive(bot_message(message_id)))
    assert len(fixture.queue.messages_in_state(BOT_NAME, DELIVERED)) == 3
    assert len(fixture.queue.messages_in_state(BOT_NAME, SKIPPED)) == 2


def test_a_person_writing_resumes_delivery(tmp_path):
    fixture = seated_fixture(tmp_path, 2)
    for message_id in range(1, 5):
        asyncio.run(fixture.receive(bot_message(message_id)))
    asyncio.run(fixture.receive(make_message(5, author_id=OWNER_ID)))
    asyncio.run(fixture.receive(bot_message(6)))
    delivered = [
        m.message_id for m in fixture.queue.messages_in_state(BOT_NAME, DELIVERED)
    ]
    assert delivered == [1, 2, 5, 6]


def test_the_bots_own_messages_count_toward_the_chain(tmp_path):
    fixture = seated_fixture(tmp_path, 2)
    asyncio.run(fixture.intake.on_message(BOT_NAME, 900, own_message(1)))
    asyncio.run(fixture.receive(bot_message(2)))
    asyncio.run(fixture.receive(bot_message(3)))
    assert [
        m.message_id for m in fixture.queue.messages_in_state(BOT_NAME, DELIVERED)
    ] == [2]


def own_message(message_id):
    return make_message(message_id, author_id=900, author_is_bot=True)


def test_zero_means_no_limit(tmp_path):
    fixture = seated_fixture(tmp_path, 0)
    for message_id in range(1, 60):
        asyncio.run(fixture.receive(bot_message(message_id)))
    assert len(fixture.queue.messages_in_state(BOT_NAME, DELIVERED)) == 59
