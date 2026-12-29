import json
import os
import sys
from collections.abc import Iterable


REPLY_TOOL = "StructuredOutput"
STEP_BY_TOOL = {
    "Bash": "command",
    "Edit": "files",
    "Glob": "files",
    "Grep": "files",
    "NotebookEdit": "files",
    "Read": "files",
    "Write": "files",
    "WebFetch": "web",
    "WebSearch": "web",
}


def record_step(step: str) -> None:
    progress_file_path = os.environ.get("CLAWDE_CHANNEL_PROGRESS_FILE")
    if progress_file_path:
        with open(progress_file_path, "a") as progress_file:
            progress_file.write(f"{step}\n")


def record_steps(event: dict) -> None:
    for block in event["message"]["content"]:
        if block["type"] == "tool_use" and block["name"] != REPLY_TOOL:
            record_step(STEP_BY_TOOL.get(block["name"], "tool"))


def final_result(output_lines: Iterable[str]) -> object:
    result = None
    for line in output_lines:
        if not line.strip():
            continue
        event = json.loads(line)
        if not isinstance(event, dict):
            raise ValueError("Claude emitted an invalid turn event")
        if event.get("type") == "assistant" and "message" in event:
            record_steps(event)
        elif event.get("type") == "result":
            result = event
    return result


def extract_assistant_reply(payload: object) -> str:
    if not isinstance(payload, dict) or payload.get("type") != "result":
        raise ValueError("Claude did not return a completed turn result")
    if payload.get("subtype") != "success" or payload.get("is_error") is not False:
        raise ValueError(
            f"Claude turn failed: {payload.get('subtype', 'unknown result')}"
        )
    envelope = payload.get("structured_output")
    return json.dumps(envelope) if envelope is not None else ""


def main() -> int:
    try:
        reply = extract_assistant_reply(final_result(sys.stdin))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    sys.stdout.write(reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
