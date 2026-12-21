import json
import subprocess

import pytest

import rex_terminal


def test_persisted_owner_is_scoped_to_session_and_agent(monkeypatch):
    monkeypatch.setenv("REX_BLOCK", "block:caller")
    for session in ("one", "two"):
        for agent in ("first", "second"):
            assert rex_terminal.owned_block(session, agent) is None
            rex_terminal.record_block(session, agent, f"block:{session}-{agent}")
    for session in ("one", "two"):
        for agent in ("first", "second"):
            assert (
                rex_terminal.owned_block(session, agent) == f"block:{session}-{agent}"
            )
            rex_terminal.record_block(session, agent, None)
            assert rex_terminal.owned_block(session, agent) is None


@pytest.mark.parametrize("failure", [OSError(), subprocess.TimeoutExpired("rex", 5)])
def test_unavailable_server_returns_no_document(monkeypatch, failure):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(subprocess, "run", fail)
    assert rex_terminal.rex_document("session", "ls") is None


def test_long_scrollback_reads_only_the_tail_of_the_owned_block(monkeypatch):
    commands = []

    def answer(*args):
        commands.append(args)
        response = (
            {"id": "result", "total": 1234567}
            if args[-2] == "format"
            else {"data": "old\nlast\n"}
        )
        return subprocess.CompletedProcess(args, 0, json.dumps(response))

    monkeypatch.setattr(rex_terminal, "run_rex", answer)
    assert rex_terminal.capture_block("block:agent", 1) == "last"
    assert len(commands) == 2
    for command in commands:
        assert command[:6] == (
            "block",
            "call",
            "-s",
            "block:agent",
            "-b",
            "block:agent",
        )
    assert (
        json.loads(commands[-1][-1])["offset"] == 1234567 - rex_terminal.CAPTURE_BYTES
    )
