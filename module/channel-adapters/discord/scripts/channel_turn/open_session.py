import queue
import time

from channel_turn.app_server_connection import CLOSED, AppServerConnection
from channel_turn.open_session_types import (
    OpenSessionDisabled,
    OpenSessionFailure,
    OpenThreadSpecification,
    OpenTurnResult,
)
from channel_turn.sandbox import TurnSandbox

HANDSHAKE_SECONDS = 30
SILENT_SERVER_SECONDS = 20
RESTARTS_ALLOWED = 3
RESTART_WINDOW_SECONDS = 600
CLIENT_NAME = "clawde-open-session"


class OpenSession:
    def __init__(
        self,
        command: list[str],
        working_directory: str,
        environment: dict[str, str],
        sandbox: TurnSandbox | None = None,
        scratch_directory: str | None = None,
        clock=time.monotonic,
        connection: AppServerConnection | None = None,
    ):
        self.connection = connection or AppServerConnection(
            command, working_directory, environment, sandbox, scratch_directory
        )
        self.clock = clock
        self.specifications: dict[str, OpenThreadSpecification] = {}
        self.thread_identifiers: dict[str, str] = {}
        self.running_turns: dict[str, str] = {}
        self.start_times: list[float] = []

    def register_thread(self, key: str, specification: OpenThreadSpecification):
        self.specifications[key] = specification

    def refuse_a_crowded_restart(self):
        now = self.clock()
        self.start_times = [
            started
            for started in self.start_times
            if now - started < RESTART_WINDOW_SECONDS
        ]
        if len(self.start_times) > RESTARTS_ALLOWED:
            raise OpenSessionDisabled(
                f"the app server started {len(self.start_times)} times "
                f"within {RESTART_WINDOW_SECONDS} seconds"
            )
        self.start_times.append(now)

    def forget_thread(self, key: str):
        self.thread_identifiers.pop(key, None)

    def ensure(self):
        if self.connection.is_alive():
            return
        self.running_turns = {}
        self.refuse_a_crowded_restart()
        self.connection.start()
        self.connection.request(
            "initialize",
            {"clientInfo": {"name": CLIENT_NAME, "title": CLIENT_NAME, "version": "1"}},
            HANDSHAKE_SECONDS,
        )
        self.connection.notify("initialized")
        for key in self.thread_identifiers:
            self.resume_thread(key)

    def thread_parameters(self, specification: OpenThreadSpecification) -> dict:
        return {
            "cwd": specification.working_directory,
            "model": specification.model,
            "approvalPolicy": "never",
            "sandbox": "danger-full-access",
            "developerInstructions": specification.developer_instructions,
        }

    def start_thread(self, key: str) -> str:
        result = self.connection.request(
            "thread/start",
            self.thread_parameters(self.specifications[key]),
            HANDSHAKE_SECONDS,
        )
        self.thread_identifiers[key] = result["thread"]["id"]
        return self.thread_identifiers[key]

    def resume_thread(self, key: str):
        parameters = self.thread_parameters(self.specifications[key])
        parameters["threadId"] = self.thread_identifiers[key]
        self.connection.request("thread/resume", parameters, HANDSHAKE_SECONDS)

    def ready_thread(self, key: str) -> str:
        self.ensure()
        if key not in self.thread_identifiers:
            self.start_thread(key)
        return self.thread_identifiers[key]

    def run_turn(
        self, key: str, text: str, effort: str, on_text=None
    ) -> OpenTurnResult:
        thread_identifier = self.ready_thread(key)
        events = self.connection.events_of(thread_identifier)
        started = self.connection.request(
            "turn/start",
            {
                "threadId": thread_identifier,
                "input": [{"type": "text", "text": text}],
                "effort": effort,
            },
            HANDSHAKE_SECONDS,
        )
        turn_identifier = started["turn"]["id"]
        self.running_turns[thread_identifier] = turn_identifier
        try:
            return self.collect_turn(events, turn_identifier, on_text)
        finally:
            self.running_turns.pop(thread_identifier, None)

    def collect_turn(self, events: queue.Queue, turn_identifier: str, on_text):
        pieces: list[str] = []
        while True:
            try:
                event = events.get(timeout=SILENT_SERVER_SECONDS)
            except queue.Empty:
                self.connection.kill()
                raise OpenSessionFailure(
                    f"the app server was silent for {SILENT_SERVER_SECONDS}s"
                )
            if event is CLOSED:
                raise OpenSessionFailure("the app server exited during a turn")
            params = event.get("params") or {}
            if event.get("method") == "item/agentMessage/delta":
                if params.get("turnId") == turn_identifier:
                    pieces.append(params["delta"])
                    if on_text is not None:
                        on_text(params["delta"])
            elif event.get("method") == "turn/completed":
                turn = params["turn"]
                if turn["id"] == turn_identifier:
                    return OpenTurnResult("".join(pieces), turn["status"])

    def interrupt(self, key: str) -> bool:
        thread_identifier = self.thread_identifiers.get(key)
        turn_identifier = self.running_turns.get(thread_identifier)
        if turn_identifier is None or not self.connection.is_alive():
            return False
        self.connection.send_request(
            "turn/interrupt",
            {"threadId": thread_identifier, "turnId": turn_identifier},
        )
        return True

    def close(self):
        self.connection.close()
        self.start_times = []

    def last_stderr(self) -> str:
        return self.connection.last_stderr()
