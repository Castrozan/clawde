import queue
import threading
from dataclasses import dataclass, field

from channel_turn.open_session_types import OpenSessionFailure
from voice.speech.filler import FillerClips, read_wave_pcm
from voice.speech.speech_output import SpeechOutput
from voice.speech.speech_service import SpeechRefused, SpeechService
from voice.speech.speech_text import SentenceSplitter, is_silence

END = object()
JOIN_SECONDS = 5


@dataclass
class AnswerParts:
    session: object
    thread_key: str
    effort: str
    speech: SpeechService
    avatar: object
    filler: FillerClips | None
    clock: object
    filler_delay_seconds: float
    log: object
    on_said: object


@dataclass
class AnswerTimeline:
    asked_at: float = 0.0
    first_text_at: float | None = None
    first_sentence_at: float | None = None
    answer_audio_at: float | None = None
    filler_audio_at: float | None = None
    failure: str | None = None
    silent: bool = False
    said: list = field(default_factory=list)

    def first_sound_at(self) -> float | None:
        candidates = [
            moment
            for moment in (self.answer_audio_at, self.filler_audio_at)
            if moment is not None
        ]
        return min(candidates) if candidates else None


class AnswerRun:
    def __init__(
        self,
        parts: AnswerParts,
        prompt: str | None,
        fixed_text: str = "",
        may_fill: bool = True,
    ):
        self.parts = parts
        self.prompt = prompt
        self.fixed_text = fixed_text
        self.may_fill = may_fill
        self.sentences: queue.Queue = queue.Queue()
        self.splitter = SentenceSplitter()
        self.output = SpeechOutput(parts.avatar, parts.speech.sample_rate, parts.clock)
        self.cancelled = threading.Event()
        self.finished = threading.Event()
        self.sound_lock = threading.Lock()
        self.filler_timer: threading.Timer | None = None
        self.filler_clip = None
        self.timeline = AnswerTimeline(asked_at=parts.clock())
        self.thread = threading.Thread(target=self.run, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def join(self) -> None:
        self.thread.join(JOIN_SECONDS)

    def run(self) -> None:
        speaker = threading.Thread(target=self.speak_sentences, daemon=True)
        try:
            self.output.open()
            self.arm_the_filler()
            speaker.start()
            self.produce_sentences()
        except OSError as failure:
            self.timeline.failure = f"no stream: {failure}"
        finally:
            self.sentences.put(END)
            if speaker.is_alive():
                speaker.join()
            self.disarm_the_filler()
            self.output.finish()
            self.finished.set()
            self.parts.log(self.summary_line())

    def produce_sentences(self) -> None:
        if self.prompt is None:
            self.feed(self.fixed_text)
        else:
            try:
                self.parts.session.run_turn(
                    self.parts.thread_key,
                    self.prompt,
                    self.parts.effort,
                    self.feed,
                )
            except OpenSessionFailure as failure:
                self.timeline.failure = str(failure)
        for sentence in self.splitter.finish():
            self.sentences.put(sentence)

    def feed(self, piece: str) -> None:
        if self.cancelled.is_set():
            return
        if self.timeline.first_text_at is None:
            self.timeline.first_text_at = self.parts.clock()
        for sentence in self.splitter.feed(piece):
            if self.timeline.first_sentence_at is None:
                self.timeline.first_sentence_at = self.parts.clock()
            self.sentences.put(sentence)

    def speak_sentences(self) -> None:
        while True:
            sentence = self.sentences.get()
            if sentence is END:
                return
            if self.cancelled.is_set():
                continue
            if is_silence(sentence):
                self.timeline.silent = True
                continue
            try:
                pieces = self.marking_the_first_audio(
                    self.parts.speech.stream_pcm(sentence)
                )
                if self.output.say(sentence, pieces):
                    self.timeline.said.append(sentence)
                    self.parts.on_said(sentence)
            except SpeechRefused as failure:
                self.timeline.failure = str(failure)

    def marking_the_first_audio(self, pieces):
        for piece in pieces:
            with self.sound_lock:
                if self.timeline.answer_audio_at is None:
                    self.timeline.answer_audio_at = self.parts.clock()
                    self.cancel_the_filler_timer()
            yield piece

    def arm_the_filler(self) -> None:
        if not self.may_fill or self.parts.filler is None or self.prompt is None:
            return
        clip = self.parts.filler.pick()
        if clip is None:
            return
        self.filler_clip = clip
        self.filler_timer = threading.Timer(
            self.parts.filler_delay_seconds, self.play_the_filler
        )
        self.filler_timer.daemon = True
        self.filler_timer.start()

    def play_the_filler(self) -> None:
        with self.sound_lock:
            if self.timeline.answer_audio_at is not None or self.cancelled.is_set():
                return
            self.timeline.filler_audio_at = self.parts.clock()
        self.output.write(read_wave_pcm(self.filler_clip.path))

    def cancel_the_filler_timer(self) -> None:
        if self.filler_timer is not None:
            self.filler_timer.cancel()

    def disarm_the_filler(self) -> None:
        self.cancel_the_filler_timer()

    def interrupt(self) -> str:
        self.cancelled.set()
        self.cancel_the_filler_timer()
        spoken = self.output.cancel()
        self.parts.session.interrupt(self.parts.thread_key)
        return spoken

    def offset(self, moment: float | None) -> str:
        if moment is None:
            return "none"
        return f"{moment - self.timeline.asked_at:.2f}s"

    def summary_line(self) -> str:
        timeline = self.timeline
        first_sound = timeline.first_sound_at()
        waited = (
            "none" if first_sound is None else f"{first_sound - timeline.asked_at:.2f}s"
        )
        return (
            f"answer ended: sentences={len(timeline.said)} first_sound={waited} "
            f"first_token={self.offset(timeline.first_text_at)} "
            f"first_sentence={self.offset(timeline.first_sentence_at)} "
            f"answer_audio={self.offset(timeline.answer_audio_at)} "
            f"filler_audio={self.offset(timeline.filler_audio_at)} "
            f"filler={timeline.filler_audio_at is not None} "
            f"silent={timeline.silent} failure={timeline.failure or 'none'}"
        )
