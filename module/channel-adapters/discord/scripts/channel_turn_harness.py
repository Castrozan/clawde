import os

from active_harness import (
    active_harness_name_for_launch_config,
    read_launch_config,
    runtime_root_directory_from_launch_config_path,
)
from channel_turn import session
from channel_turn.result import ChannelTurnResult
from harness_failover import failover_rotation, harness_for_next_launch
from harness_productivity_record import (
    begin_harness_productivity_record,
    harness_productivity_record_path,
    read_harness_productivity_record,
    record_observed_heartbeat_turn,
)

ONE_SHOT_TURN_COMMANDS_LAUNCH_CONFIG_KEY = "harness_one_shot_turn_commands"
OPEN_SESSION_COMMANDS_LAUNCH_CONFIG_KEY = "harness_open_session_commands"


def fingerprint_of_the_agent_instructions(
    launch_config_path: str, agent_name: str
) -> str | None:
    return session.fingerprint_of_the_instructions(
        os.path.join(
            runtime_root_directory_from_launch_config_path(launch_config_path),
            "instructions",
            f"{agent_name}.md",
        )
    )


def resolve_active_one_shot_turn_command(
    launch_config_path: str,
) -> tuple[str, str | None]:
    launch_config = read_launch_config(launch_config_path)
    active_harness_name = active_harness_name_for_launch_config(
        launch_config, launch_config_path
    )
    commands = launch_config.get(ONE_SHOT_TURN_COMMANDS_LAUNCH_CONFIG_KEY)
    if not isinstance(commands, dict):
        return active_harness_name, None
    command = commands.get(active_harness_name)
    return active_harness_name, command if isinstance(command, str) else None


def resolve_open_session_command(launch_config_path: str) -> tuple[str, str | None]:
    launch_config = read_launch_config(launch_config_path)
    active_harness_name = active_harness_name_for_launch_config(
        launch_config, launch_config_path
    )
    commands = launch_config.get(OPEN_SESSION_COMMANDS_LAUNCH_CONFIG_KEY)
    if not isinstance(commands, dict):
        return active_harness_name, None
    command = commands.get(active_harness_name)
    return active_harness_name, command if isinstance(command, str) else None


def harness_for_next_channel_turn(launch_config_path: str, agent_name: str) -> str:
    return harness_for_next_launch(
        agent_name, read_launch_config(launch_config_path), launch_config_path
    )


def harnesses_that_can_rescue_a_turn(
    launch_config_path: str, failed_harness_name: str
) -> list[tuple[str, str]]:
    launch_config = read_launch_config(launch_config_path)
    commands = launch_config.get(ONE_SHOT_TURN_COMMANDS_LAUNCH_CONFIG_KEY)
    if not isinstance(commands, dict):
        return []
    rotation = failover_rotation(launch_config)
    if failed_harness_name in rotation:
        failed_position = rotation.index(failed_harness_name)
        rotation = rotation[failed_position + 1 :] + rotation[:failed_position]
    return [
        (harness_name, commands[harness_name])
        for harness_name in rotation
        if isinstance(commands.get(harness_name), str)
    ]


def record_channel_turn_result(
    launch_config_path: str,
    agent_name: str,
    active_harness_name: str,
    result: ChannelTurnResult,
) -> None:
    record_path = harness_productivity_record_path(
        runtime_root_directory_from_launch_config_path(launch_config_path), agent_name
    )
    record = read_harness_productivity_record(record_path)
    if record.get("harness") != active_harness_name:
        begin_harness_productivity_record(record_path, active_harness_name)
    record_observed_heartbeat_turn(record_path, result.succeeded)
