import json
import time
from dataclasses import dataclass

from hub.hub_database import execute_write, fetch_rows
from hub.holder_identity import Holder

SEAT_COLUMNS = (
    "bot, harness, session, pane, machine, name, answer, since, "
    "missed_checks, previous_nicknames"
)


@dataclass(frozen=True)
class Seat:
    bot: str
    holder: Holder
    answer: str
    since: float
    missed_checks: int
    previous_nicknames: dict


def seat_from_row(row: tuple) -> Seat:
    return Seat(
        bot=row[0],
        holder=Holder(row[1], row[2], row[3], row[4], row[5]),
        answer=row[6],
        since=row[7],
        missed_checks=row[8],
        previous_nicknames=json.loads(row[9]),
    )


class SeatStore:
    def __init__(self, database_path: str):
        self.database_path = database_path

    def seat_of(self, bot: str) -> Seat | None:
        rows = fetch_rows(
            self.database_path,
            f"SELECT {SEAT_COLUMNS} FROM seats WHERE bot = ?",
            (bot,),
        )
        return seat_from_row(rows[0]) if rows else None

    def all_seats(self) -> list[Seat]:
        rows = fetch_rows(
            self.database_path, f"SELECT {SEAT_COLUMNS} FROM seats ORDER BY bot"
        )
        return [seat_from_row(row) for row in rows]

    def take(
        self, bot: str, holder: Holder, answer: str, previous_nicknames: dict
    ) -> None:
        execute_write(
            self.database_path,
            f"INSERT OR REPLACE INTO seats ({SEAT_COLUMNS})"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
            (
                bot,
                holder.harness,
                holder.session,
                holder.pane,
                holder.machine,
                holder.name,
                answer,
                time.time(),
                json.dumps(previous_nicknames),
            ),
        )

    def change_answer(self, bot: str, answer: str) -> None:
        execute_write(
            self.database_path,
            "UPDATE seats SET answer = ? WHERE bot = ?",
            (answer, bot),
        )

    def remember_nicknames(self, bot: str, previous_nicknames: dict) -> None:
        execute_write(
            self.database_path,
            "UPDATE seats SET previous_nicknames = ? WHERE bot = ?",
            (json.dumps(previous_nicknames), bot),
        )

    def free(self, bot: str) -> Seat | None:
        seat = self.seat_of(bot)
        execute_write(self.database_path, "DELETE FROM seats WHERE bot = ?", (bot,))
        return seat

    def record_check(self, bot: str, holder_is_listed: bool | None) -> int:
        if holder_is_listed is None:
            seat = self.seat_of(bot)
            return seat.missed_checks if seat else 0
        if holder_is_listed:
            execute_write(
                self.database_path,
                "UPDATE seats SET missed_checks = 0 WHERE bot = ?",
                (bot,),
            )
            return 0
        execute_write(
            self.database_path,
            "UPDATE seats SET missed_checks = missed_checks + 1 WHERE bot = ?",
            (bot,),
        )
        seat = self.seat_of(bot)
        return seat.missed_checks if seat else 0
