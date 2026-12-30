import json
import subprocess

import pytest

from hub.command_runner import CommandResult
from voice.avatar_contract import (
    AvatarRefused,
    AvatarVoice,
    BotLeft,
    CannotHear,
    Joined,
    Left,
    SpeechStarted,
    Utterance,
    parse_heard_line,
)


class RecordingRunner:
    def __init__(self, result=None):
        self.calls = []
        self.result = result or CommandResult(0, '{"ok":true}\n', "")

    def __call__(self, argv, timeout_seconds, input_text=None):
        self.calls.append(argv)
        return self.result


def test_an_utterance_line_carries_who_said_what_and_when():
    line = json.dumps(
        {
            "event": "utterance",
            "user": "42",
            "name": "friend",
            "bot": False,
            "text": "hello there",
            "start_ms": 100,
            "end_ms": 900,
        }
    )
    assert parse_heard_line(line) == Utterance(
        42, "friend", False, "hello there", 100, 900
    )


def test_the_other_events_are_recognised():
    assert parse_heard_line('{"event":"speech_started","user":7}') == SpeechStarted(7)
    assert parse_heard_line('{"event":"joined"}') == Joined()
    assert parse_heard_line('{"event":"left"}') == Left()
    assert parse_heard_line('{"event":"bot_left","bot":"golden"}') == BotLeft()
    line = '{"event":"cannot_hear","user":"7","name":"friend","reason":"no hex"}'
    assert parse_heard_line(line) == CannotHear("no hex")


@pytest.mark.parametrize(
    "line",
    [
        "",
        "not json",
        "[1, 2]",
        '{"event":"unknown"}',
        '{"event":"utterance","user":"x","text":"hi"}',
        '{"event":"utterance","user":"1"}',
    ],
)
def test_lines_that_are_not_events_are_skipped(line):
    assert parse_heard_line(line) is None


def test_every_command_names_the_bot_and_the_subcommand():
    runner = RecordingRunner()
    avatar = AvatarVoice("avatar", "monster", runner)
    avatar.join(998)
    avatar.leave()
    avatar.play("/work/a.wav")
    avatar.status()
    assert runner.calls == [
        ["avatar", "discord-voice", "join", "--channel", "998", "--bot", "monster"],
        ["avatar", "discord-voice", "leave", "--bot", "monster"],
        ["avatar", "discord-voice", "play", "/work/a.wav", "--bot", "monster"],
        ["avatar", "discord-voice", "status", "--bot", "monster"],
    ]


def test_a_failing_avatar_command_raises_with_its_output():
    runner = RecordingRunner(CommandResult(1, '{"refused":"not in a call"}', ""))
    with pytest.raises(AvatarRefused, match="not in a call"):
        AvatarVoice("avatar", "monster", runner).leave()


def test_the_stream_and_the_hearing_are_started_as_processes():
    started = []

    def start(command, **keyword_arguments):
        started.append((command, keyword_arguments))
        return object()

    avatar = AvatarVoice("avatar", "monster", RecordingRunner(), start)
    avatar.open_stream(24000)
    avatar.open_hearing()
    assert started[0][0] == [
        "avatar",
        "discord-voice",
        "stream",
        "--rate",
        "24000",
        "--bot",
        "monster",
    ]
    assert started[0][1]["stdin"] == subprocess.PIPE
    assert started[1][0] == ["avatar", "discord-voice", "hear", "--bot", "monster"]
    assert started[1][1]["stdout"] == subprocess.PIPE


def test_hearing_other_bots_is_asked_for_explicitly():
    started = []
    avatar = AvatarVoice(
        "avatar",
        "monster",
        RecordingRunner(),
        lambda command, **_: started.append(command),
    )
    avatar.open_hearing(True)
    assert started[0] == [
        "avatar",
        "discord-voice",
        "hear",
        "--with-bots",
        "--bot",
        "monster",
    ]


def status_of(entries):
    return CommandResult(0, json.dumps({"bots": entries}), "")


OWN_ENTRY = {
    "name": "monster",
    "joined": True,
    "present": [
        {"id": "1", "name": "friend", "bot": False},
        {"id": "2", "name": "other", "bot": True},
    ],
}


def test_the_people_in_a_call_are_read_from_the_entry_of_the_bot():
    entries = [{"name": "silver", "joined": False, "present": []}, OWN_ENTRY]
    avatar = AvatarVoice("avatar", "monster", RecordingRunner(status_of(entries)))
    assert avatar.people_in_call() == 1


def test_bots_count_as_present_when_they_are_to_be_heard():
    runner = RecordingRunner(status_of([OWN_ENTRY]))
    assert (
        AvatarVoice("avatar", "monster", runner, counts_bots=True).people_in_call() == 2
    )


def test_a_bot_that_has_not_joined_has_no_people():
    entry = {"name": "monster", "joined": False, "present": []}
    runner = RecordingRunner(status_of([entry]))
    assert AvatarVoice("avatar", "monster", runner).people_in_call() is None
