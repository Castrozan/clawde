import json
import os
import subprocess
from pathlib import Path
from urllib.parse import quote

from clawde_runtime_layout import runtime_root_directory

CAPTURE_BYTES = 65536


def run_rex(
    *arguments: str, input_text: str | None = None
) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["rex", "--autostart=false", "--timeout", "3s", *arguments],
            input=input_text,
            capture_output=True,
            text=True,
            timeout=5,
            env={
                key: value
                for key, value in os.environ.items()
                if not key.startswith("REX_")
            },
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return None


def read_document(result: subprocess.CompletedProcess[str] | None) -> dict | None:
    if result is None or result.returncode:
        return None
    try:
        document = json.loads(result.stdout)
    except ValueError:
        return None
    return document if isinstance(document, dict) else None


def rex_document(*arguments: str) -> dict | None:
    return read_document(run_rex(*arguments, "--json"))


def block_file(session_name: str, agent_name: str) -> Path:
    return (
        Path(runtime_root_directory())
        / "rex-blocks"
        / f"session-{quote(session_name, safe='')}"
        / f"{quote(agent_name, safe='')}.block"
    )


def owned_block(session_name: str, agent_name: str) -> str | None:
    try:
        block_id = block_file(session_name, agent_name).read_text().strip()
    except (OSError, UnicodeError):
        return None
    return block_id if block_id.startswith("block:") and block_id[6:] else None


def record_block(session_name: str, agent_name: str, block_id: str | None) -> None:
    path = block_file(session_name, agent_name)
    if block_id is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(block_id)
    temporary.replace(path)


def capture_block(block_id: str, line_count: int) -> str | None:
    def call(method: str, **parameters) -> dict:
        return (
            read_document(
                run_rex(
                    "block",
                    "call",
                    "-s",
                    block_id,
                    "-b",
                    block_id,
                    method,
                    json.dumps({"max_bytes": CAPTURE_BYTES, **parameters}),
                )
            )
            or {}
        )

    screen = call("format", format="text", trim=True, unwrap=True)
    content = screen.get("content")
    if screen.get("id"):
        total = screen.get("total")
        if not isinstance(total, int) or total < 0:
            return None
        content = call(
            "blob_read", id=screen["id"], offset=max(0, total - CAPTURE_BYTES)
        ).get("data")
    if not isinstance(content, str):
        return None
    return "\n".join(content.rstrip().splitlines()[-line_count:])


def send_block_key(block_id: str, key: str) -> bool:
    result = run_rex("send-key", "-s", block_id, "-b", block_id, key.lower())
    return result is not None and result.returncode == 0
