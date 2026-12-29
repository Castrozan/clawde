import os
import signal
import subprocess
import threading
import time


class TurnStopped(Exception):
    pass


class RunningTurn:
    def __init__(self):
        self._guard = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._started_at = 0.0
        self._was_stopped = False
        self.progress_file_path = ""

    def steps(self) -> list[str]:
        try:
            with open(self.progress_file_path, encoding="utf-8") as progress_file:
                return progress_file.read().split()
        except (OSError, UnicodeError):
            return []

    def seconds_running(self) -> int | None:
        with self._guard:
            if self._process is None:
                return None
            return round(time.monotonic() - self._started_at)

    def stop(self) -> bool:
        with self._guard:
            if self._process is None:
                return False
            self._was_stopped = True
            kill_process_group(self._process)
            return True

    def run(
        self,
        command: list[str],
        working_directory: str,
        environment: dict[str, str],
        timeout_seconds: int,
    ) -> subprocess.CompletedProcess:
        with self._guard:
            process = subprocess.Popen(
                command,
                cwd=working_directory,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
            self._process = process
            self._started_at = time.monotonic()
            self._was_stopped = False
        try:
            output, errors = process.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            kill_process_group(process)
            process.communicate()
            raise
        finally:
            with self._guard:
                self._process = None
        if self._was_stopped:
            raise TurnStopped
        return subprocess.CompletedProcess(command, process.returncode, output, errors)


def kill_process_group(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
