import re
import unicodedata
from dataclasses import dataclass, field

from voice.room_gate import RoomGate

MEMORY_SECONDS = 120
TRAILING_MARKS = (",", "...", "…", "-", "—")
DANGLING_WORDS = frozenset(
    "e ou mas que se de do da dos das para pra pro com em no na nos nas um uma o a "
    "os as porque quando então tipo meu minha seu sua and or but the to of with "
    "because if when my your".split()
)


@dataclass(frozen=True)
class DecisionOptions:
    names: tuple[str, ...]
    follow_up_seconds: float
    short_words: int
    crowd_people: int
    crowd_window_seconds: float
    quiet_seconds: float
    minimum_people: int


@dataclass(frozen=True)
class HeardLine:
    speaker_id: int
    name: str
    text: str
    at: float


@dataclass(frozen=True)
class Decision:
    answer: bool
    reason: str


@dataclass
class RoomMemory:
    heard: list[HeardLine] = field(default_factory=list)
    unanswered: list[HeardLine] = field(default_factory=list)
    own_line_at: float | None = None
    answered_speaker: int | None = None
    last_quip_check_at: float = 0.0

    def hear(self, line: HeardLine) -> None:
        self.heard = [
            earlier for earlier in self.heard if line.at - earlier.at < MEMORY_SECONDS
        ]
        self.heard.append(line)
        self.unanswered.append(line)

    def addressed(self, speaker_id: int | None, at: float) -> None:
        self.own_line_at = at
        self.answered_speaker = speaker_id

    def answered(self, speaker_id: int | None, at: float) -> None:
        self.addressed(speaker_id, at)
        self.unanswered = []

    def last_heard_at(self) -> float | None:
        return self.heard[-1].at if self.heard else None

    def speakers_within(self, seconds: float, now: float) -> set[int]:
        return {line.speaker_id for line in self.heard if now - line.at <= seconds}


def plain_words(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )


def says_a_name(text: str, names: tuple[str, ...]) -> bool:
    spoken = plain_words(text)
    return any(
        re.search(rf"(?<!\w){re.escape(plain_words(name))}(?!\w)", spoken)
        for name in names
    )


def is_short_or_a_question(text: str, short_words: int) -> bool:
    return "?" in text or len(text.split()) <= short_words


def trails_off(text: str) -> bool:
    spoken = text.strip()
    if spoken.endswith(TRAILING_MARKS):
        return True
    if not spoken or spoken.endswith(("?", "!")):
        return False
    return spoken.split()[-1].strip(".\"'”").casefold() in DANGLING_WORDS


def is_near_the_last_answer(
    options: DecisionOptions, memory: RoomMemory, line: HeardLine
) -> bool:
    return (
        memory.own_line_at is not None
        and line.at - memory.own_line_at <= options.follow_up_seconds
    )


def decide_on_line(
    options: DecisionOptions,
    gate: RoomGate,
    memory: RoomMemory,
    line: HeardLine,
    people_present: int | None,
) -> Decision:
    if gate.silenced_for(line.speaker_id):
        return Decision(False, "muted")
    if says_a_name(line.text, options.names):
        return Decision(True, "named")
    if people_present == 1:
        return Decision(True, "alone")
    near = is_near_the_last_answer(options, memory, line)
    if near and line.speaker_id == memory.answered_speaker:
        return Decision(True, "follow_up")
    crowd = memory.speakers_within(options.crowd_window_seconds, line.at)
    if len(crowd) >= options.crowd_people:
        return Decision(False, "crowded")
    if near and is_short_or_a_question(line.text, options.short_words):
        return Decision(True, "follow_up")
    return Decision(False, "overheard")


def decide_on_quiet(
    options: DecisionOptions,
    gate: RoomGate,
    memory: RoomMemory,
    guild_id: int,
    people_present: int,
    now: float,
) -> Decision:
    last_heard_at = memory.last_heard_at()
    if people_present < options.minimum_people or last_heard_at is None:
        return Decision(False, "too_few_people")
    if now - last_heard_at < options.quiet_seconds:
        return Decision(False, "room_not_quiet")
    if memory.last_quip_check_at >= last_heard_at:
        return Decision(False, "already_considered")
    memory.last_quip_check_at = now
    if not gate.admits_an_unprompted_line(guild_id):
        return Decision(False, "no_energy_or_muted")
    return Decision(True, "quip")
