import dataclasses
import urllib.error

from application_flags import fetch_application_flags, intents_the_application_refuses

from moments.bridge_options import (
    ARRIVAL,
    EVENT_START,
    REACTION,
    VOICE_GATHERING,
    BridgeOptions,
)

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
        refused = intents_the_application_refuses(fetch_flags(bot_token))
    except (OSError, ValueError, urllib.error.URLError) as failure:
        report(f"arrival moments are off: cannot read the application flags: {failure}")
        return without_arrival(options)
    if "members" in refused:
        report(
            "arrival moments are off: the server members intent is not enabled"
            " for this application in the Discord developer portal"
        )
        return without_arrival(options)
    return options
