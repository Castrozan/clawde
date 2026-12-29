import time
from dataclasses import dataclass

from hub.hub_database import execute_write, fetch_rows

MESSAGE_KIND = "message"
EVENT_KIND = "event"
PENDING = "pending"
DELIVERED = "delivered"
SKIPPED = "skipped"
MESSAGE_COLUMNS = (
    "message_id, bot, channel_id, channel_name, author_id, author_name, "
    "author_is_bot, body, kind, state, reason"
)


@dataclass(frozen=True)
class QueuedMessage:
    message_id: int
    bot: str
    channel_id: int
    channel_name: str
    author_id: int
    author_name: str
    author_is_bot: bool
    body: str
    kind: str = MESSAGE_KIND
    state: str = PENDING
    reason: str = ""


def message_from_row(row: tuple) -> QueuedMessage:
    return QueuedMessage(
        message_id=row[0],
        bot=row[1],
        channel_id=row[2],
        channel_name=row[3],
        author_id=row[4],
        author_name=row[5],
        author_is_bot=bool(row[6]),
        body=row[7],
        kind=row[8],
        state=row[9],
        reason=row[10],
    )


class MessageQueue:
    def __init__(self, database_path: str):
        self.database_path = database_path

    def record(self, message: QueuedMessage, state: str, reason: str = "") -> None:
        execute_write(
            self.database_path,
            f"INSERT OR REPLACE INTO messages ({MESSAGE_COLUMNS}, created)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                message.message_id,
                message.bot,
                message.channel_id,
                message.channel_name,
                message.author_id,
                message.author_name,
                int(message.author_is_bot),
                message.body,
                message.kind,
                state,
                reason,
                time.time(),
            ),
        )

    def pending(self, bot: str) -> list[QueuedMessage]:
        rows = fetch_rows(
            self.database_path,
            f"SELECT {MESSAGE_COLUMNS} FROM messages"
            " WHERE bot = ? AND state = ? ORDER BY created, message_id",
            (bot, PENDING),
        )
        return [message_from_row(row) for row in rows]

    def mark(self, message_id: int, state: str, reason: str = "") -> None:
        execute_write(
            self.database_path,
            "UPDATE messages SET state = ?, reason = ? WHERE message_id = ?",
            (state, reason, message_id),
        )

    def messages_in_state(self, bot: str, state: str) -> list[QueuedMessage]:
        rows = fetch_rows(
            self.database_path,
            f"SELECT {MESSAGE_COLUMNS} FROM messages"
            " WHERE bot = ? AND state = ? ORDER BY message_id",
            (bot, state),
        )
        return [message_from_row(row) for row in rows]

    def channel_of(self, message_id: int) -> int | None:
        rows = fetch_rows(
            self.database_path,
            "SELECT channel_id FROM messages WHERE message_id = ?",
            (message_id,),
        )
        return rows[0][0] if rows else None

    def bot_of(self, message_id: int) -> str | None:
        rows = fetch_rows(
            self.database_path,
            "SELECT bot FROM messages WHERE message_id = ?",
            (message_id,),
        )
        return rows[0][0] if rows else None
