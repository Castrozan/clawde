import json
import os
import socket
import sys

from hub.command_parsing import USAGE, parse_command
from hub.command_requests import build_request
from hub.command_runner import run_command
from hub.hub_client import send_request
from hub.hub_errors import HubError
from hub.remote_relay import relay_through_host
from hub.socket_choice import HOST_VARIABLE, MACHINE_VARIABLE, choose_socket


HELP_WORDS = (["--help"], ["-h"], ["help"])


def run_local(argv, timeout_seconds, input_text=None):
    return run_command(argv, timeout_seconds, input_text)


def format_seats(seats: list[dict]) -> str:
    lines = []
    for seat in seats:
        holder = seat["holder"]
        if seat.get("permanent_holder"):
            lines.append(
                f"{seat['bot']}\theld permanently by {seat['permanent_holder']}"
            )
            continue
        if holder is None:
            lines.append(f"{seat['bot']}\tfree")
            continue
        lines.append(
            f"{seat['bot']}\t{holder['name']}@{holder['machine']}"
            f" ({holder['harness']})\tanswers {seat['answer']}"
            f"\thears {seat['hear']}\tevents {','.join(seat['events']) or 'none'}"
        )
    return "\n".join(lines)


def format_result(verb: str, result) -> str:
    if verb == "seats":
        return format_seats(result)
    return json.dumps(result, ensure_ascii=False)


def execute(tokens: list[str], environment: dict, stdin_text: str | None = None) -> str:
    command = parse_command(tokens)
    if command.verb == "relay":
        request = json.loads(stdin_text or "")
        answer = send_request(choose_socket(environment), request)
        return json.dumps(answer, ensure_ascii=False)
    machine = environment.get(MACHINE_VARIABLE) or socket.gethostname()
    request = build_request(command, environment, run_local, machine)
    host = command.option("--host") or environment.get(HOST_VARIABLE)
    if host:
        answer = relay_through_host(host, request, run_local)
    else:
        answer = send_request(choose_socket(environment), request)
    if not answer.get("ok"):
        raise HubError(answer.get("error", "hub refused"), answer.get("detail"))
    return format_result(command.verb, answer["result"])


def main() -> int:
    tokens = sys.argv[1:]
    if tokens in HELP_WORDS:
        print(USAGE)
        return 0
    stdin_text = sys.stdin.read() if tokens[:1] == ["relay"] else None
    try:
        output = execute(tokens, dict(os.environ), stdin_text)
    except HubError as failure:
        print(str(failure), file=sys.stderr)
        if failure.detail is not None:
            print(json.dumps(failure.detail), file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
