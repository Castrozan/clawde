import threading
from collections.abc import Iterable
from dataclasses import dataclass

from voice.answer_decision import (
    Decision,
    DecisionOptions,
    HeardLine,
    RoomMemory,
    decide_on_line,
    decide_on_quiet,
    trails_off,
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

FILLED_REASONS = ("named", "alone")


@dataclass
class HeldAnswer:
    reason: str
    line: HeardLine
    timer: threading.Timer | None = None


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
    unfinished_seconds: float = 1.5
    resumed_seconds: float = 8.0


class CallLoop:
    def __init__(self, parts: LoopParts):
        self.parts = parts
        self.clock = parts.answer.clock
        self.log = parts.answer.log
        self.memory = RoomMemory()
        self.lock = threading.RLock()
        self.stopped = threading.Event()
        self.current: AnswerRun | None = None
        self.held: HeldAnswer | None = None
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
            self.wait_for_the_rest(event)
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
            reason = self.reason_to_answer(decision, line)
            unfinished = reason is not None and trails_off(line.text)
            self.log(
                f"heard a line: answer={reason is not None} "
                f"reason={reason or decision.reason} unfinished={unfinished}"
            )
            if reason is None:
                return
            if unfinished:
                self.hold(HeldAnswer(reason, line), self.parts.unfinished_seconds)
            else:
                self.begin_answer(reason, line)

    def reason_to_answer(self, decision: Decision, line: HeardLine) -> str | None:
        if decision.answer:
            return decision.reason
        if decision.reason == "muted" or self.held is None:
            return None
        if self.held.line.speaker_id != line.speaker_id:
            return None
        return self.held.reason

    def hold(self, held: HeldAnswer, seconds: float) -> None:
        self.let_go_of_the_held_answer()
        held.timer = threading.Timer(seconds, self.answer_the_held_line, [held])
        held.timer.daemon = True
        self.held = held
        held.timer.start()

    def let_go_of_the_held_answer(self) -> None:
        if self.held is not None:
            self.held.timer.cancel()
        self.held = None

    def answer_the_held_line(self, held: HeldAnswer) -> None:
        with self.lock:
            if self.held is held and not self.stopped.is_set():
                self.begin_answer(held.reason, held.line)

    def wait_for_the_rest(self, event: SpeechStarted) -> None:
        with self.lock:
            held = self.held
            if held is not None and event.user_id in (None, held.line.speaker_id):
                self.hold(
                    HeldAnswer(held.reason, held.line), self.parts.resumed_seconds
                )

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
                if self.is_answering() or self.held is not None:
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
        self.let_go_of_the_held_answer()
        self.cancel_the_current_answer()
        prompt = call_prompt(reason, list(self.memory.unanswered), self.cut_off_note)
        self.cut_off_note = None
        self.start_run(
            AnswerRun(self.parts.answer, prompt, may_fill=reason in FILLED_REASONS)
        )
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
            self.let_go_of_the_held_answer()
            self.cancel_the_current_answer()
