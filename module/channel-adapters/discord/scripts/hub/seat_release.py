from hub.hub_log import log
from hub.nicknames import restore_nicknames
from hub.seat_store import Seat, SeatStore


async def release_seat(store: SeatStore, connection, bot: str) -> Seat | None:
    seat = store.free(bot)
    if seat is not None and seat.previous_nicknames:
        for refusal in await restore_nicknames(connection, seat.previous_nicknames):
            log(f"{bot} nickname not restored: {refusal}")
    return seat
