import asyncio

from hub.hub_errors import HubError

PULSE_SECONDS = 8
LIMIT_SECONDS = 120


class TypingIndicators:
    def __init__(
        self,
        pulse,
        pulse_seconds: float = PULSE_SECONDS,
        limit_seconds: float = LIMIT_SECONDS,
    ):
        self.pulse = pulse
        self.pulse_seconds = pulse_seconds
        self.limit_seconds = limit_seconds
        self.tasks: dict[tuple[str, int], asyncio.Task] = {}

    def start(self, bot: str, channel_id: int) -> None:
        self.stop(bot, channel_id)
        self.tasks[(bot, channel_id)] = asyncio.ensure_future(
            self.keep_typing(bot, channel_id)
        )

    def stop(self, bot: str, channel_id: int) -> None:
        task = self.tasks.pop((bot, channel_id), None)
        if task is not None:
            task.cancel()

    async def keep_typing(self, bot: str, channel_id: int) -> None:
        deadline = asyncio.get_running_loop().time() + self.limit_seconds
        while asyncio.get_running_loop().time() < deadline:
            try:
                await self.pulse(bot, channel_id)
            except HubError:
                return
            await asyncio.sleep(self.pulse_seconds)
