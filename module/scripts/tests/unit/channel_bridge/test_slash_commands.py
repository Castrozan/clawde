import asyncio
import types

from .discord_bridge_test_support import (
    RecordingChannel,
    StubMessage,
    bridge,
    build_client,
)

OPERATOR = 284143065877184512
ANSWER = 'printf \'{"action":"reply","text":"%s"}\' "$CLAWDE_CHANNEL_SESSION_CONTINUATION" > "$CLAWDE_CHANNEL_REPLY_FILE"'


class RecordingInteraction:
    def __init__(self, user_identifier):
        self.user = types.SimpleNamespace(id=user_identifier)
        self.response = types.SimpleNamespace(defer=self.defer)
        self.followup = types.SimpleNamespace(send=self.send)
        self.answers = []

    async def defer(self, **_):
        return None

    async def send(self, content, ephemeral):
        assert ephemeral
        self.answers.append(content)


def test_only_the_operator_may_use_a_command(tmp_path):
    import slash_commands

    client, _ = build_client(tmp_path, ANSWER)
    client.access_document_reader = lambda: {"allowFrom": [str(OPERATOR)]}
    respond = slash_commands.operator_command(
        client, lambda _: client.stop_current_turn("")
    )
    operator, guest = RecordingInteraction(OPERATOR), RecordingInteraction(5)
    asyncio.run(respond(operator))
    asyncio.run(respond(guest))
    assert operator.answers == ["Nothing is running."]
    assert guest.answers == [slash_commands.REFUSAL]


def test_stopping_a_reply_posts_nothing_and_leaves_nothing_to_resume(tmp_path):
    channel = RecordingChannel()
    client, _ = build_client(tmp_path, "sleep 60")

    async def stop_once_running():
        reply = asyncio.create_task(
            client.on_message(StubMessage(channel, clean_content="hello"))
        )
        while (
            client.conversations.in_channel("").running_turn.seconds_running() is None
        ):
            await asyncio.sleep(0.01)
        answer = await client.stop_current_turn("")
        await asyncio.wait_for(reply, 10)
        return answer

    assert asyncio.run(stop_once_running()) == "Stopped the current reply."
    assert channel.sent == []
    assert client.ledger.unfinished_messages() == []
    assert not (tmp_path / "harness-productivity" / "monster.json").exists()


def test_a_new_conversation_forgets_the_previous_one(tmp_path):
    channel = RecordingChannel()
    client, _ = build_client(tmp_path, ANSWER.replace("%s", "said%s"))
    for _ in range(2):
        asyncio.run(client.on_message(StubMessage(channel, clean_content="hello")))
    asyncio.run(client.start_new_conversation(str(channel.id)))
    asyncio.run(client.on_message(StubMessage(channel, clean_content="hello")))
    assert [content for content, _ in channel.sent] == ["said", "said1", "said"]


def test_status_names_the_active_agent(tmp_path):
    client, _ = build_client(tmp_path, ANSWER)
    status = asyncio.run(client.describe_status(""))
    assert "Agent: codex" in status
    assert "Now: idle" in status


def test_channels_with_their_own_conversations_are_renewed_one_at_a_time(tmp_path):
    first, second = RecordingChannel(), RecordingChannel()
    second.id = first.id + 1
    client, _ = build_client(tmp_path, ANSWER.replace("%s", "said%s"))
    client.conversations = bridge.Conversations(True, 2)
    client.access_document_reader = lambda: {
        "groups": {
            str(channel.id): {"requireMention": False, "allowFrom": []}
            for channel in (first, second)
        }
    }
    for channel in (first, first, second, second):
        asyncio.run(client.on_message(StubMessage(channel, clean_content="hello")))
    asyncio.run(client.start_new_conversation(str(first.id)))
    for channel in (first, second):
        asyncio.run(client.on_message(StubMessage(channel, clean_content="hello")))
    assert [content for content, _ in first.sent] == ["said", "said1", "said"]
    assert [content for content, _ in second.sent] == ["said", "said1", "said1"]
