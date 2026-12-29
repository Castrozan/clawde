import json

from hub.command_runner import argv_for_machine

LISTING_TIMEOUT_SECONDS = 30


def parse_a2a_listing(output: str) -> list[dict] | None:
    try:
        document = json.loads(output)
    except ValueError:
        return None
    if not isinstance(document, dict):
        return None
    return [entry for entry in document.values() if isinstance(entry, dict)]


def list_sessions(run, machine: str, local_machine: str) -> list[dict] | None:
    result = run(
        argv_for_machine(["a2a", "list", "--json"], machine, local_machine),
        LISTING_TIMEOUT_SECONDS,
    )
    if result.timed_out or result.returncode != 0:
        return None
    return parse_a2a_listing(result.stdout)
