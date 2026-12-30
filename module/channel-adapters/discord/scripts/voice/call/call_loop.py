import threading
from collections.abc import Iterable
from dataclasses import dataclass

from voice.answer_decision import (
    DecisionOptions,
    HeardLine,
    RoomMemory,
    decide_on_line,
    decide_on_quiet,
)
from voice.avatar_contract import (
    BotLeft,
    CannotHear,
    HeardEvent,
    Joined,
    Left,
    SpeechStarted,
    Utterance,
)
from voice.call.answer_run import AnswerParts, AnswerRun
from voice.call.call_prompt import CANNOT_HEAR_PROMPT, call_prompt, cut_off_sentence
from channel_turn.open_session_types import OpenSessionFailure
from voice.room_gate import RoomGate
from voice.speech.speech_text import is_silence


@dataclass
class LoopParts:
    answer: AnswerParts
    gate: RoomGate
    options: DecisionOptions
    guild_id: int
    channel_id: int
    notes: object
    people_present: object
    quiet_poll_seconds: float
    presence_poll_seconds: float
    post_to_chat: object = None
    hear_bots: bool = False


class CallLoop:
    def __init__(self, parts: LoopParts):
        self.parts = parts
        self.clock = parts.answer.clock
        self.log = parts.answer.log
        self.memory = RoomMemory()
        self.lock = threading.RLock()
        self.stopped = threading.Event()
        self.current: AnswerRun | None = None
        self.cut_off_note: str | None = None
        self.line_number = 0
        self.lines_heard = 0
        self.said_it_cannot_hear = False
        self.people = 0
        self.people_checked_at = float("-inf")

    def run(self, events: Iterable[HeardEvent]) -> None:
        threading.Thread(target=self.watch_the_quiet, daemon=True).start()
        try:
            for event in events:
                if self.stopped.is_set():
                    break
                self.handle(event)
        finally:
            self.stop()

    def handle(self, event: HeardEvent) -> None:
        if isinstance(event, SpeechStarted):
            self.cut_in()
        elif isinstance(event, BotLeft):
            self.stopped.set()
        elif isinstance(event, CannotHear):
            self.admit_the_deafness(event)
        elif isinstance(event, (Joined, Left)):
            self.people_checked_at = float("-inf")
        elif (
            isinstance(event, Utterance)
            and (self.parts.hear_bots or not event.is_bot)
            and event.text.strip()
        ):
            self.hear(event)

    def hear(self, utterance: Utterance) -> None:
        with self.lock:
            line = HeardLine(
                utterance.user_id, utterance.name, utterance.text, self.clock()
            )
            self.parts.notes.heard(line.name, line.text)
            self.memory.hear(line)
            self.lines_heard += 1
            decision = decide_on_line(
                self.parts.options,
                self.parts.gate,
                self.memory,
                line,
                self.count_people(),
            )
            self.log(f"heard a line: answer={decision.answer} reason={decision.reason}")
            if decision.answer:
                self.begin_answer(decision.reason, line)

    def admit_the_deafness(self, event: CannotHear) -> None:
        with self.lock:
            if self.said_it_cannot_hear:
                return
            self.said_it_cannot_hear = True
        self.log(f"the avatar cannot hear: {event.reason}")
        threading.Thread(target=self.tell_the_chat_it_cannot_hear, daemon=True).start()

    def tell_the_chat_it_cannot_hear(self) -> None:
        if self.parts.post_to_chat is None:
            return
        answer = self.parts.answer
        try:
            result = answer.session.run_turn(
                answer.thread_key, CANNOT_HEAR_PROMPT, answer.effort
            )
        except OpenSessionFailure as failure:
            self.log(f"could not say it cannot hear: {failure}")
            return
        text = result.text.strip()
        if text and not is_silence(text):
            self.parts.post_to_chat(self.parts.channel_id, text)

    def watch_the_quiet(self) -> None:
        while not self.stopped.wait(self.parts.quiet_poll_seconds):
            with self.lock:
                if self.is_answering():
                    continue
                decision = decide_on_quiet(
                    self.parts.options,
                    self.parts.gate,
                    self.memory,
                    self.parts.guild_id,
                    self.count_people(),
                    self.clock(),
                )
                if decision.answer:
                    self.log("the room is quiet: answer=True reason=quip")
                    self.begin_answer("quip", None)

    def count_people(self) -> int:
        now = self.clock()
        if now - self.people_checked_at >= self.parts.presence_poll_seconds:
            self.people_checked_at = now
            self.people = self.parts.people_present()
        return self.people

    def is_answering(self) -> bool:
        return self.current is not None and not self.current.finished.is_set()

    def begin_answer(self, reason: str, line: HeardLine | None) -> None:
        self.cancel_the_current_answer()
        prompt = call_prompt(reason, list(self.memory.unanswered), self.cut_off_note)
        self.cut_off_note = None
        self.start_run(AnswerRun(self.parts.answer, prompt, may_fill=reason != "quip"))
        speaker_id = line.speaker_id if line is not None else None
        self.memory.answered(speaker_id, self.clock())
        self.note_the_answer(reason)

    def note_the_answer(self, reason: str) -> None:
        if reason == "named":
            self.parts.gate.note_named_answer(self.parts.guild_id)
        elif reason == "quip":
            self.line_number += 1
            self.parts.gate.note_spoken(
                self.parts.guild_id, self.parts.channel_id, self.line_number
            )

    def say(self, text: str) -> None:
        with self.lock:
            self.cancel_the_current_answer()
            self.start_run(AnswerRun(self.parts.answer, None, text))

    def start_run(self, run: AnswerRun) -> None:
        self.current = run
        run.start()

    def cancel_the_current_answer(self) -> None:
        run = self.current
        if run is not None and not run.finished.is_set():
            run.interrupt()
            run.join()

    def cut_in(self) -> None:
        with self.lock:
            run = self.current
            if run is None or run.finished.is_set() or run.cancelled.is_set():
                return
            spoken = run.interrupt()
            self.cut_off_note = cut_off_sentence(spoken)
            self.log(f"someone spoke over the answer: spoken_chars={len(spoken)}")

    def stop(self) -> None:
        self.stopped.set()
        with self.lock:
            self.cancel_the_current_answer()
