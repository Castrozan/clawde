import shlex
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


def run_command(
    argv: list[str], timeout_seconds: float, input_text: str | None = None
) -> CommandResult:
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            input=input_text,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CommandResult(-1, "", "", timed_out=True)
    except OSError as failure:
        return CommandResult(127, "", str(failure))
    return CommandResult(completed.returncode, completed.stdout, completed.stderr)


def argv_for_machine(argv: list[str], machine: str, local_machine: str) -> list[str]:
    if machine == local_machine:
        return argv
    return ["ssh", "-o", "BatchMode=yes", machine, shlex.join(argv)]
