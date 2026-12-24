import json
from subprocess import CompletedProcess

import supervisor_backend_rex as rex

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
ONLY_SAVED_BLOCK_INSPECTION = {
    "session_id": SESSION_ID,
    "windows": [{"layers": [{"blocks": [{"block_id": SAVED_BLOCK}]}]}],
}
EMPTY_SESSION_INSPECTION = {"session_id": SESSION_ID, "label": "clawde-fleet"}
WINDOW_CREATED = {"window_id": "window:created", "block_ids": [NEW_BLOCK]}
SESSION_CREATED = {"session_id": SESSION_ID, "initial_windows": [WINDOW_CREATED]}
WRAPPER_ARGUMENTS = ("--shell=none", "--json", "--", "/bin/sh", "-c", WRAPPER_COMMAND)


def build_rex_backend(monkeypatch):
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
        ("session", "kill"): CompletedProcess([], 0, "", ""),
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
