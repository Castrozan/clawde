import json
from subprocess import CompletedProcess

import pytest

import agent_wrapper_reconcile
import supervisor_backend_rex as rex
from supervisor_backend_base import select_supervisor_backend


SESSION_NAME = "fleet"
AGENT_NAME = "bronze"
WRAPPER_COMMAND = "exec env CLAWDE_MULTIPLEXER=rex /wrapper"
SESSION_ID = "session:fleet"
SAVED_BLOCK = "block:saved"
NEW_BLOCK = "block:created"
SESSION_LIST = {"sessions": [{"label": "clawde-fleet", "session_id": SESSION_ID}]}
SESSION_INSPECTION = {
    "windows": [
        {
            "layers": [
                {"blocks": [{"block_id": SAVED_BLOCK}, {"block_id": "block:other"}]}
            ]
        }
    ]
}
WINDOW_CREATED = {"window_id": "window:created", "block_ids": [NEW_BLOCK]}
SESSION_CREATED = {"session_id": SESSION_ID, "initial_windows": [WINDOW_CREATED]}
WRAPPER_ARGUMENTS = ("--shell=none", "--json", "--", "/bin/sh", "-c", WRAPPER_COMMAND)


@pytest.fixture
def rex_backend(monkeypatch):
    issued = []
    mappings = {}
    documents = {
        ("session", "ls"): SESSION_LIST,
        ("session", "inspect", SESSION_ID): SESSION_INSPECTION,
    }
    responses = {
        ("session", "new"): CompletedProcess([], 0, json.dumps(SESSION_CREATED), ""),
        ("window", "new"): CompletedProcess([], 0, json.dumps(WINDOW_CREATED), ""),
        ("block", "close"): CompletedProcess([], 0, "", ""),
    }

    def read_document(*arguments):
        issued.append(arguments)
        return documents[arguments]

    def run_command(*arguments):
        issued.append(arguments)
        return responses[arguments[:2]]

    def record_block(session_name, agent_name, block_id):
        if block_id is None:
            mappings.pop((session_name, agent_name), None)
        else:
            mappings[session_name, agent_name] = block_id

    monkeypatch.setattr(rex, "rex_document", read_document)
    monkeypatch.setattr(rex, "run_rex", run_command)
    monkeypatch.setattr(
        rex,
        "owned_block",
        lambda session_name, agent_name: mappings.get((session_name, agent_name)),
    )
    monkeypatch.setattr(rex, "record_block", record_block)
    return rex.RexSupervisorBackend(), issued, mappings, documents, responses


def test_selects_rex_backend(monkeypatch):
    monkeypatch.setenv("CLAWDE_MULTIPLEXER", "rex")
    assert isinstance(select_supervisor_backend(), rex.RexSupervisorBackend)


def test_rex_does_not_run_tmux_renaming(monkeypatch):
    monkeypatch.setenv("CLAWDE_MULTIPLEXER", "rex")
    monkeypatch.setattr(
        agent_wrapper_reconcile,
        "find_session_agent_wrapper_processes",
        lambda _: [{"agent_name": AGENT_NAME, "process_id": 1}],
    )
    monkeypatch.setattr(
        agent_wrapper_reconcile,
        "rename_windows_to_match_running_wrapper_identity",
        lambda *_: pytest.fail("tmux rename on Rex"),
    )
    assert agent_wrapper_reconcile.agent_names_with_running_wrapper_after_reconcile(
        SESSION_NAME, {AGENT_NAME}
    ) == {AGENT_NAME}


def test_no_bootstrap_or_unmapped_dormant_agent_commands(rex_backend):
    backend, issued, _, _, _ = rex_backend
    assert not backend.ensure_host_ready(SESSION_NAME)
    backend.remove_bootstrap_scaffolding(SESSION_NAME)
    backend.remove_agent_window(SESSION_NAME, AGENT_NAME)
    assert not backend.agent_window_exists(SESSION_NAME, AGENT_NAME)
    assert issued == []


def test_create_session_with_first_agent_only_when_exact_label_absent(rex_backend):
    backend, issued, mappings, documents, _ = rex_backend
    documents["session", "ls"] = {
        "sessions": [{"label": "clawde-fleet-other", "session_id": "session:other"}]
    }
    assert backend.ensure_agent_window(SESSION_NAME, AGENT_NAME, WRAPPER_COMMAND)
    assert issued == [
        ("session", "ls"),
        ("session", "new", "clawde-fleet", "--window", AGENT_NAME, *WRAPPER_ARGUMENTS),
    ]
    assert mappings[SESSION_NAME, AGENT_NAME] == NEW_BLOCK


