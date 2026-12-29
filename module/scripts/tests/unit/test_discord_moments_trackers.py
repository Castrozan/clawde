import datetime
import zoneinfo

from discord_moments_test_support import GUILD, NOON, FixedRandom, World
from moments.trackers import GatheringTracker, LullTracker, WhimPlanner

MINUTE = 60


def test_two_people_stay_together_for_the_hold_before_a_gathering_is_ready():
    tracker = GatheringTracker(2, 120)
    tracker.update(1, {10, 11}, 1000)
    assert tracker.ready(1100) == []
    assert tracker.ready(1120) == [(1, (10, 11))]
    assert tracker.ready(1500) == []


def test_one_person_alone_never_makes_a_gathering():
    tracker = GatheringTracker(2, 120)
    tracker.update(1, {10}, 1000)
    assert tracker.ready(5000) == []


def test_someone_leaving_before_the_hold_resets_the_gathering():
    tracker = GatheringTracker(2, 120)
    tracker.update(1, {10, 11}, 1000)
    tracker.update(1, {10}, 1060)
    tracker.update(1, {10, 12}, 1100)
    assert tracker.ready(1200) == []
    assert tracker.ready(1220) == [(1, (10, 12))]


def test_a_gathering_that_dissolves_can_form_again():
    tracker = GatheringTracker(2, 120)
    tracker.update(1, {10, 11}, 0)
    assert tracker.ready(200)
    tracker.update(1, set(), 300)
    tracker.update(1, {10, 11}, 400)
    assert tracker.ready(600) == [(1, (10, 11))]


def lively_channel(tracker, start, messages):
    for position in range(messages):
        tracker.record(1, 20 + position % 3, start + position * 30)
    return start + (messages - 1) * 30


def test_a_lively_channel_that_goes_quiet_for_the_wait_makes_a_lull():
    tracker = LullTracker(15, 20 * MINUTE, 10 * MINUTE)
    last = lively_channel(tracker, 0, 15)
    assert tracker.quiet(last + 9 * MINUTE) == []
    assert tracker.quiet(last + 10 * MINUTE) == [(1, (20, 21, 22))]
    assert tracker.quiet(last + 30 * MINUTE) == []


def test_a_channel_that_was_never_lively_makes_no_lull():
    tracker = LullTracker(15, 20 * MINUTE, 10 * MINUTE)
    last = lively_channel(tracker, 0, 14)
    assert tracker.quiet(last + 11 * MINUTE) == []


def test_messages_spread_over_more_than_the_window_are_not_lively():
    tracker = LullTracker(15, 20 * MINUTE, 10 * MINUTE)
    for position in range(15):
        tracker.record(1, 20, position * 3 * MINUTE)
    assert tracker.quiet(15 * 3 * MINUTE + 11 * MINUTE) == []


def test_a_new_message_restarts_the_wait():
    tracker = LullTracker(15, 20 * MINUTE, 10 * MINUTE)
    last = lively_channel(tracker, 0, 15)
    tracker.record(1, 20, last + 8 * MINUTE)
    assert tracker.quiet(last + 12 * MINUTE) == []
    assert tracker.quiet(last + 19 * MINUTE) == [(1, (20, 21, 22))]


def planner_for(tmp_path, **overrides):
    world = World(tmp_path, ["whim"], **overrides)
    return world, WhimPlanner(
        world.options.moments, world.store, FixedRandom(), world.clock
    )


def test_the_first_look_plans_a_whim_and_fires_nothing(tmp_path):
    world, planner = planner_for(tmp_path)
    assert not planner.is_due(GUILD, world.clock())
    next_at, _, fired = world.store.whim_plan(GUILD)
    assert next_at == NOON + 45 * MINUTE
    assert fired == 0


def test_a_whim_is_due_when_its_time_comes_inside_the_active_hours(tmp_path):
    world, planner = planner_for(tmp_path)
    planner.is_due(GUILD, world.clock())
    world.clock.advance(44 * MINUTE)
    assert not planner.is_due(GUILD, world.clock())
    world.clock.advance(2 * MINUTE)
    assert planner.is_due(GUILD, world.clock())


def test_the_daily_limit_stops_whims_until_the_next_day(tmp_path):
    world, planner = planner_for(tmp_path, whim_daily_limit=2)
    planner.is_due(GUILD, world.clock())
    for _ in range(2):
        world.clock.advance(60 * MINUTE)
        assert planner.is_due(GUILD, world.clock())
        planner.record_fired(GUILD, world.clock())
    world.clock.advance(60 * MINUTE)
    assert not planner.is_due(GUILD, world.clock())
    world.clock.advance(24 * 3600)
    for _ in range(3):
        world.clock.advance(60 * MINUTE)
        if planner.is_due(GUILD, world.clock()):
            break
    assert planner.is_due(GUILD, world.clock())


def test_a_planned_time_outside_the_active_hours_moves_into_the_next_window(tmp_path):
    world, planner = planner_for(tmp_path, active_hours_start=9, active_hours_end=13)
    world.clock.advance(50 * MINUTE)
    next_time = planner.next_time_after(world.clock())
    local = datetime.datetime.fromtimestamp(next_time, zoneinfo.ZoneInfo("UTC"))
    assert local.day == 16
    assert (local.hour, local.minute) == (9, 45)


def test_the_active_hours_follow_the_time_zone(tmp_path):
    world, planner = planner_for(tmp_path, time_zone="Asia/Tokyo")
    assert planner.in_active_hours(NOON + 3 * 3600) is False
    assert planner.in_active_hours(NOON - 6 * 3600) is True


def test_a_postponed_whim_keeps_the_count_of_the_day(tmp_path):
    world, planner = planner_for(tmp_path)
    planner.is_due(GUILD, world.clock())
    world.clock.advance(60 * MINUTE)
    planner.record_fired(GUILD, world.clock())
    planner.postpone(GUILD, world.clock())
    assert world.store.whim_plan(GUILD)[2] == 1


def test_active_hours_may_cross_midnight(tmp_path):
    world, planner = planner_for(tmp_path, active_hours_start=18, active_hours_end=2)
    assert planner.in_active_hours(NOON + 8 * 3600) is True
    assert planner.in_active_hours(NOON + 13 * 3600) is True
    assert planner.in_active_hours(NOON) is False
    assert planner.in_active_hours(NOON + 5 * 3600) is False


def test_a_planned_time_outside_hours_that_cross_midnight_moves_to_the_evening(
    tmp_path,
):
    world, planner = planner_for(tmp_path, active_hours_start=18, active_hours_end=2)
    world.clock.advance(50 * MINUTE)
    next_time = planner.next_time_after(world.clock())
    local = datetime.datetime.fromtimestamp(next_time, zoneinfo.ZoneInfo("UTC"))
    assert local.day == 15
    assert (local.hour, local.minute) == (18, 45)
