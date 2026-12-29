SECONDS_PER_MINUTE = 60
SECONDS_PER_DAY = 24 * 60 * SECONDS_PER_MINUTE
POST_RETENTION_SECONDS = 7 * SECONDS_PER_DAY


class MomentEngine:
    def __init__(self, options, store, energy, mute, clock):
        self.options = options
        self.store = store
        self.energy = energy
        self.mute = mute
        self.clock = clock

    def admits(self, kind: str, guild_id: int) -> bool:
        if not self.options.moment_kind_is_on(kind):
            return False
        if self.mute.is_muted():
            return False
        return self.energy.allows_a_moment(guild_id)

    def wakes_for_an_uninvited_line(self, guild_id: int) -> bool:
        if not self.options.moments_are_on:
            return True
        return self.energy.allows_a_moment(guild_id)

    def note_answered(self, channel_id: int, user_id: int) -> None:
        window = self.options.moments.exchange_minutes * SECONDS_PER_MINUTE
        self.store.open_exchange(channel_id, user_id, self.clock() + window)

    def in_exchange(self, channel_id: int, user_id: int) -> bool:
        until = self.store.exchange_until(channel_id, user_id)
        return until is not None and self.clock() <= until

    def note_spoken(self, guild_id: int, channel_id: int, message_id: int) -> None:
        self.energy.spend(guild_id, self.options.moments.energy.speak_cost)
        self.store.add_post(message_id, guild_id, channel_id, self.clock())

    def note_engagement(self, message_id: int, guild_id: int, user_id: int) -> None:
        self.store.resolve_post(message_id)
        if self.store.claim_engagement(message_id, user_id, self.clock()):
            self.energy.gain(guild_id, self.options.moments.energy.reply_gain)

    def claim_reaction_turn(self, message_id: int) -> bool:
        return self.store.claim_reaction_turn(message_id, self.clock())

    def note_reply_to_post(self, message_id: int) -> bool:
        guild_id = self.store.resolve_post(message_id)
        if guild_id is None:
            return False
        self.energy.gain(guild_id, self.options.moments.energy.reply_gain)
        return True

    def settle_ignored_posts(self) -> int:
        energy_options = self.options.moments.energy
        now = self.clock()
        cutoff = now - energy_options.ignored_after_minutes * SECONDS_PER_MINUTE
        ignored = self.store.ignored_posts_before(cutoff)
        for message_id, guild_id in ignored:
            self.store.resolve_post(message_id)
            self.energy.spend(guild_id, energy_options.ignored_cost)
        self.store.forget_old_posts(now - POST_RETENTION_SECONDS)
        self.store.forget_closed_exchanges(now)
        self.store.forget_old_reactions(now - POST_RETENTION_SECONDS)
        return len(ignored)

    def note_human_message(self, guild_id: int, channel_id: int, user_id: int) -> bool:
        now = self.clock()
        previously_seen = self.store.last_seen(guild_id, user_id)
        self.store.note_seen(guild_id, user_id, now)
        self.store.note_guild_activity(guild_id, channel_id, user_id, now)
        if previously_seen is None:
            return False
        absence = now - previously_seen
        return absence >= self.options.moments.returning_after_days * SECONDS_PER_DAY
