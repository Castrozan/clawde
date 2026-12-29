from hub.hub_database import execute_write, fetch_rows


class ReplyChain:
    def __init__(self, database_path: str, limit: int):
        self.database_path = database_path
        self.limit = limit

    def note_message(self, bot: str, channel_id: int, author_is_bot: bool) -> int:
        if not author_is_bot:
            execute_write(
                self.database_path,
                "INSERT INTO reply_chains (bot, channel_id, length) VALUES (?, ?, 0)"
                " ON CONFLICT (bot, channel_id) DO UPDATE SET length = 0",
                (bot, channel_id),
            )
            return 0
        execute_write(
            self.database_path,
            "INSERT INTO reply_chains (bot, channel_id, length) VALUES (?, ?, 1)"
            " ON CONFLICT (bot, channel_id) DO UPDATE SET length = length + 1",
            (bot, channel_id),
        )
        return self.length_of(bot, channel_id)

    def length_of(self, bot: str, channel_id: int) -> int:
        rows = fetch_rows(
            self.database_path,
            "SELECT length FROM reply_chains WHERE bot = ? AND channel_id = ?",
            (bot, channel_id),
        )
        return rows[0][0] if rows else 0

    def is_paused(self, bot: str, channel_id: int) -> bool:
        return self.limit > 0 and self.length_of(bot, channel_id) > self.limit
