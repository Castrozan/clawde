import datetime
import types

from hub.command_runner import CommandResult
from hub.hub_database import prepare_database
from hub.hub_errors import HubError
from hub.holder_identity import Holder
from hub.event_intake import EventIntake
from hub.message_intake import MessageIntake
from hub.message_queue import MessageQueue
from hub.pending_delivery import PendingDelivery
from hub.reply_chain import ReplyChain
from hub.seat_store import SeatStore
from message_ledger import MessageLedger

OWNER_ID = 100
STRANGER_ID = 200
BOT_NAME = "alpha"
BOT_USER_ID = 900

CLAUDE_HOLDER = Holder("claude", "sess-1", "block:one", "chise", "worker")
CODEX_HOLDER = Holder("codex", "sess-2", "block:two", "chise", "other")
OPENCODE_HOLDER = Holder("opencode", "ses_abc", "", "chise", "ses_abc")
REMOTE_HOLDER = Holder("claude", "sess-3", "block:three", "mac", "remote")


class RecordingRunner:
    def __init__(self, result=None):
        self.calls = []
        self.result = result or CommandResult(0, "", "")

    def __call__(self, argv, timeout_seconds, input_text=None):
        self.calls.append((argv, input_text))
        return self.result


class FakeConnection:
    def __init__(self, guilds=(1,), nicknames=None, refuse_guilds=()):
        self.guilds = list(guilds)
        self.nicknames = dict(nicknames or {})
        self.user = types.SimpleNamespace(id=BOT_USER_ID)
        self.refuse_guilds = set(refuse_guilds)
        self.calls = []
        self.sent = []
        self.reactions = []

    def guild_ids(self):
        return self.guilds

    async def call(self, method, path, body):
        self.calls.append((method, path, body))
        parts = path.split("/")
        if parts[1] == "guilds" and int(parts[2]) in self.refuse_guilds:
            raise HubError("discord answered 403: Missing Permissions")
        if method == "GET" and path.endswith("/members/@me"):
            raise HubError('discord answered 400: Value "@me" is not snowflake.')
        if parts[1] == "guilds" and method == "GET":
            return {"nick": self.nicknames.get(int(parts[2]))}
        if parts[1] == "guilds" and method == "PATCH":
            self.nicknames[int(parts[2])] = body["nick"]
            return {}
        return {"echo": path, "token": "secret-token-value"}

    async def send(self, channel_id, text, files, choices, reply_to):
        self.sent.append((channel_id, text, files, choices, reply_to))
        return []

    async def react(self, channel_id, message_id, emoji):
        self.reactions.append((channel_id, message_id, emoji))


def make_message(
    message_id,
    author_id=OWNER_ID,
    author_is_bot=False,
    channel_id=5,
    in_guild=True,
    mentions_bot=True,
):
    return types.SimpleNamespace(
        id=message_id,
        author=NamedAuthor(author_id, author_is_bot),
        channel=types.SimpleNamespace(id=channel_id, name="general"),
        guild=object() if in_guild else None,
        mentions=[types.SimpleNamespace(id=BOT_USER_ID)] if mentions_bot else [],
        reference=None,
        created_at=datetime.datetime.now(datetime.timezone.utc),
    )


class NamedAuthor:
    def __init__(self, identifier, is_bot):
        self.id = identifier
        self.bot = is_bot

    def __str__(self):
        return f"user{self.id}"


class RecordingTyping:
    def __init__(self):
        self.started = []
        self.stopped = []

    def start(self, bot, channel_id):
        self.started.append((bot, channel_id))

    def stop(self, bot, channel_id):
        self.stopped.append((bot, channel_id))


class HubFixture:
    def __init__(self, directory, limit=20, runner=None, bots=(BOT_NAME,)):
        database_path = prepare_database(str(directory))
        self.store = SeatStore(database_path)
        self.queue = MessageQueue(database_path)
        self.chain = ReplyChain(database_path, limit)
        self.ledgers = {bot: MessageLedger(str(directory / bot)) for bot in bots}
        self.runner = runner or RecordingRunner()
        self.typing = RecordingTyping()
        self.asleep = []
        self.delivery = PendingDelivery(
            self.store,
            self.queue,
            self.ledgers,
            OWNER_ID,
            "chise",
            self.runner,
            self.typing,
        )

        async def mark_asleep(bot, channel_id, message_id):
            self.asleep.append((bot, channel_id, message_id))

        async def build_body(message, bot, bot_user_id):
            return f"body of {message.id}"

        self.intake = MessageIntake(
            OWNER_ID,
            self.store,
            self.queue,
            self.chain,
            self.ledgers,
            build_body,
            self.delivery.deliver,
            self.typing,
            mark_asleep,
        )
        self.events = EventIntake(
            OWNER_ID, self.store, self.queue, self.delivery.deliver
        )

    async def receive(self, message, bot=BOT_NAME):
        await self.intake.on_message(bot, BOT_USER_ID, message)
