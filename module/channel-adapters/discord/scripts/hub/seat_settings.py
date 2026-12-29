from hub.hub_errors import HubError

HEAR_MENTIONS = "mentions"
HEAR_ALL = "all"
EVENT_KINDS = ("voice", "reactions", "members", "scheduled")


def normalize_hear(text: str) -> str:
    stripped = text.strip().lower()
    if stripped not in (HEAR_MENTIONS, HEAR_ALL):
        raise HubError("hear must be mentions or all")
    return stripped


def normalize_events(text: str) -> tuple[str, ...]:
    names = [part for part in text.lower().replace(" ", "").split(",") if part]
    if names == ["none"]:
        return ()
    unknown = [name for name in names if name not in EVENT_KINDS]
    if unknown:
        raise HubError(
            f"unknown events {unknown}, choose from {', '.join(EVENT_KINDS)}"
        )
    return tuple(name for name in EVENT_KINDS if name in names)
