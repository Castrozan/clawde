import argparse
import asyncio
import os
import sys

import discord
from channel_access import load_access_document, message_is_for_this_agent
from channel_message.inbound_context import prompt_with_discord_message_context
from channel_turn_harness import (
    harness_for_next_channel_turn,
    harnesses_that_can_rescue_a_turn,
    record_channel_turn_result,
    resolve_active_one_shot_turn_command,
)
from channel_message.inbound_media import prompt_for_message_with_media
from channel_message.outbound_reply import (
    send_reply,
    split_reply_into_text_and_attachments,
)
from channel_turn.execution import run_one_turn
from channel_turn.result import ChannelTurnResult

BOT_TOKEN_ENVIRONMENT_VARIABLE = "DISCORD_BOT_TOKEN"
LOGGED_FAILURE_CHARACTER_LIMIT = 400


def log(agent_name: str, message: str) -> None:
    print(f"[clawde-discord-bridge:{agent_name}] {message}", flush=True)


class AgentBridgeClient(discord.Client):
    def __init__(
        self,
        agent_name: str,
        launch_config_path: str,
        workspace_directory: str,
        state_directory: str,
        daily_session_rotation: bool,
        access_document_reader,
    ):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(intents=intents)
        self.agent_name = agent_name
        self.launch_config_path = launch_config_path
        self.workspace_directory = workspace_directory
        self.state_directory = state_directory
        self.daily_session_rotation = daily_session_rotation
        self.access_document_reader = access_document_reader
        self.turn_lock = asyncio.Lock()

    async def on_ready(self):
        log(self.agent_name, f"connected as {self.user}")

    def run_turn_on_harness(
        self,
        harness_name: str,
        one_shot_turn_command: str,
        prompt: str,
        channel_identifier: str,
    ) -> ChannelTurnResult:
        result = run_one_turn(
            one_shot_turn_command,
            self.workspace_directory,
            os.path.join(self.state_directory, "sessions", harness_name),
            prompt,
            self.daily_session_rotation,
            channel_identifier,
        )
        if not result.succeeded:
            log(
                self.agent_name,
                f"{harness_name} turn failed: "
                f"{result.failure[-LOGGED_FAILURE_CHARACTER_LIMIT:]}",
            )
        return result

    def run_turn_on_the_first_working_harness(
        self,
        active_harness_name: str,
        one_shot_turn_command: str,
        prompt: str,
        channel_identifier: str,
    ) -> ChannelTurnResult:
        result = self.run_turn_on_harness(
            active_harness_name, one_shot_turn_command, prompt, channel_identifier
        )
        record_channel_turn_result(
            self.launch_config_path, self.agent_name, active_harness_name, result
        )
        for rescue_harness_name, rescue_command in harnesses_that_can_rescue_a_turn(
            self.launch_config_path, active_harness_name
        ):
            if result.succeeded or result.timed_out:
                break
            result = self.run_turn_on_harness(
                rescue_harness_name, rescue_command, prompt, channel_identifier
            )
        return result

    async def on_message(self, message: discord.Message):
        is_bot_mentioned = self.user in message.mentions
        if not message_is_for_this_agent(
            self.access_document_reader(),
            str(message.channel.id),
            str(message.author.id),
            message.author.bot,
            is_bot_mentioned,
            message.guild is None,
        ):
            return
        async with self.turn_lock:
            async with message.channel.typing():
                harness_for_next_channel_turn(self.launch_config_path, self.agent_name)
                active_harness_name, one_shot_turn_command = (
                    resolve_active_one_shot_turn_command(self.launch_config_path)
                )
                if one_shot_turn_command is None:
                    log(
                        self.agent_name,
                        f"active harness {active_harness_name} has no one-shot "
                        "turn command to answer Discord with",
                    )
                    return
                prompt = await prompt_for_message_with_media(
                    message,
                    self.state_directory,
                    lambda note: log(self.agent_name, note),
                )
                if not prompt.strip():
                    log(
                        self.agent_name,
                        f"message {message.id} carried nothing this bridge can render",
                    )
                    return
                result = await asyncio.to_thread(
                    self.run_turn_on_the_first_working_harness,
                    active_harness_name,
                    one_shot_turn_command,
                    prompt_with_discord_message_context(
                        message, prompt, is_bot_mentioned
                    ),
                    str(message.channel.id),
                )
            if not result.succeeded:
                return
            if result.discarded_reply_reason:
                log(
                    self.agent_name,
                    f"discarded output: {result.discarded_reply_reason}",
                )
            if not result.reply:
                return
            split = split_reply_into_text_and_attachments(
                result.reply, self.workspace_directory
            )
            for refused_path in split.refused_paths:
                log(self.agent_name, f"refused to attach {refused_path}")
            await send_reply(
                message.channel, split, lambda note: log(self.agent_name, note)
            )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="clawde-discord-bridge",
        description="Carry one clawde agent's Discord channel for a harness that has "
        "no inbound transport of its own. Each allowed message runs a single "
        "headless turn of the agent's harness, continuing the previous turn, and "
        "posts the reply back.",
    )
    parser.add_argument("--agent-name", required=True)
    parser.add_argument("--launch-config", required=True)
    parser.add_argument("--workspace-directory", required=True)
    parser.add_argument("--state-directory", required=True)
    parser.add_argument(
        "--daily-session-rotation",
        action="store_true",
        help="Start the channel session fresh whenever the last completed turn is "
        "from an earlier local date.",
    )
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    bot_token = os.environ.get(BOT_TOKEN_ENVIRONMENT_VARIABLE, "")
    if not bot_token:
        sys.exit(
            f"{BOT_TOKEN_ENVIRONMENT_VARIABLE} is unset, so the bridge for "
            f"{arguments.agent_name} has no way to reach Discord."
        )
    AgentBridgeClient(
        arguments.agent_name,
        arguments.launch_config,
        arguments.workspace_directory,
        arguments.state_directory,
        arguments.daily_session_rotation,
        lambda: load_access_document(arguments.state_directory),
    ).run(bot_token, log_handler=None)


if __name__ == "__main__":
    main()
