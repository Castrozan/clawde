import argparse
import asyncio
import contextlib
import os
import sys
import threading

import discord
from channel_access import (
    channel_identifier_that_grants_access,
    load_access_document,
    message_is_for_this_agent,
)
from hub.discord_actions import DiscordActions
from hub.hub_operations import HubOperations
from hub.recent_message_channels import NoSeats, RecentMessageChannels
from hub.socket_server import serve_unix_socket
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
from channel_turn import session
from channel_turn.conversations import Conversations
from channel_turn.execution import BOT_TOKEN_ENVIRONMENT_VARIABLE, run_one_turn
from channel_turn.progress import progress_shown, remove_progress
from channel_turn.result import ChannelTurnResult
from channel_turn.running_turn import RunningTurn
from channel_turn.sandbox import TurnSandbox, load_turn_sandbox
from message_ledger import ANSWERED, MessageLedger, UnfinishedMessage
from missed_messages import missed_messages, open_channel
from reply_choices import (
    chosen_label,
    message_choosing,
    offered_choices,
    view_offering,
)
from slash_commands import register_slash_commands

LOGGED_FAILURE_CHARACTER_LIMIT = 400
FAILED_TURN_REACTION = "\N{WARNING SIGN}\N{VARIATION SELECTOR-16}"
RESEND_AS_ENVELOPE_PROMPT = (
    "Your last answer was not delivered: it was not the required JSON object. "
    "Without repeating any work, send that same answer again as exactly one JSON "
    'object, {"action":"reply","text":"your answer"}, or '
    '{"action":"silence","text":""} if you meant to say nothing. '
    "Do not mention this message."
)


def log(agent_name: str, message: str) -> None:
    print(f"[clawde-discord-bridge:{agent_name}] {message}", flush=True)


