import os
import sqlite3
from contextlib import closing

MOMENT_STORE_FILE_NAME = "moments.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS energy (
    guild_id INTEGER PRIMARY KEY,
    value REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS mute (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    muted INTEGER NOT NULL,
    changed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS moment_posts (
    message_id INTEGER PRIMARY KEY,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    posted_at REAL NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS last_seen (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    seen_at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS guild_activity (
    guild_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS reaction_turns (
    message_id INTEGER PRIMARY KEY,
    at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS engagements (
    message_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (message_id, user_id)
);
CREATE TABLE IF NOT EXISTS exchanges (
    channel_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    until REAL NOT NULL,
    PRIMARY KEY (channel_id, user_id)
);
CREATE TABLE IF NOT EXISTS whims (
    guild_id INTEGER PRIMARY KEY,
    next_at REAL NOT NULL,
    day TEXT NOT NULL,
    fired INTEGER NOT NULL
);
"""


class MomentStore:
    def __init__(self, state_directory: str):
        os.makedirs(state_directory, exist_ok=True)
        self.path = os.path.join(state_directory, MOMENT_STORE_FILE_NAME)
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
        os.chmod(self.path, 0o600)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def _write(self, statement: str, parameters: tuple = ()) -> int:
        with closing(self._connect()) as connection, connection:
            return connection.execute(statement, parameters).rowcount

    def _row(self, statement: str, parameters: tuple = ()):
        with closing(self._connect()) as connection:
            return connection.execute(statement, parameters).fetchone()

    def _rows(self, statement: str, parameters: tuple = ()) -> list:
        with closing(self._connect()) as connection:
            return connection.execute(statement, parameters).fetchall()

    def energy_row(self, guild_id: int) -> tuple[float, float] | None:
        row = self._row(
            "SELECT value, updated_at FROM energy WHERE guild_id = ?", (guild_id,)
        )
        return (row[0], row[1]) if row else None

    def set_energy(self, guild_id: int, value: float, now: float) -> None:
        self._write(
            "INSERT INTO energy (guild_id, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT (guild_id) DO UPDATE SET"
            " value = excluded.value, updated_at = excluded.updated_at",
            (guild_id, value, now),
        )

    def known_energy_guilds(self) -> list[int]:
        return [row[0] for row in self._rows("SELECT guild_id FROM energy ORDER BY 1")]

    def is_muted(self) -> bool:
        row = self._row("SELECT muted FROM mute WHERE singleton = 1")
        return bool(row[0]) if row else False

    def set_muted(self, muted: bool, now: float) -> None:
        self._write(
            "INSERT INTO mute (singleton, muted, changed_at) VALUES (1, ?, ?)"
            " ON CONFLICT (singleton) DO UPDATE SET"
            " muted = excluded.muted, changed_at = excluded.changed_at",
            (int(muted), now),
        )

    def add_post(
        self, message_id: int, guild_id: int, channel_id: int, now: float
    ) -> None:
        self._write(
            "INSERT OR IGNORE INTO moment_posts"
            " (message_id, guild_id, channel_id, posted_at) VALUES (?, ?, ?, ?)",
            (message_id, guild_id, channel_id, now),
        )

    def resolve_post(self, message_id: int) -> int | None:
        row = self._row(
            "SELECT guild_id FROM moment_posts WHERE message_id = ? AND resolved = 0",
            (message_id,),
        )
        if row is None:
            return None
        self._write(
            "UPDATE moment_posts SET resolved = 1 WHERE message_id = ?", (message_id,)
        )
        return row[0]

    def ignored_posts_before(self, cutoff: float) -> list[tuple[int, int]]:
        return [
            (row[0], row[1])
            for row in self._rows(
                "SELECT message_id, guild_id FROM moment_posts"
                " WHERE resolved = 0 AND posted_at < ? ORDER BY message_id",
                (cutoff,),
            )
        ]

    def forget_old_posts(self, cutoff: float) -> None:
        self._write(
            "DELETE FROM moment_posts WHERE resolved = 1 AND posted_at < ?", (cutoff,)
        )

    def last_seen(self, guild_id: int, user_id: int) -> float | None:
        row = self._row(
            "SELECT seen_at FROM last_seen WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        return row[0] if row else None

    def note_seen(self, guild_id: int, user_id: int, now: float) -> None:
        self._write(
            "INSERT INTO last_seen (guild_id, user_id, seen_at) VALUES (?, ?, ?)"
            " ON CONFLICT (guild_id, user_id) DO UPDATE SET seen_at = excluded.seen_at",
            (guild_id, user_id, now),
        )

    def note_guild_activity(
        self, guild_id: int, channel_id: int, user_id: int, now: float
    ) -> None:
        self._write(
            "INSERT INTO guild_activity (guild_id, channel_id, user_id, at)"
            " VALUES (?, ?, ?, ?) ON CONFLICT (guild_id) DO UPDATE SET"
            " channel_id = excluded.channel_id, user_id = excluded.user_id,"
            " at = excluded.at",
            (guild_id, channel_id, user_id, now),
        )

    def guild_activity(self, guild_id: int) -> tuple[int, int, float] | None:
        row = self._row(
            "SELECT channel_id, user_id, at FROM guild_activity WHERE guild_id = ?",
            (guild_id,),
        )
        return (row[0], row[1], row[2]) if row else None

    def guilds_with_activity(self) -> list[int]:
        return [
            row[0]
            for row in self._rows("SELECT guild_id FROM guild_activity ORDER BY 1")
        ]

    def open_exchange(self, channel_id: int, user_id: int, until: float) -> None:
        self._write(
            "INSERT INTO exchanges (channel_id, user_id, until) VALUES (?, ?, ?)"
            " ON CONFLICT (channel_id, user_id) DO UPDATE SET until = excluded.until",
            (channel_id, user_id, until),
        )

    def exchange_until(self, channel_id: int, user_id: int) -> float | None:
        row = self._row(
            "SELECT until FROM exchanges WHERE channel_id = ? AND user_id = ?",
            (channel_id, user_id),
        )
        return row[0] if row else None

    def claim_reaction_turn(self, message_id: int, now: float) -> bool:
        return (
            self._write(
                "INSERT OR IGNORE INTO reaction_turns (message_id, at) VALUES (?, ?)",
                (message_id, now),
            )
            == 1
        )

    def claim_engagement(self, message_id: int, user_id: int, now: float) -> bool:
        return (
            self._write(
                "INSERT OR IGNORE INTO engagements (message_id, user_id, at)"
                " VALUES (?, ?, ?)",
                (message_id, user_id, now),
            )
            == 1
        )

    def forget_old_reactions(self, cutoff: float) -> None:
        self._write("DELETE FROM reaction_turns WHERE at < ?", (cutoff,))
        self._write("DELETE FROM engagements WHERE at < ?", (cutoff,))

    def forget_closed_exchanges(self, now: float) -> None:
        self._write("DELETE FROM exchanges WHERE until < ?", (now,))

    def whim_plan(self, guild_id: int) -> tuple[float, str, int] | None:
        row = self._row(
            "SELECT next_at, day, fired FROM whims WHERE guild_id = ?", (guild_id,)
        )
        return (row[0], row[1], row[2]) if row else None

    def set_whim_plan(
        self, guild_id: int, next_at: float, day: str, fired: int
    ) -> None:
        self._write(
            "INSERT INTO whims (guild_id, next_at, day, fired) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (guild_id) DO UPDATE SET next_at = excluded.next_at,"
            " day = excluded.day, fired = excluded.fired",
            (guild_id, next_at, day, fired),
        )
