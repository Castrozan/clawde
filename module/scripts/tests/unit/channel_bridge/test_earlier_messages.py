import asyncio
import datetime
import json
import types

from channel_turn import execution as harness_turn
from channel_turn.earlier_messages import EarlierMessages

from .discord_bridge_test_support import RecordingChannel, read_earlier_messages

BOT = 7
ECHO_THE_PROMPT = (
    'python3 -c \'import json, os; print(json.dumps({"action": "reply", '
    '"text": os.environ["CLAWDE_CHANNEL_PROMPT"]}))\' > "$CLAWDE_CHANNEL_REPLY_FILE"'
)


def turn(tmp_path, chat_id, newest, asked, messages=(), **options):
    def read_since(seen):
        asked.append(seen)
        return list(messages)

    return harness_turn.run_one_turn(
        ECHO_THE_PROMPT,
        str(tmp_path),
        str(tmp_path / "state"),
        "envelope",
        earlier_messages=EarlierMessages(chat_id, newest, read_since),
        **options,
    ).reply


def message(identifier, author, content):
    return types.SimpleNamespace(
        id=identifier,
        author=types.SimpleNamespace(id=author, display_name=f"user {author}"),
        content=content,
        attachments=[],
        poll=None,
        embeds=[],
        created_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC),
    )


def test_each_channel_is_read_from_the_last_message_this_conversation_saw(tmp_path):
    asked = []
    turn(tmp_path, "1", 100, asked)
    turn(tmp_path, "1", 200, asked)
    turn(tmp_path, "2", 300, asked)
    turn(tmp_path, "1", 400, asked)
    assert asked == [None, 100, None, 200]


def test_a_fresh_conversation_reads_the_channel_again(tmp_path):
    asked = []
    turn(tmp_path, "1", 100, asked, instructions_fingerprint="old")
    turn(tmp_path, "1", 200, asked, instructions_fingerprint="new")
    assert asked == [None, None]


def test_earlier_messages_come_before_the_envelope(tmp_path):
    said = [{"name": "Ana", "content": "50"}]
    history, envelope = turn(tmp_path, "1", 100, [], said).split("\n")
    assert json.loads(history) == {
        "source": "discord_history",
        "chat_id": "1",
        "messages": said,
    }
    assert envelope == "envelope"
    assert turn(tmp_path, "1", 200, []) == "envelope"


def test_only_a_fresh_conversation_is_told_its_own_messages():
    channel = RecordingChannel()
    channel.said = [message(1, 5, "50"), message(2, BOT, "lower"), message(3, 5, "25")]

    def told(seen, newest):
        read = asyncio.run(
            read_earlier_messages(channel, seen, newest, BOT, lambda _: True)
        )
        return [(line["content"], line.get("you", False)) for line in read]

    assert told(None, 3) == [("50", False), ("lower", True)]
    assert told(1, 4) == [("25", False)]


def test_people_the_channel_keeps_out_are_not_read():
    channel = RecordingChannel()
    channel.said = [
        message(1, 5, "allowed"),
        message(2, 6, "kept out"),
        message(3, BOT, "own"),
    ]
    read = asyncio.run(
        read_earlier_messages(channel, None, 4, BOT, lambda author: author == 5)
    )
    assert [line["content"] for line in read] == ["allowed", "own"]
