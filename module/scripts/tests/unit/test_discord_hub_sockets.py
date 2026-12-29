import asyncio
import json
import os
import stat
import tempfile

from discord_hub_test_support import (
    BOT_NAME,
    CLAUDE_HOLDER,
    FakeConnection,
    HubFixture,
)
from hub.hub_operations import HubOperations
from hub.socket_paths import bot_socket_path, operator_socket_path
from hub.socket_server import serve_unix_socket

TOKEN = "secret-token-value"


async def ask(path, request):
    reader, writer = await asyncio.open_unix_connection(path)
    writer.write((json.dumps(request) + "\n").encode())
    await writer.drain()
    line = await reader.readline()
    writer.close()
    return json.loads(line)


async def with_servers(tmp_path, scenario):
    fixture = HubFixture(tmp_path, bots=("alpha", "beta"))
    connections = {"alpha": FakeConnection(), "beta": FakeConnection()}
    operations = HubOperations(
        fixture.store, fixture.queue, connections, lambda bot: None
    )
    directory = tempfile.mkdtemp(prefix="hub")
    servers = [
        await serve_unix_socket(
            operator_socket_path(directory),
            lambda request: operations.handle(request),
            lambda: [TOKEN],
        )
    ]
    for name in connections:
        servers.append(
            await serve_unix_socket(
                bot_socket_path(directory, name),
                lambda request, name=name: operations.handle(request, name),
                lambda: [TOKEN],
            )
        )
    try:
        await scenario(directory, connections)
    finally:
        for server in servers:
            server.close()


def test_every_socket_is_private_to_the_user(tmp_path):
    async def scenario(directory, connections):
        for name in ("operator.sock", "bot-alpha.sock", "bot-beta.sock"):
            mode = stat.S_IMODE(os.stat(os.path.join(directory, name)).st_mode)
            assert mode == 0o600

    asyncio.run(with_servers(tmp_path, scenario))


def test_a_bot_socket_acts_only_as_its_bot(tmp_path):
    async def scenario(directory, connections):
        own = await ask(
            bot_socket_path(directory, "alpha"),
            {"verb": "say", "channel": 5, "text": "hi"},
        )
        assert own["ok"]
        assert connections["alpha"].sent and not connections["beta"].sent
        other = await ask(
            bot_socket_path(directory, "alpha"),
            {"verb": "say", "bot": "beta", "channel": 5, "text": "hi"},
        )
        assert not other["ok"]
        assert not connections["beta"].sent

    asyncio.run(with_servers(tmp_path, scenario))


def test_a_bot_socket_lists_only_its_own_seat(tmp_path):
    async def scenario(directory, connections):
        seats = await ask(bot_socket_path(directory, "alpha"), {"verb": "seats"})
        assert [seat["bot"] for seat in seats["result"]] == ["alpha"]

    asyncio.run(with_servers(tmp_path, scenario))


def test_the_operator_socket_reaches_every_bot(tmp_path):
    async def scenario(directory, connections):
        path = operator_socket_path(directory)
        await ask(path, {"verb": "say", "bot": "beta", "channel": 5, "text": "hi"})
        assert connections["beta"].sent
        seats = await ask(path, {"verb": "seats"})
        assert [seat["bot"] for seat in seats["result"]] == ["alpha", "beta"]

    asyncio.run(with_servers(tmp_path, scenario))


def test_a_token_never_leaves_in_an_answer(tmp_path):
    async def scenario(directory, connections):
        answer = await ask(
            operator_socket_path(directory),
            {"verb": "call", "bot": "alpha", "method": "get", "path": "/users/@me"},
        )
        assert answer["ok"]
        assert TOKEN not in json.dumps(answer)
        assert "[redacted]" in json.dumps(answer)

    asyncio.run(with_servers(tmp_path, scenario))


def test_call_passes_method_path_and_body_without_filtering(tmp_path):
    async def scenario(directory, connections):
        await ask(
            operator_socket_path(directory),
            {
                "verb": "call",
                "bot": "alpha",
                "method": "delete",
                "path": "/channels/1",
                "body": {"x": 1},
            },
        )
        assert connections["alpha"].calls == [("DELETE", "/channels/1", {"x": 1})]

    asyncio.run(with_servers(tmp_path, scenario))


def test_reply_finds_the_bot_and_channel_from_the_message_id(tmp_path):
    from discord_hub_test_support import make_message

    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    asyncio.run(fixture.receive(make_message(41, channel_id=8)))
    connection = FakeConnection()
    operations = HubOperations(
        fixture.store, fixture.queue, {BOT_NAME: connection}, lambda b: None
    )
    answer = asyncio.run(
        operations.handle({"verb": "reply", "message_id": 41, "text": "yes"})
    )
    assert answer["ok"]
    assert connection.sent == [(8, "yes", [], [], 41)]
