import base64
import binascii

from hub.answer_audience import ANSWER_ME, normalize_answer
from hub.holder_identity import Holder
from hub.hub_errors import HubError
from hub.hub_log import log
from hub.nicknames import apply_nickname
from hub.seat_settings import HEAR_MENTIONS, normalize_events, normalize_hear
from hub.message_queue import MessageQueue
from hub.seat_release import release_seat
from hub.seat_store import Seat, SeatStore


def describe_seat(seat: Seat) -> dict:
    return {
        "bot": seat.bot,
        "holder": seat.holder.to_dict(),
        "answer": seat.answer,
        "hear": seat.hear,
        "events": list(seat.events),
        "since": seat.since,
    }


def decode_files(entries: list) -> list[tuple[str, bytes]]:
    try:
        return [
            (entry["name"], base64.b64decode(entry["data_b64"], validate=True))
            for entry in entries
        ]
    except (KeyError, TypeError, binascii.Error) as failure:
        raise HubError("files are malformed") from failure


class HubOperations:
    def __init__(
        self,
        store: SeatStore,
        queue: MessageQueue,
        connections: dict,
        trigger_delivery,
        voice_calls=None,
    ):
        self.store = store
        self.queue = queue
        self.connections = connections
        self.trigger_delivery = trigger_delivery
        self.voice_calls = voice_calls

    async def handle(self, request: dict, bound_bot: str | None = None) -> dict:
        try:
            verb = request.get("verb")
            handler = getattr(self, f"verb_{verb}", None)
            if handler is None:
                raise HubError(f"unknown verb {verb!r}")
            return {"ok": True, "result": await handler(request, bound_bot)}
        except HubError as failure:
            return {"ok": False, "error": str(failure), "detail": failure.detail}

    def resolve_bot(self, request: dict, bound_bot: str | None) -> str:
        requested = request.get("bot")
        if bound_bot is not None:
            if requested not in (None, bound_bot):
                raise HubError(f"this socket acts only as {bound_bot}")
            return bound_bot
        if requested is None and request.get("message_id") is not None:
            requested = self.queue.bot_of(self.integer_of(request, "message_id"))
        if requested not in self.connections:
            raise HubError(f"unknown bot {requested!r}, name it with --bot")
        return requested

    def integer_of(self, request: dict, key: str) -> int:
        try:
            return int(request[key])
        except (KeyError, TypeError, ValueError) as failure:
            raise HubError(f"{key} must be a number") from failure

    async def verb_seats(self, request: dict, bound_bot: str | None) -> list:
        seats = {seat.bot: seat for seat in self.store.all_seats()}
        names = [bound_bot] if bound_bot else sorted(self.connections)
        return [self.describe_bot(name, seats.get(name)) for name in names]

    def describe_bot(self, name: str, seat: Seat | None) -> dict:
        permanent_holder = getattr(self.connections[name], "permanent_holder", None)
        if permanent_holder:
            return {"bot": name, "holder": None, "permanent_holder": permanent_holder}
        return describe_seat(seat) if seat else {"bot": name, "holder": None}

    def refuse_permanent(self, bot: str) -> None:
        permanent_holder = getattr(self.connections[bot], "permanent_holder", None)
        if permanent_holder:
            raise HubError(
                f"{bot} is held permanently by {permanent_holder},"
                " so take, free and give do not apply"
            )

    async def verb_take(self, request: dict, bound_bot: str | None) -> dict:
        bot = self.resolve_bot(request, bound_bot)
        self.refuse_permanent(bot)
        holder = Holder.from_dict(request.get("holder") or {})
        existing = self.store.seat_of(bot)
        if existing is not None and existing.holder.key() != holder.key():
            raise HubError(f"{bot} is held by {existing.holder.label()}")
        answer = request.get("answer")
        hear = request.get("hear")
        events = request.get("events")
        settings = {
            "answer": normalize_answer(answer) if answer else None,
            "hear": normalize_hear(hear) if hear else None,
            "events": normalize_events(events) if events is not None else None,
        }
        if existing is None:
            self.store.take(
                bot,
                holder,
                settings["answer"] or ANSWER_ME,
                {},
                settings["hear"] or HEAR_MENTIONS,
                settings["events"] or (),
            )
        else:
            self.store.change_settings(bot, **settings)
        refusals = await self.apply_requested_nickname(bot, request.get("name"))
        self.trigger_delivery(bot)
        return {**describe_seat(self.store.seat_of(bot)), "nickname_refusals": refusals}

    async def apply_requested_nickname(self, bot: str, nickname: str | None) -> list:
        if not nickname:
            return []
        seat = self.store.seat_of(bot)
        previous, refusals = await apply_nickname(self.connections[bot], nickname)
        merged = {**previous, **seat.previous_nicknames}
        self.store.remember_nicknames(bot, merged)
        return refusals

    async def verb_free(self, request: dict, bound_bot: str | None) -> dict:
        bot = self.resolve_bot(request, bound_bot)
        self.refuse_permanent(bot)
        seat = await release_seat(self.store, self.connections[bot], bot)
        return {"bot": bot, "freed": seat is not None}

    async def verb_give(self, request: dict, bound_bot: str | None) -> dict:
        bot = self.resolve_bot(request, bound_bot)
        self.refuse_permanent(bot)
        holder = Holder.from_dict(request.get("holder") or {})
        answer = normalize_answer(request.get("answer") or ANSWER_ME)
        await release_seat(self.store, self.connections[bot], bot)
        self.store.take(bot, holder, answer, {})
        self.trigger_delivery(bot)
        return describe_seat(self.store.seat_of(bot))

    async def verb_voice(self, request: dict, bound_bot: str | None) -> dict:
        if self.voice_calls is None:
            raise HubError("voice calls are not enabled for this agent")
        if bound_bot is None:
            raise HubError("voice calls are only available on the agent's own socket")
        return await self.voice_calls.handle(request)

    async def forwarded(self, bot: str, request: dict):
        forward = getattr(self.connections[bot], "forward", None)
        return await forward(request) if forward else None

    async def verb_reply(self, request: dict, bound_bot: str | None) -> dict:
        bot = self.resolve_bot(request, bound_bot)
        if hasattr(self.connections[bot], "forward"):
            return await self.forwarded(bot, request)
        message_id = self.integer_of(request, "message_id")
        channel_id = request.get("channel") or self.queue.channel_of(message_id)
        if channel_id is None:
            raise HubError("message is unknown here, give --channel")
        return await self.send(bot, int(channel_id), request, message_id)

    async def verb_say(self, request: dict, bound_bot: str | None) -> dict:
        bot = self.resolve_bot(request, bound_bot)
        if hasattr(self.connections[bot], "forward"):
            return await self.forwarded(bot, request)
        return await self.send(bot, self.integer_of(request, "channel"), request, None)

    async def send(
        self, bot: str, channel_id: int, request: dict, reply_to: int | None
    ) -> dict:
        text = request.get("text") or ""
        files = decode_files(request.get("files") or [])
        choices = list(request.get("choices") or [])
        if not text.strip() and not files:
            raise HubError("nothing to send")
        notes = await self.connections[bot].send(
            channel_id, text, files, choices, reply_to
        )
        return {"sent": True, "notes": notes}

    async def verb_react(self, request: dict, bound_bot: str | None) -> dict:
        bot = self.resolve_bot(request, bound_bot)
        if hasattr(self.connections[bot], "forward"):
            return await self.forwarded(bot, request)
        message_id = self.integer_of(request, "message_id")
        channel_id = request.get("channel") or self.queue.channel_of(message_id)
        if channel_id is None:
            raise HubError("message is unknown here, give --channel")
        await self.connections[bot].react(int(channel_id), message_id, request["emoji"])
        return {"reacted": True}

    async def verb_mute(self, request: dict, bound_bot: str | None) -> dict:
        bot = self.resolve_bot(request, bound_bot)
        if hasattr(self.connections[bot], "forward"):
            return await self.forwarded(bot, request)
        connection = self.connections[bot]
        if not hasattr(connection, "set_muted"):
            raise HubError(f"{bot} has no mute")
        state = request.get("state")
        if state in ("on", "off"):
            await connection.set_muted(state == "on")
        return {"bot": bot, "muted": connection.currently_muted()}

    async def verb_call(self, request: dict, bound_bot: str | None):
        bot = self.resolve_bot(request, bound_bot)
        if hasattr(self.connections[bot], "forward"):
            return await self.forwarded(bot, request)
        method = str(request.get("method", "")).upper()
        path = str(request.get("path", ""))
        if not method or not path.startswith("/"):
            raise HubError("call needs a METHOD and a PATH starting with /")
        log(f"{bot} call {method} {path.partition('?')[0]}")
        return await self.connections[bot].call(method, path, request.get("body"))
