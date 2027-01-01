import json
import time

from pane_content import HeartbeatMultiplexerBackend
from rex_terminal import capture_block, owned_block, run_rex, send_block_key

CAPTURE_LINE_COUNT = 10
DELAY_BETWEEN_TYPING_INPUT_AND_PRESSING_ENTER_SECONDS = 0.25
REPORTED_AGENT_STATES_THAT_FORBID_TYPING = ("working", "blocked")


class RexPaneHandle:
    def __init__(self, block_id: str):
        self.block_id = block_id


class RexHeartbeatBackend(HeartbeatMultiplexerBackend):
    def prepare_pane_handle(
        self, session_name: str, window_name: str
    ) -> RexPaneHandle | None:
        block_id = owned_block(session_name, window_name)
        return RexPaneHandle(block_id) if block_id else None

    def reported_agent_state(self, pane_handle: RexPaneHandle) -> str | None:
        result = run_rex(
            "block",
            "call",
            "-s",
            pane_handle.block_id,
            "-b",
            pane_handle.block_id,
            "program_status",
        )
        if result is None or result.returncode != 0:
            return None
        try:
            payload = json.loads(result.stdout)
        except (ValueError, TypeError):
            return None
        if not isinstance(payload, dict) or not isinstance(
            payload.get("records"), list
        ):
            return None
        return next(
            (
                record.get("state")
                for record in payload["records"]
                if isinstance(record, dict) and not record.get("id")
            ),
            None,
        )

    def pane_reports_active_work(self, pane_handle: RexPaneHandle) -> bool:
        return (
            self.reported_agent_state(pane_handle)
            in REPORTED_AGENT_STATES_THAT_FORBID_TYPING
        )

    def pane_is_mid_turn(
        self, pane_handle: RexPaneHandle, harness_runtime_profile
    ) -> bool:
        reported_state = self.reported_agent_state(pane_handle)
        if reported_state is None:
            return super().pane_is_mid_turn(pane_handle, harness_runtime_profile)
        return reported_state in REPORTED_AGENT_STATES_THAT_FORBID_TYPING

    def pane_is_idle(self, pane_handle: RexPaneHandle, harness_runtime_profile):
        if self.pane_reports_active_work(pane_handle):
            return False
        return super().pane_is_idle(pane_handle, harness_runtime_profile)

    def capture_recent_pane(self, pane_handle: RexPaneHandle) -> str | None:
        return capture_block(pane_handle.block_id, CAPTURE_LINE_COUNT)

    def send_single_key_to_pane(self, pane_handle: RexPaneHandle, key: str) -> bool:
        return send_block_key(pane_handle.block_id, key)

    def send_prompt_to_pane(self, pane_handle: RexPaneHandle, content: str) -> bool:
        result = run_rex(
            "send",
            "-s",
            pane_handle.block_id,
            "-b",
            pane_handle.block_id,
            input_text=content,
        )
        if result is None or result.returncode != 0:
            return False
        time.sleep(DELAY_BETWEEN_TYPING_INPUT_AND_PRESSING_ENTER_SECONDS)
        return self.send_single_key_to_pane(pane_handle, "Enter")
