import time

from hub.answer_audience import audience_allows
from hub.event_reports import EventReport
from hub.message_queue import EVENT_KIND, PENDING, MessageQueue, QueuedMessage
from hub.seat_store import SeatStore


def next_event_identifier() -> int:
    return -time.time_ns()


class EventIntake:
    def __init__(
        self, owner_id: int, store: SeatStore, queue: MessageQueue, deliver_pending
    ):
        self.owner_id = owner_id
        self.store = store
        self.queue = queue
        self.deliver_pending = deliver_pending

    async def on_event(
        self, bot: str, bot_user_id: int, report: EventReport | None
    ) -> None:
        if report is None or report.actor_id == bot_user_id:
            return
        seat = self.store.seat_of(bot)
        if seat is None or report.kind not in seat.events:
            return
        if not audience_allows(seat.answer, self.owner_id, report.actor_id):
            return
        self.queue.record(
            QueuedMessage(
                message_id=next_event_identifier(),
                bot=bot,
                channel_id=report.channel_id,
                channel_name=report.channel_name,
                author_id=report.actor_id,
                author_name=report.actor_name,
                author_is_bot=report.actor_is_bot,
                body=report.describe(),
                kind=EVENT_KIND,
            ),
            PENDING,
        )
        await self.deliver_pending(bot)
