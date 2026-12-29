import asyncio
import json
import tempfile

import pytest
from discord_hub_test_support import BOT_NAME, CLAUDE_HOLDER, HubFixture
from hub.discord_command import format_seats
from hub.hub_config import load_hub_config
from hub.hub_errors import HubError
from hub.hub_operations import HubOperations
from hub.socket_forwarded_bot import SocketForwardedBot
from hub.socket_server import serve_unix_socket


def write_config(tmp_path, bots):
    path = tmp_path / "hub.json"
    path.write_text(
        json.dumps(
            {
                "owner_id": 1,
                "bots": bots,
                "state_directory": "/state",
                "socket_directory": "/sockets",
            }
        )
    )
    return str(path)


def test_a_bot_entry_names_a_token_file_or_a_socket(tmp_path):
    config = load_hub_config(
        write_config(
            tmp_path,
            [
                {"name": "a", "token_file": "/t"},
                {"name": "monster", "socket": "/s"},
            ],
        )
    )
    assert [(bot.token_file, bot.socket) for bot in config.bots] == [
        ("/t", None),
        (None, "/s"),
    ]


@pytest.mark.parametrize(
    "entry",
    [{"name": "a"}, {"name": "a", "token_file": "/t", "socket": "/s"}],
)
def test_a_bot_entry_with_neither_or_both_is_refused(tmp_path, entry):
    with pytest.raises(HubError):
        load_hub_config(write_config(tmp_path, [entry]))


async def with_bridge(scenario):
    received = []

    async def bridge_handler(request):
        received.append(request)
        if request["verb"] == "call" and request["path"] == "/denied":
            return {
                "ok": False,
                "error": "discord answered 403",
                "detail": {"status": 403},
            }
        return {"ok": True, "result": {"relayed": request["verb"]}}

    directory = tempfile.mkdtemp(prefix="fw")
    path = directory + "/bridge.sock"
    server = await serve_unix_socket(path, bridge_handler, lambda: [])
    try:
        await scenario(path, received)
    finally:
        server.close()


def operations_for(tmp_path, socket_path):
    fixture = HubFixture(tmp_path)
    connections = {"monster": SocketForwardedBot("monster", socket_path)}
    return fixture, HubOperations(
        fixture.store, fixture.queue, connections, lambda bot: None
    )


def test_say_reply_react_and_call_are_forwarded_to_the_named_socket(tmp_path):
    async def scenario(path, received):
        _, operations = operations_for(tmp_path, path)
        for request in (
            {"verb": "say", "bot": "monster", "channel": 1, "text": "hi"},
            {"verb": "reply", "bot": "monster", "message_id": 2, "text": "yes"},
            {"verb": "react", "bot": "monster", "message_id": 2, "emoji": "x"},
            {"verb": "call", "bot": "monster", "method": "GET", "path": "/users/@me"},
        ):
            answer = await operations.handle(request)
            assert answer == {"ok": True, "result": {"relayed": request["verb"]}}
        assert [request["verb"] for request in received] == [
            "say",
            "reply",
            "react",
            "call",
        ]
        assert all("bot" not in request for request in received)

    asyncio.run(with_bridge(scenario))


def test_the_bridges_refusal_comes_back_with_its_detail(tmp_path):
    async def scenario(path, received):
        _, operations = operations_for(tmp_path, path)
        answer = await operations.handle(
            {"verb": "call", "bot": "monster", "method": "GET", "path": "/denied"}
        )
        assert answer["ok"] is False
        assert answer["detail"] == {"status": 403}

    asyncio.run(with_bridge(scenario))


def test_seats_shows_a_forwarded_bot_as_held_permanently(tmp_path):
    async def scenario(path, received):
        _, operations = operations_for(tmp_path, path)
        answer = await operations.handle({"verb": "seats"})
        seat = answer["result"][0]
        assert seat["permanent_holder"]
        assert "held permanently" in format_seats(answer["result"])

    asyncio.run(with_bridge(scenario))


def test_take_free_and_give_are_refused_for_a_forwarded_bot(tmp_path):
    async def scenario(path, received):
        _, operations = operations_for(tmp_path, path)
        for verb in ("take", "free", "give"):
            answer = await operations.handle(
                {"verb": verb, "bot": "monster", "holder": CLAUDE_HOLDER.to_dict()}
            )
            assert answer["ok"] is False
            assert "held permanently" in answer["error"]
        assert received == []
        assert BOT_NAME

    asyncio.run(with_bridge(scenario))
