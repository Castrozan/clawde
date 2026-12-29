import asyncio
import importlib
import sys
import types

import pytest
from discord_stub_test_support import install_discord_stub

EVERY_FLAG = 1 << 13 | 1 << 15 | 1 << 19
ONLY_MESSAGE_TEXT = 1 << 19


class HubStopped(BaseException):
    pass


def load_bot_start():
    stub = install_discord_stub()
    stub.Client = type("Client", (), {})
    stub.Intents = types.SimpleNamespace(
        all=lambda: types.SimpleNamespace(
            presences=True, members=True, message_content=True, voice_states=True
        )
    )
    for module in ("hub.bot_connection", "hub.bot_start"):
        sys.modules.pop(module, None)
    return importlib.import_module("hub.bot_start")


class Connection:
    def __init__(self, intents, failure):
        self.intents = intents
        self.failure = failure
        self.closed = False

    async def start(self, token):
        raise self.failure

    async def close(self):
        self.closed = True


def bot_with_token(tmp_path):
    token_file = tmp_path / "token"
    token_file.write_text("secret-token")
    return types.SimpleNamespace(name="claude", token_file=str(token_file))


def run_until(waits_allowed, bot, failures, fetch_flags, capsys):
    bot_start = load_bot_start()
    opened, waits, tokens = [], [], {}

    def open_connection(_, intents):
        opened.append(Connection(intents, failures[len(opened)]))
        return opened[-1]

    async def wait(seconds):
        waits.append(seconds)
        if len(waits) == waits_allowed:
            raise HubStopped

    with pytest.raises(HubStopped):
        asyncio.run(
            bot_start.keep_bot_connected(
                bot, open_connection, tokens, fetch_flags, wait
            )
        )
    return opened, waits, tokens, capsys.readouterr().out


def test_a_bot_asks_only_for_what_its_application_allows(tmp_path, capsys):
    opened, _, tokens, output = run_until(
        1,
        bot_with_token(tmp_path),
        [RuntimeError("gone")],
        lambda token: ONLY_MESSAGE_TEXT,
        capsys,
    )
    intents = opened[0].intents
    assert (intents.presences, intents.members) == (False, False)
    assert (intents.message_content, intents.voice_states) == (True, True)
    assert tokens == {"claude": "secret-token"}
    assert "claude connects without presences, members" in output


def test_a_fully_allowed_bot_asks_for_everything(tmp_path, capsys):
    opened, _, _, output = run_until(
        1,
        bot_with_token(tmp_path),
        [RuntimeError("gone")],
        lambda token: EVERY_FLAG,
        capsys,
    )
    intents = opened[0].intents
    assert intents.presences and intents.members and intents.message_content
    assert "connects without" not in output


def test_a_bot_that_fails_is_closed_and_retried_alone(tmp_path, capsys):
    opened, waits, _, output = run_until(
        2,
        bot_with_token(tmp_path),
        [RuntimeError("first"), RuntimeError("second")],
        lambda token: EVERY_FLAG,
        capsys,
    )
    assert [connection.closed for connection in opened] == [True, True]
    assert waits == [120, 120]
    assert "claude is offline, next try in 120 s: first" in output
    assert "secret-token" not in output


def test_a_bot_waits_when_discord_cannot_be_reached(tmp_path, capsys):
    def unreachable(token):
        raise OSError("no network")

    opened, waits, _, output = run_until(
        1, bot_with_token(tmp_path), [], unreachable, capsys
    )
    assert opened == []
    assert waits == [120]
    assert "no network" in output
