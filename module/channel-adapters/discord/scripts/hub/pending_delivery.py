import asyncio

from hub.answer_audience import audience_allows
from hub.holder_delivery import delivery_failure, delivery_text
from hub.hub_log import log
from hub.message_queue import DELIVERED, MESSAGE_KIND, SKIPPED, MessageQueue
from hub.seat_store import SeatStore

OUT_OF_AUDIENCE_REASON = "author is not in who this seat answers"


class PendingDelivery:
    def __init__(
        self,
        store: SeatStore,
        queue: MessageQueue,
        ledgers: dict,
        owner_id: int,
        local_machine: str,
        run,
        typing,
    ):
        self.store = store
        self.queue = queue
        self.ledgers = ledgers
        self.owner_id = owner_id
        self.local_machine = local_machine
        self.run = run
        self.typing = typing
        self.locks = {bot: asyncio.Lock() for bot in ledgers}

    async def deliver(self, bot: str) -> None:
        async with self.locks[bot]:
            for message in self.queue.pending(bot):
                seat = self.store.seat_of(bot)
                if seat is None:
                    return
                if not audience_allows(seat.answer, self.owner_id, message.author_id):
                    self.queue.mark(message.message_id, SKIPPED, OUT_OF_AUDIENCE_REASON)
                    self.ledgers[bot].finish(message.message_id)
                    continue
                failure = await asyncio.to_thread(
                    delivery_failure,
                    seat.holder,
                    delivery_text(message, self.owner_id),
                    self.local_machine,
                    self.run,
                )
                if failure is not None:
                    log(
                        f"{bot} could not reach {seat.holder.label()},"
                        f" will retry: {failure}"
                    )
                    return
                self.queue.mark(message.message_id, DELIVERED)
                self.ledgers[bot].finish(message.message_id)
                if message.kind == MESSAGE_KIND:
                    self.typing.start(bot, message.channel_id)