class AgentBridgeClient(DiscordActions, discord.Client):
    def __init__(
        self,
        agent_name: str,
        launch_config_path: str,
        workspace_directory: str,
        state_directory: str,
        daily_session_rotation: bool,
        access_document_reader,
        sandbox: TurnSandbox | None = None,
        conversation_per_channel: bool = False,
        concurrent_replies: int = 1,
        shows_progress: bool = False,
        hub_socket_path: str | None = None,
    ):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(
            intents=intents,
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=True
            ),
        )
        self.agent_name = agent_name
        self.launch_config_path = launch_config_path
        self.workspace_directory = workspace_directory
        self.state_directory = state_directory
        self.daily_session_rotation = daily_session_rotation
        self.access_document_reader = access_document_reader
        self.sandbox = sandbox
        self.conversations = Conversations(conversation_per_channel, concurrent_replies)
        self.shows_progress = shows_progress
        self.hub_socket_path = hub_socket_path
        self.permanent_holder = agent_name
        self.recent_messages = RecentMessageChannels(agent_name)
        self.hub_operations = HubOperations(
            NoSeats(),
            self.recent_messages,
            {agent_name: self},
            lambda bot: None,
        )
        self.hub_server = None
        self.harness_record_guard = threading.Lock()
        self.slash_commands = register_slash_commands(self)
        self.ledger = MessageLedger(state_directory)
        self.is_caught_up = False
        self.unfinished_at_start = self.ledger.unfinished_messages()

    async def serve_hub_socket(self) -> None:
        async def handle(request: dict) -> dict:
            return await self.hub_operations.handle(request, self.agent_name)

        def secrets() -> list[str]:
            return [os.environ.get(BOT_TOKEN_ENVIRONMENT_VARIABLE, "")]

        self.hub_server = await serve_unix_socket(self.hub_socket_path, handle, secrets)

    async def setup_hook(self) -> None:
        if self.hub_socket_path:
            await self.serve_hub_socket()
        try:
            await self.slash_commands.sync()
        except discord.HTTPException as failure:
            log(self.agent_name, f"cannot register slash commands: {failure}")

    async def stop_current_turn(self, channel_identifier: str) -> str:
        if self.conversations.in_channel(channel_identifier).running_turn.stop():
            return "Stopped the current reply."
        return "Nothing is running."

    def conversation_directory(self, harness_name: str, channel_identifier: str) -> str:
        return session.conversation_directory(
            self.state_directory,
            harness_name,
            self.conversations.name_for(channel_identifier),
        )

    async def start_new_conversation(self, channel_identifier: str) -> str:
        sessions_directory = os.path.join(self.state_directory, "sessions")
        async with self.conversations.in_channel(channel_identifier).lock:
            if os.path.isdir(sessions_directory):
                for harness_name in os.listdir(sessions_directory):
                    session.forget_the_channel_session(
                        self.conversation_directory(harness_name, channel_identifier)
                    )
        return "Started a fresh conversation."

    async def describe_status(self, channel_identifier: str) -> str:
        harness_name, _ = resolve_active_one_shot_turn_command(self.launch_config_path)
        conversation = self.conversations.in_channel(channel_identifier)
        seconds = conversation.running_turn.seconds_running()
        activity = "idle" if seconds is None else f"replying for {seconds} seconds"
        unfinished = len(self.ledger.unfinished_messages())
        isolation = "off" if self.sandbox is None else "on"
        return (
            f"Agent: {harness_name}\nNow: {activity}\n"
            f"Replies running: {self.conversations.replies_running()}\n"
            f"Unfinished messages: {unfinished}\nSandbox: {isolation}"
        )

    async def on_ready(self):
        log(self.agent_name, f"connected as {self.user}")
        unfinished, self.unfinished_at_start = self.unfinished_at_start, []
        missed = await self.claim_missed_messages()
        self.is_caught_up = True
        for unfinished_message in unfinished:
            await self.resume_unfinished_message(unfinished_message)
        for message in missed:
            await self.answer_claimed_message(message)

    async def on_disconnect(self):
        self.is_caught_up = False

    async def on_resumed(self):
        self.is_caught_up = True

    async def claim_missed_messages(self) -> list:
        found = await missed_messages(
            self,
            self.access_document_reader(),
            self.ledger,
            lambda note: log(self.agent_name, note),
        )
        claimed = [
            message
            for message in found
            if self.is_for_this_agent(message)
            and self.ledger.claim(message.id, message.channel.id)
        ]
        for message in found:
            self.ledger.advance_cursor(message.channel.id, message.id)
        if claimed:
            log(self.agent_name, f"catching up on {len(claimed)} missed messages")
        return claimed

    async def resume_unfinished_message(self, unfinished: UnfinishedMessage) -> None:
        try:
            channel = await open_channel(self, unfinished.channel_id)
            await remove_progress(
                channel,
                unfinished.message_id,
                self.ledger,
                lambda note: log(self.agent_name, note),
            )
            message = await channel.fetch_message(unfinished.message_id)
        except discord.NotFound:
            self.ledger.finish(unfinished.message_id)
            return
        except discord.HTTPException as failure:
            log(self.agent_name, f"cannot resume {unfinished.message_id}: {failure}")
            return
        if unfinished.state == ANSWERED:
            await self.deliver_answer(message, unfinished.reply)
        elif unfinished.may_run_again and self.is_for_this_agent(message):
            await self.answer_claimed_message(message)
        else:
            await self.give_up_on(message)

    def is_mentioned_in(self, message: discord.Message) -> bool:
        return self.user in message.mentions

    def is_for_this_agent(self, message: discord.Message) -> bool:
        access_document = self.access_document_reader()
        return message_is_for_this_agent(
            access_document,
            channel_identifier_that_grants_access(access_document, message.channel),
            str(message.author.id),
            message.author.bot,
            self.is_mentioned_in(message),
            message.guild is None,
        )

    async def give_up_on(self, message: discord.Message) -> None:
        self.ledger.finish(message.id)
        if message.guild is not None and not self.is_mentioned_in(message):
            return
        try:
            await message.add_reaction(FAILED_TURN_REACTION)
        except discord.HTTPException as failure:
            log(self.agent_name, f"cannot mark {message.id} as failed: {failure}")

    async def deliver_answer(
        self, message: discord.Message, reply: str, choices: tuple[str, ...] = ()
    ) -> None:
        split = split_reply_into_text_and_attachments(reply, self.workspace_directory)
        for refused_path in split.refused_paths:
            log(self.agent_name, f"refused to attach {refused_path}")
        try:
            await send_reply(
                message.channel, split, lambda note: log(self.agent_name, note), choices
            )
        except discord.HTTPException as failure:
            log(self.agent_name, f"cannot deliver to {message.id}: {failure}")
            await self.give_up_on(message)
            return
        self.ledger.finish(message.id)

    def run_turn_on_harness(
        self,
        harness_name: str,
        one_shot_turn_command: str,
        prompt: str,
        channel_identifier: str,
    ) -> ChannelTurnResult:
        def run(turn_prompt: str, daily_session_rotation: bool) -> ChannelTurnResult:
            return run_one_turn(
                one_shot_turn_command,
                self.workspace_directory,
                self.conversation_directory(harness_name, channel_identifier),
                turn_prompt,
                daily_session_rotation,
                channel_identifier,
                self.sandbox,
                self.conversations.in_channel(channel_identifier).running_turn,
            )

        result = run(prompt, self.daily_session_rotation)
        if result.discarded_reply_reason:
            log(
                self.agent_name,
                f"asking {harness_name} to resend: {result.discarded_reply_reason}",
            )
            result = run(RESEND_AS_ENVELOPE_PROMPT, False)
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
        if result.stopped:
            return result
        with self.harness_record_guard:
            record_channel_turn_result(
                self.launch_config_path, self.agent_name, active_harness_name, result
            )
        for rescue_harness_name, rescue_command in harnesses_that_can_rescue_a_turn(
            self.launch_config_path, active_harness_name
        ):
            if result.succeeded or result.timed_out or result.stopped:
                break
            result = self.run_turn_on_harness(
                rescue_harness_name, rescue_command, prompt, channel_identifier
            )
        return result

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        label = chosen_label(interaction)
        if label is None:
            return
        choice = message_choosing(interaction, label, self.user)
        if not self.is_for_this_agent(choice):
            await interaction.response.send_message(
                "These buttons are not for you.", ephemeral=True
            )
            return
        labels = [offered for _, offered in offered_choices(interaction.message)]
        await interaction.response.edit_message(view=view_offering(labels, label))
        await self.on_message(choice)

    async def on_message(self, message: discord.Message):
        self.recent_messages.remember(message.id, message.channel.id)
        if not self.is_for_this_agent(message):
            return
        if not self.ledger.claim(message.id, message.channel.id):
            return
        if self.is_caught_up:
            self.ledger.advance_cursor(message.channel.id, message.id)
        await self.answer_claimed_message(message)

    def progress_of(self, message: discord.Message, running_turn: RunningTurn):
        addressed = message.guild is None or self.is_mentioned_in(message)
        if not (self.shows_progress and addressed):
            return contextlib.nullcontext()
        return progress_shown(
            message,
            running_turn,
            self.ledger,
            lambda note: log(self.agent_name, note),
        )

    async def answer_claimed_message(self, message: discord.Message) -> None:
        conversation = self.conversations.in_channel(str(message.channel.id))
        async with conversation.lock:
            async with message.channel.typing(), self.conversations.reply_slots:
                self.ledger.begin_turn(message.id)
                with self.harness_record_guard:
                    harness_for_next_channel_turn(
                        self.launch_config_path, self.agent_name
                    )
                active_harness_name, one_shot_turn_command = (
                    resolve_active_one_shot_turn_command(self.launch_config_path)
                )
                if one_shot_turn_command is None:
                    log(
                        self.agent_name,
                        f"active harness {active_harness_name} has no one-shot "
                        "turn command to answer Discord with",
                    )
                    await self.give_up_on(message)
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
                    self.ledger.finish(message.id)
                    return
                async with self.progress_of(message, conversation.running_turn):
                    result = await asyncio.to_thread(
                        self.run_turn_on_the_first_working_harness,
                        active_harness_name,
                        one_shot_turn_command,
                        prompt_with_discord_message_context(
                            message, prompt, self.is_mentioned_in(message)
                        ),
                        str(message.channel.id),
                    )
            if result.stopped:
                self.ledger.finish(message.id)
                return
            if not result.succeeded:
                await self.give_up_on(message)
                return
            if result.discarded_reply_reason:
                log(
                    self.agent_name,
                    f"discarded output: {result.discarded_reply_reason}",
                )
                self.ledger.finish(message.id)
                return
            if not result.reply:
                self.ledger.finish(message.id)
                return
            self.ledger.record_answer(message.id, result.reply)
            await self.deliver_answer(message, result.reply, result.choices)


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
    parser.add_argument(
        "--conversation-per-channel",
        action="store_true",
        help="Give each channel, thread and direct message its own conversation. "
        "Without it one conversation covers them all.",
    )
    parser.add_argument(
        "--concurrent-replies",
        type=int,
        default=1,
        help="How many conversations may be answered at the same time.",
    )
    parser.add_argument(
        "--show-progress",
        action="store_true",
        help="Post what a long reply is doing, and remove it when the reply ends.",
    )
    parser.add_argument(
        "--hub-socket",
        help="Unix socket on which the bridge serves the discord command for its bot.",
    )
    parser.add_argument(
        "--sandbox-specification",
        help="JSON file naming the only files a turn may see. Without it a turn "
        "has the full access of the user running the bridge.",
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
        load_turn_sandbox(arguments.sandbox_specification),
        arguments.conversation_per_channel,
        arguments.concurrent_replies,
        arguments.show_progress,
        arguments.hub_socket,
    ).run(bot_token, log_handler=None)


if __name__ == "__main__":
    main()
