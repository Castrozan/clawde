import argparse
import datetime
import json
import os
import time

from active_hours_override import (
    active_hours_gate_allows_run,
    clear_override,
    override_file_path_for_agent,
    override_is_stale,
    read_override_active_until,
    runtime_root_directory_from_launch_config_path,
)
from agent_launch_iterations import (
    run_triggered_launch_iteration,
    run_warm_session_iteration,
)
from agent_log import emit_timestamped_log
from redeploy_signals import (
    install_exit_signal_handlers,
    install_redeploy_signal_handler,
)
from active_harness import (
    active_launch_command,
    active_runtime_profile_mapping,
)
from harness_failover import (
    build_refusing_harness_replacement_reason,
    harness_for_next_launch,
    next_harness_after_refusal,
)
from harness_productivity_record import harness_productivity_record_path
from harness_runtime_profile import HarnessRuntimeProfile
from heartbeat_driver_process import heartbeat_driver_log_path_for_agent
from restart_scheduling import (
    INITIAL_RESTART_DELAY_SECONDS,
    is_within_active_hours,
    seconds_until_active_hours_start,
)


def build_tmux_target(tmux_session: str | None, agent_name: str) -> str | None:
    if not tmux_session:
        return None
    return f"{tmux_session}:{agent_name}"


def load_agent_launch_config(config_file_path: str) -> dict:
    with open(config_file_path) as config_file:
        return json.load(config_file)


def supervise_agent_forever(agent_name: str, config_file_path: str) -> None:
    restart_delay_seconds = INITIAL_RESTART_DELAY_SECONDS

    while True:
        try:
            config = load_agent_launch_config(config_file_path)
        except (OSError, ValueError) as config_error:
            emit_timestamped_log(
                agent_name,
                f"could not read launch config {config_file_path}: "
                f"{config_error}. Retrying shortly.",
            )
            time.sleep(INITIAL_RESTART_DELAY_SECONDS)
            continue

        active_harness = harness_for_next_launch(agent_name, config, config_file_path)
        launch_command = active_launch_command(config, active_harness)
        harness_runtime_profile = HarnessRuntimeProfile(
            active_runtime_profile_mapping(config, active_harness)
        )
        heartbeat_driver_argv = config.get("heartbeat_driver_argv")
        active_hours_start = config.get("active_hours_start")
        active_hours_end = config.get("active_hours_end")
        active_weekdays_only = config.get("active_weekdays_only", False)
        daily_session_rotation = config.get("daily_session_rotation", False)
        launch_gate_interval_seconds = config.get("launch_gate_interval_seconds")
        workspace_directory = config.get("workspace_directory")
        tmux_target = build_tmux_target(config.get("tmux_session"), agent_name)

        runtime_root_directory = runtime_root_directory_from_launch_config_path(
            config_file_path
        )
        override_file = override_file_path_for_agent(
            runtime_root_directory,
            agent_name,
        )
        heartbeat_driver_log_path = heartbeat_driver_log_path_for_agent(
            runtime_root_directory,
            agent_name,
        )
        override_active_until = read_override_active_until(override_file)
        now = datetime.datetime.now()
        within_active_hours = is_within_active_hours(
            active_hours_start, active_hours_end, now, active_weekdays_only
        )

        if override_is_stale(within_active_hours, override_active_until, now):
            clear_override(override_file)

        if not active_hours_gate_allows_run(
            within_active_hours, override_active_until, now
        ):
            sleep_seconds = seconds_until_active_hours_start(active_hours_start)
            emit_timestamped_log(
                agent_name,
                f"outside active hours. Sleeping {sleep_seconds} seconds until "
                f"{active_hours_start}:00...",
            )
            time.sleep(sleep_seconds)
            continue

        if not within_active_hours:
            emit_timestamped_log(
                agent_name,
                f"active-hours override in effect until "
                f"{override_active_until.isoformat()}. Running outside normal hours.",
            )

        if launch_gate_interval_seconds is not None:
            run_triggered_launch_iteration(
                agent_name,
                launch_command,
                tmux_target,
                runtime_root_directory,
                daily_session_rotation,
                harness_runtime_profile,
                workspace_directory,
            )
            return

        restart_delay_seconds = run_warm_session_iteration(
            agent_name,
            launch_command,
            heartbeat_driver_argv,
            tmux_target,
            runtime_root_directory,
            daily_session_rotation,
            override_file,
            active_hours_start,
            active_hours_end,
            active_weekdays_only,
            heartbeat_driver_log_path,
            restart_delay_seconds,
            harness_runtime_profile,
            workspace_directory,
            build_refusing_harness_replacement_reason(
                harness_productivity_record_path(runtime_root_directory, agent_name),
                active_harness,
                next_harness_after_refusal(config, active_harness),
            ),
        )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="clawde-agent-wrapper",
        description="Run a clawde agent launch command in a restart loop with "
        "exponential backoff, re-reading the agent's launch config on every restart "
        "so a deployment's warm restart applies config changes without a full respawn",
    )
    parser.add_argument(
        "--agent-name",
        required=True,
        help="Agent name used in restart log messages and as the tmux window name",
    )
    parser.add_argument(
        "--config-file",
        required=True,
        help="Path to the agent's JSON launch config (launch command, heartbeat "
        "driver argv, active hours, rotation, tmux session), re-read on every restart",
    )
    return parser.parse_args()


def main() -> None:
    install_exit_signal_handlers()
    install_redeploy_signal_handler()
    arguments = parse_arguments()
    if os.environ.get("CLAWDE_MULTIPLEXER") == "rex":
        from rex_terminal import record_block

        config = load_agent_launch_config(arguments.config_file)
        record_block(
            config["tmux_session"], arguments.agent_name, os.environ["REX_BLOCK"]
        )
    supervise_agent_forever(arguments.agent_name, arguments.config_file)


if __name__ == "__main__":
    main()
