import os
import sqlite3
from contextlib import closing

DATABASE_FILE_NAME = "hub.sqlite"
SCHEMA = """
CREATE TABLE IF NOT EXISTS seats (
    bot TEXT PRIMARY KEY,
    harness TEXT NOT NULL,
    session TEXT NOT NULL,
    pane TEXT NOT NULL,
    machine TEXT NOT NULL,
    name TEXT NOT NULL,
    answer TEXT NOT NULL,
    hear TEXT NOT NULL DEFAULT 'mentions',
    events TEXT NOT NULL DEFAULT '',
    since REAL NOT NULL,
    missed_checks INTEGER NOT NULL DEFAULT 0,
    previous_nicknames TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS messages (
    message_id INTEGER PRIMARY KEY,
    bot TEXT NOT NULL,
    channel_id INTEGER NOT NULL,
    channel_name TEXT NOT NULL,
    author_id INTEGER NOT NULL,
    author_name TEXT NOT NULL,
    author_is_bot INTEGER NOT NULL,
    body TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'message',
    state TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS reply_chains (
    bot TEXT NOT NULL,
    channel_id INTEGER NOT NULL,
    length INTEGER NOT NULL,
    PRIMARY KEY (bot, channel_id)
);
"""


def prepare_database(state_directory: str) -> str:
    os.makedirs(state_directory, mode=0o700, exist_ok=True)
    path = os.path.join(state_directory, DATABASE_FILE_NAME)
    with closing(sqlite3.connect(path, timeout=10)) as connection:
        with connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
    os.chmod(path, 0o600)
    return path


def execute_write(path: str, statement: str, parameters: tuple = ()) -> int:
    with closing(sqlite3.connect(path, timeout=10)) as connection, connection:
        return connection.execute(statement, parameters).rowcount


def fetch_rows(path: str, statement: str, parameters: tuple = ()) -> list[tuple]:
    with closing(sqlite3.connect(path, timeout=10)) as connection:
        return connection.execute(statement, parameters).fetchall()
