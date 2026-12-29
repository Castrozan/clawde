import base64
import json
import os

from hub.command_parsing import ParsedCommand, join_text
from hub.holder_identity import resolve_calling_holder, resolve_session_reference
from hub.hub_errors import HubError
from hub.session_listing import list_sessions


def read_attachment(path: str) -> dict:
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as failure:
        raise HubError(f"cannot read {path}: {failure.strerror}") from failure
    return {
        "name": os.path.basename(path),
        "data_b64": base64.b64encode(data).decode(),
    }


def parse_json_body(words: list[str]):
    if not words:
        return None
    try:
        return json.loads(join_text(words))
    except ValueError as failure:
        raise HubError(f"body is not JSON: {failure}") from failure


def local_sessions(run, machine: str) -> list[dict]:
    sessions = list_sessions(run, machine, machine)
    if sessions is None:
        raise HubError("a2a list failed on this machine")
    return sessions


def integer_word(word: str, what: str) -> int:
    if not word.isdigit():
        raise HubError(f"{what} must be a number, got {word!r}")
    return int(word)


def mute_state(words: list[str]) -> str | None:
    if not words:
        return None
    if words[0] not in ("on", "off"):
        raise HubError(f"mute takes on or off, got {words[0]!r}")
    return words[0]


VOICE_ACTIONS_WITHOUT_ARGUMENTS = ("leave", "status")
VOICE_ACTIONS = ("join", "say", "play", *VOICE_ACTIONS_WITHOUT_ARGUMENTS)


def voice_request(words: list[str]) -> dict:
    action, arguments = words[0], words[1:]
    if action not in VOICE_ACTIONS:
        raise HubError(
            f"unknown voice action {action!r}, use {', '.join(VOICE_ACTIONS)}"
        )
    if action in VOICE_ACTIONS_WITHOUT_ARGUMENTS:
        if arguments:
            raise HubError(f"voice {action} takes no arguments")
        return {"action": action}
    if not arguments:
        raise HubError(f"voice {action} needs an argument")
    if action == "say":
        return {"action": action, "text": join_text(arguments)}
    if len(arguments) != 1:
        raise HubError(f"voice {action} takes exactly one argument")
    if action == "join":
        return {"action": action, "channel": integer_word(arguments[0], "channel")}
    return {"action": action, "path": arguments[0]}


def build_request(command: ParsedCommand, environment: dict, run, machine: str) -> dict:
    verb = command.verb
    request: dict = {"verb": verb}
    explicit_bot = command.option("--bot")
    if explicit_bot:
        request["bot"] = explicit_bot
    words = command.words
    if verb in ("take", "free", "give"):
        request["bot"] = words[0]
    if verb == "take":
        sessions = local_sessions(run, machine)
        request["holder"] = resolve_calling_holder(
            environment, sessions, machine
        ).to_dict()
        request["answer"] = command.option("--answer")
        request["name"] = command.option("--name")
        request["hear"] = command.option("--hear")
        request["events"] = command.option("--events")
    elif verb == "give":
        sessions = local_sessions(run, machine)
        request["holder"] = resolve_session_reference(
            words[1], sessions, machine
        ).to_dict()
        request["answer"] = command.option("--answer")
    elif verb in ("reply", "say"):
        key = "message_id" if verb == "reply" else "channel"
        request[key] = integer_word(words[0], key)
        request["text"] = join_text(words[1:])
        request["files"] = [
            read_attachment(path) for path in command.option_values("--file")
        ]
        request["choices"] = command.option_values("--choice")
    elif verb == "react":
        request["message_id"] = integer_word(words[0], "message_id")
        request["emoji"] = words[1]
    elif verb == "mute":
        request["state"] = mute_state(words)
    elif verb == "voice":
        request.update(voice_request(words))
    elif verb == "call":
        request["method"] = words[0]
        request["path"] = words[1]
        request["body"] = parse_json_body(words[2:])
    return request
