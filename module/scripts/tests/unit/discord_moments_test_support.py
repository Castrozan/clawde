import asyncio
import types

from moments.bridge_options import BridgeOptions, parse_bridge_options
from moments.energy import Energy
from moments.engine import MomentEngine
from moments.moment_source import DISCORD_EPOCH_MILLISECONDS, MomentSource
from moments.moment_store import MomentStore
from moments.mute import Mute

OWNER = "284143065877184512"
BOT_USER = 7001
GUILD = 5001
CHANNEL = 6001
VOICE_CHANNEL = 6002
FRIEND = 8001
OTHER_FRIEND = 8002
NOON = 1_800_000_000 + 4 * 3600


class Clock:
    def __init__(self, now: float = NOON):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FixedRandom:
    def __init__(self, fraction: float = 0.0):
        self.fraction = fraction

    def uniform(self, low: float, high: float) -> float:
        return low + (high - low) * self.fraction


def options_for(kinds, **overrides) -> BridgeOptions:
    energy = overrides.pop("energy", {})
    return parse_bridge_options(
        {
            "owner_id": OWNER,
            "moments": {"kinds": list(kinds), "energy": energy, **overrides},
        }
    )


def snowflake_at(seconds: float) -> int:
    return (int(seconds * 1000) - DISCORD_EPOCH_MILLISECONDS) << 22


class StubGuild:
    def __init__(self, text_channels=(), voice_channels=(), members=()):
        self.id = GUILD
        self.name = "the clubhouse"
        self.text_channels = list(text_channels)
        self.voice_channels = list(voice_channels)
        self.stage_channels = []
        self.threads = []
        self.system_channel = None
        self.me = object()
        self.members = {member.id: member for member in members}

    def get_member(self, identifier):
        return self.members.get(identifier)


class StubMember:
    def __init__(self, identifier, name="a friend", bot=False):
        self.id = identifier
        self.display_name = name
        self.bot = bot

    def __str__(self):
        return self.display_name


class StubChannel:
    def __init__(self, identifier, guild, name="general", members=()):
        self.id = identifier
        self.guild = guild
        self.name = name
        self.members = list(members)
        self.fetched = {}

    async def fetch_message(self, identifier):
        return self.fetched[identifier]


class WorldClient:
    def __init__(self, guild):
        self.user = types.SimpleNamespace(id=BOT_USER)
        self.guild = guild
        self.guilds = [guild]
        self.moments = []
        self.failures = []

    def get_channel(self, identifier):
        for channel in [*self.guild.text_channels, *self.guild.voice_channels]:
            if channel.id == identifier:
                return channel
        return None

    def get_guild(self, identifier):
        return self.guild if identifier == GUILD else None

    async def answer_moment(self, moment):
        self.moments.append(moment)

    def report_moment_failure(self, note):
        self.failures.append(note)


class World:
    def __init__(self, tmp_path, kinds, **overrides):
        self.clock = Clock()
        self.options = options_for(kinds, **overrides)
        self.store = MomentStore(str(tmp_path / "state"))
        self.energy = Energy(self.store, self.options.moments.energy, self.clock)
        self.mute = Mute(self.store, OWNER, self.clock)
        self.engine = MomentEngine(
            self.options, self.store, self.energy, self.mute, self.clock
        )
        self.friend = StubMember(FRIEND, "first friend")
        self.other_friend = StubMember(OTHER_FRIEND, "second friend")
        self.text = StubChannel(CHANNEL, None)
        self.voice = StubChannel(VOICE_CHANNEL, None, "voice")
        self.guild = StubGuild(
            [self.text], [self.voice], [self.friend, self.other_friend]
        )
        self.text.guild = self.guild
        self.voice.guild = self.guild
        self.client = WorldClient(self.guild)
        self.source = MomentSource(
            self.client, self.options, self.engine, self.clock, FixedRandom()
        )

    def run(self, action):
        async def scenario():
            result = action() if callable(action) else action
            if asyncio.iscoroutine(result):
                result = await result
            await self.source.wait_until_idle()
            return result

        return asyncio.run(scenario())

    def kinds_started(self) -> list[str]:
        return [moment.kind for moment in self.client.moments]
