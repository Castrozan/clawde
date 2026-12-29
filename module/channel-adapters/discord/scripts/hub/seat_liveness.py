import json

from hub.command_runner import argv_for_machine
from hub.holder_identity import OPENCODE_HARNESS
from hub.session_listing import list_sessions
from hub.seat_store import Seat, SeatStore

MISSED_CHECKS_TO_FREE = 2
SSH_FAILURE_RETURN_CODE = 255
PROBE_TIMEOUT_SECONDS = 30


def opencode_session_is_listed(seat: Seat, run, local_machine: str) -> bool | None:
    result = run(
        argv_for_machine(
            ["opencode", "api", "get", f"/api/session/{seat.holder.session}"],
            seat.holder.machine,
            local_machine,
        ),
        PROBE_TIMEOUT_SECONDS,
    )
    if result.timed_out or result.returncode == SSH_FAILURE_RETURN_CODE:
        return None
    if result.returncode != 0:
        return False
    try:
        document = json.loads(result.stdout)
    except ValueError:
        return False
    return isinstance(document, dict) and document.get("id") == seat.holder.session


def listed_holders(
    seats: list[Seat], run, local_machine: str
) -> dict[str, bool | None]:
    listings = {}
    listed = {}
    for seat in seats:
        machine = seat.holder.machine
        if seat.holder.harness == OPENCODE_HARNESS:
            listed[seat.bot] = opencode_session_is_listed(seat, run, local_machine)
            continue
        if machine not in listings:
            listings[machine] = list_sessions(run, machine, local_machine)
        sessions = listings[machine]
        if sessions is None:
            listed[seat.bot] = None
        else:
            listed[seat.bot] = any(
                entry.get("paneId") == seat.holder.pane for entry in sessions
            )
    return listed


def bots_with_lost_holders(
    store: SeatStore, listed_by_bot: dict[str, bool | None]
) -> list[str]:
    return [
        bot
        for bot, listed in listed_by_bot.items()
        if store.record_check(bot, listed) >= MISSED_CHECKS_TO_FREE
    ]
