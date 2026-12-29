import io
import threading
import time

from channel_turn.open_session_types import OpenTurnResult
from voice.answer_decision import DecisionOptions
from voice.avatar_contract import Utterance
from voice.call.answer_run import AnswerParts
from voice.call.call_loop import CallLoop, LoopParts

PCM_PIECE = b"\x01\x00" * 480
WAIT_SECONDS = 5

DECISION_OPTIONS = DecisionOptions(
    names=("Monstro",),
    follow_up_seconds=8,
    short_words=6,
    crowd_people=3,
    crowd_window_seconds=4,
    quiet_seconds=0.05,
    minimum_people=2,
)


class FakeStream:
    def __init__(self):
        self.stdin = self
        self.audio = io.BytesIO()
        self.wrote = threading.Event()
        self.closed = threading.Event()
        self.terminated = threading.Event()
        self.writes = []

    def write(self, pcm):
        self.writes.append(pcm)
        self.audio.write(pcm)
        self.wrote.set()

    def flush(self):
        return None

    def close(self):
        self.closed.set()

    def terminate(self):
        self.terminated.set()
        self.closed.set()

    def wait(self, timeout=None):
        self.closed.wait(timeout)


class FakeAvatar:
    def __init__(self):
        self.streams = []

    def open_stream(self, sample_rate):
        stream = FakeStream()
        self.streams.append(stream)
        return stream

    def people_in_call(self):
        return 3


class FakeSpeech:
    sample_rate = 24000
    identity = "fake:voice"

    def __init__(self):
        self.spoken = []

    def stream_pcm(self, text):
        self.spoken.append(text)
        yield PCM_PIECE
        yield PCM_PIECE


class FakeSession:
    def __init__(self, reply_pieces=("Oi, tudo bem? ", "Que bom te ouvir."), delay=0.0):
        self.reply_pieces = list(reply_pieces)
        self.delay = delay
        self.prompts = []
        self.asked = threading.Event()
        self.interrupted = threading.Event()
        self.hold_after_first_piece = False

    def run_turn(self, key, text, effort, on_text=None):
        self.prompts.append(text)
        self.asked.set()
        time.sleep(self.delay)
        for index, piece in enumerate(self.reply_pieces):
            if self.interrupted.is_set():
                return OpenTurnResult("", "interrupted")
            if on_text is not None:
                on_text(piece)
            if index == 0 and self.hold_after_first_piece:
                self.interrupted.wait(WAIT_SECONDS)
        return OpenTurnResult("".join(self.reply_pieces), "completed")

    def interrupt(self, key):
        self.interrupted.set()
        return True


class FakeGate:
    def __init__(self, muted=False, admits=False):
        self.muted = muted
        self.admits = admits
        self.named = 0
        self.spoken = []

    def silenced_for(self, speaker_id):
        return self.muted

    def admits_an_unprompted_line(self, guild_id):
        return self.admits

    def note_named_answer(self, guild_id):
        self.named += 1

    def note_spoken(self, guild_id, channel_id, line_number):
        self.spoken.append(line_number)


class FakeNotes:
    def __init__(self):
        self.heard_lines = []
        self.said_lines = []

    def heard(self, name, text):
        self.heard_lines.append((name, text))

    def said(self, text):
        self.said_lines.append(text)


def utterance(user_id, text, name="friend"):
    return Utterance(user_id, name, False, text, 0, 1000)


class CallRig:
    def __init__(
        self,
        session=None,
        gate=None,
        filler=None,
        people=3,
        filler_delay=0.0,
        hear_bots=False,
    ):
        self.session = session or FakeSession()
        self.gate = gate or FakeGate()
        self.avatar = FakeAvatar()
        self.speech = FakeSpeech()
        self.notes = FakeNotes()
        self.logs = []
        self.posted = []
        parts = AnswerParts(
            session=self.session,
            thread_key="call",
            effort="low",
            speech=self.speech,
            avatar=self.avatar,
            filler=filler,
            clock=time.monotonic,
            filler_delay_seconds=filler_delay,
            log=self.logs.append,
            on_said=self.notes.said,
        )
        self.loop = CallLoop(
            LoopParts(
                answer=parts,
                gate=self.gate,
                options=DECISION_OPTIONS,
                guild_id=5,
                channel_id=6,
                notes=self.notes,
                people_present=lambda: people,
                quiet_poll_seconds=0.01,
                presence_poll_seconds=0.0,
                hear_bots=hear_bots,
                post_to_chat=lambda channel, text: self.posted.append((channel, text)),
            )
        )

    def run(self, events):
        self.loop.run(events)

    def wait_for_the_answer(self):
        while self.loop.current is None:
            time.sleep(0.005)
        self.loop.current.finished.wait(WAIT_SECONDS)


class SteppedRandom:
    def __init__(self, values):
        self.values = list(values)

    def random(self):
        return self.values.pop(0)

    def choice(self, options):
        return options[0]
