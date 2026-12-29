import json
import urllib.request

APPLICATION_URL = "https://discord.com/api/v10/applications/@me"
REQUEST_TIMEOUT_SECONDS = 15
USER_AGENT = "DiscordBot (clawde, 1)"

FLAGS_THAT_ALLOW_INTENT = {
    "presences": 1 << 12 | 1 << 13,
    "members": 1 << 14 | 1 << 15,
    "message_content": 1 << 18 | 1 << 19,
}


def fetch_application_flags(bot_token: str, open_url=urllib.request.urlopen) -> int:
    request = urllib.request.Request(
        APPLICATION_URL,
        headers={"Authorization": f"Bot {bot_token}", "User-Agent": USER_AGENT},
    )
    with open_url(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return int(json.load(response).get("flags", 0))


def intents_the_application_refuses(application_flags: int) -> list[str]:
    return [
        intent
        for intent, allowing_flags in FLAGS_THAT_ALLOW_INTENT.items()
        if not application_flags & allowing_flags
    ]
