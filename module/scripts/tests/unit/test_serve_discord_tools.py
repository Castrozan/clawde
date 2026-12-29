import json
import sys

import pytest
import serve_discord_tools

ACCESS_DOCUMENT = {"groups": {"111": {}, "222": {}}}


def run_main(tmp_path, monkeypatch, access_document):
    (tmp_path / "access.json").write_text(json.dumps(access_document))
    (tmp_path / "token").write_text("secret\n")
    launched = []
    monkeypatch.setattr(
        serve_discord_tools.os,
        "execve",
        lambda path, arguments, environment: launched.append((arguments, environment)),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "serve_discord_tools.py",
            "--server",
            "/bin/discord-mcp",
            "--token-file",
            str(tmp_path / "token"),
            "--state-directory",
            str(tmp_path),
            "--tools",
            "discord_get_messages",
        ],
    )
    serve_discord_tools.main()
    return launched[0]


def test_a_channel_turn_reaches_only_its_own_channel(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAWDE_CHANNEL_IDENTIFIER", "222")
    monkeypatch.setenv("DISCORD_MCP_ENABLE_REST", "1")

    arguments, environment = run_main(tmp_path, monkeypatch, ACCESS_DOCUMENT)

    assert arguments == ["/bin/discord-mcp"]
    assert environment["DISCORD_BOT_TOKEN"] == "secret"
    assert environment["DISCORD_MCP_ALLOWED_CHANNELS"] == "222"
    assert environment["DISCORD_MCP_TOOLS"] == "discord_get_messages"
    assert "DISCORD_MCP_ENABLE_REST" not in environment


def test_outside_a_turn_the_allowed_channels_apply(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAWDE_CHANNEL_IDENTIFIER", raising=False)

    _, environment = run_main(tmp_path, monkeypatch, ACCESS_DOCUMENT)

    assert environment["DISCORD_MCP_ALLOWED_CHANNELS"] == "111,222"


def test_no_allowed_channel_stops_the_server(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAWDE_CHANNEL_IDENTIFIER", raising=False)

    with pytest.raises(SystemExit, match="every channel"):
        run_main(tmp_path, monkeypatch, {})
