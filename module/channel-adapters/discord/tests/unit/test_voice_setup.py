import json
from types import SimpleNamespace

import pytest

from voice.voice_setup import VoiceSetupInvalid, open_session_for


def launch_config_with(tmp_path, commands):
    path = tmp_path / "launch.json"
    path.write_text(
        json.dumps(
            {
                "declared_harness": "codex",
                "harness_fallback_chain": ["codex"],
                "harness_launch_commands": {},
                "harness_one_shot_turn_commands": {},
                "harness_open_session_commands": commands,
            }
        )
    )
    return str(path)


def options_with(tmp_path):
    instructions = tmp_path / "instructions.md"
    instructions.write_text("be brief")
    return SimpleNamespace(instructions_file=str(instructions), model="m", effort="low")


def test_the_open_session_runs_the_harness_command_not_its_name(tmp_path):
    launch_config = launch_config_with(tmp_path, {"codex": "exec codex app-server"})
    session = open_session_for(
        options_with(tmp_path), launch_config, str(tmp_path), str(tmp_path), None
    )
    assert session.connection.command == [
        "bash",
        "-o",
        "pipefail",
        "-c",
        "exec codex app-server",
    ]
    assert session.specifications["call"].developer_instructions == "be brief"


def test_a_harness_without_an_open_session_command_fails_loudly(tmp_path):
    launch_config = launch_config_with(tmp_path, {})
    with pytest.raises(VoiceSetupInvalid):
        open_session_for(
            options_with(tmp_path), launch_config, str(tmp_path), str(tmp_path), None
        )
