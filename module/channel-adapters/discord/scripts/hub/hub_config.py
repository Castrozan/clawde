import json
import re
import socket
from dataclasses import dataclass

from hub.hub_errors import HubError

DEFAULT_BOT_REPLY_LIMIT = 20
BOT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class BotSpec:
    name: str
    token_file: str | None = None
    socket: str | None = None


@dataclass(frozen=True)
class HubConfig:
    owner_id: int
    bots: tuple[BotSpec, ...]
    state_directory: str
    socket_directory: str
    bot_reply_limit: int
    machine: str


def load_hub_config(path: str) -> HubConfig:
    with open(path) as config_file:
        document = json.load(config_file)
    bots = tuple(
        BotSpec(
            name=entry["name"],
            token_file=entry.get("token_file"),
            socket=entry.get("socket"),
        )
        for entry in document["bots"]
    )
    for bot in bots:
        if (bot.token_file is None) == (bot.socket is None):
            raise HubError(f"bot {bot.name} needs exactly one of token_file and socket")
    names = [bot.name for bot in bots]
    if len(set(names)) != len(names):
        raise HubError("bot names must be unique")
    for name in names:
        if not BOT_NAME_PATTERN.match(name):
            raise HubError(f"bot name {name!r} may only hold letters, digits, - and _")
    return HubConfig(
        owner_id=int(document["owner_id"]),
        bots=bots,
        state_directory=document["state_directory"],
        socket_directory=document["socket_directory"],
        bot_reply_limit=int(document.get("bot_reply_limit", DEFAULT_BOT_REPLY_LIMIT)),
        machine=document.get("machine") or socket.gethostname(),
    )
