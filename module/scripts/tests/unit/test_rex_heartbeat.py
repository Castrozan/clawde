import importlib
import json
import subprocess

import pytest

from heartbeat_test_support import load_heartbeat_module
from harness_profile_test_helpers import make_claude_profile

multiplexer = load_heartbeat_module("multiplexer")
rex = importlib.import_module("rex")
pane_capture = importlib.import_module("multiplexer_pane_capture")

BLOCK_ID = "block:owned"
TARGET = "clawde:steward"


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setenv("CLAWDE_MULTIPLEXER", "rex")
    monkeypatch.setenv("REX_BLOCK", "block:unrelated")
    return multiplexer.select_heartbeat_backend()


def test_backend_resolves_the_owned_block(backend, monkeypatch):
    def lookup(session_name, agent_name):
        assert (session_name, agent_name) == ("clawde", "steward")
        return BLOCK_ID

    monkeypatch.setattr(rex, "owned_block", lookup)
    assert isinstance(backend, rex.RexHeartbeatBackend)
    assert backend.prepare_pane_handle("clawde", "steward").block_id == BLOCK_ID
    monkeypatch.setattr(rex, "owned_block", lambda *_: None)
    assert backend.prepare_pane_handle("clawde", "steward") is None


@pytest.mark.parametrize(
    ("state", "content", "expected"),
    [
        ("working", "Done.\n ❯\n", False),
        ("blocked", "Done.\n ❯\n", False),
        ("idle", "Done.\n ❯\n", True),
        ("done", "Done.\n ❯\n", True),
        ("idle", None, False),
        (None, "Done.\n ❯\n", True),
    ],
)
def test_idle_requires_both_rex_and_prompt_checks(
    backend, monkeypatch, state, content, expected
):
    def run(*arguments):
        assert arguments == (
            "block",
            "call",
            "-s",
            BLOCK_ID,
            "-b",
            BLOCK_ID,
            "program_status",
        )
        return subprocess.CompletedProcess(
            [], 0, json.dumps({"records": [{"state": state}]}), ""
        )

    def capture(block_id, line_count):
        assert (block_id, line_count) == (BLOCK_ID, 10)
        return content

    monkeypatch.setattr(rex, "run_rex", run)
    monkeypatch.setattr(rex, "capture_block", capture)
    assert (
        backend.pane_is_idle(rex.RexPaneHandle(BLOCK_ID), make_claude_profile())
        is expected
    )


@pytest.mark.parametrize(
    ("state", "content", "expected"),
    [
        ("working", "Done.\n ❯\n", True),
        ("blocked", None, True),
        ("idle", "Reading the file", False),
        ("idle", None, False),
        (None, "Done.\n ❯\n", False),
        (None, None, False),
        (None, "Reading the file", True),
    ],
)
def test_mid_turn_needs_proof_of_work(backend, monkeypatch, state, content, expected):
    monkeypatch.setattr(backend, "reported_agent_state", lambda pane: state)
    monkeypatch.setattr(backend, "capture_recent_pane", lambda pane: content)
    pane = rex.RexPaneHandle(BLOCK_ID)
    assert backend.pane_is_mid_turn(pane, make_claude_profile()) is expected


@pytest.mark.parametrize("send_result", [None, 1, 0])
def test_send_prompt_enters_only_after_successful_stdin_send(
    backend, monkeypatch, send_result
):
    events = []

    def run(*arguments, input_text):
        events.append((arguments, input_text))
        if send_result is None:
            return None
        return subprocess.CompletedProcess([], send_result, "", "")

    def send_key(block_id, key):
        events.append((block_id, key))
        return True

    monkeypatch.setattr(rex, "run_rex", run)
    monkeypatch.setattr(rex, "send_block_key", send_key)
    monkeypatch.setattr(rex.time, "sleep", lambda delay: events.append(delay))
    prompt = "-first line\nsecond line"
    assert backend.send_prompt_to_pane(rex.RexPaneHandle(BLOCK_ID), prompt) is (
        send_result == 0
    )
    expected_events = [(("send", "-s", BLOCK_ID, "-b", BLOCK_ID), prompt)]
    if send_result == 0:
        expected_events.extend([0.25, (BLOCK_ID, "Enter")])
    assert events == expected_events


def test_wrapper_capture_and_keys_use_only_owned_block(monkeypatch, backend):
    def lookup(session_name, agent_name):
        assert (session_name, agent_name) == ("clawde", "steward")
        return BLOCK_ID

    def capture(block_id, line_count):
        assert (block_id, line_count) == (BLOCK_ID, 80)
        return "output"

    def send_key(block_id, key):
        assert (block_id, key) == (BLOCK_ID, "Enter")
        return True

    monkeypatch.setattr(pane_capture, "owned_block", lookup)
    monkeypatch.setattr(pane_capture, "capture_block", capture)
    monkeypatch.setattr(pane_capture, "send_block_key", send_key)
    assert pane_capture.capture_pane_content(TARGET) == "output"
    assert pane_capture.send_key_to_pane(TARGET, "Enter")
    monkeypatch.setattr(pane_capture, "owned_block", lambda *_: None)
    assert pane_capture.capture_pane_content(TARGET) is None
    assert not pane_capture.send_key_to_pane(TARGET, "Enter")
