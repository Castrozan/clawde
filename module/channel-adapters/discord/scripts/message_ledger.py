import os
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass

LEDGER_FILE_NAME = "messages.sqlite"
RETENTION_SECONDS = 30 * 24 * 60 * 60
MAXIMUM_TURN_ATTEMPTS = 2

RECEIVED = "received"
RUNNING = "running"
ANSWERED = "answered"
FINISHED = "finished"

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    message_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    state TEXT NOT NULL,
    reply TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS channel_cursors (
    channel_id INTEGER PRIMARY KEY,
    message_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS progress_posts (
    message_id INTEGER PRIMARY KEY,
    progress_id INTEGER NOT NULL
);
"""


@dataclass(frozen=True)
class UnfinishedMessage:
    message_id: int
    channel_id: int
    state: str
    reply: str
    attempts: int

    @property
    def may_run_again(self) -> bool:
        return self.attempts < MAXIMUM_TURN_ATTEMPTS


class MessageLedger:
    def __init__(self, state_directory: str):
        os.makedirs(state_directory, exist_ok=True)
        self.path = os.path.join(state_directory, LEDGER_FILE_NAME)
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
        os.chmod(self.path, 0o600)
        self._forget_old_finished_messages()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def _write(self, statement: str, parameters: tuple) -> int:
        with closing(self._connect()) as connection, connection:
            return connection.execute(statement, parameters).rowcount

    def _forget_old_finished_messages(self) -> None:
        self._write(
            "DELETE FROM messages WHERE state = ? AND updated_at < ?",
            (FINISHED, time.time() - RETENTION_SECONDS),
        )

    def claim(self, message_id: int, channel_id: int) -> bool:
        return (
            self._write(
                "INSERT OR IGNORE INTO messages"
                " (message_id, channel_id, state, updated_at) VALUES (?, ?, ?, ?)",
                (message_id, channel_id, RECEIVED, time.time()),
            )
            == 1
        )

    def begin_turn(self, message_id: int) -> None:
        self._write(
            "UPDATE messages SET state = ?, attempts = attempts + 1, updated_at = ?"
            " WHERE message_id = ?",
            (RUNNING, time.time(), message_id),
        )

    def record_answer(self, message_id: int, reply: str) -> None:
        self._write(
            "UPDATE messages SET state = ?, reply = ?, updated_at = ?"
            " WHERE message_id = ?",
            (ANSWERED, reply, time.time(), message_id),
        )

    def finish(self, message_id: int) -> None:
        self._write(
            "UPDATE messages SET state = ?, reply = '', updated_at = ?"
            " WHERE message_id = ?",
            (FINISHED, time.time(), message_id),
        )

    def unfinished_messages(self) -> list[UnfinishedMessage]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT message_id, channel_id, state, reply, attempts FROM messages"
                " WHERE state != ? ORDER BY message_id",
                (FINISHED,),
            ).fetchall()
        return [UnfinishedMessage(*row) for row in rows]

    def remember_progress(self, message_id: int, progress_id: int) -> None:
        self._write(
            "INSERT OR REPLACE INTO progress_posts (message_id, progress_id)"
            " VALUES (?, ?)",
            (message_id, progress_id),
        )

    def progress_of(self, message_id: int) -> int | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT progress_id FROM progress_posts WHERE message_id = ?",
                (message_id,),
            ).fetchone()
        return row[0] if row else None

    def forget_progress(self, message_id: int) -> None:
        self._write("DELETE FROM progress_posts WHERE message_id = ?", (message_id,))

    def advance_cursor(self, channel_id: int, message_id: int) -> None:
        self._write(
            "INSERT INTO channel_cursors (channel_id, message_id) VALUES (?, ?)"
            " ON CONFLICT (channel_id) DO UPDATE"
            " SET message_id = max(message_id, excluded.message_id)",
            (channel_id, message_id),
        )

    def cursor(self, channel_id: int) -> int | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT message_id FROM channel_cursors WHERE channel_id = ?",
                (channel_id,),
            ).fetchone()
        return row[0] if row else None
