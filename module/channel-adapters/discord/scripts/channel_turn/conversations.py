import asyncio
from collections import defaultdict

from channel_turn.running_turn import RunningTurn


class Conversation:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.running_turn = RunningTurn()


class Conversations:
    def __init__(self, per_channel: bool, concurrent_replies: int):
        self._per_channel = per_channel
        self._by_name: dict[str, Conversation] = defaultdict(Conversation)
        self.reply_slots = asyncio.Semaphore(concurrent_replies)

    def name_for(self, channel_identifier: str) -> str:
        return channel_identifier if self._per_channel else ""

    def in_channel(self, channel_identifier: str) -> Conversation:
        return self._by_name[self.name_for(channel_identifier)]

    def replies_running(self) -> int:
        return sum(
            conversation.running_turn.seconds_running() is not None
            for conversation in self._by_name.values()
        )
