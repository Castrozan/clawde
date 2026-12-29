import json
from dataclasses import dataclass

from voice.answer_decision import DecisionOptions
from voice.speech.speech_service import ElevenLabsSpeech, GeminiSpeech, SpeechService

SPEECH_SERVICES = ("elevenlabs", "gemini")


class VoiceOptionsInvalid(Exception):
    pass


@dataclass(frozen=True)
class FillerOptions:
    enabled: bool
    phrases: tuple[str, ...]
    chance: float
    after_seconds: float
    hearing_seconds: float


@dataclass(frozen=True)
class VoiceOptions:
    avatar_program: str
    avatar_bot: str
    instructions_file: str
    model: str
    hear_bots: bool
    effort: str
    speech_service: str
    speech_settings: dict
    filler: FillerOptions
    decision: DecisionOptions
    quiet_poll_seconds: float
    presence_poll_seconds: float
    named_answer_gain: float


def decision_options_from(record: dict, names: list) -> DecisionOptions:
    return DecisionOptions(
        names=tuple(names),
        follow_up_seconds=float(record["follow_up_seconds"]),
        short_words=int(record["short_words"]),
        crowd_people=int(record["crowd_people"]),
        crowd_window_seconds=float(record["crowd_window_seconds"]),
        quiet_seconds=float(record["quiet_seconds"]),
        minimum_people=int(record["minimum_people"]),
    )


def filler_options_from(record: dict) -> FillerOptions:
    return FillerOptions(
        enabled=bool(record["enable"]),
        phrases=tuple(record["phrases"]),
        chance=float(record["chance"]),
        after_seconds=float(record["after_seconds"]),
        hearing_seconds=float(record["hearing_seconds"]),
    )


def parse_voice_options(record: dict) -> VoiceOptions:
    try:
        options = VoiceOptions(
            avatar_program=record["avatar_program"],
            avatar_bot=record["avatar_bot"],
            instructions_file=record["instructions_file"],
            model=record["model"],
            hear_bots=bool(record["hear_bots"]),
            effort=record["effort"],
            speech_service=record["speech_service"],
            speech_settings=record["speech"],
            filler=filler_options_from(record["filler"]),
            decision=decision_options_from(record["decision"], record["names"]),
            quiet_poll_seconds=float(record["quiet_poll_seconds"]),
            presence_poll_seconds=float(record["presence_poll_seconds"]),
            named_answer_gain=float(record["named_answer_gain"]),
        )
    except (KeyError, TypeError, ValueError) as failure:
        raise VoiceOptionsInvalid(f"voice options are incomplete: {failure!r}")
    if options.speech_service not in SPEECH_SERVICES:
        raise VoiceOptionsInvalid(f"unknown speech service {options.speech_service!r}")
    if not options.decision.names:
        raise VoiceOptionsInvalid("voice needs at least one name to answer to")
    return options


def load_voice_options(path: str) -> VoiceOptions:
    try:
        with open(path, encoding="utf-8") as options_file:
            record = json.load(options_file)
    except (OSError, ValueError) as failure:
        raise VoiceOptionsInvalid(f"cannot read voice options: {failure}")
    return parse_voice_options(record)


def speech_service_for(options: VoiceOptions) -> SpeechService:
    settings = options.speech_settings
    if options.speech_service == "gemini":
        return GeminiSpeech(
            key_file=settings["key_file"],
            voice_name=settings["voice"],
            model=settings["model"],
        )
    return ElevenLabsSpeech(
        key_file=settings["key_file"],
        voice_identifier=settings["voice_identifier"],
        model=settings["model"],
        language=settings["language"],
        latency_optimization=int(settings["latency_optimization"]),
    )