def test_relaunch_creates_nonfocused_window_before_closing_only_saved_block(
    rex_backend,
):
    backend, issued, mappings, _, _ = rex_backend
    mappings[SESSION_NAME, AGENT_NAME] = SAVED_BLOCK
    assert backend.ensure_agent_window(SESSION_NAME, AGENT_NAME, WRAPPER_COMMAND)
    assert issued == [
        ("session", "ls"),
        ("session", "inspect", SESSION_ID),
        (
            "window",
            "new",
            "--session",
            SESSION_ID,
            AGENT_NAME,
            "--focus=false",
            *WRAPPER_ARGUMENTS,
        ),
        ("block", "close", "-s", SESSION_ID, SAVED_BLOCK),
    ]
    assert mappings[SESSION_NAME, AGENT_NAME] == NEW_BLOCK


@pytest.mark.parametrize(
    "document",
    [
        None,
        {},
        {"sessions": None},
        {"sessions": [None]},
        {"sessions": [{"label": "clawde-fleet"}]},
        {"sessions": SESSION_LIST["sessions"] * 2},
    ],
)
def test_invalid_or_ambiguous_session_listing_never_creates_or_closes(
    rex_backend, document
):
    backend, issued, mappings, documents, _ = rex_backend
    mappings[SESSION_NAME, AGENT_NAME] = SAVED_BLOCK
    documents["session", "ls"] = document
    assert not backend.ensure_agent_window(SESSION_NAME, AGENT_NAME, WRAPPER_COMMAND)
    backend.remove_agent_window(SESSION_NAME, AGENT_NAME)
    assert issued == [("session", "ls")] * 2
    assert mappings[SESSION_NAME, AGENT_NAME] == SAVED_BLOCK


@pytest.mark.parametrize(
    "document",
    [
        None,
        {},
        {"windows": [None]},
        {"windows": [{"layers": [{}]}]},
        {"windows": [{"layers": [{"blocks": [None]}]}]},
    ],
)
def test_invalid_session_inspection_preserves_saved_block(rex_backend, document):
    backend, issued, mappings, documents, _ = rex_backend
    mappings[SESSION_NAME, AGENT_NAME] = SAVED_BLOCK
    documents["session", "inspect", SESSION_ID] = document
    assert not backend.ensure_agent_window(SESSION_NAME, AGENT_NAME, WRAPPER_COMMAND)
    backend.remove_agent_window(SESSION_NAME, AGENT_NAME)
    assert issued == [("session", "ls"), ("session", "inspect", SESSION_ID)] * 2
    assert mappings[SESSION_NAME, AGENT_NAME] == SAVED_BLOCK


@pytest.mark.parametrize(
    "response",
    [
        None,
        CompletedProcess([], 1, "", ""),
        CompletedProcess([], 0, "bad json", ""),
        CompletedProcess(
            [], 0, json.dumps({"window_id": "window:created", "block_ids": []}), ""
        ),
    ],
)
def test_failed_window_creation_preserves_saved_block(rex_backend, response):
    backend, issued, mappings, _, responses = rex_backend
    mappings[SESSION_NAME, AGENT_NAME] = SAVED_BLOCK
    responses["window", "new"] = response
    assert not backend.ensure_agent_window(SESSION_NAME, AGENT_NAME, WRAPPER_COMMAND)
    assert not any(command[:2] == ("block", "close") for command in issued)
    assert mappings[SESSION_NAME, AGENT_NAME] == SAVED_BLOCK


def test_dormant_agent_closes_owned_block_only(rex_backend):
    backend, issued, mappings, _, _ = rex_backend
    mappings[SESSION_NAME, AGENT_NAME] = SAVED_BLOCK
    assert backend.agent_window_exists(SESSION_NAME, AGENT_NAME)
    issued.clear()
    backend.remove_agent_window(SESSION_NAME, AGENT_NAME)
    assert issued == [
        ("session", "ls"),
        ("session", "inspect", SESSION_ID),
        ("block", "close", "-s", SESSION_ID, SAVED_BLOCK),
    ]
    assert mappings == {}


def test_dormant_agent_with_missing_block_forgets_mapping_without_closing_any_block(
    rex_backend,
):
    backend, issued, mappings, _, _ = rex_backend
    mappings[SESSION_NAME, AGENT_NAME] = "block:absent"
    assert not backend.agent_window_exists(SESSION_NAME, AGENT_NAME)
    issued.clear()
    backend.remove_agent_window(SESSION_NAME, AGENT_NAME)
    assert issued == [("session", "ls"), ("session", "inspect", SESSION_ID)]
    assert mappings == {}


def test_failed_dormant_close_preserves_mapping_for_retry(rex_backend):
    backend, _, mappings, _, responses = rex_backend
    mappings[SESSION_NAME, AGENT_NAME] = SAVED_BLOCK
    responses["block", "close"] = None
    backend.remove_agent_window(SESSION_NAME, AGENT_NAME)
    assert mappings[SESSION_NAME, AGENT_NAME] == SAVED_BLOCK
