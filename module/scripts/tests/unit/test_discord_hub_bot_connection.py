import asyncio
import datetime
import importlib
import sys
import types

from discord_hub_test_support import (
    BOT_NAME,
    BOT_USER_ID,
    CLAUDE_HOLDER,
    OWNER_ID,
    HubFixture,
    NamedAuthor,
    make_message,
)
from discord_stub_test_support import install_discord_stub
from hub.event_reports import voice_report


class RecordingClient:
    def __init__(self, **options):
        self.options = options


class RecordingEvents:
    def __init__(self):
        self.reports = []

    async def on_event(self, bot, bot_user_id, report):
        self.reports.append(report)


def load_connection_class():
    stub = install_discord_stub()
    stub.Client = RecordingClient
    stub.Intents = types.SimpleNamespace(all=lambda: "all-intents")
    stub.AllowedMentions = types.SimpleNamespace(all=lambda: "all-mentions")
    sys.modules.pop("hub.bot_connection", None)
    return importlib.import_module("hub.bot_connection").BotConnection


def connect(tmp_path, fixture, events=None):
    connection = load_connection_class()(
        BOT_NAME, str(tmp_path), fixture.intake, events or fixture.events
    )
    connection.user = types.SimpleNamespace(id=BOT_USER_ID)
    connection.guilds = []
    connection.private_channels = []
    return connection


class HistoryChannel:
    def __init__(self, identifier, messages):
        self.id = identifier
        self.name = "general"
        self.history_messages = messages
        self.last_message_id = max((m.id for m in messages), default=None)

    async def history(self, limit):
        for message in self.history_messages[:limit]:
            yield message


def message_in(channel, identifier, age_hours=1, author_id=OWNER_ID):
    message = make_message(identifier, author_id=author_id, channel_id=channel.id)
    message.channel = channel
    message.created_at = datetime.datetime.now(
        datetime.timezone.utc
    ) - datetime.timedelta(hours=age_hours)
    return message


def visible_guild(channel):
    permissions = types.SimpleNamespace(view_channel=True, read_message_history=True)
    channel.permissions_for = lambda member: permissions
    return types.SimpleNamespace(text_channels=[channel], me=object())


def owner_dm(connection, channel):
    async def fetch_user(identifier):
        return types.SimpleNamespace(dm_channel=channel)

    connection.fetch_user = fetch_user


def test_the_bot_may_mention_everyone_and_roles_and_sees_every_intent(tmp_path):
    connection = connect(tmp_path, HubFixture(tmp_path))
    assert connection.options["allowed_mentions"] == "all-mentions"
    assert connection.options["intents"] == "all-intents"


def test_a_voice_event_from_discord_reaches_the_event_intake(tmp_path):
    events = RecordingEvents()
    connection = connect(tmp_path, HubFixture(tmp_path), events)
    member = NamedAuthor(OWNER_ID, False)
    member.guild = types.SimpleNamespace(id=1)
    channel = types.SimpleNamespace(id=9, name="lounge")
    asyncio.run(
        connection.on_voice_state_update(
            member,
            types.SimpleNamespace(channel=None),
            types.SimpleNamespace(channel=channel),
        )
    )
    assert events.reports == [
        voice_report(
            member,
            types.SimpleNamespace(channel=None),
            types.SimpleNamespace(channel=channel),
        )
    ]


def test_messages_missed_while_away_are_caught_up_for_a_held_bot(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    channel = HistoryChannel(5, [])
    channel.history_messages = [
        message_in(channel, 11),
        message_in(channel, 12),
        message_in(channel, 9),
        message_in(channel, 13, age_hours=30),
    ]
    fixture.ledgers[BOT_NAME].advance_cursor(5, 10)
    connection = connect(tmp_path, fixture)
    connection.guilds = [visible_guild(channel)]
    owner_dm(connection, HistoryChannel(6, []))
    asyncio.run(connection.on_ready())
    delivered = [call[0][3].splitlines()[4] for call in fixture.runner.calls]
    assert delivered == ["message id: 11", "message id: 12"]


def test_nothing_arrives_twice_after_a_second_reconnect(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    channel = HistoryChannel(5, [])
    channel.history_messages = [message_in(channel, 11)]
    fixture.ledgers[BOT_NAME].advance_cursor(5, 10)
    connection = connect(tmp_path, fixture)
    connection.guilds = [visible_guild(channel)]
    owner_dm(connection, HistoryChannel(6, []))
    asyncio.run(connection.on_ready())
    asyncio.run(connection.on_resumed())
    assert len(fixture.runner.calls) == 1


def test_a_message_already_received_live_is_not_replayed(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    channel = HistoryChannel(5, [])
    live = message_in(channel, 11)
    channel.history_messages = [live]
    fixture.ledgers[BOT_NAME].advance_cursor(5, 10)
    asyncio.run(fixture.receive(live))
    connection = connect(tmp_path, fixture)
    connection.guilds = [visible_guild(channel)]
    owner_dm(connection, HistoryChannel(6, []))
    asyncio.run(connection.on_resumed())
    assert len(fixture.runner.calls) == 1


def test_direct_messages_are_caught_up_too(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "me", {})
    direct = HistoryChannel(6, [])
    message = message_in(direct, 21)
    message.guild = None
    direct.history_messages = [message]
    fixture.ledgers[BOT_NAME].advance_cursor(6, 20)
    connection = connect(tmp_path, fixture)
    owner_dm(connection, direct)
    asyncio.run(connection.on_ready())
    assert len(fixture.runner.calls) == 1


def test_a_bot_nobody_holds_catches_up_on_nothing(tmp_path):
    fixture = HubFixture(tmp_path)
    channel = HistoryChannel(5, [])
    channel.history_messages = [message_in(channel, 11)]
    fixture.ledgers[BOT_NAME].advance_cursor(5, 10)
    connection = connect(tmp_path, fixture)
    connection.guilds = [visible_guild(channel)]
    owner_dm(connection, HistoryChannel(6, []))
    asyncio.run(connection.on_ready())
    assert fixture.queue.pending(BOT_NAME) == []


def test_catch_up_keeps_the_limits_of_missed_messages(tmp_path):
    fixture = HubFixture(tmp_path)
    fixture.store.take(BOT_NAME, CLAUDE_HOLDER, "everyone", {})
    channels = []
    for position in range(3):
        channel = HistoryChannel(100 + position, [])
        channel.history_messages = [
            message_in(channel, 1000 * (position + 1) + number) for number in range(25)
        ]
        fixture.ledgers[BOT_NAME].advance_cursor(channel.id, 1)
        channels.append(channel)
    connection = connect(tmp_path, fixture)
    connection.guilds = [
        types.SimpleNamespace(
            text_channels=channels,
            me=object(),
        )
    ]
    permissions = types.SimpleNamespace(view_channel=True, read_message_history=True)
    for channel in channels:
        channel.permissions_for = lambda member: permissions
    owner_dm(connection, HistoryChannel(6, []))
    asyncio.run(connection.on_ready())
    assert len(fixture.runner.calls) == 30
