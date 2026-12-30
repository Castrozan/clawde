import json
import pathlib
import sys
from types import SimpleNamespace

import pytest

from channel_turn import open_session
from channel_turn.app_server_connection import AppServerConnection
from channel_turn.open_session import OpenSession
from channel_turn.open_session_types import (
    OpenSessionDisabled,
    OpenSessionFailure,
    OpenThreadSpecification,
)
from channel_turn.sandbox import TurnNetwork, TurnSandbox

STUB_SERVER = str(pathlib.Path(__file__).with_name("open_session_stub_server.py"))
CALL_THREAD = "call"


def logged_methods(log_path):
    if not log_path.exists():
        return []
    return [json.loads(line) for line in log_path.read_text().splitlines()]


def open_stub_session(tmp_path, **keyword_arguments):
    log_path = tmp_path / "log.jsonl"
    session = OpenSession(
        [sys.executable, STUB_SERVER, str(log_path)],
        str(tmp_path),
        {"PATH": "/usr/bin:/bin"},
        **keyword_arguments,
    )
    session.register_thread(
        CALL_THREAD, OpenThreadSpecification("be brief", "a-model", str(tmp_path))
    )
    return session, log_path


def test_a_turn_returns_the_words_the_server_streamed(tmp_path):
    session, _ = open_stub_session(tmp_path)
    heard = []
    result = session.run_turn(CALL_THREAD, "hi", "low", heard.append)
    session.close()
    assert result.text == "ola mundo"
    assert result.succeeded
    assert heard == ["ola ", "mundo"]


def test_the_thread_starts_once_and_keeps_its_instructions(tmp_path):
    session, log_path = open_stub_session(tmp_path)
    session.run_turn(CALL_THREAD, "one", "low")
    session.run_turn(CALL_THREAD, "two", "low")
    session.close()
    starts = [
        entry for entry in logged_methods(log_path) if entry["method"] == "thread/start"
    ]
    assert len(starts) == 1
    assert starts[0]["params"]["developerInstructions"] == "be brief"
    assert starts[0]["params"]["sandbox"] == "danger-full-access"


def test_a_killed_server_is_replaced_and_the_thread_resumed(tmp_path):
    session, log_path = open_stub_session(tmp_path)
    session.run_turn(CALL_THREAD, "one", "low")
    session.connection.kill()
    session.connection.process.wait()
    result = session.run_turn(CALL_THREAD, "two", "low")
    session.close()
    methods = [entry["method"] for entry in logged_methods(log_path)]
    assert result.text == "ola mundo"
    assert methods.count("initialize") == 2
    assert methods.count("thread/start") == 1
    assert methods.count("thread/resume") == 1


def test_a_server_that_dies_during_a_turn_fails_the_turn(tmp_path):
    session, _ = open_stub_session(tmp_path)
    with pytest.raises(OpenSessionFailure):
        session.run_turn(CALL_THREAD, "DIE", "low")
    session.close()


def test_an_interrupted_turn_ends_with_the_interrupted_status(tmp_path):
    session, _ = open_stub_session(tmp_path)
    heard = []

    def interrupt_after_first_words(piece):
        heard.append(piece)
        session.interrupt(CALL_THREAD)

    result = session.run_turn(CALL_THREAD, "SLOW", "low", interrupt_after_first_words)
    session.close()
    assert result.interrupted
    assert result.text == "ola "


def test_interrupting_without_a_running_turn_does_nothing(tmp_path):
    session, _ = open_stub_session(tmp_path)
    assert session.interrupt(CALL_THREAD) is False


def test_a_silent_server_is_killed_and_the_turn_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(open_session, "SILENT_SERVER_SECONDS", 0.3)
    session, _ = open_stub_session(tmp_path)
    with pytest.raises(OpenSessionFailure):
        session.run_turn(CALL_THREAD, "SLOW", "low")
    session.close()


def restart_repeatedly(session):
    for _ in range(open_session.RESTARTS_ALLOWED + 1):
        session.ensure()
        session.connection.kill()
        session.connection.process.wait()


def test_too_many_restarts_turn_the_open_session_off(tmp_path):
    moments = iter([0, 10, 20, 30, 40])
    session, _ = open_stub_session(tmp_path, clock=lambda: next(moments))
    restart_repeatedly(session)
    with pytest.raises(OpenSessionDisabled):
        session.ensure()
    session.close()


def test_restarts_far_apart_are_not_counted_together(tmp_path):
    moments = iter([0, 700, 1400, 2100, 2800])
    session, _ = open_stub_session(tmp_path, clock=lambda: next(moments))
    restart_repeatedly(session)
    session.ensure()
    session.close()


def test_a_sandboxed_server_starts_behind_the_sandbox_prefix(tmp_path):
    sandbox = TurnSandbox(
        executable="bwrap",
        home_directory=str(tmp_path),
        read_only_paths=(),
        writable_directories=(str(tmp_path / "workspace"),),
        writable_files=(),
        network=TurnNetwork("pasta", "ip", "/bin/sh", ()),
    )
    connection = AppServerConnection(
        ["codex", "app-server"], str(tmp_path), {}, sandbox, str(tmp_path)
    )
    command = connection.launch_command()
    prefix = sandbox.command_prefix(connection.reply_directory)
    assert command[: len(prefix)] == prefix
    assert command[-2:] == ["codex", "app-server"]


def test_the_bot_token_never_reaches_the_server_environment(tmp_path):
    recorded = {}

    class FinishedProcess:
        stdin = None
        stdout = iter(())
        stderr = iter(())

        def poll(self):
            return 1

    def spawn(command, **keyword_arguments):
        recorded.update(keyword_arguments["env"])
        return FinishedProcess()

    connection = AppServerConnection(
        ["codex"],
        str(tmp_path),
        {"PATH": "/bin", "DISCORD_BOT_TOKEN": "secret", "CODEX_HOME": "/x"},
        None,
        None,
        spawn,
    )
    connection.start()
    assert "DISCORD_BOT_TOKEN" not in recorded
    assert recorded["PATH"] == "/bin"


def test_closing_on_purpose_does_not_count_toward_the_restart_limit(tmp_path):
    session = OpenSession(
        ["true"],
        str(tmp_path),
        {},
        None,
        None,
        connection=SimpleNamespace(close=lambda: None),
    )
    session.start_times = [1.0, 2.0, 3.0, 4.0]
    session.close()
    assert session.start_times == []
