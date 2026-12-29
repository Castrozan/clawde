import json
import os
import sys
import tempfile
from pathlib import Path

from channel_turn.execution import run_one_turn
from channel_turn.session import read_channel_session_identifier

NAMED_BY_THE_HARNESS = {"codex": "codex-session", "opencode": "opencode-session"}

commands = json.loads(Path(sys.argv[1]).read_text())["harness_one_shot_turn_commands"]
with tempfile.TemporaryDirectory() as directory:
    for harness, command in commands.items():
        cases = [
            (json.dumps({"action": "reply", "text": "public answer"}), "public answer"),
            (json.dumps({"action": "silence", "text": ""}), ""),
            (json.dumps({"action": [], "text": "bad"}), ""),
            ("", ""),
            ("*(no reply)*", ""),
        ]
        for reply, expected in cases:
            os.environ["FIXTURE_REPLY"] = reply
            os.environ["FIXTURE_FAILURE"] = "0"
            result = run_one_turn(
                command, directory, str(Path(directory) / harness), "hello"
            )
            assert result.succeeded, (harness, result)
            assert result.reply == expected, (harness, result)
            conversation = read_channel_session_identifier(
                str(Path(directory) / harness)
            )
            assert conversation == NAMED_BY_THE_HARNESS.get(harness, conversation)
        os.environ["FIXTURE_REPLY"] = json.dumps(
            {"action": "reply", "text": "incomplete text"}
        )
        os.environ["FIXTURE_FAILURE"] = "1"
        result = run_one_turn(
            command, directory, str(Path(directory) / harness), "hello"
        )
        assert not result.succeeded, (harness, result)
        assert not result.reply, (harness, result)
        print(f"{harness}: reply, silence, placeholder and failure verified")
