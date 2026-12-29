import hashlib
import os
import wave
from dataclasses import dataclass

from voice.speech.speech_service import SAMPLE_WIDTH_BYTES, SpeechRefused, SpeechService


@dataclass(frozen=True)
class FillerClip:
    phrase: str
    path: str


def clip_file_name(phrase: str, voice_identity: str) -> str:
    digest = hashlib.sha256(f"{voice_identity}\n{phrase}".encode()).hexdigest()
    return f"filler-{digest[:12]}.wav"


def write_wave(path: str, pcm: bytes, sample_rate: int) -> None:
    temporary_path = f"{path}.partial"
    with wave.open(temporary_path, "wb") as container:
        container.setnchannels(1)
        container.setsampwidth(SAMPLE_WIDTH_BYTES)
        container.setframerate(sample_rate)
        container.writeframes(pcm)
    os.replace(temporary_path, path)


def read_wave_pcm(path: str) -> bytes:
    with wave.open(path, "rb") as container:
        return container.readframes(container.getnframes())


class FillerClips:
    def __init__(
        self,
        directory: str,
        phrases: tuple[str, ...],
        speech: SpeechService,
        chance: float,
        random_source,
    ):
        self.directory = directory
        self.phrases = phrases
        self.speech = speech
        self.chance = chance
        self.random_source = random_source
        self.clips: list[FillerClip] = []
        self.last_phrase: str | None = None

    def ensure(self) -> int:
        os.makedirs(self.directory, exist_ok=True)
        made = 0
        ready = []
        for phrase in self.phrases:
            path = os.path.join(
                self.directory, clip_file_name(phrase, self.speech.identity)
            )
            if not os.path.isfile(path):
                try:
                    pcm = b"".join(self.speech.stream_pcm(phrase))
                except SpeechRefused:
                    continue
                write_wave(path, pcm, self.speech.sample_rate)
                made += 1
            ready.append(FillerClip(phrase, path))
        self.clips = ready
        return made

    def pick(self) -> FillerClip | None:
        if self.random_source.random() >= self.chance:
            return None
        different = [clip for clip in self.clips if clip.phrase != self.last_phrase]
        if not different:
            return None
        chosen = self.random_source.choice(different)
        self.last_phrase = chosen.phrase
        return chosen
