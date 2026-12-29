from discord_moments_test_support import (
    GUILD,
    OWNER,
    World,
)
from moments.moment_store import MomentStore
from moments.mute import Mute

OTHER_GUILD = GUILD + 1


def test_a_server_starts_with_full_energy(tmp_path):
    world = World(tmp_path, ["whim"])
    assert world.energy.level(GUILD) == 10
    assert world.energy.describe(GUILD) == "10.0/10"


def test_speaking_costs_and_energy_below_the_threshold_blocks_moments(tmp_path):
    world = World(tmp_path, ["whim"])
    for _ in range(4):
        world.energy.spend(GUILD, 2)
    assert world.energy.level(GUILD) == 2
    assert world.energy.allows_a_moment(GUILD)
    world.energy.spend(GUILD, 0.5)
    assert not world.energy.allows_a_moment(GUILD)
    assert world.energy.allows_a_moment(OTHER_GUILD)


def test_energy_never_drops_below_zero_or_rises_above_the_maximum(tmp_path):
    world = World(tmp_path, ["whim"])
    world.energy.spend(GUILD, 50)
    assert world.energy.level(GUILD) == 0
    world.energy.gain(GUILD, 50)
    assert world.energy.level(GUILD) == 10


def test_energy_recovers_by_the_hour(tmp_path):
    world = World(tmp_path, ["whim"], energy={"recovery_per_hour": 1})
    world.energy.spend(GUILD, 6)
    world.clock.advance(3600 * 2.5)
    assert world.energy.level(GUILD) == 6.5
    world.clock.advance(3600 * 100)
    assert world.energy.level(GUILD) == 10


def test_every_number_of_energy_comes_from_the_options(tmp_path):
    world = World(
        tmp_path,
        ["whim"],
        energy={"maximum": 4, "wake_threshold": 3, "recovery_per_hour": 0.5},
    )
    assert world.energy.level(GUILD) == 4
    world.energy.spend(GUILD, 2)
    assert not world.energy.allows_a_moment(GUILD)
    world.clock.advance(3600 * 2)
    assert world.energy.allows_a_moment(GUILD)


def test_energy_survives_a_restart(tmp_path):
    world = World(tmp_path, ["whim"])
    world.energy.spend(GUILD, 6)
    reopened = MomentStore(str(tmp_path / "state"))
    assert reopened.energy_row(GUILD) == (4, world.clock.now)


def test_the_mute_survives_a_restart_and_a_new_day(tmp_path):
    world = World(tmp_path, ["whim"])
    world.mute.set_muted(True)
    world.clock.advance(86400 * 3)
    reopened = Mute(MomentStore(str(tmp_path / "state")), OWNER, world.clock)
    assert reopened.is_muted()
    reopened.set_muted(False)
    assert not Mute(MomentStore(str(tmp_path / "state")), OWNER, world.clock).is_muted()


def test_a_muted_bridge_silences_everyone_but_the_owner(tmp_path):
    world = World(tmp_path, ["whim"])
    assert not world.mute.silences(8001)
    world.mute.set_muted(True)
    assert world.mute.silences(8001)
    assert not world.mute.silences(int(OWNER))
    assert world.mute.is_owner(OWNER)
    assert not world.mute.is_owner(8001)
