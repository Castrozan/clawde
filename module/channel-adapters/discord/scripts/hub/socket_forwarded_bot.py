import asyncio

from hub.hub_client import send_request
from hub.hub_errors import HubError

PERMANENT_HOLDER_LABEL = "its own bridge"


class SocketForwardedBot:
    permanent_holder = PERMANENT_HOLDER_LABEL

    def __init__(self, bot_name: str, socket_path: str):
        self.bot_name = bot_name
        self.socket_path = socket_path

    def guild_ids(self) -> list[int]:
        return []

    async def forward(self, request: dict):
        forwarded = {key: value for key, value in request.items() if key != "bot"}
        answer = await asyncio.to_thread(send_request, self.socket_path, forwarded)
        if not answer.get("ok"):
            raise HubError(answer.get("error", "bridge refused"), answer.get("detail"))
        return answer["result"]
