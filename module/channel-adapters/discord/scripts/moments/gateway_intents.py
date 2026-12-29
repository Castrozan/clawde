import dataclasses
import json
import urllib.error
import urllib.request

from moments.bridge_options import (
    ARRIVAL,
    EVENT_START,
    REACTION,
    VOICE_GATHERING,
    BridgeOptions,
)

APPLICATION_URL = "https://discord.com/api/v10/applications/@me"
APPLICATION_REQUEST_TIMEOUT_SECONDS = 15
APPLICATION_USER_AGENT = "DiscordBot (clawde-discord-bridge, 1)"
GATEWAY_GUILD_MEMBERS = 1 << 14
GATEWAY_GUILD_MEMBERS_LIMITED = 1 << 15
INTENT_THAT_EACH_KIND_NEEDS = {
    VOICE_GATHERING: "voice_states",
    ARRIVAL: "members",
    REACTION: "reactions",
    EVENT_START: "guild_scheduled_events",
}


def apply_moment_intents(intents, kinds: tuple[str, ...]):
    needed = {
        INTENT_THAT_EACH_KIND_NEEDS[kind]
        for kind in kinds
        if kind in INTENT_THAT_EACH_KIND_NEEDS
    }
    for intent_name in INTENT_THAT_EACH_KIND_NEEDS.values():
        setattr(intents, intent_name, intent_name in needed)
    return intents


def members_intent_is_enabled(application_flags: int) -> bool:
    return bool(
        application_flags & (GATEWAY_GUILD_MEMBERS | GATEWAY_GUILD_MEMBERS_LIMITED)
    )


def fetch_application_flags(bot_token: str, open_url=urllib.request.urlopen) -> int:
    request = urllib.request.Request(
        APPLICATION_URL,
        headers={
            "Authorization": f"Bot {bot_token}",
            "User-Agent": APPLICATION_USER_AGENT,
        },
    )
    with open_url(request, timeout=APPLICATION_REQUEST_TIMEOUT_SECONDS) as response:
        return int(json.load(response).get("flags", 0))


def without_arrival(options: BridgeOptions) -> BridgeOptions:
    kinds = tuple(kind for kind in options.moments.kinds if kind != ARRIVAL)
    return dataclasses.replace(
        options, moments=dataclasses.replace(options.moments, kinds=kinds)
    )


def options_the_application_can_serve(
    options: BridgeOptions, bot_token: str, report, fetch_flags=fetch_application_flags
) -> BridgeOptions:
    if not options.moment_kind_is_on(ARRIVAL):
        return options
    try:
        enabled = members_intent_is_enabled(fetch_flags(bot_token))
    except (OSError, ValueError, urllib.error.URLError) as failure:
        report(f"arrival moments are off: cannot read the application flags: {failure}")
        return without_arrival(options)
    if not enabled:
        report(
            "arrival moments are off: the server members intent is not enabled"
            " for this application in the Discord developer portal"
        )
        return without_arrival(options)
    return options
