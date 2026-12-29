import pytest
from discord_moments_test_support import CHANNEL, FRIEND, GUILD, World

DAY = 86400


def test_a_kind_that_is_off_never_fires(tmp_path):
    world = World(tmp_path, ["lull"])
    assert world.engine.admits("lull", GUILD)
    assert not world.engine.admits("whim", GUILD)


def test_a_muted_bridge_admits_no_moment(tmp_path):
    world = World(tmp_path, ["lull"])
    world.mute.set_muted(True)
    assert not world.engine.admits("lull", GUILD)


def test_a_tired_server_admits_no_moment_before_anything_runs(tmp_path):
    world = World(tmp_path, ["lull"])
    world.energy.spend(GUILD, 9)
    assert not world.engine.admits("lull", GUILD)


def test_speaking_spends_energy_and_remembers_the_post(tmp_path):
    world = World(tmp_path, ["lull"])
    world.engine.note_spoken(GUILD, CHANNEL, 900)
    assert world.energy.level(GUILD) == 8


def test_an_ignored_post_costs_more_after_the_wait(tmp_path):
    world = World(tmp_path, ["lull"])
    world.engine.note_spoken(GUILD, CHANNEL, 900)
    world.clock.advance(29 * 60)
    assert world.engine.settle_ignored_posts() == 0
    world.clock.advance(2 * 60)
    assert world.engine.settle_ignored_posts() == 1
    assert world.energy.level(GUILD) == pytest.approx(6 + 31 * 60 / 3600)
    world.clock.advance(3600)
    assert world.engine.settle_ignored_posts() == 0


def test_a_reply_to_a_post_gives_energy_back_once(tmp_path):
    world = World(tmp_path, ["lull"])
    world.engine.note_spoken(GUILD, CHANNEL, 900)
    assert world.engine.note_reply_to_post(900)
    assert world.energy.level(GUILD) == 10
    assert not world.engine.note_reply_to_post(900)
    world.clock.advance(3600)
    assert world.engine.settle_ignored_posts() == 0
    assert world.energy.level(GUILD) == 10


def test_a_reply_to_something_else_changes_nothing(tmp_path):
    world = World(tmp_path, ["lull"])
    assert not world.engine.note_reply_to_post(12345)
    assert world.energy.level(GUILD) == 10


def test_a_reaction_gives_energy_back_and_settles_the_post(tmp_path):
    world = World(tmp_path, ["reaction"])
    world.engine.note_spoken(GUILD, CHANNEL, 900)
    world.engine.note_engagement(900, GUILD, FRIEND)
    assert world.energy.level(GUILD) == 10
    world.clock.advance(3600)
    assert world.engine.settle_ignored_posts() == 0


def test_writing_again_after_the_absence_is_recognised_once(tmp_path):
    world = World(tmp_path, ["arrival"])
    assert not world.engine.note_human_message(GUILD, CHANNEL, FRIEND)
    world.clock.advance(13 * DAY)
    assert not world.engine.note_human_message(GUILD, CHANNEL, FRIEND)
    world.clock.advance(15 * DAY)
    assert world.engine.note_human_message(GUILD, CHANNEL, FRIEND)
    assert not world.engine.note_human_message(GUILD, CHANNEL, FRIEND)


def test_the_absence_is_an_option(tmp_path):
    world = World(tmp_path, ["arrival"], returning_after_days=2)
    world.engine.note_human_message(GUILD, CHANNEL, FRIEND)
    world.clock.advance(3 * DAY)
    assert world.engine.note_human_message(GUILD, CHANNEL, FRIEND)


def test_the_last_activity_of_a_server_is_remembered(tmp_path):
    world = World(tmp_path, ["whim"])
    world.engine.note_human_message(GUILD, CHANNEL, FRIEND)
    assert world.store.guild_activity(GUILD) == (CHANNEL, FRIEND, world.clock.now)


def test_one_person_gives_energy_back_once_per_message(tmp_path):
    world = World(tmp_path, ["reaction"], energy={"maximum": 100})
    world.energy.spend(GUILD, 50)
    world.engine.note_engagement(900, GUILD, FRIEND)
    assert world.energy.level(GUILD) == 52
    world.engine.note_engagement(900, GUILD, FRIEND)
    assert world.energy.level(GUILD) == 52
    world.engine.note_engagement(900, GUILD, FRIEND + 1)
    assert world.energy.level(GUILD) == 54
    world.engine.note_engagement(901, GUILD, FRIEND)
    assert world.energy.level(GUILD) == 56


def test_a_message_starts_one_reaction_turn(tmp_path):
    world = World(tmp_path, ["reaction"])
    assert world.engine.claim_reaction_turn(900)
    assert not world.engine.claim_reaction_turn(900)
    assert world.engine.claim_reaction_turn(901)
