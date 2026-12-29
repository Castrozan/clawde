import datetime
import zoneinfo
from collections import deque

SECONDS_PER_MINUTE = 60


class GatheringTracker:
    def __init__(self, minimum_people: int, hold_seconds: float):
        self.minimum_people = minimum_people
        self.hold_seconds = hold_seconds
        self.gathered_since: dict[int, float] = {}
        self.people: dict[int, tuple[int, ...]] = {}
        self.announced: set[int] = set()

    def update(self, channel_id: int, people: set[int], now: float) -> None:
        if len(people) >= self.minimum_people:
            self.gathered_since.setdefault(channel_id, now)
            self.people[channel_id] = tuple(sorted(people))
            return
        self.gathered_since.pop(channel_id, None)
        self.people.pop(channel_id, None)
        self.announced.discard(channel_id)

    def ready(self, now: float) -> list[tuple[int, tuple[int, ...]]]:
        ripe = [
            (channel_id, self.people[channel_id])
            for channel_id, since in sorted(self.gathered_since.items())
            if channel_id not in self.announced and now - since >= self.hold_seconds
        ]
        self.announced.update(channel_id for channel_id, _ in ripe)
        return ripe


class LullTracker:
    def __init__(
        self, minimum_messages: int, window_seconds: float, quiet_seconds: float
    ):
        self.minimum_messages = minimum_messages
        self.window_seconds = window_seconds
        self.quiet_seconds = quiet_seconds
        self.recent: dict[int, deque] = {}
        self.waiting_for_quiet: set[int] = set()

    def record(self, channel_id: int, author_id: int, now: float) -> None:
        messages = self.recent.setdefault(channel_id, deque())
        messages.append((now, author_id))
        while messages and messages[0][0] < now - self.window_seconds:
            messages.popleft()
        self.waiting_for_quiet.add(channel_id)

    def quiet(self, now: float) -> list[tuple[int, tuple[int, ...]]]:
        gone_quiet = []
        for channel_id in sorted(self.waiting_for_quiet):
            messages = self.recent[channel_id]
            if now - messages[-1][0] < self.quiet_seconds:
                continue
            self.waiting_for_quiet.discard(channel_id)
            if len(messages) >= self.minimum_messages:
                authors = tuple(sorted({author for _, author in messages}))
                gone_quiet.append((channel_id, authors))
            del self.recent[channel_id]
        return gone_quiet


class WhimPlanner:
    def __init__(self, options, store, random_source, clock):
        self.options = options
        self.store = store
        self.random_source = random_source
        self.clock = clock
        self.zone = zoneinfo.ZoneInfo(options.time_zone)

    def local(self, timestamp: float) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(timestamp, self.zone)

    def at_hours(self, day: datetime.date, hours: float) -> datetime.datetime:
        midnight = datetime.datetime.combine(day, datetime.time(), self.zone)
        return midnight + datetime.timedelta(hours=hours)

    def in_active_hours(self, timestamp: float) -> bool:
        moment = self.local(timestamp)
        hours = moment.hour + moment.minute / 60
        start = self.options.active_hours_start
        end = self.options.active_hours_end
        if start < end:
            return start <= hours < end
        return hours >= start or hours < end

    def random_gap_seconds(self) -> float:
        return SECONDS_PER_MINUTE * self.random_source.uniform(
            self.options.whim_minimum_gap_minutes,
            self.options.whim_maximum_gap_minutes,
        )

    def next_time_after(self, now: float) -> float:
        candidate = now + self.random_gap_seconds()
        if self.in_active_hours(candidate):
            return candidate
        moment = self.local(candidate)
        day = moment.date()
        crossing = self.options.active_hours_start > self.options.active_hours_end
        if not crossing and moment.hour + moment.minute / 60 >= (
            self.options.active_hours_end
        ):
            day += datetime.timedelta(days=1)
        window_start = self.at_hours(day, self.options.active_hours_start)
        return window_start.timestamp() + self.random_gap_seconds()

    def today(self, now: float) -> str:
        return self.local(now).date().isoformat()

    def is_due(self, guild_id: int, now: float) -> bool:
        plan = self.store.whim_plan(guild_id)
        if plan is None:
            self.store.set_whim_plan(
                guild_id, self.next_time_after(now), self.today(now), 0
            )
            return False
        next_at, day, fired = plan
        if day != self.today(now):
            fired = 0
            self.store.set_whim_plan(guild_id, next_at, self.today(now), 0)
        if now < next_at:
            return False
        if fired >= self.options.whim_daily_limit or not self.in_active_hours(now):
            self.postpone(guild_id, now)
            return False
        return True

    def postpone(self, guild_id: int, now: float) -> None:
        plan = self.store.whim_plan(guild_id)
        fired = plan[2] if plan and plan[1] == self.today(now) else 0
        self.store.set_whim_plan(
            guild_id, self.next_time_after(now), self.today(now), fired
        )

    def record_fired(self, guild_id: int, now: float) -> None:
        plan = self.store.whim_plan(guild_id)
        fired = plan[2] if plan and plan[1] == self.today(now) else 0
        self.store.set_whim_plan(
            guild_id, self.next_time_after(now), self.today(now), fired + 1
        )
