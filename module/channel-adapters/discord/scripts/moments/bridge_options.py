import json
import zoneinfo
from dataclasses import dataclass, field, fields

VOICE_GATHERING = "voice_gathering"
ARRIVAL = "arrival"
LULL = "lull"
REACTION = "reaction"
EVENT_START = "event_start"
WHIM = "whim"
MOMENT_KINDS = (VOICE_GATHERING, ARRIVAL, LULL, REACTION, EVENT_START, WHIM)


@dataclass(frozen=True)
class Reach:
    all_channels: bool = False
    direct_messages: bool = False
    hears: str = "all"


@dataclass(frozen=True)
class EnergyOptions:
    maximum: float = 10
    wake_threshold: float = 2
    speak_cost: float = 2
    ignored_cost: float = 2
    reply_gain: float = 2
    recovery_per_hour: float = 1
    ignored_after_minutes: float = 30


@dataclass(frozen=True)
class MomentOptions:
    kinds: tuple[str, ...] = ()
    gathering_minimum_people: int = 2
    gathering_minutes: float = 2
    returning_after_days: float = 14
    exchange_minutes: float = 5
    lull_minimum_messages: int = 15
    lull_window_minutes: float = 20
    lull_quiet_minutes: float = 10
    reaction_maximum_age_minutes: float = 10
    whim_recent_activity_minutes: float = 60
    whim_daily_limit: int = 3
    whim_minimum_gap_minutes: float = 45
    whim_maximum_gap_minutes: float = 240
    active_hours_start: float = 9
    active_hours_end: float = 23
    time_zone: str = "UTC"
    energy: EnergyOptions = field(default_factory=EnergyOptions)


@dataclass(frozen=True)
class BridgeOptions:
    owner_id: str | None = None
    reach: Reach = field(default_factory=Reach)
    moments: MomentOptions = field(default_factory=MomentOptions)

    def moment_kind_is_on(self, kind: str) -> bool:
        return kind in self.moments.kinds

    @property
    def moments_are_on(self) -> bool:
        return bool(self.moments.kinds)

    @property
    def mute_is_available(self) -> bool:
        return self.owner_id is not None


def dataclass_from(cls, data: dict):
    known = {each.name for each in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"unknown {cls.__name__} options: {sorted(unknown)}")
    return cls(**data)


REACH_HEARS = ("all", "mentions")


def validate_reach(reach: Reach) -> None:
    if reach.hears not in REACH_HEARS:
        raise ValueError(f"reach hears must be one of {list(REACH_HEARS)}")


def validate_moment_options(options: MomentOptions) -> None:
    unknown_kinds = set(options.kinds) - set(MOMENT_KINDS)
    if unknown_kinds:
        raise ValueError(f"unknown moment kinds: {sorted(unknown_kinds)}")
    start, end = options.active_hours_start, options.active_hours_end
    if not (0 <= start <= 24 and 0 <= end <= 24 and start != end):
        raise ValueError(
            "active hours must lie within 0 to 24 and start and end must differ"
        )
    if options.whim_minimum_gap_minutes > options.whim_maximum_gap_minutes:
        raise ValueError("whim minimum gap exceeds the maximum gap")
    zoneinfo.ZoneInfo(options.time_zone)


def parse_bridge_options(data: dict) -> BridgeOptions:
    moments_data = dict(data.get("moments", {}))
    energy = dataclass_from(EnergyOptions, moments_data.pop("energy", {}))
    moments = dataclass_from(
        MomentOptions,
        {
            **moments_data,
            "kinds": tuple(moments_data.get("kinds", ())),
            "energy": energy,
        },
    )
    validate_moment_options(moments)
    reach = dataclass_from(Reach, data.get("reach", {}))
    validate_reach(reach)
    options = BridgeOptions(
        owner_id=data.get("owner_id"),
        reach=reach,
        moments=moments,
    )
    if options.moments_are_on and options.owner_id is None:
        raise ValueError("moments need an owner_id for the mute")
    return options


def load_bridge_options(path: str | None) -> BridgeOptions:
    if path is None:
        return BridgeOptions()
    with open(path) as options_file:
        return parse_bridge_options(json.load(options_file))
