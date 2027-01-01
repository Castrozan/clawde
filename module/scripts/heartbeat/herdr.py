import json
import os
import subprocess
import time

from pane_content import HeartbeatMultiplexerBackend

CAPTURE_LINE_COUNT = 10
DELAY_BETWEEN_TYPING_INPUT_AND_PRESSING_ENTER_SECONDS = 0.25
HERDR_PANE_ID_ENVIRONMENT_VARIABLE = "HERDR_PANE_ID"
REPORTED_AGENT_STATES_THAT_FORBID_TYPING = ("working", "blocked")


def run_herdr_command(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["herdr", *arguments],
        capture_output=True,
        text=True,
    )


def parse_herdr_json(stdout: str) -> dict | None:
    try:
        return json.loads(stdout)
    except (ValueError, TypeError):
        return None


def resolve_pane_id_for_tab_label(tab_label: str) -> str | None:
    tab_list_result = run_herdr_command("tab", "list")
    if tab_list_result.returncode != 0:
        return None
    tab_list = parse_herdr_json(tab_list_result.stdout)
    if tab_list is None:
        return None
    matching_tab_id = next(
        (
            tab["tab_id"]
            for tab in tab_list.get("result", {}).get("tabs", [])
            if tab.get("label") == tab_label
        ),
        None,
    )
    if matching_tab_id is None:
        return None

    pane_list_result = run_herdr_command("pane", "list")
    if pane_list_result.returncode != 0:
        return None
    pane_list = parse_herdr_json(pane_list_result.stdout)
    if pane_list is None:
        return None
    return next(
        (
            pane["pane_id"]
            for pane in pane_list.get("result", {}).get("panes", [])
            if pane.get("tab_id") == matching_tab_id
        ),
        None,
    )


class HerdrPaneHandle:
    def __init__(self, pane_id: str):
        self.pane_id = pane_id


class HerdrHeartbeatBackend(HeartbeatMultiplexerBackend):
    def prepare_pane_handle(
        self, session_name: str, window_name: str
    ) -> HerdrPaneHandle | None:
        pane_id_from_environment = os.environ.get(HERDR_PANE_ID_ENVIRONMENT_VARIABLE)
        if pane_id_from_environment:
            return HerdrPaneHandle(pane_id_from_environment)
        pane_id = resolve_pane_id_for_tab_label(window_name)
        if pane_id is None:
            return None
        return HerdrPaneHandle(pane_id)

    def reported_agent_state(self, pane_handle: HerdrPaneHandle) -> str | None:
        result = run_herdr_command("pane", "get", pane_handle.pane_id)
        if result.returncode != 0:
            return None
        payload = parse_herdr_json(result.stdout)
        if payload is None:
            return None
        return payload.get("result", {}).get("pane", {}).get("agent_status")

    def pane_reports_active_work(self, pane_handle: HerdrPaneHandle) -> bool:
        return (
            self.reported_agent_state(pane_handle)
            in REPORTED_AGENT_STATES_THAT_FORBID_TYPING
        )

    def pane_is_mid_turn(
        self, pane_handle: HerdrPaneHandle, harness_runtime_profile
    ) -> bool:
        reported_state = self.reported_agent_state(pane_handle)
        if reported_state is None:
            return super().pane_is_mid_turn(pane_handle, harness_runtime_profile)
        return reported_state in REPORTED_AGENT_STATES_THAT_FORBID_TYPING

    def pane_is_idle(self, pane_handle: HerdrPaneHandle, harness_runtime_profile):
        if self.pane_reports_active_work(pane_handle):
            return False
        return super().pane_is_idle(pane_handle, harness_runtime_profile)

    def capture_recent_pane(self, pane_handle: HerdrPaneHandle) -> str | None:
        result = run_herdr_command(
            "pane",
            "read",
            pane_handle.pane_id,
            "--source",
            "visible",
            "--lines",
            str(CAPTURE_LINE_COUNT),
        )
        return result.stdout if result.returncode == 0 else None

    def send_single_key_to_pane(self, pane_handle: HerdrPaneHandle, key: str) -> bool:
        result = run_herdr_command("pane", "send-keys", pane_handle.pane_id, key)
        return result.returncode == 0

    def send_prompt_to_pane(self, pane_handle: HerdrPaneHandle, content: str) -> bool:
        send_text_result = run_herdr_command(
            "pane", "send-text", pane_handle.pane_id, content
        )
        if send_text_result.returncode != 0:
            return False
        time.sleep(DELAY_BETWEEN_TYPING_INPUT_AND_PRESSING_ENTER_SECONDS)
        enter_result = run_herdr_command(
            "pane", "send-keys", pane_handle.pane_id, "Enter"
        )
        return enter_result.returncode == 0
