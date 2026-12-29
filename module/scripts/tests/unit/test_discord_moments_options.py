import json

import pytest
from discord_moments_test_support import OWNER, options_for
from moments.bridge_options import (
    BridgeOptions,
    load_bridge_options,
    parse_bridge_options,
)


def test_without_a_file_every_moment_and_reach_is_off():
    options = load_bridge_options(None)
    assert not options.moments_are_on
    assert not options.mute_is_available
    assert not options.reach.all_channels
    assert not options.reach.direct_messages


def test_a_file_from_nix_sets_the_reach_and_every_number(tmp_path):
    path = tmp_path / "options.json"
    path.write_text(
        json.dumps(
            {
                "owner_id": OWNER,
                "reach": {"all_channels": True, "direct_messages": True},
                "moments": {
                    "kinds": ["whim"],
                    "whim_daily_limit": 5,
                    "time_zone": "America/Sao_Paulo",
                    "energy": {"speak_cost": 3},
                },
            }
        )
    )
    options = load_bridge_options(str(path))
    assert options.reach.all_channels and options.reach.direct_messages
    assert options.moments.whim_daily_limit == 5
    assert options.moments.energy.speak_cost == 3
    assert options.moments.energy.wake_threshold == 2
    assert options.moment_kind_is_on("whim")
    assert not options.moment_kind_is_on("lull")


def test_moments_without_an_owner_fail_loudly():
    with pytest.raises(ValueError, match="owner_id"):
        parse_bridge_options({"moments": {"kinds": ["lull"]}})


def test_an_unknown_kind_fails_loudly():
    with pytest.raises(ValueError, match="unknown moment kinds"):
        options_for(["karaoke"])


def test_an_unknown_option_fails_loudly():
    with pytest.raises(ValueError, match="unknown MomentOptions"):
        options_for(["lull"], whim_every_second=True)


def test_active_hours_may_cross_midnight_but_not_be_empty():
    options_for(["whim"], active_hours_start=22, active_hours_end=9)
    with pytest.raises(ValueError, match="active hours"):
        options_for(["whim"], active_hours_start=9, active_hours_end=9)
    with pytest.raises(ValueError, match="active hours"):
        options_for(["whim"], active_hours_start=9, active_hours_end=25)


def test_the_whim_gap_must_be_ordered():
    with pytest.raises(ValueError, match="gap"):
        options_for(["whim"], whim_minimum_gap_minutes=90, whim_maximum_gap_minutes=30)


def test_an_unknown_time_zone_fails_loudly():
    with pytest.raises(Exception, match="Nowhere"):
        options_for(["whim"], time_zone="Nowhere/Land")


def test_the_mute_needs_only_an_owner():
    options = parse_bridge_options({"owner_id": OWNER})
    assert options == BridgeOptions(owner_id=OWNER)
    assert options.mute_is_available
    assert not options.moments_are_on


def test_what_reach_hears_defaults_to_all_and_accepts_mentions():
    assert parse_bridge_options({"reach": {"all_channels": True}}).reach.hears == "all"
    options = parse_bridge_options({"reach": {"hears": "mentions"}})
    assert options.reach.hears == "mentions"


def test_an_unknown_reach_hearing_fails_loudly():
    with pytest.raises(ValueError, match="hears"):
        parse_bridge_options({"reach": {"hears": "whispers"}})
