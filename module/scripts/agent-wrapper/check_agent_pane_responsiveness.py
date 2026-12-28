import argparse
import sys
import time

from agent_process_tree import child_process_ids, process_age_seconds
from agent_wrapper_processes import find_wrapper_process_id_for_agent
from harness_runtime_profile import load_harness_runtime_profile_from_launch_config
from multiplexer_pane_capture import capture_pane_content
from restart_scheduling import INITIAL_RESTART_DELAY_SECONDS
from stuck_indicators import pane_poll_is_stuck_evidence

SECONDS_BETWEEN_CAPTURES = 3
STARTUP_GRACE_SECONDS = 60
RELAUNCH_WAIT_SECONDS = INITIAL_RESTART_DELAY_SECONDS - SECONDS_BETWEEN_CAPTURES + 1
HEALTHY_EXIT_CODE = 0
UNRESPONSIVE_EXIT_CODE = 1


def determine_pane_health_exit_code(
    harness_runtime_profile,
    first_pane_content: str | None,
    second_pane_content: str | None,
) -> int:
    if second_pane_content is None:
        return HEALTHY_EXIT_CODE
    if pane_poll_is_stuck_evidence(
        harness_runtime_profile, second_pane_content, first_pane_content
    ):
        return UNRESPONSIVE_EXIT_CODE
    return HEALTHY_EXIT_CODE


def harness_age_seconds(wrapper_process_id: int) -> int | None:
    ages = [
        age
        for child_process_id in child_process_ids(wrapper_process_id)
        if (age := process_age_seconds(child_process_id)) is not None
    ]
    return max(ages, default=None)


def agent_has_just_started(agent_name: str) -> bool:
    relaunch_deadline = time.monotonic() + RELAUNCH_WAIT_SECONDS
    while True:
        wrapper_process_id = find_wrapper_process_id_for_agent(agent_name)
        if wrapper_process_id is not None:
            harness_age = harness_age_seconds(wrapper_process_id)
            if harness_age is not None:
                return harness_age < STARTUP_GRACE_SECONDS
        if time.monotonic() >= relaunch_deadline:
            return False
        time.sleep(1)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="check-agent-pane-responsiveness",
        description="Exit non-zero when a clawde agent's pane is unresponsive: "
        "frozen and not at the idle prompt across two captures, or showing a "
        "usage-limit modal. Captures twice so a working agent that merely mentions "
        "an error is not flagged. Captures via the active multiplexer backend "
        "(tmux, Rex or Herdr) selected by CLAWDE_MULTIPLEXER.",
    )
    parser.add_argument(
        "--agent-name",
        required=True,
        help="Name of the clawde agent, used to find when its harness started",
    )
    parser.add_argument(
        "--tmux-target",
        required=True,
        help="tmux target in session:window form for the agent pane to inspect",
    )
    parser.add_argument(
        "--launch-config",
        required=True,
        help="Path to the agent's JSON launch config, read for the harness runtime "
        "profile that says what an idle prompt and a quota modal look like",
    )
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    harness_runtime_profile = load_harness_runtime_profile_from_launch_config(
        arguments.launch_config
    )
    first_pane_content = capture_pane_content(arguments.tmux_target)
    time.sleep(SECONDS_BETWEEN_CAPTURES)
    second_pane_content = capture_pane_content(arguments.tmux_target)
    exit_code = determine_pane_health_exit_code(
        harness_runtime_profile, first_pane_content, second_pane_content
    )
    if exit_code == UNRESPONSIVE_EXIT_CODE and agent_has_just_started(
        arguments.agent_name
    ):
        exit_code = HEALTHY_EXIT_CODE
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
