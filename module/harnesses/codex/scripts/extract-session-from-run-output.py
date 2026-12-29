import json
import os
import sys
from collections.abc import Iterable


STEP_BY_ITEM_TYPE = {
    "command_execution": "command",
    "file_change": "files",
    "mcp_tool_call": "tool",
    "web_search": "web",
}


def record_step(step: str) -> None:
    progress_file_path = os.environ.get("CLAWDE_CHANNEL_PROGRESS_FILE")
    if progress_file_path:
        with open(progress_file_path, "a") as progress_file:
            progress_file.write(f"{step}\n")


def session_and_failures(output_lines: Iterable[str]) -> tuple[str, list[str]]:
    session_identifier = ""
    failures = []
    for line in output_lines:
        if not line.strip():
            continue
        event = json.loads(line)
        event_type = event.get("type")
        if event_type == "thread.started":
            session_identifier = event["thread_id"]
        elif event_type == "item.started":
            step = STEP_BY_ITEM_TYPE.get(event["item"]["type"])
            if step:
                record_step(step)
        elif event_type == "turn.failed":
            failures.append(event["error"]["message"])
        elif event_type == "error":
            failures.append(event["message"])
    return session_identifier, failures


def main() -> None:
    session_identifier, failures = session_and_failures(sys.stdin)
    for failure in dict.fromkeys(failures):
        print(failure, file=sys.stderr)
    sys.stdout.write(session_identifier)


if __name__ == "__main__":
    main()
