import json
import os
from collections.abc import Callable
from dataclasses import dataclass

SEEN_MESSAGES_FILE_NAME = "channel-session-seen-messages.json"


@dataclass(frozen=True)
class EarlierMessages:
    chat_id: str
    newest_message_id: int
    read_since: Callable[[int | None], list[dict]]


def seen_messages_path(state_directory: str) -> str:
    return os.path.join(state_directory, SEEN_MESSAGES_FILE_NAME)


def read_seen_messages(state_directory: str) -> dict[str, int]:
    try:
        with open(seen_messages_path(state_directory)) as seen_file:
            return json.load(seen_file)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def remember_seen_messages(
    state_directory: str, seen: dict[str, int], earlier: EarlierMessages
) -> None:
    with open(seen_messages_path(state_directory), "w") as seen_file:
        json.dump({**seen, earlier.chat_id: earlier.newest_message_id}, seen_file)


def prompt_after_earlier_messages(
    prompt: str, earlier: EarlierMessages, seen: dict[str, int]
) -> str:
    messages = earlier.read_since(seen.get(earlier.chat_id))
    if not messages:
        return prompt
    history = json.dumps(
        {
            "source": "discord_history",
            "chat_id": earlier.chat_id,
            "messages": messages,
        },
        ensure_ascii=False,
    )
    return f"{history}\n{prompt}"
