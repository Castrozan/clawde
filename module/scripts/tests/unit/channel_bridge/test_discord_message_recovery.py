import asyncio

from .discord_bridge_test_support import (
    RecordingChannel,
    StubMessage,
    bridge,
    build_client,
)

ANSWER = 'printf \'{"action":"reply","text":"pong"}\' > "$CLAWDE_CHANNEL_REPLY_FILE"'


class ReadableChannel(RecordingChannel):
    def __init__(self):
        super().__init__()
        self.messages = {}

    async def fetch_message(self, identifier):
        return self.messages[identifier]


def message_in(channel, content="hello"):
    message = StubMessage(channel, clean_content=content)
    channel.messages[message.id] = message
    return message


def restart_with_missed(client, channel, missed):
    async def find_missed(*_):
        return missed

    client.get_channel = lambda _: channel
    client.unfinished_at_start = client.ledger.unfinished_messages()
    client.is_caught_up = False
    original = bridge.missed_messages
    bridge.missed_messages = find_missed
    try:
        asyncio.run(client.on_ready())
    finally:
        bridge.missed_messages = original


def test_the_same_message_delivered_twice_is_answered_once(tmp_path):
    channel = ReadableChannel()
    client, _ = build_client(tmp_path, ANSWER)
    message = message_in(channel)
    asyncio.run(client.on_message(message))
    asyncio.run(client.on_message(message))
    assert channel.sent == [("pong", None)]


def test_a_message_missed_while_away_is_answered_once(tmp_path):
    channel = ReadableChannel()
    client, _ = build_client(tmp_path, ANSWER)
    message = message_in(channel)
    restart_with_missed(client, channel, [message])
    asyncio.run(client.on_message(message))
    assert channel.sent == [("pong", None)]
    assert client.ledger.cursor(channel.id) == message.id


def test_an_answer_interrupted_by_a_crash_is_finished(tmp_path):
    channel = ReadableChannel()
    client, _ = build_client(tmp_path, ANSWER)
    message = message_in(channel)
    client.ledger.claim(message.id, channel.id)
    client.ledger.begin_turn(message.id)
    restart_with_missed(client, channel, [])
    assert channel.sent == [("pong", None)]
    assert client.ledger.unfinished_messages() == []


def test_a_finished_answer_is_sent_without_asking_the_model_again(tmp_path):
    channel = ReadableChannel()
    client, _ = build_client(tmp_path, "exit 3")
    message = message_in(channel)
    client.ledger.claim(message.id, channel.id)
    client.ledger.record_answer(message.id, "ready")
    restart_with_missed(client, channel, [])
    assert channel.sent == [("ready", None)]


def test_a_failed_direct_request_is_marked_and_room_chat_is_not(tmp_path):
    channel = ReadableChannel()
    client, _ = build_client(tmp_path, "exit 3")
    room_chat = message_in(channel)
    direct = message_in(channel)
    direct.mentions = [client.user]
    asyncio.run(client.on_message(room_chat))
    asyncio.run(client.on_message(direct))
    assert room_chat.reactions == []
    assert direct.reactions == [bridge.FAILED_TURN_REACTION]
    assert channel.sent == []


def test_a_thread_follows_the_rules_of_its_channel(tmp_path):
    channel = ReadableChannel()
    client, _ = build_client(tmp_path, ANSWER)
    allowed_thread = ReadableChannel()
    allowed_thread.id, allowed_thread.parent_id = 7, channel.id
    unknown_thread = ReadableChannel()
    unknown_thread.id, unknown_thread.parent_id = 8, 9
    asyncio.run(client.on_message(message_in(allowed_thread)))
    asyncio.run(client.on_message(message_in(unknown_thread)))
    assert allowed_thread.sent == [("pong", None)]
    assert unknown_thread.sent == []


def test_a_message_arriving_before_ready_is_answered_once(tmp_path):
    channel = ReadableChannel()
    client, _ = build_client(tmp_path, f"sleep 0.3; {ANSWER}")
    message = message_in(channel)
    client.get_channel = lambda _: channel

    async def connect_while_a_message_arrives():
        reply = asyncio.create_task(client.on_message(message))
        while (
            client.conversations.in_channel("").running_turn.seconds_running() is None
        ):
            await asyncio.sleep(0)
        await client.on_ready()
        await reply

    async def find_missed(*_):
        return []

    original = bridge.missed_messages
    bridge.missed_messages = find_missed
    try:
        asyncio.run(connect_while_a_message_arrives())
    finally:
        bridge.missed_messages = original
    assert channel.sent == [("pong", None)]


def test_a_placeholder_for_silence_leaves_no_mark_on_a_mention(tmp_path):
    channel = ReadableChannel()
    client, _ = build_client(
        tmp_path, "printf '(no reply)' > \"$CLAWDE_CHANNEL_REPLY_FILE\""
    )
    message = message_in(channel)
    message.mentions = [client.user]
    asyncio.run(client.on_message(message))
    assert channel.sent == []
    assert message.reactions == []
    assert client.ledger.unfinished_messages() == []
