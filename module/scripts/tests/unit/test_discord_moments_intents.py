import types
import urllib.error

from moments.bridge_options import BridgeOptions
from moments.gateway_intents import (
    GATEWAY_GUILD_MEMBERS,
    GATEWAY_GUILD_MEMBERS_LIMITED,
    apply_moment_intents,
    members_intent_is_enabled,
    options_the_application_can_serve,
)
from discord_moments_test_support import options_for


def intents_for(kinds):
    return apply_moment_intents(
        types.SimpleNamespace(
            voice_states=True,
            reactions=True,
            guild_scheduled_events=True,
            members=False,
        ),
        tuple(kinds),
    )


def test_without_moments_no_optional_intent_is_requested():
    intents = intents_for([])
    assert not any(
        [
            intents.voice_states,
            intents.reactions,
            intents.guild_scheduled_events,
            intents.members,
        ]
    )


def test_each_kind_requests_only_its_own_intent():
    assert intents_for(["voice_gathering"]).voice_states
    assert not intents_for(["voice_gathering"]).reactions
    assert intents_for(["reaction"]).reactions
    assert intents_for(["event_start"]).guild_scheduled_events
    assert intents_for(["arrival"]).members
    assert not intents_for(["lull", "whim"]).members
    assert not intents_for(["lull", "whim"]).voice_states


def test_the_members_intent_is_read_from_the_application_flags():
    assert members_intent_is_enabled(GATEWAY_GUILD_MEMBERS)
    assert members_intent_is_enabled(GATEWAY_GUILD_MEMBERS_LIMITED)
    assert members_intent_is_enabled(GATEWAY_GUILD_MEMBERS | 1 << 18)
    assert not members_intent_is_enabled(1 << 18)
    assert not members_intent_is_enabled(0)


def test_an_application_with_the_members_intent_keeps_arrival():
    notes = []
    options = options_for(["arrival", "lull"])
    served = options_the_application_can_serve(
        options, "token", notes.append, lambda token: GATEWAY_GUILD_MEMBERS
    )
    assert served == options
    assert notes == []


def test_an_application_without_the_members_intent_loses_only_arrival():
    notes = []
    served = options_the_application_can_serve(
        options_for(["arrival", "lull"]), "token", notes.append, lambda token: 0
    )
    assert served.moments.kinds == ("lull",)
    assert len(notes) == 1
    assert "arrival moments are off" in notes[0]
    assert "token" not in notes[0]


def test_an_unreadable_application_leaves_arrival_off_and_the_bridge_running():
    def unreachable(token):
        raise urllib.error.URLError("no route")

    notes = []
    served = options_the_application_can_serve(
        options_for(["arrival"]), "secret-token", notes.append, unreachable
    )
    assert not served.moments_are_on
    assert "secret-token" not in notes[0]


def test_the_application_is_not_asked_when_arrival_is_off():
    def must_not_run(token):
        raise AssertionError("the application flags were read")

    options = options_for(["whim"])
    assert (
        options_the_application_can_serve(options, "t", print, must_not_run) == options
    )
    assert (
        options_the_application_can_serve(BridgeOptions(), "t", print, must_not_run)
        == BridgeOptions()
    )
