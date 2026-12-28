import os
import re
import signal
import subprocess

ELAPSED_TIME_PATTERN = re.compile(
    r"(?:(?:(?P<days>\d+)-)?(?P<hours>\d+):)?(?P<minutes>\d+):(?P<seconds>\d+)"
)


def child_process_ids(parent_process_id: int) -> list[int]:
    result = subprocess.run(
        ["pgrep", "-P", str(parent_process_id)],
        capture_output=True,
        text=True,
    )
    return [int(line) for line in result.stdout.split()]


def parse_elapsed_seconds(elapsed_time: str) -> int | None:
    match = ELAPSED_TIME_PATTERN.fullmatch(elapsed_time.strip())
    if match is None:
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


def process_age_seconds(process_id: int) -> int | None:
    result = subprocess.run(
        ["ps", "-o", "etime=", "-p", str(process_id)],
        capture_output=True,
        text=True,
    )
    return parse_elapsed_seconds(result.stdout)


def collect_descendant_process_ids(parent_process_id: int) -> list[int]:
    descendant_process_ids: list[int] = []
    for child_process_id in child_process_ids(parent_process_id):
        descendant_process_ids.extend(collect_descendant_process_ids(child_process_id))
        descendant_process_ids.append(child_process_id)
    return descendant_process_ids


def terminate_process_tree(root_process_id: int) -> None:
    for process_id in collect_descendant_process_ids(root_process_id) + [
        root_process_id
    ]:
        try:
            os.kill(process_id, signal.SIGTERM)
        except ProcessLookupError:
            pass
