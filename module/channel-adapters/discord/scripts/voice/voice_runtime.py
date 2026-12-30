import random
import threading
import time
from dataclasses import dataclass, field

from channel_turn.open_session_types import OpenSessionFailure
from voice.avatar_contract import parse_heard_line
from voice.call.answer_run import AnswerParts
from voice.call.call_loop import CallLoop, LoopParts
from voice.call.call_prompt import SUMMARY_PROMPT
from voice.call.call_records import CallNotes, CallSummaries
from voice.speech.filler import FillerClips
from voice.voice_options import VoiceOptions

CALL_THREAD = "call"
PRESENCE_MISSES_THAT_END_A_CALL = 2
HEARING_RESTARTS_WITHOUT_EVENTS = 5


@dataclass
class ActiveCall:
    guild_id: int
    channel_id: int
    hearing: object
    loop: CallLoop | None = None
    thread: threading.Thread | None = None
    presence_misses: int = 0
    notes: object = field(default=None)


class VoiceRuntime:
    def __init__(
        self,
        options: VoiceOptions,
        session,
        avatar,
        speech,
        gate,
        summaries: CallSummaries,
        workspace_directory: str,
        filler_directory: str,
        guild_of,
        log,
        post_to_chat=None,
        clock=time.monotonic,
        random_source=random,
    ):
        self.options = options
        self.session = session
        self.avatar = avatar
        self.speech = speech
        self.gate = gate
        self.summaries = summaries
        self.workspace_directory = workspace_directory
        self.guild_of = guild_of
        self.log = log
        self.post_to_chat = post_to_chat
        self.clock = clock
        self.filler = (
            FillerClips(
                filler_directory,
                options.filler.phrases,
                speech,
                options.filler.chance,
                random_source,
            )
            if options.filler.enabled
            else None
        )
        self.lock = threading.Lock()
        self.call: ActiveCall | None = None

    def in_call(self) -> bool:
        call = self.call
        return call is not None and not call.loop.stopped.is_set()

    def start(self, channel_id: int) -> None:
        with self.lock:
            self.stop_the_call()
            self.session.forget_thread(CALL_THREAD)
            call = ActiveCall(self.guild_of(channel_id), channel_id, None)
            call.notes = CallNotes(self.workspace_directory, channel_id)
            call.loop = CallLoop(self.loop_parts(call))
            call.hearing = self.avatar.open_hearing(self.options.hear_bots)
            call.thread = threading.Thread(
                target=self.run_the_call, args=(call,), daemon=True
            )
            self.call = call
            threading.Thread(target=self.warm_up, daemon=True).start()
            call.thread.start()

    def loop_parts(self, call: ActiveCall) -> LoopParts:
        options = self.options
        return LoopParts(
            answer=AnswerParts(
                session=self.session,
                thread_key=CALL_THREAD,
                effort=options.effort,
                speech=self.speech,
                avatar=self.avatar,
                filler=self.filler,
                clock=self.clock,
                filler_delay_seconds=max(
                    0.0, options.filler.after_seconds - options.filler.hearing_seconds
                ),
                log=self.log,
                on_said=lambda sentence: call.notes.said(sentence),
            ),
            gate=self.gate,
            options=options.decision,
            guild_id=call.guild_id,
            channel_id=call.channel_id,
            notes=call.notes,
            people_present=lambda: self.count_people(call),
            quiet_poll_seconds=options.quiet_poll_seconds,
            presence_poll_seconds=options.presence_poll_seconds,
            post_to_chat=self.post_to_chat,
            hear_bots=self.options.hear_bots,
        )

    def warm_up(self) -> None:
        try:
            self.session.ready_thread(CALL_THREAD)
        except OpenSessionFailure as failure:
            self.log(
                f"the open session did not warm up: {failure}: "
                f"{self.session.last_stderr()}"
            )
        if self.filler is not None:
            made = self.filler.ensure()
            self.log(f"filler clips ready: new={made} total={len(self.filler.clips)}")

    def count_people(self, call: ActiveCall) -> int:
        people = self.avatar.people_in_call()
        if people is None:
            call.presence_misses += 1
            if call.presence_misses >= PRESENCE_MISSES_THAT_END_A_CALL:
                call.loop.stopped.set()
            return 0
        call.presence_misses = 0
        return people

    def events_from(self, call):
        silent_restarts = 0
        while not call.loop.stopped.is_set():
            for line in call.hearing.stdout:
                event = parse_heard_line(line)
                if event is not None:
                    silent_restarts = 0
                    yield event
            if call.loop.stopped.is_set() or not self.still_in_the_call():
                return
            silent_restarts += 1
            if silent_restarts > HEARING_RESTARTS_WITHOUT_EVENTS:
                self.log("the hearing keeps ending without a word, giving up")
                return
            self.log("the hearing ended while the call is open, starting it again")
            self.end_the_hearing(call.hearing)
            call.hearing = self.avatar.open_hearing(self.options.hear_bots)

    def still_in_the_call(self) -> bool:
        return self.avatar.people_in_call() is not None

    def run_the_call(self, call: ActiveCall) -> None:
        try:
            call.loop.run(self.events_from(call))
        finally:
            self.end_the_hearing(call.hearing)
            self.remember_the_call(call)
            with self.lock:
                if self.call is call:
                    self.call = None
                    self.session.close()

    def end_the_hearing(self, hearing) -> None:
        try:
            hearing.terminate()
        except OSError:
            pass

    def remember_the_call(self, call: ActiveCall) -> None:
        if call.loop.lines_heard == 0:
            return
        try:
            result = self.session.run_turn(
                CALL_THREAD, SUMMARY_PROMPT, self.options.effort
            )
        except OpenSessionFailure as failure:
            self.log(f"no call summary: {failure}")
            return
        self.summaries.store(call.guild_id, result.text)

    def stop_the_call(self) -> None:
        call = self.call
        if call is None:
            return
        call.loop.stopped.set()
        self.end_the_hearing(call.hearing)

    def stop(self) -> None:
        with self.lock:
            self.stop_the_call()

    def say(self, text: str) -> None:
        call = self.call
        if call is not None:
            call.loop.say(text)
