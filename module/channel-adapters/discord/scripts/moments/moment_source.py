import asyncio

from moments.bridge_options import (
    ARRIVAL,
    EVENT_START,
    LULL,
    REACTION,
    VOICE_GATHERING,
    WHIM,
)
from moments.moment import Moment, Person
from moments.trackers import (
    SECONDS_PER_MINUTE,
    GatheringTracker,
    LullTracker,
    WhimPlanner,
)

CLOCK_TICK_SECONDS = 15
REMEMBERED_NAMES = 5000
DISCORD_EPOCH_MILLISECONDS = 1420070400000
EVENTS_THAT_EACH_KIND_LISTENS_TO = {
    VOICE_GATHERING: ("on_voice_state_update",),
    ARRIVAL: ("on_member_join",),
    REACTION: ("on_raw_reaction_add",),
    EVENT_START: ("on_scheduled_event_update",),
}


def seconds_since_creation(snowflake: int, now: float) -> float:
    created_at = ((snowflake >> 22) + DISCORD_EPOCH_MILLISECONDS) / 1000
    return now - created_at


def display_name(user) -> str:
    return getattr(user, "display_name", None) or str(user)


def channel_label(channel) -> str:
    return getattr(channel, "name", None) or str(channel.id)


class MomentSource:
    def __init__(self, client, options, engine, clock, random_source):
        self.client = client
        self.options = options
        self.engine = engine
        self.clock = clock
        moments = options.moments
        self.gatherings = GatheringTracker(
            moments.gathering_minimum_people,
            moments.gathering_minutes * SECONDS_PER_MINUTE,
        )
        self.lulls = LullTracker(
            moments.lull_minimum_messages,
            moments.lull_window_minutes * SECONDS_PER_MINUTE,
            moments.lull_quiet_minutes * SECONDS_PER_MINUTE,
        )
        self.whims = WhimPlanner(moments, engine.store, random_source, clock)
        self.running: set[asyncio.Future] = set()
        self.names: dict[int, str] = {}

    def remember_name(self, user) -> None:
        self.names.pop(user.id, None)
        self.names[user.id] = display_name(user)
        while len(self.names) > REMEMBERED_NAMES:
            del self.names[next(iter(self.names))]

    def person_in(self, guild, user_identifier: int) -> Person:
        member = guild.get_member(user_identifier)
        if member is not None:
            return Person(user_identifier, display_name(member))
        return Person(user_identifier, self.names.get(user_identifier, "unknown"))

    def channel_for_a_greeting(self, guild):
        if guild.system_channel is not None:
            return guild.system_channel
        activity = self.engine.store.guild_activity(guild.id)
        if activity is not None:
            recent = self.client.get_channel(activity[0])
            if recent is not None:
                return recent
        for channel in guild.text_channels:
            if channel.permissions_for(guild.me).send_messages:
                return channel
        return None

    def register_events(self) -> None:
        for kind in self.options.moments.kinds:
            for event_name in EVENTS_THAT_EACH_KIND_LISTENS_TO.get(kind, ()):
                setattr(self.client, event_name, getattr(self, event_name))

    def launch(self, moment: Moment) -> None:
        task = asyncio.ensure_future(self.client.answer_moment(moment))
        self.running.add(task)
        task.add_done_callback(self.running.discard)

    async def wait_until_idle(self) -> None:
        while self.running:
            await asyncio.gather(*list(self.running), return_exceptions=True)

    async def run_clock(self) -> None:
        while True:
            await asyncio.sleep(CLOCK_TICK_SECONDS)
            try:
                self.tick()
            except Exception as failure:
                self.client.report_moment_failure(f"moment clock failed: {failure!r}")

    def tick(self) -> None:
        now = self.clock()
        self.engine.settle_ignored_posts()
        if self.options.moment_kind_is_on(VOICE_GATHERING):
            self.fire_voice_gatherings(now)
        if self.options.moment_kind_is_on(LULL):
            self.fire_lulls(now)
        if self.options.moment_kind_is_on(WHIM):
            self.fire_whims(now)

    def fire_voice_gatherings(self, now: float) -> None:
        for channel_id, people in self.gatherings.ready(now):
            channel = self.client.get_channel(channel_id)
            if channel is None or not self.engine.admits(
                VOICE_GATHERING, channel.guild.id
            ):
                continue
            self.launch(
                Moment(
                    VOICE_GATHERING,
                    channel.guild.id,
                    channel.guild.name,
                    channel.id,
                    channel_label(channel),
                    tuple(self.person_in(channel.guild, person) for person in people),
                    f"{len(people)} people have stayed in this voice channel for"
                    f" {self.options.moments.gathering_minutes:g} minutes;"
                    " you are answering in its own text chat",
                    (("voice_channel_id", channel.id),),
                )
            )

    def fire_lulls(self, now: float) -> None:
        for channel_id, authors in self.lulls.quiet(now):
            channel = self.client.get_channel(channel_id)
            guild = getattr(channel, "guild", None)
            if guild is None or not self.engine.admits(LULL, guild.id):
                continue
            self.launch(
                Moment(
                    LULL,
                    guild.id,
                    guild.name,
                    channel.id,
                    channel_label(channel),
                    tuple(self.person_in(guild, author) for author in authors),
                    "a lively channel has gone quiet for"
                    f" {self.options.moments.lull_quiet_minutes:g} minutes",
                )
            )

    def fire_whims(self, now: float) -> None:
        moments = self.options.moments
        for guild in self.client.guilds:
            if not self.whims.is_due(guild.id, now):
                continue
            activity = self.engine.store.guild_activity(guild.id)
            recent = (
                activity is not None
                and now - activity[2] <= moments.whim_recent_activity_minutes * 60
            )
            channel = self.client.get_channel(activity[0]) if recent else None
            if channel is None or not self.engine.admits(WHIM, guild.id):
                self.whims.postpone(guild.id, now)
                continue
            self.whims.record_fired(guild.id, now)
            self.launch(
                Moment(
                    WHIM,
                    guild.id,
                    guild.name,
                    channel.id,
                    channel_label(channel),
                    (self.person_in(guild, activity[1]),),
                    "nobody asked; before you decide, open your notes about this"
                    " server and its people and anything left unfinished here,"
                    " then start something in this channel or stay silent",
                )
            )

    async def on_voice_state_update(self, member, before, after) -> None:
        if member.bot:
            return
        self.remember_name(member)
        for channel in (before.channel, after.channel):
            if channel is None:
                continue
            people = {each.id for each in channel.members if not each.bot}
            self.gatherings.update(channel.id, people, self.clock())

    async def on_member_join(self, member) -> None:
        if member.bot or not self.engine.admits(ARRIVAL, member.guild.id):
            return
        channel = self.channel_for_a_greeting(member.guild)
        if channel is None:
            return
        self.launch(
            Moment(
                ARRIVAL,
                member.guild.id,
                member.guild.name,
                channel.id,
                channel_label(channel),
                (Person(member.id, display_name(member)),),
                "someone has just joined the server",
            )
        )

    async def on_scheduled_event_update(self, before, after) -> None:
        became_active = getattr(after.status, "name", after.status) == "active"
        was_active = getattr(before.status, "name", before.status) == "active"
        if not became_active or was_active:
            return
        guild = after.guild
        if not self.engine.admits(EVENT_START, guild.id):
            return
        channel = after.channel or self.channel_for_a_greeting(guild)
        if channel is None:
            return
        creator = after.creator
        people = (Person(creator.id, display_name(creator)),) if creator else ()
        self.launch(
            Moment(
                EVENT_START,
                guild.id,
                guild.name,
                channel.id,
                channel_label(channel),
                people,
                f"the scheduled event {after.name!r} has just begun",
                (("event_id", after.id),),
            )
        )

    async def on_raw_reaction_add(self, payload) -> None:
        if payload.guild_id is None or payload.user_id == self.client.user.id:
            return
        author_identifier = getattr(payload, "message_author_id", None)
        if author_identifier is None:
            author_identifier = await self.author_of_reacted_message(payload)
        if author_identifier != self.client.user.id:
            return
        self.engine.note_engagement(
            payload.message_id, payload.guild_id, payload.user_id
        )
        age = seconds_since_creation(payload.message_id, self.clock())
        limit = self.options.moments.reaction_maximum_age_minutes * SECONDS_PER_MINUTE
        if age > limit or not self.engine.admits(REACTION, payload.guild_id):
            return
        guild = self.client.get_guild(payload.guild_id)
        channel = self.client.get_channel(payload.channel_id)
        if guild is None or channel is None:
            return
        if not self.engine.claim_reaction_turn(payload.message_id):
            return
        reactor = getattr(payload, "member", None)
        name = (
            display_name(reactor)
            if reactor
            else self.person_in(guild, payload.user_id).name
        )
        self.launch(
            Moment(
                REACTION,
                guild.id,
                guild.name,
                channel.id,
                channel_label(channel),
                (Person(payload.user_id, name),),
                f"someone reacted {payload.emoji} to your message",
                (("message_id", payload.message_id),),
            )
        )

    async def author_of_reacted_message(self, payload) -> int | None:
        channel = self.client.get_channel(payload.channel_id)
        if channel is None:
            return None
        try:
            message = await channel.fetch_message(payload.message_id)
        except Exception as failure:
            self.client.report_moment_failure(
                f"cannot read reacted message {payload.message_id}: {failure!r}"
            )
            return None
        return message.author.id

    def note_message(self, message, addressed: bool) -> None:
        guild = message.guild
        if guild is None or message.author.bot:
            return
        self.remember_name(message.author)
        reference = message.reference
        if reference is not None and reference.message_id is not None:
            self.engine.note_reply_to_post(reference.message_id)
        returning = self.engine.note_human_message(
            guild.id, message.channel.id, message.author.id
        )
        if self.options.moment_kind_is_on(LULL):
            self.lulls.record(message.channel.id, message.author.id, self.clock())
        if returning and not addressed and self.engine.admits(ARRIVAL, guild.id):
            self.launch(
                Moment(
                    ARRIVAL,
                    guild.id,
                    guild.name,
                    message.channel.id,
                    channel_label(message.channel),
                    (Person(message.author.id, display_name(message.author)),),
                    "someone writes again after a long absence",
                    (("message_id", message.id),),
                )
            )
