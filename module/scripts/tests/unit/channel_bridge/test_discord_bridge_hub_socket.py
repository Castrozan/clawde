import asyncio
import json
import os
import tempfile

from .discord_bridge_test_support import RecordingChannel, StubMessage, build_client

TOKEN = "bridge-token-value"


async def ask(path, request):
    reader, writer = await asyncio.open_unix_connection(path)
    writer.write((json.dumps(request) + "\n").encode())
    await writer.drain()
    answer = json.loads(await reader.readline())
    writer.close()
    return answer


class ReferenceRecordingChannel(RecordingChannel):
    def __init__(self):
        super().__init__()
        self.references = []

    async def send(self, content, files=None, silent=False, reference=None):
        self.references.append(reference)
        return await super().send(content, files=files, silent=silent)


def serving_client(tmp_path, monkeypatch):
    client, _ = build_client(tmp_path, "true")
    client.hub_socket_path = os.path.join(tempfile.mkdtemp(prefix="br"), "hub.sock")
    monkeypatch.setenv("DISCORD_BOT_TOKEN", TOKEN)
    channel = ReferenceRecordingChannel()

    async def fetch_channel(identifier):
        return channel

    async def call(method, path, body):
        return {"method": method, "path": path, "token": TOKEN}

    client.fetch_channel = fetch_channel
    client.call = call
    return client, channel


def with_socket(client, scenario):
    async def run():
        await client.serve_hub_socket()
        try:
            await scenario(client.hub_socket_path)
        finally:
            client.hub_server.close()

    asyncio.run(run())


def test_the_bridge_serves_say_call_and_seats_as_its_own_bot(tmp_path, monkeypatch):
    client, channel = serving_client(tmp_path, monkeypatch)

    async def scenario(path):
        said = await ask(path, {"verb": "say", "channel": channel.id, "text": "hi"})
        assert said["ok"]
        assert [text for text, _ in channel.sent] == ["hi"]
        called = await ask(
            path, {"verb": "call", "method": "get", "path": "/users/@me"}
        )
        assert called["result"]["path"] == "/users/@me"
        assert TOKEN not in json.dumps(called)
        seats = await ask(path, {"verb": "seats"})
        assert seats["result"][0]["permanent_holder"] == "monster"

    with_socket(client, scenario)


def test_take_free_and_give_are_refused_with_a_clear_error(tmp_path, monkeypatch):
    client, _ = serving_client(tmp_path, monkeypatch)

    async def scenario(path):
        for verb in ("take", "free", "give"):
            answer = await ask(path, {"verb": verb, "holder": {}})
            assert not answer["ok"]
            assert "held permanently by monster" in answer["error"]

    with_socket(client, scenario)


def test_reply_finds_the_channel_of_a_message_the_bridge_saw(tmp_path, monkeypatch):
    client, channel = serving_client(tmp_path, monkeypatch)
    message = StubMessage(channel)
    client.recent_messages.remember(message.id, channel.id)

    async def scenario(path):
        answer = await ask(
            path, {"verb": "reply", "message_id": message.id, "text": "yes"}
        )
        assert answer["ok"], answer
        assert channel.references[0].fields["message_id"] == message.id

    with_socket(client, scenario)
