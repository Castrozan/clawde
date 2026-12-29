import os

from channel_turn import execution
from channel_turn.sandbox import (
    TurnNetwork,
    TurnSandbox,
    environment_visible_to_the_turn,
)


def sandbox_for(tmp_path, executable="bwrap", pasta="pasta"):
    return TurnSandbox(
        executable=executable,
        home_directory=str(tmp_path),
        read_only_paths=(str(tmp_path / "instructions.md"),),
        writable_directories=(str(tmp_path / "workspace"),),
        writable_files=(str(tmp_path / "auth.json"),),
        network=TurnNetwork(pasta, "ip", "/bin/sh", (5055,)),
    )


def mounts_in(arguments, kind):
    return [
        arguments[position + 1]
        for position, argument in enumerate(arguments)
        if argument == kind
    ]


def test_a_sandboxed_turn_may_write_only_what_it_was_given(tmp_path):
    arguments = sandbox_for(tmp_path).command_prefix(str(tmp_path))
    assert mounts_in(arguments, "--bind") == [
        str(tmp_path / "auth.json"),
        str(tmp_path / "workspace"),
        str(tmp_path),
    ]
    assert str(tmp_path) in mounts_in(arguments, "--tmpfs")
    assert arguments[-1] == "--"
    assert mounts_in(arguments, "--uid") == [str(os.getuid())]
    assert os.path.isdir(tmp_path / "workspace")


def test_a_sandboxed_turn_reaches_only_the_listed_local_port(tmp_path):
    arguments = sandbox_for(tmp_path).command_prefix(str(tmp_path))
    assert mounts_in(arguments, "--tcp-ns") == ["5055"]
    assert "--no-map-gw" in arguments
    script = arguments[arguments.index("-c") + 1]
    for private_range in ("10.0.0.0/8", "100.64.0.0/10", "192.168.0.0/16"):
        assert f"route add unreachable {private_range}" in script


def test_a_sandboxed_turn_sees_no_secret_from_the_environment():
    visible = environment_visible_to_the_turn(
        {
            "PATH": "/bin",
            "DISCORD_BOT_TOKEN": "secret",
            "SSH_AUTH_SOCK": "/agent",
            "CLAWDE_CHANNEL_PROMPT": "hello",
        }
    )
    assert visible == {"PATH": "/bin", "CLAWDE_CHANNEL_PROMPT": "hello"}


def test_no_turn_ever_inherits_the_bot_token(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "secret")
    environment = execution.build_turn_environment(
        "hi", "/reply", "/session", False, "id", "1", "/progress"
    )
    assert "DISCORD_BOT_TOKEN" not in environment


def test_the_turn_runs_through_the_sandbox_command(tmp_path):
    recorder = tmp_path / "recorder"
    recorder.write_text(
        '#!/bin/sh\necho used > "$(dirname "$0")/used"\n'
        'while [ "$1" != "--" ]; do shift; done\nshift\nexec "$@"\n'
    )
    network = tmp_path / "network"
    network.write_text(
        '#!/bin/sh\nwhile [ "$1" != "turn-network" ]; do shift; done\nshift\nexec "$@"\n'
    )
    network.chmod(0o755)
    recorder.chmod(0o755)
    (tmp_path / "workspace").mkdir()
    result = execution.run_one_turn(
        'printf \'{"action":"reply","text":"pong"}\' > "$CLAWDE_CHANNEL_REPLY_FILE"',
        str(tmp_path / "workspace"),
        str(tmp_path / "state"),
        "hello",
        sandbox=sandbox_for(tmp_path, str(recorder), str(network)),
    )
    assert result.reply == "pong"
    assert (tmp_path / "used").exists()
