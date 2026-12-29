from collections import OrderedDict

REMEMBERED_MESSAGES = 5000


class RecentMessageChannels:
    def __init__(self, bot_name: str):
        self.bot_name = bot_name
        self.channels: OrderedDict[int, int] = OrderedDict()

    def remember(self, message_id: int, channel_id: int) -> None:
        self.channels[message_id] = channel_id
        while len(self.channels) > REMEMBERED_MESSAGES:
            self.channels.popitem(last=False)

    def channel_of(self, message_id: int) -> int | None:
        return self.channels.get(message_id)

    def bot_of(self, message_id: int) -> str | None:
        return self.bot_name if message_id in self.channels else None


class NoSeats:
    def all_seats(self) -> list:
        return []

    def seat_of(self, bot: str):
        return None
