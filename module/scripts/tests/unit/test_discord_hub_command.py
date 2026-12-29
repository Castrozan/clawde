import json

import pytest
from discord_hub_test_support import RecordingRunner
from hub.command_parsing import parse_command
from hub.command_requests import build_request
from hub.command_runner import CommandResult
from hub.discord_route import split_request_path
from hub.hub_errors import HubError
from hub.remote_relay import relay_through_host
from hub.socket_choice import choose_socket

LISTING = json.dumps(
    {
        "worker": {
            "harness": "claude",
            "paneId": "block:one",
            "sessionId": "sess-1",
            "name": "worker",
        }
    }
)


def request_for(tokens, environment=None, listing=LISTING, files=None):
    runner = RecordingRunner(CommandResult(0, listing, ""))
    return build_request(parse_command(tokens), environment or {}, runner, "chise")


def test_help_prints_the_usage_and_succeeds(monkeypatch, capsys):
    from hub import discord_command

    monkeypatch.setattr("sys.argv", ["discord", "--help"])
    assert discord_command.main() == 0
    assert capsys.readouterr().out.startswith("usage: discord")


def test_reply_joins_every_text_argument_with_a_space():
    request = request_for(["reply", "42", "one", "two", "three four"])
    assert request["text"] == "one two three four"
    assert request["message_id"] == 42


def test_text_may_hold_words_that_look_like_options():
    request = request_for(["reply", "42", "list:", "--all", "-x", "done"])
    assert request["text"] == "list: --all -x done"


def test_files_come_only_through_the_file_option(tmp_path):
    attachment = tmp_path / "note.txt"
    attachment.write_text("data")
    request = request_for(["reply", "42", str(attachment), "--file", str(attachment)])
    assert request["text"] == str(attachment)
    assert [entry["name"] for entry in request["files"]] == ["note.txt"]


def test_say_takes_a_channel_then_text():
    request = request_for(["say", "7", "hello", "world"])
    assert (request["channel"], request["text"]) == (7, "hello world")


def test_call_parses_the_json_body_and_keeps_method_and_path():
    request = request_for(["call", "POST", "/channels/1/messages", '{"content": "x"}'])
    assert request["method"] == "POST"
    assert request["path"] == "/channels/1/messages"
    assert request["body"] == {"content": "x"}


def test_call_with_broken_json_is_refused():
    with pytest.raises(HubError):
        request_for(["call", "POST", "/x", "{nope"])


def test_take_finds_the_calling_session_from_rex_block_or_herdr_pane():
    for variable in ("REX_BLOCK", "HERDR_PANE_ID"):
        request = request_for(
            ["take", "alpha", "--answer", "everyone", "--name", "Scout"],
            {variable: "block:one"},
        )
        assert request["holder"]["pane"] == "block:one"
        assert request["holder"]["harness"] == "claude"
        assert request["answer"] == "everyone"
        assert request["name"] == "Scout"


def test_take_for_opencode_uses_its_session_variable():
    request = request_for(["take", "alpha"], {"OPENCODE_SESSION_ID": "ses_9"})
    assert request["holder"]["harness"] == "opencode"
    assert request["holder"]["session"] == "ses_9"


def test_take_outside_any_listed_session_is_refused():
    with pytest.raises(HubError):
        request_for(["take", "alpha"], {"REX_BLOCK": "block:unknown"})


def test_give_resolves_a_session_by_name():
    request = request_for(["give", "alpha", "worker"])
    assert request["holder"]["pane"] == "block:one"


def test_the_bot_socket_variable_beats_the_operator_socket():
    environment = {
        "DISCORD_HUB_SOCKET": "/run/bot.sock",
        "DISCORD_HUB_OPERATOR_SOCKET": "/run/operator.sock",
    }
    assert choose_socket(environment) == "/run/bot.sock"
    del environment["DISCORD_HUB_SOCKET"]
    assert choose_socket(environment) == "/run/operator.sock"


def test_a_remote_host_runs_the_command_there_over_ssh():
    runner = RecordingRunner(CommandResult(0, '{"ok": true, "result": 1}', ""))
    answer = relay_through_host("chise", {"verb": "seats"}, runner)
    argv, stdin = runner.calls[0]
    assert argv == ["ssh", "-o", "BatchMode=yes", "chise", "discord", "relay"]
    assert json.loads(stdin) == {"verb": "seats"}
    assert answer["ok"]


def test_options_before_the_verb_are_accepted():
    command = parse_command(["--bot", "alpha", "react", "5", "👍"])
    assert command.option("--bot") == "alpha"
    assert command.words == ["5", "👍"]


def test_unknown_options_on_non_text_verbs_are_refused():
    with pytest.raises(HubError):
        parse_command(["free", "alpha", "--force"])


def test_route_splitting_keeps_rate_limit_major_parameters():
    route = split_request_path("/channels/123/messages?limit=5")
    assert route.template == "/channels/{channel_id}/messages"
    assert route.parameters == {"channel_id": "123"}
    assert route.query == {"limit": "5"}
    plain = split_request_path("/users/@me")
    assert (plain.template, plain.parameters) == ("/users/@me", {})


def test_take_carries_hear_and_events_options():
    request = request_for(
        ["take", "alpha", "--hear", "all", "--events", "voice,members"],
        {"OPENCODE_SESSION_ID": "ses_9"},
    )
    assert request["hear"] == "all"
    assert request["events"] == "voice,members"


def test_the_turn_sandbox_shows_the_hub_socket_but_never_the_bot_token():
    from channel_turn.sandbox import environment_visible_to_the_turn

    visible = environment_visible_to_the_turn(
        {
            "DISCORD_HUB_SOCKET": "/state/hub.sock",
            "DISCORD_BOT_TOKEN": "secret",
            "PATH": "/bin",
        }
    )
    assert visible["DISCORD_HUB_SOCKET"] == "/state/hub.sock"
    assert "DISCORD_BOT_TOKEN" not in visible
