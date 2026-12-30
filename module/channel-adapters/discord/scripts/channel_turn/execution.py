import os
import subprocess
import tempfile
import time
from pathlib import Path

from channel_turn import session
from channel_turn.earlier_messages import (
    EarlierMessages,
    prompt_after_earlier_messages,
    read_seen_messages,
    remember_seen_messages,
)
from channel_turn.result import ChannelTurnResult, completed_channel_turn
from channel_turn.running_turn import RunningTurn, TurnStopped
from channel_turn.sandbox import TurnSandbox, environment_visible_to_the_turn

TURN_TIMEOUT_SECONDS = 900
CHANNEL_IDENTIFIER_ENVIRONMENT_VARIABLE = "CLAWDE_CHANNEL_IDENTIFIER"
BOT_TOKEN_ENVIRONMENT_VARIABLE = "DISCORD_BOT_TOKEN"


def build_turn_environment(
    prompt: str,
    reply_file_path: str,
    session_file_path: str,
    resuming: bool,
    session_identifier: str,
    channel_identifier: str,
    progress_file_path: str,
) -> dict[str, str]:
    inherited_environment = {
        name: value
        for name, value in os.environ.items()
        if name != BOT_TOKEN_ENVIRONMENT_VARIABLE
    }
    return {
        **inherited_environment,
        CHANNEL_IDENTIFIER_ENVIRONMENT_VARIABLE: channel_identifier,
        "CLAWDE_CHANNEL_PROMPT": prompt,
        "CLAWDE_CHANNEL_REPLY_FILE": reply_file_path,
        "CLAWDE_CHANNEL_SESSION_FILE": session_file_path,
        "CLAWDE_CHANNEL_PROGRESS_FILE": progress_file_path,
        "CLAWDE_CHANNEL_SESSION_CONTINUATION": "1" if resuming else "",
        "CLAWDE_CHANNEL_SESSION_IDENTIFIER": session_identifier,
    }


def run_one_turn(
    one_shot_turn_command: str,
    workspace_directory: str,
    state_directory: str,
    prompt: str,
    daily_session_rotation: bool = False,
    channel_identifier: str = "",
    sandbox: TurnSandbox | None = None,
    running_turn: RunningTurn | None = None,
    instructions_fingerprint: str | None = None,
    earlier_messages: EarlierMessages | None = None,
) -> ChannelTurnResult:
    running_turn = running_turn or RunningTurn()
    session.rotate_the_channel_session_if_needed(
        state_directory, daily_session_rotation, instructions_fingerprint
    )
    session_identifier = session.read_channel_session_identifier(state_directory)
    resuming = (
        session.a_previous_turn_is_resumable(state_directory)
        and session_identifier is not None
    )
    if not resuming:
        session_identifier = session.mint_fresh_channel_session_identifier(
            state_directory
        )
    seen_messages = read_seen_messages(state_directory) if resuming else {}
    if earlier_messages is not None:
        prompt = prompt_after_earlier_messages(prompt, earlier_messages, seen_messages)
    with tempfile.TemporaryDirectory() as reply_directory:
        reply_file_path = os.path.join(reply_directory, "reply.txt")
        session_file_path = os.path.join(reply_directory, "session.txt")
        running_turn.progress_file_path = os.path.join(reply_directory, "progress.txt")
        command = ["bash", "-o", "pipefail", "-c", one_shot_turn_command]
        environment = build_turn_environment(
            prompt,
            reply_file_path,
            session_file_path,
            resuming,
            session_identifier,
            channel_identifier,
            running_turn.progress_file_path,
        )
        if sandbox is not None:
            command = [*sandbox.command_prefix(reply_directory), *command]
            environment = environment_visible_to_the_turn(environment)
        try:
            completed_turn = running_turn.run(
                command, workspace_directory, environment, TURN_TIMEOUT_SECONDS
            )
        except TurnStopped:
            return ChannelTurnResult(failure="stopped by the operator", stopped=True)
        except subprocess.TimeoutExpired:
            session.forget_the_channel_session(state_directory)
            return ChannelTurnResult(
                failure=f"one-shot turn exceeded {TURN_TIMEOUT_SECONDS} seconds",
                timed_out=True,
            )
        except OSError as error:
            session.forget_the_channel_session(state_directory)
            return ChannelTurnResult(failure=f"could not start one-shot turn: {error}")
        if completed_turn.returncode != 0:
            session.forget_the_channel_session(state_directory)
            return ChannelTurnResult(
                failure=completed_turn.stderr.strip()
                or f"one-shot turn exited with status {completed_turn.returncode}"
            )
        try:
            reply = Path(reply_file_path).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            session.forget_the_channel_session(state_directory)
            return ChannelTurnResult(
                failure=f"one-shot turn did not publish a readable reply result: {error}"
            )
        named_by_the_harness = session.read_identifier(session_file_path)
    if named_by_the_harness is not None:
        session.write_channel_session_identifier(state_directory, named_by_the_harness)
    session.remember_that_a_turn_completed(state_directory)
    session.write_channel_session_instructions(
        state_directory, instructions_fingerprint
    )
    if earlier_messages is not None:
        remember_seen_messages(state_directory, seen_messages, earlier_messages)
    session.write_channel_session_last_turn_date(
        state_directory, time.strftime("%Y-%m-%d")
    )
    return completed_channel_turn(reply)
