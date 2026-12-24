import pytest

from rex_supervisor_test_support import (
    AGENT_NAME,
    EMPTY_SESSION_INSPECTION,
    ONLY_SAVED_BLOCK_INSPECTION,
    SAVED_BLOCK,
    SESSION_ID,
    SESSION_NAME,
    build_rex_backend,
)


@pytest.fixture
def rex_backend(monkeypatch):
    return build_rex_backend(monkeypatch)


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


@pytest.mark.parametrize(
    "inspection", [ONLY_SAVED_BLOCK_INSPECTION, EMPTY_SESSION_INSPECTION]
)
def test_dormant_agent_ends_a_session_holding_nothing_else(rex_backend, inspection):
    backend, issued, mappings, documents, _ = rex_backend
    mappings[SESSION_NAME, AGENT_NAME] = SAVED_BLOCK
    documents["session", "inspect", SESSION_ID] = inspection
    backend.remove_agent_window(SESSION_NAME, AGENT_NAME)
    assert issued == [
        ("session", "ls"),
        ("session", "inspect", SESSION_ID),
        ("session", "kill", SESSION_ID),
    ]
    assert mappings == {}


def test_failed_session_end_preserves_mapping_for_retry(rex_backend):
    backend, _, mappings, documents, responses = rex_backend
    mappings[SESSION_NAME, AGENT_NAME] = SAVED_BLOCK
    documents["session", "inspect", SESSION_ID] = EMPTY_SESSION_INSPECTION
    responses["session", "kill"] = None
    backend.remove_agent_window(SESSION_NAME, AGENT_NAME)
    assert mappings[SESSION_NAME, AGENT_NAME] == SAVED_BLOCK
