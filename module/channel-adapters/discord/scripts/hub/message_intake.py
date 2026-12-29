from hub.answer_audience import ANSWER_ME, audience_allows
from hub.hub_errors import HubError
from hub.hub_log import log
from hub.message_queue import PENDING, SKIPPED, MessageQueue, QueuedMessage
from hub.pending_delivery import OUT_OF_AUDIENCE_REASON
from hub.reply_chain import ReplyChain
from hub.seat_settings import HEAR_ALL
from hub.seat_store import SeatStore

BOT_REPLY_LIMIT_REASON = "bot reply limit reached, waiting for a person to write"


def message_is_addressed_to_bot(message, bot_user_id: int) -> bool:
    if message.guild is None:
        return True
    if any(mentioned.id == bot_user_id for mentioned in message.mentions):
        return True
    resolved = getattr(message.reference, "resolved", None)
    return getattr(getattr(resolved, "author", None), "id", None) == bot_user_id


def channel_label(channel) -> str:
    return getattr(channel, "name", None) or "direct message"


class MessageIntake:
    def __init__(
        self,
        owner_id: int,
        store: SeatStore,
        queue: MessageQueue,
        chain: ReplyChain,
        ledgers: dict,
        build_body,
        deliver_pending,
        typing,
        mark_asleep,
    ):
        self.owner_id = owner_id
        self.store = store
        self.queue = queue
        self.chain = chain
        self.ledgers = ledgers
        self.build_body = build_body
        self.deliver_pending = deliver_pending
        self.typing = typing
        self.mark_asleep = mark_asleep

    async def on_message(self, bot: str, bot_user_id: int, message) -> None:
        self.chain.note_message(bot, message.channel.id, message.author.bot)
        ledger = self.ledgers[bot]
        ledger.advance_cursor(message.channel.id, message.id)
        if message.author.id == bot_user_id:
            self.typing.stop(bot, message.channel.id)
            return
        seat = self.store.seat_of(bot)
        hears_everything = seat is not None and seat.hear == HEAR_ALL
        if not hears_everything and not message_is_addressed_to_bot(
            message, bot_user_id
        ):
            return
        if not ledger.claim(message.id, message.channel.id):
            return
        answer = seat.answer if seat else ANSWER_ME
        queued = QueuedMessage(
            message_id=message.id,
            bot=bot,
            channel_id=message.channel.id,
            channel_name=channel_label(message.channel),
            author_id=message.author.id,
            author_name=str(message.author),
            author_is_bot=message.author.bot,
            body="",
        )
        skipped_reason = None
        if not audience_allows(answer, self.owner_id, message.author.id):
            skipped_reason = OUT_OF_AUDIENCE_REASON
        elif message.author.bot and self.chain.is_paused(bot, message.channel.id):
            skipped_reason = BOT_REPLY_LIMIT_REASON
        if skipped_reason is not None:
            self.queue.record(queued, SKIPPED, skipped_reason)
            ledger.finish(message.id)
            return
        body = await self.build_body(message, bot, bot_user_id)
        self.queue.record(QueuedMessage(**{**queued.__dict__, "body": body}), PENDING)
        if seat is None:
            await self.show_nobody_holds_the_bot(bot, message)
        await self.deliver_pending(bot)

    async def show_nobody_holds_the_bot(self, bot: str, message) -> None:
        try:
            await self.mark_asleep(bot, message.channel.id, message.id)
        except HubError as failure:
            log(f"{bot} could not mark message {message.id} as waiting: {failure}")
