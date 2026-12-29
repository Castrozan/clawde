import pytest

from hub.command_parsing import parse_command
from hub.command_requests import build_request
from hub.command_runner import CommandResult
from hub.hub_errors import HubError


def request_for(tokens):
    return build_request(
        parse_command(tokens), {}, lambda *_: CommandResult(0, "", ""), "machine"
    )


def test_join_takes_one_channel_number():
    assert request_for(["voice", "join", "998"]) == {
        "verb": "voice",
        "action": "join",
        "channel": 998,
    }


def test_say_joins_its_words_and_lets_them_look_like_options():
    request = request_for(["voice", "say", "oi", "--gente", "tudo", "bem"])
    assert request["text"] == "oi --gente tudo bem"


def test_play_takes_exactly_one_file():
    assert request_for(["voice", "play", "/a/b.wav"])["path"] == "/a/b.wav"
    with pytest.raises(HubError):
        request_for(["voice", "play", "/a/b.wav", "/a/c.wav"])


@pytest.mark.parametrize(
    "tokens",
    [
        ["voice"],
        ["voice", "dance"],
        ["voice", "join"],
        ["voice", "join", "not-a-number"],
        ["voice", "join", "1", "2"],
        ["voice", "leave", "now"],
        ["voice", "status", "now"],
        ["voice", "say"],
        ["voice", "play"],
    ],
)
def test_bad_voice_arguments_are_refused(tokens):
    with pytest.raises(HubError):
        request_for(tokens)
