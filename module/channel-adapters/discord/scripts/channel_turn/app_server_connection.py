import collections
import itertools
import json
import queue
import shutil
import subprocess
import tempfile
import threading

from channel_turn.open_session_types import OpenSessionFailure
from channel_turn.running_turn import kill_process_group
from channel_turn.sandbox import TurnSandbox, environment_visible_to_the_turn

STDERR_LINES_KEPT = 20
KILL_WAIT_SECONDS = 5
METHOD_NOT_FOUND = -32601
CLOSED = {"closed": True}


class AppServerConnection:
    def __init__(
        self,
        command: list[str],
        working_directory: str,
        environment: dict[str, str],
        sandbox: TurnSandbox | None,
        scratch_directory: str | None,
        spawn=subprocess.Popen,
    ):
        self.command = command
        self.working_directory = working_directory
        self.environment = environment
        self.sandbox = sandbox
        self.scratch_directory = scratch_directory
        self.spawn = spawn
        self.process: subprocess.Popen | None = None
        self.reply_directory: str | None = None
        self.stderr_tail: collections.deque = collections.deque(
            maxlen=STDERR_LINES_KEPT
        )
        self.request_numbers = itertools.count(1)
        self.pending: dict[int, queue.Queue] = {}
        self.thread_events: dict[str, queue.Queue] = {}
        self.write_lock = threading.Lock()
        self.events_lock = threading.Lock()

    def is_alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def launch_command(self) -> list[str]:
        if self.sandbox is None:
            return self.command
        self.reply_directory = tempfile.mkdtemp(dir=self.scratch_directory)
        return [*self.sandbox.command_prefix(self.reply_directory), *self.command]

    def start(self):
        self.forget_the_previous_process()
        try:
            self.process = self.spawn(
                self.launch_command(),
                cwd=self.working_directory,
                env=environment_visible_to_the_turn(self.environment),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
        except OSError as failure:
            raise OpenSessionFailure(f"could not start the app server: {failure}")
        threading.Thread(
            target=self.read_lines, args=(self.process,), daemon=True
        ).start()
        threading.Thread(
            target=self.keep_stderr, args=(self.process,), daemon=True
        ).start()

    def forget_the_previous_process(self):
        self.pending = {}
        self.thread_events = {}
        if self.reply_directory is not None:
            shutil.rmtree(self.reply_directory, ignore_errors=True)
            self.reply_directory = None

    def keep_stderr(self, process):
        for line in process.stderr:
            self.stderr_tail.append(line.rstrip())

    def read_lines(self, process):
        for line in process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            self.route(message)
        self.announce_the_end()

    def route(self, message: dict):
        if "method" in message and "id" in message:
            self.refuse_server_request(message["id"])
        elif "id" in message:
            waiting = self.pending.get(message["id"])
            if waiting is not None:
                waiting.put(message)
        else:
            thread_identifier = (message.get("params") or {}).get("threadId")
            if thread_identifier is not None:
                self.events_of(thread_identifier).put(message)

    def refuse_server_request(self, identifier):
        try:
            self.write(
                {
                    "id": identifier,
                    "error": {
                        "code": METHOD_NOT_FOUND,
                        "message": "this client answers no server requests",
                    },
                }
            )
        except OpenSessionFailure:
            pass

    def announce_the_end(self):
        for waiting in list(self.pending.values()):
            waiting.put(CLOSED)
        for events in list(self.thread_events.values()):
            events.put(CLOSED)

    def events_of(self, thread_identifier: str) -> queue.Queue:
        with self.events_lock:
            return self.thread_events.setdefault(thread_identifier, queue.Queue())

    def write(self, message: dict):
        line = json.dumps(message) + "\n"
        with self.write_lock:
            try:
                self.process.stdin.write(line)
                self.process.stdin.flush()
            except (OSError, ValueError, AttributeError) as failure:
                raise OpenSessionFailure(f"the app server is gone: {failure}")

    def notify(self, method: str, params: dict | None = None):
        message = {"method": method}
        if params is not None:
            message["params"] = params
        self.write(message)

    def send_request(self, method: str, params: dict) -> queue.Queue:
        identifier = next(self.request_numbers)
        answers: queue.Queue = queue.Queue()
        self.pending[identifier] = answers
        self.write({"method": method, "id": identifier, "params": params})
        return answers

    def request(self, method: str, params: dict, timeout_seconds: float) -> dict:
        answers = self.send_request(method, params)
        try:
            answer = answers.get(timeout=timeout_seconds)
        except queue.Empty:
            self.kill()
            raise OpenSessionFailure(f"{method} got no answer in {timeout_seconds}s")
        if answer is CLOSED:
            raise OpenSessionFailure(f"the app server exited during {method}")
        if "error" in answer:
            raise OpenSessionFailure(f"{method} refused: {answer['error']}")
        return answer["result"]

    def kill(self):
        if not self.is_alive():
            return
        try:
            kill_process_group(self.process)
        except PermissionError:
            pass
        try:
            self.process.wait(timeout=KILL_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            pass

    def close(self):
        self.kill()
        self.forget_the_previous_process()

    def last_stderr(self) -> str:
        return "\n".join(self.stderr_tail)
