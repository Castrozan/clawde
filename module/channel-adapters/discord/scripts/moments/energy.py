SECONDS_PER_HOUR = 3600


class Energy:
    def __init__(self, store, options, clock):
        self.store = store
        self.options = options
        self.clock = clock

    def level(self, guild_id: int) -> float:
        row = self.store.energy_row(guild_id)
        if row is None:
            return self.options.maximum
        value, updated_at = row
        recovered = (
            self.options.recovery_per_hour
            * max(0.0, self.clock() - updated_at)
            / SECONDS_PER_HOUR
        )
        return min(self.options.maximum, value + recovered)

    def allows_a_moment(self, guild_id: int) -> bool:
        return self.level(guild_id) >= self.options.wake_threshold

    def spend(self, guild_id: int, amount: float) -> None:
        self.store.set_energy(
            guild_id, max(0.0, self.level(guild_id) - amount), self.clock()
        )

    def gain(self, guild_id: int, amount: float) -> None:
        self.store.set_energy(
            guild_id,
            min(self.options.maximum, self.level(guild_id) + amount),
            self.clock(),
        )

    def describe(self, guild_id: int) -> str:
        return f"{self.level(guild_id):.1f}/{self.options.maximum:g}"
