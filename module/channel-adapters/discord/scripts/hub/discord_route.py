import re
import urllib.parse
from dataclasses import dataclass, field

MAJOR_PARAMETER_PATTERNS = (
    re.compile(r"^/channels/(?P<channel_id>\d+)"),
    re.compile(r"^/guilds/(?P<guild_id>\d+)"),
    re.compile(r"^/webhooks/(?P<webhook_id>\d+)/(?P<webhook_token>[^/]+)"),
)


@dataclass(frozen=True)
class RequestRoute:
    template: str
    parameters: dict
    query: dict = field(default_factory=dict)


def escape_braces(text: str) -> str:
    return text.replace("{", "{{").replace("}", "}}")


def split_request_path(path: str) -> RequestRoute:
    location, _, query_text = path.partition("?")
    query = dict(urllib.parse.parse_qsl(query_text))
    for pattern in MAJOR_PARAMETER_PATTERNS:
        match = pattern.match(location)
        if match is None:
            continue
        template = ""
        cursor = 0
        for name in match.groupdict():
            start, end = match.span(name)
            template += escape_braces(location[cursor:start]) + "{" + name + "}"
            cursor = end
        template += escape_braces(location[cursor:])
        return RequestRoute(template, match.groupdict(), query)
    return RequestRoute(location, {}, query)
