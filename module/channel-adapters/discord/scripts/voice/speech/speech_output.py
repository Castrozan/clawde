import subprocess
import threading
import time

from voice.speech.speech_service import SAMPLE_WIDTH_BYTES

FINISH_WAIT_SECONDS = 60
PLAYBACK_LEAD_SECONDS = 0.2


class SpokenTracker:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.sentences: list[list] = []
        self.first_audio_at: float | None = None

    def begin(self, sentence: str) -> None:
        if self.first_audio_at is None:
            self.first_audio_at = self.clock()
        self.sentences.append([sentence, 0.0])

    def add_audio(self, seconds: float) -> None:
        self.sentences[-1][1] += seconds

    def spoken_so_far(self) -> str:
        if self.first_audio_at is None:
            return ""
        position = max(0.0, self.clock() - self.first_audio_at - PLAYBACK_LEAD_SECONDS)
        spoken = []
        for sentence, duration in self.sentences:
            if position >= duration:
                spoken.append(sentence)
                position -= duration
                continue
            share = position / duration if duration else 0.0
            partial = sentence[: int(len(sentence) * share)].rsplit(" ", 1)[0]
            if partial:
                spoken.append(partial + "...")
            break
        return " ".join(spoken)


class SpeechOutput:
    def __init__(self, avatar, sample_rate: int, clock=time.monotonic):
        self.avatar = avatar
        self.sample_rate = sample_rate
        self.process = None
        self.cancelled = threading.Event()
        self.write_lock = threading.Lock()
        self.tracker = SpokenTracker(clock)

    def open(self) -> None:
        self.process = self.avatar.open_stream(self.sample_rate)

    def write(self, pcm: bytes) -> bool:
        if self.cancelled.is_set() or self.process is None:
            return False
        try:
            with self.write_lock:
                self.process.stdin.write(pcm)
                self.process.stdin.flush()
        except (OSError, ValueError):
            self.cancelled.set()
            return False
        return True

    def say(self, sentence: str, pieces) -> bool:
        self.tracker.begin(sentence)
        for pcm in pieces:
            if not self.write(pcm):
                return False
            self.tracker.add_audio(len(pcm) / (self.sample_rate * SAMPLE_WIDTH_BYTES))
        return True

    def finish(self) -> None:
        if self.process is None:
            return
        try:
            self.process.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.process.wait(timeout=FINISH_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            self.process.terminate()

    def cancel(self) -> str:
        self.cancelled.set()
        spoken = self.tracker.spoken_so_far()
        if self.process is not None:
            try:
                self.process.terminate()
            except OSError:
                pass
        return spoken
