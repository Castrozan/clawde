import sys

from rex_terminal import owned_block, read_document, record_block, rex_document, run_rex
from supervisor_backend_base import SupervisorMultiplexerBackend


def valid_identifier(identifier: object, prefix: str) -> bool:
    return (
        isinstance(identifier, str)
        and identifier.startswith(prefix)
        and len(identifier) > len(prefix)
    )


def find_session_id(session_name: str) -> tuple[bool, str | None]:
    document = rex_document("session", "ls")
    if document is None or not isinstance(document.get("sessions"), list):
        return False, None
    matching_session_ids = []
    for session in document["sessions"]:
        if (
            not isinstance(session, dict)
            or not isinstance(session.get("label"), str)
            or not valid_identifier(session.get("session_id"), "session:")
        ):
            return False, None
        if session["label"] == f"clawde-{session_name}":
            matching_session_ids.append(session["session_id"])
    if len(matching_session_ids) > 1:
        return False, None
    return True, matching_session_ids[0] if matching_session_ids else None


def session_block_ids(session_id: str) -> set[str] | None:
    document = rex_document("session", "inspect", session_id)
    if document is None:
        return None
    if "windows" not in document and document.get("session_id") == session_id:
        return set()
    if not isinstance(document.get("windows"), list):
        return None
    block_ids = set()
    for window in document["windows"]:
        if not isinstance(window, dict) or not isinstance(window.get("layers"), list):
            return None
        for layer in window["layers"]:
            if not isinstance(layer, dict) or not isinstance(layer.get("blocks"), list):
                return None
            for block in layer["blocks"]:
                if not isinstance(block, dict) or not valid_identifier(
                    block.get("block_id"), "block:"
                ):
                    return None
                block_ids.add(block["block_id"])
    return block_ids


def close_agent_block(session_id: str, block_id: str, block_ids: set[str]) -> bool:
    if block_ids <= {block_id}:
        result = run_rex("session", "kill", session_id)
    elif block_id in block_ids:
        result = run_rex("block", "close", "-s", session_id, block_id)
    else:
        return True
    return result is not None and result.returncode == 0


def created_block_id(document: dict | None, new_session: bool) -> str | None:
    if document is None:
        return None
    if new_session:
        windows = document.get("initial_windows")
        if (
            not valid_identifier(document.get("session_id"), "session:")
            or not isinstance(windows, list)
            or len(windows) != 1
        ):
            return None
        document = windows[0]
    if not isinstance(document, dict) or not valid_identifier(
        document.get("window_id"), "window:"
    ):
        return None
    block_ids = document.get("block_ids")
    if (
        not isinstance(block_ids, list)
        or len(block_ids) != 1
        or not valid_identifier(block_ids[0], "block:")
    ):
        return None
    return block_ids[0]


class RexSupervisorBackend(SupervisorMultiplexerBackend):
    def ensure_host_ready(self, session_name: str) -> bool:
        return False

    def remove_bootstrap_scaffolding(self, session_name: str) -> None:
        pass

    def agent_window_exists(self, session_name: str, agent_name: str) -> bool:
        block_id = owned_block(session_name, agent_name)
        if block_id is None:
            return False
        success, session_id = find_session_id(session_name)
        if not success or session_id is None:
            return False
        block_ids = session_block_ids(session_id)
        return block_ids is not None and block_id in block_ids

    def create_agent_window(
        self, session_name: str, agent_name: str, wrapper_command: str
    ) -> bool:
        success, session_id = find_session_id(session_name)
        if not success:
            return False
        previous_block_id = owned_block(session_name, agent_name)
        if previous_block_id is not None and session_id is not None:
            block_ids = session_block_ids(session_id)
            if block_ids is None:
                return False
            if previous_block_id not in block_ids:
                previous_block_id = None
        else:
            previous_block_id = None
        if session_id is None:
            arguments = (
                "session",
                "new",
                f"clawde-{session_name}",
                "--window",
                agent_name,
            )
        else:
            arguments = (
                "window",
                "new",
                "--session",
                session_id,
                agent_name,
                "--focus=false",
            )
        result = run_rex(
            *arguments, "--shell=none", "--json", "--", "/bin/sh", "-c", wrapper_command
        )
        block_id = created_block_id(read_document(result), session_id is None)
        if block_id is None or block_id == previous_block_id:
            return False
        record_block(session_name, agent_name, block_id)
        if previous_block_id is not None:
            result = run_rex("block", "close", "-s", session_id, previous_block_id)
            if result is None or result.returncode != 0:
                print(
                    f"Error: failed to close superseded Rex block {previous_block_id!r}",
                    file=sys.stderr,
                )
        return True

    def relaunch_wrapper_in_window(
        self, session_name: str, agent_name: str, wrapper_command: str
    ) -> bool:
        return self.create_agent_window(session_name, agent_name, wrapper_command)

    def ensure_agent_window(
        self, session_name: str, agent_name: str, wrapper_command: str
    ) -> bool:
        return self.create_agent_window(session_name, agent_name, wrapper_command)

    def remove_agent_window(self, session_name: str, agent_name: str) -> None:
        block_id = owned_block(session_name, agent_name)
        if block_id is None:
            return
        success, session_id = find_session_id(session_name)
        if not success:
            return
        if session_id is not None:
            block_ids = session_block_ids(session_id)
            if block_ids is None:
                return
            if not close_agent_block(session_id, block_id, block_ids):
                return
        record_block(session_name, agent_name, None)
