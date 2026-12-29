import json
import subprocess
from dataclasses import dataclass

from hub.command_runner import run_command

EVENT_KEY = "event"
SPEECH_STARTED = "speech_started"
UTTERANCE = "utterance"
JOINED = "joined"
LEFT = "left"
BOT_LEFT = "bot_left"
CANNOT_HEAR = "cannot_hear"
COMMAND_TIMEOUT_SECONDS = 30
STREAM_SAMPLE_RATE = 24000


@dataclass(frozen=True)
class SpeechStarted:
    user_id: int | None


@dataclass(frozen=True)
class Utterance:
    user_id: int
    name: str
    is_bot: bool
    text: str
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class Joined:
    pass


@dataclass(frozen=True)
class Left:
    pass


@dataclass(frozen=True)
class BotLeft:
    pass


@dataclass(frozen=True)
class CannotHear:
    reason: str


HeardEvent = SpeechStarted | Utterance | Joined | Left | BotLeft | CannotHear


class AvatarRefused(Exception):
    pass


def parse_heard_line(line: str) -> HeardEvent | None:
    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    kind = record.get(EVENT_KEY)
    if kind == SPEECH_STARTED:
        return SpeechStarted(_integer_or_none(record.get("user")))
    if kind == UTTERANCE:
        return _utterance_from(record)
    if kind == JOINED:
        return Joined()
    if kind == LEFT:
        return Left()
    if kind == BOT_LEFT:
        return BotLeft()
    if kind == CANNOT_HEAR:
        return CannotHear(str(record.get("reason") or ""))
    return None


def _integer_or_none(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _utterance_from(record: dict) -> Utterance | None:
    user_id = _integer_or_none(record.get("user"))
    text = record.get("text")
    if user_id is None or not isinstance(text, str):
        return None
    return Utterance(
        user_id=user_id,
        name=str(record.get("name") or ""),
        is_bot=bool(record.get("bot")),
        text=text,
        start_ms=_integer_or_none(record.get("start_ms")) or 0,
        end_ms=_integer_or_none(record.get("end_ms")) or 0,
    )


class AvatarVoice:
    def __init__(
        self,
        program: str,
        bot: str,
        run=run_command,
        start=subprocess.Popen,
        counts_bots: bool = False,
    ):
        self.program = program
        self.bot = bot
        self.counts_bots = counts_bots
        self.run = run
        self.start = start

    def command(self, subcommand: str, *arguments: str) -> list[str]:
        return [
            self.program,
            "discord-voice",
            subcommand,
            *arguments,
            "--bot",
            self.bot,
        ]

    def run_checked(self, subcommand: str, *arguments: str) -> str:
        result = self.run(self.command(subcommand, *arguments), COMMAND_TIMEOUT_SECONDS)
        if result.returncode != 0:
            detail = (result.stdout or result.stderr).strip()
            raise AvatarRefused(f"avatar discord-voice {subcommand} failed: {detail}")
        return result.stdout.strip()

    def join(self, channel_id: int) -> str:
        return self.run_checked("join", "--channel", str(channel_id))

    def leave(self) -> str:
        return self.run_checked("leave")

    def play(self, clip_path: str) -> str:
        return self.run_checked("play", clip_path)

    def status(self) -> str:
        return self.run_checked("status")

    def people_in_call(self) -> int | None:
        try:
            record = json.loads(self.status())
        except (AvatarRefused, ValueError):
            return None
        record = self.own_entry(record)
        if record is None or record.get("joined") is not True:
            return None
        return sum(
            1
            for occupant in record.get("present", [])
            if isinstance(occupant, dict)
            and (self.counts_bots or not occupant.get("bot"))
        )

    def own_entry(self, record) -> dict | None:
        if not isinstance(record, dict):
            return None
        if "bots" not in record:
            return record
        for entry in record["bots"]:
            if isinstance(entry, dict) and entry.get("name") == self.bot:
                return entry
        return None

    def open_stream(self, sample_rate: int = STREAM_SAMPLE_RATE) -> subprocess.Popen:
        return self.start(
            self.command("stream", "--rate", str(sample_rate)),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def open_hearing(self, with_bots: bool = False) -> subprocess.Popen:
        flags = ["--with-bots"] if with_bots else []
        return self.start(
            self.command("hear", *flags),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
