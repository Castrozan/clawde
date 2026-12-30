import io
import threading
from types import SimpleNamespace

from voice.avatar_contract import Utterance
from voice.voice_runtime import VoiceRuntime


def line(text):
    return (
        '{"event":"utterance","user":"7","name":"friend","bot":false,"text":"%s",'
        '"start_ms":0,"end_ms":1}\n' % text
    )


class Avatar:
    def __init__(self, hearings, people):
        self.hearings = list(hearings)
        self.people = people
        self.opened = 0

    def open_hearing(self, with_bots=False):
        self.opened += 1
        return SimpleNamespace(
            stdout=io.StringIO(self.hearings.pop(0)),
            terminate=lambda: None,
        )

    def people_in_call(self):
        return self.people


def runtime_with(avatar, logs):
    options = SimpleNamespace(filler=SimpleNamespace(enabled=False), hear_bots=False)
    return VoiceRuntime(
        options, None, avatar, None, None, None, "w", "f", None, logs.append
    )


def the_call(avatar):
    first = avatar.open_hearing()
    return SimpleNamespace(
        hearing=first, loop=SimpleNamespace(stopped=threading.Event())
    )


def test_a_hearing_that_ends_inside_an_open_call_is_started_again():
    avatar = Avatar([line("um"), line("dois"), ""], people=2)
    avatar.hearings.insert(0, line("zero"))
    logs = []
    runtime = runtime_with(avatar, logs)
    call = the_call(avatar)
    heard = []
    for event in runtime.events_from(call):
        assert isinstance(event, Utterance)
        heard.append(event.text)
        if len(heard) == 3:
            call.loop.stopped.set()
    assert heard == ["zero", "um", "dois"]
    assert avatar.opened >= 3


def test_a_hearing_that_ends_with_the_call_is_not_started_again():
    avatar = Avatar([line("zero")], people=None)
    runtime = runtime_with(avatar, [])
    call = the_call(avatar)
    assert [event.text for event in runtime.events_from(call)] == ["zero"]
    assert avatar.opened == 1


def test_a_hearing_that_never_says_anything_is_given_up_on():
    avatar = Avatar([""] * 10, people=2)
    logs = []
    runtime = runtime_with(avatar, logs)
    call = the_call(avatar)
    assert list(runtime.events_from(call)) == []
    assert any("giving up" in entry for entry in logs)
