import json
import os
import signal
import subprocess
import sys
import time

from agent_wrapper_processes import (
    find_agent_wrapper_process_ids,
    parse_agent_wrapper_command_line,
    read_full_command_line,
)
from harness_runtime_profile import load_harness_runtime_profile_from_launch_config

GRACE_DELAY_SECONDS_BEFORE_SIGNALING = 2
REDEPLOY_LOG_RELATIVE_PATH = "Library/Logs/clawde-redeploy.log"
RESUME_NUDGE_SCRIPT_ENVIRONMENT_VARIABLE = "CLAWDE_RESUME_NUDGE_SCRIPT"
HEARTBEAT_SCRIPTS_DIRECTORY_ENVIRONMENT_VARIABLE = "CLAWDE_HEARTBEAT_SCRIPTS_DIR"
INHERITED_HERDR_PANE_ID_ENVIRONMENT_VARIABLE = "HERDR_PANE_ID"


def read_tmux_session_from_launch_config(config_file_path: str) -> str | None:
    try:
        with open(config_file_path) as config_file:
            return json.load(config_file).get("tmux_session")
    except (OSError, ValueError):
        return None


def describe_agent_wrappers() -> list[dict]:
    agent_wrappers = []
    for process_id in find_agent_wrapper_process_ids():
        parsed_command_line = parse_agent_wrapper_command_line(
            read_full_command_line(process_id)
        )
        if parsed_command_line is None:
            continue
        agent_name, config_file_path = parsed_command_line
        tmux_session = read_tmux_session_from_launch_config(config_file_path)
        if tmux_session is None:
            continue
        agent_wrappers.append(
            {
                "process_id": process_id,
                "agent_name": agent_name,
                "tmux_session": tmux_session,
                "config_file_path": config_file_path,
            }
        )
    return agent_wrappers


def signal_agent_wrappers_to_restart_on_continued_sessions(
    agent_wrappers: list[dict],
) -> None:
    for agent_wrapper in agent_wrappers:
        try:
            os.kill(agent_wrapper["process_id"], signal.SIGUSR1)
        except ProcessLookupError:
            pass


def load_heartbeat_backend_or_none_when_pane_state_is_unavailable():
    heartbeat_scripts_directory = os.environ.get(
        HEARTBEAT_SCRIPTS_DIRECTORY_ENVIRONMENT_VARIABLE
    )
    if not heartbeat_scripts_directory:
        return None
    sys.path.insert(0, heartbeat_scripts_directory)
    from multiplexer import select_heartbeat_backend

    return select_heartbeat_backend()


def select_wrappers_with_in_flight_work_before_restart(
    agent_wrappers: list[dict], heartbeat_backend
) -> list[dict]:
    os.environ.pop(INHERITED_HERDR_PANE_ID_ENVIRONMENT_VARIABLE, None)
    wrappers_with_in_flight_work = []
    for agent_wrapper in agent_wrappers:
        pane_handle = heartbeat_backend.prepare_pane_handle(
            agent_wrapper["tmux_session"], agent_wrapper["agent_name"]
        )
        if pane_handle is None:
            print(f"No pane found for {agent_wrapper['agent_name']}; not nudging it.")
            continue
        if pane_is_mid_turn_for_wrapper(heartbeat_backend, pane_handle, agent_wrapper):
            wrappers_with_in_flight_work.append(agent_wrapper)
    return wrappers_with_in_flight_work


def pane_is_mid_turn_for_wrapper(heartbeat_backend, pane_handle, agent_wrapper) -> bool:
    try:
        harness_runtime_profile = load_harness_runtime_profile_from_launch_config(
            agent_wrapper["config_file_path"]
        )
    except (KeyError, OSError, ValueError) as error:
        print(
            f"No launch config for {agent_wrapper['agent_name']}: {error}; not nudging it."
        )
        return False
    return heartbeat_backend.pane_is_mid_turn(pane_handle, harness_runtime_profile)


def spawn_resume_nudges(agent_wrappers: list[dict]) -> None:
    resume_nudge_script_path = os.environ.get(RESUME_NUDGE_SCRIPT_ENVIRONMENT_VARIABLE)
    if not resume_nudge_script_path:
        return
    for agent_wrapper in agent_wrappers:
        subprocess.Popen(
            [
                sys.executable,
                resume_nudge_script_path,
                "--session",
                agent_wrapper["tmux_session"],
                "--window",
                agent_wrapper["agent_name"],
                "--launch-config",
                agent_wrapper["config_file_path"],
            ]
        )


def redirect_standard_streams_to_redeploy_log_file() -> None:
    redeploy_log_file_path = os.path.join(
        os.path.expanduser("~"), REDEPLOY_LOG_RELATIVE_PATH
    )
    os.makedirs(os.path.dirname(redeploy_log_file_path), exist_ok=True)
    read_only_devnull_descriptor = os.open(os.devnull, os.O_RDONLY)
    append_log_descriptor = os.open(
        redeploy_log_file_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644
    )
    os.dup2(read_only_devnull_descriptor, sys.stdin.fileno())
    os.dup2(append_log_descriptor, sys.stdout.fileno())
    os.dup2(append_log_descriptor, sys.stderr.fileno())


def detach_into_background_daemon_escaping_caller_process_tree() -> None:
    if os.fork() > 0:
        os._exit(0)
    os.setsid()
    if os.fork() > 0:
        os._exit(0)
    os.chdir("/")
    redirect_standard_streams_to_redeploy_log_file()


def main() -> None:
    agent_wrappers = describe_agent_wrappers()
    if not agent_wrappers:
        print("No running clawde agent wrappers matched; nothing to redeploy.")
        return
    print(
        f"Signaling {len(agent_wrappers)} clawde agent wrapper(s) to restart and "
        "resume each agent's own previous session, detached after a short grace delay."
    )
    sys.stdout.flush()
    detach_into_background_daemon_escaping_caller_process_tree()
    time.sleep(GRACE_DELAY_SECONDS_BEFORE_SIGNALING)
    surviving_agent_wrappers = describe_agent_wrappers()
    heartbeat_backend = load_heartbeat_backend_or_none_when_pane_state_is_unavailable()
    if heartbeat_backend is None:
        print("No multiplexer to read agents from; nudging none of them.")
    wrappers_to_resume_nudge = (
        []
        if heartbeat_backend is None
        else select_wrappers_with_in_flight_work_before_restart(
            surviving_agent_wrappers, heartbeat_backend
        )
    )
    print(
        f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] clawde-redeploy signaling "
        f"{len(surviving_agent_wrappers)} wrapper(s) with SIGUSR1 and scheduling "
        f"{len(wrappers_to_resume_nudge)} resume nudge(s) for agents that were mid-task"
    )
    signal_agent_wrappers_to_restart_on_continued_sessions(surviving_agent_wrappers)
    spawn_resume_nudges(wrappers_to_resume_nudge)


if __name__ == "__main__":
    main()
