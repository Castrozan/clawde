import asyncio

from channel_turn import progress

from .discord_bridge_test_support import (
    RecordingChannel,
    StubMessage,
    bridge,
    build_client,
)

COUNT_TURNS_SEEN_TOGETHER = """
touch "running-$$"
for _ in $(seq 20); do
  seen=$(ls | grep -c running-)
  [ "$seen" -ge 2 ] && break
  sleep 0.05
done
sleep 0.2
rm "running-$$"
printf '{"action":"reply","text":"%s"}' "$seen" > "$CLAWDE_CHANNEL_REPLY_FILE"
"""
SLOW_COMMAND_STEP = """
echo command >> "$CLAWDE_CHANNEL_PROGRESS_FILE"
sleep 0.5
printf '{"action":"%s","text":"%s"}' > "$CLAWDE_CHANNEL_REPLY_FILE"
"""


def two_channels():
    first, second = RecordingChannel(), RecordingChannel()
    second.id = first.id + 1
    return first, second


def answer_together(client, *channels):
    async def answer():
        messages = [StubMessage(channel, clean_content="hello") for channel in channels]
        await asyncio.gather(*map(client.answer_claimed_message, messages))

    asyncio.run(answer())


def answer_slowly(tmp_path, monkeypatch, action, text, in_direct_message=True):
    monkeypatch.setattr(progress, "SECONDS_BEFORE_PROGRESS", 0.1)
    monkeypatch.setattr(progress, "SECONDS_BETWEEN_UPDATES", 0.05)
    client, _ = build_client(tmp_path, SLOW_COMMAND_STEP % (action, text))
    client.shows_progress = True
    message = StubMessage(RecordingChannel(), clean_content="hello")
    if in_direct_message:
        message.guild = None
    asyncio.run(client.answer_claimed_message(message))
    return client, message


def test_channels_with_their_own_conversations_are_answered_together(tmp_path):
    client, _ = build_client(tmp_path, COUNT_TURNS_SEEN_TOGETHER)
    client.conversations = bridge.Conversations(True, 2)
    first, second = two_channels()
    answer_together(client, first, second)
    assert [first.sent[0][0], second.sent[0][0]] == ["2", "2"]


def test_the_limit_on_replies_holds_across_channels(tmp_path):
    client, _ = build_client(tmp_path, COUNT_TURNS_SEEN_TOGETHER)
    client.conversations = bridge.Conversations(True, 1)
    first, second = two_channels()
    answer_together(client, first, second)
    assert [first.sent[0][0], second.sent[0][0]] == ["1", "1"]


def test_messages_of_one_channel_are_answered_one_at_a_time(tmp_path):
    client, _ = build_client(tmp_path, COUNT_TURNS_SEEN_TOGETHER)
    client.conversations = bridge.Conversations(True, 2)
    channel = RecordingChannel()
    answer_together(client, channel, channel)
    assert [content for content, _ in channel.sent] == ["1", "1"]


def test_a_long_reply_shows_its_step_and_leaves_only_the_answer(tmp_path, monkeypatch):
    client, message = answer_slowly(tmp_path, monkeypatch, "reply", "done")
    channel = message.channel
    assert channel.deleted == ["-# Running a command, step 1 (0s)"]
    assert channel.edits
    assert [content for content, _ in channel.sent] == ["done"]
    assert client.ledger.progress_of(message.id) is None


def test_a_silent_turn_leaves_no_progress_behind(tmp_path, monkeypatch):
    _, message = answer_slowly(tmp_path, monkeypatch, "silence", "")
    assert message.channel.deleted
    assert message.channel.sent == []


def test_progress_is_not_shown_to_a_channel_that_did_not_ask(tmp_path, monkeypatch):
    _, message = answer_slowly(
        tmp_path, monkeypatch, "reply", "done", in_direct_message=False
    )
    assert message.channel.deleted == []
    assert [content for content, _ in message.channel.sent] == ["done"]
