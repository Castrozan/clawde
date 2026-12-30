import argparse
import asyncio
import contextlib
import os
import random
import sys
import threading
import time

import discord
from channel_access import (
    author_is_allowed_in_channel,
    channel_identifier_that_grants_access,
    load_access_document,
    message_is_for_this_agent,
)
from hub.discord_actions import DiscordActions
from hub.hub_errors import HubError
from hub.hub_operations import HubOperations
from hub.message_intake import message_is_addressed_to_bot
from hub.recent_message_channels import NoSeats, RecentMessageChannels
from hub.socket_server import serve_unix_socket
from channel_message.channel_history import earlier_messages_reader
from channel_message.inbound_context import prompt_with_discord_message_context
from channel_turn_harness import (
    fingerprint_of_the_agent_instructions,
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
from channel_turn.earlier_messages import EarlierMessages
from channel_turn.execution import BOT_TOKEN_ENVIRONMENT_VARIABLE, run_one_turn
from channel_turn.progress import progress_shown, remove_progress
from channel_turn.result import ChannelTurnResult
from channel_turn.running_turn import RunningTurn
from channel_turn.sandbox import TurnSandbox, load_turn_sandbox
from message_ledger import ANSWERED, MessageLedger, UnfinishedMessage
from missed_messages import missed_messages, open_channel
from moments.bridge_options import WHIM, BridgeOptions, load_bridge_options
from moments.energy import Energy
from moments.engine import MomentEngine
from moments.gateway_intents import (
    apply_moment_intents,
    options_the_application_can_serve,
)
from moments.moment import Moment, moment_envelope
from moments.moment_source import MomentSource
from moments.moment_store import MomentStore
from moments.mute import Mute
from reply_choices import (
    chosen_label,
    message_choosing,
    offered_choices,
    view_offering,
)
from slash_commands import register_slash_commands
from voice.answer_decision import says_a_name
from voice.voice_setup import build_voice_calls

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
    bridge_options = BridgeOptions()
    mute = None
    moment_engine = None
    moment_source = None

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
        bridge_options: BridgeOptions = BridgeOptions(),
        voice_options_path: str | None = None,
    ):
        intents = apply_moment_intents(
            discord.Intents.default(), bridge_options.moments.kinds
        )
        intents.message_content = True
        super().__init__(
            intents=intents,
            allowed_mentions=discord.AllowedMentions.all(),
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
        self.bridge_options = bridge_options
        self.start_moments(state_directory)
        self.hub_operations.voice_calls = self.voice_calls_from(voice_options_path)

    def start_moments(self, state_directory: str) -> None:
        if not self.bridge_options.mute_is_available:
            return
        store = MomentStore(state_directory)
        self.mute = Mute(store, self.bridge_options.owner_id, time.time)
        if not self.bridge_options.moments_are_on:
            return
        energy = Energy(store, self.bridge_options.moments.energy, time.time)
        self.moment_engine = MomentEngine(
            self.bridge_options, store, energy, self.mute, time.time
        )
        self.moment_source = MomentSource(
            self, self.bridge_options, self.moment_engine, time.time, random.Random()
        )
        self.moment_source.register_events()

    def report_moment_failure(self, note: str) -> None:
        log(self.agent_name, note)

    def voice_calls_from(self, voice_options_path: str | None):
        if voice_options_path is None:
            return None
        return build_voice_calls(
            voice_options_path,
            self.launch_config_path,
            self.workspace_directory,
            self.state_directory,
            self.sandbox,
            lambda channel_id: self.get_channel(channel_id).guild.id,
            lambda message: log(self.agent_name, message),
            self.mute,
            self.moment_engine,
            self.post_to_voice_chat,
        )

    def post_to_voice_chat(self, channel_id: int, text: str) -> None:
        future = asyncio.run_coroutine_threadsafe(
            self.get_channel(channel_id).send(text), self.loop
        )
        future.result(timeout=30)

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
        if self.moment_source is not None:
            self.moment_clock = asyncio.ensure_future(self.moment_source.run_clock())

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

    def currently_muted(self) -> bool:
        return self.mute is not None and self.mute.is_muted()

    async def set_muted(self, muted: bool) -> bool:
        if self.mute is None:
            raise HubError("the mute needs an owner id in the bridge options")
        self.mute.set_muted(muted)
        log(self.agent_name, "muted" if muted else "unmuted")
        return muted

    async def change_mute_from_command(self, muted: bool) -> str:
        try:
            await self.set_muted(muted)
        except HubError as failure:
            return str(failure)
        if muted:
            return "Muted. No moment fires and only the owner starts turns."
        return "Unmuted."

    def user_is_the_owner(self, user_identifier: int) -> bool:
        return self.mute is not None and self.mute.is_owner(user_identifier)

    def describe_mute_and_energy(self, guild_identifier: int | None) -> str:
        if self.mute is None:
            return ""
        lines = [f"Muted: {'yes' if self.mute.is_muted() else 'no'}"]
        if self.moment_engine is not None:
            energy = self.moment_engine.energy
            guilds = (
                [guild_identifier]
                if guild_identifier
                else energy.store.known_energy_guilds()
            )
            lines += [f"Energy {guild}: {energy.describe(guild)}" for guild in guilds]
            if not guilds:
                lines.append("Energy: full in every server")
        return "\n".join(lines) + "\n"

    async def describe_status(
        self, channel_identifier: str, guild_identifier: int | None = None
    ) -> str:
        harness_name, _ = resolve_active_one_shot_turn_command(self.launch_config_path)
        conversation = self.conversations.in_channel(channel_identifier)
        seconds = conversation.running_turn.seconds_running()
        activity = "idle" if seconds is None else f"replying for {seconds} seconds"
        unfinished = len(self.ledger.unfinished_messages())
        isolation = "off" if self.sandbox is None else "on"
        return (
            f"Agent: {harness_name}\nNow: {activity}\n"
            f"Replies running: {self.conversations.replies_running()}\n"
            f"Unfinished messages: {unfinished}\nSandbox: {isolation}\n"
            f"{self.describe_mute_and_energy(guild_identifier)}"
        ).rstrip("\n")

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
            self.bridge_options.reach,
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
            self.bridge_options.reach,
            message_is_addressed_to_bot(message, self.user.id),
        ) and not self.is_silenced_by_mute(message)

    def is_addressed_in(self, message: discord.Message) -> bool:
        if message_is_addressed_to_bot(message, self.user.id):
            return True
        own_member = message.guild.me or self.user
        names = (self.agent_name, self.user.display_name, own_member.display_name)
        return says_a_name(message.clean_content, names)

    def is_direct_talk(self, message: discord.Message) -> bool:
        if self.moment_engine is None:
            return True
        if message.guild is None or self.is_addressed_in(message):
            return True
        return self.moment_engine.in_exchange(message.channel.id, message.author.id)

    def is_woken_by(self, message: discord.Message) -> bool:
        if self.moment_engine is None or message.guild is None:
            return True
        return (
            self.is_direct_talk(message)
            or self.user_is_the_owner(message.author.id)
            or self.moment_engine.wakes_for_an_uninvited_line(message.guild.id)
        )

    def note_answer_for_energy(
        self,
        message: discord.Message,
        was_direct_talk: bool,
        first_message: discord.Message | None,
    ) -> None:
        if self.moment_engine is None or message.guild is None or first_message is None:
            return
        self.moment_engine.note_answered(message.channel.id, message.author.id)
        if not was_direct_talk:
            self.moment_engine.note_spoken(
                message.guild.id, message.channel.id, first_message.id
            )

    def is_silenced_by_mute(self, message: discord.Message) -> bool:
        return self.mute is not None and self.mute.silences(message.author.id)

    def note_message_for_moments(self, message: discord.Message) -> None:
        if self.moment_source is None:
            return
        try:
            self.moment_source.note_message(message, self.is_addressed_in(message))
        except Exception as failure:
            log(self.agent_name, f"cannot note a message for moments: {failure!r}")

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
    ) -> discord.Message | None:
        split = split_reply_into_text_and_attachments(reply, self.workspace_directory)
        for refused_path in split.refused_paths:
            log(self.agent_name, f"refused to attach {refused_path}")
        try:
            first_message = await send_reply(
                message.channel, split, lambda note: log(self.agent_name, note), choices
            )
        except discord.HTTPException as failure:
            log(self.agent_name, f"cannot deliver to {message.id}: {failure}")
            await self.give_up_on(message)
            return None
        self.ledger.finish(message.id)
        return first_message

    def earlier_messages_in(self, channel, newest_message_id: int) -> EarlierMessages:
        access_document = self.access_document_reader()
        granting_channel = channel_identifier_that_grants_access(
            access_document, channel
        )

        return EarlierMessages(
            str(channel.id),
            newest_message_id,
            earlier_messages_reader(
                channel,
                newest_message_id,
                self.user.id,
                lambda author_id: author_is_allowed_in_channel(
                    access_document, granting_channel, str(author_id)
                ),
                lambda note: log(self.agent_name, note),
            ),
        )

    def run_turn_on_harness(
        self,
        harness_name: str,
        one_shot_turn_command: str,
        prompt: str,
        channel_identifier: str,
        earlier_messages: EarlierMessages | None = None,
    ) -> ChannelTurnResult:
        def run(
            turn_prompt: str,
            daily_session_rotation: bool,
            earlier_messages: EarlierMessages | None = None,
        ) -> ChannelTurnResult:
            return run_one_turn(
                one_shot_turn_command,
                self.workspace_directory,
                self.conversation_directory(harness_name, channel_identifier),
                turn_prompt,
                daily_session_rotation,
                channel_identifier,
                self.sandbox,
                self.conversations.in_channel(channel_identifier).running_turn,
                fingerprint_of_the_agent_instructions(
                    self.launch_config_path, self.agent_name
                ),
                earlier_messages,
            )

        result = run(prompt, self.daily_session_rotation, earlier_messages)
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
        earlier_messages: EarlierMessages | None = None,
    ) -> ChannelTurnResult:
        result = self.run_turn_on_harness(
            active_harness_name,
            one_shot_turn_command,
            prompt,
            channel_identifier,
            earlier_messages,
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
                rescue_harness_name,
                rescue_command,
                prompt,
                channel_identifier,
                earlier_messages,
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
        self.note_message_for_moments(message)
        if not self.is_for_this_agent(message):
            if self.is_silenced_by_mute(message) and self.is_caught_up:
                self.ledger.advance_cursor(message.channel.id, message.id)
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

    def next_turn_command(self) -> tuple[str, str | None]:
        with self.harness_record_guard:
            harness_for_next_channel_turn(self.launch_config_path, self.agent_name)
        return resolve_active_one_shot_turn_command(self.launch_config_path)

    async def answer_moment(self, moment: Moment) -> None:
        channel_identifier = str(moment.channel_id)
        conversation = self.conversations.in_channel(channel_identifier)
        if conversation.lock.locked() and moment.kind != WHIM:
            log(self.agent_name, f"{moment.kind} skipped: {channel_identifier} is busy")
            return
        try:
            channel = await open_channel(self, moment.channel_id)
        except discord.HTTPException as failure:
            log(self.agent_name, f"{moment.kind} skipped: {failure}")
            return
        async with conversation.lock, self.conversations.reply_slots:
            active_harness_name, one_shot_turn_command = self.next_turn_command()
            if one_shot_turn_command is None:
                log(
                    self.agent_name, f"active harness {active_harness_name} has no turn"
                )
                return
            result = await asyncio.to_thread(
                self.run_turn_on_the_first_working_harness,
                active_harness_name,
                one_shot_turn_command,
                moment_envelope(moment),
                channel_identifier,
                self.earlier_messages_in(
                    channel, discord.utils.time_snowflake(discord.utils.utcnow())
                ),
            )
        if not result.succeeded or result.stopped:
            log(self.agent_name, f"{moment.kind} turn ended without an answer")
            return
        if result.discarded_reply_reason:
            log(
                self.agent_name,
                f"{moment.kind} discarded: {result.discarded_reply_reason}",
            )
            return
        if not result.reply or self.currently_muted():
            log(self.agent_name, f"{moment.kind} in {channel_identifier}: silence")
            return
        await self.deliver_moment_answer(channel, moment, result)

    async def deliver_moment_answer(
        self, channel, moment: Moment, result: ChannelTurnResult
    ) -> None:
        split = split_reply_into_text_and_attachments(
            result.reply, self.workspace_directory
        )
        for refused_path in split.refused_paths:
            log(self.agent_name, f"refused to attach {refused_path}")
        try:
            first_message = await send_reply(
                channel,
                split,
                lambda note: log(self.agent_name, note),
                choices=result.choices,
            )
        except discord.HTTPException as failure:
            log(self.agent_name, f"cannot deliver {moment.kind}: {failure}")
            return
        if first_message is not None:
            self.moment_engine.note_spoken(
                moment.guild_id, moment.channel_id, first_message.id
            )
        log(self.agent_name, f"{moment.kind} in {moment.channel_id}: spoke")

    async def answer_claimed_message(self, message: discord.Message) -> None:
        conversation = self.conversations.in_channel(str(message.channel.id))
        async with conversation.lock:
            if not self.is_woken_by(message):
                log(self.agent_name, f"message {message.id} left alone: no energy")
                self.ledger.finish(message.id)
                return
            was_direct_talk = self.is_direct_talk(message)
            async with message.channel.typing(), self.conversations.reply_slots:
                self.ledger.begin_turn(message.id)
                active_harness_name, one_shot_turn_command = self.next_turn_command()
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
                        self.earlier_messages_in(message.channel, message.id),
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
            first_message = await self.deliver_answer(
                message, result.reply, result.choices
            )
            self.note_answer_for_energy(message, was_direct_talk, first_message)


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
        "--bridge-options",
        help="JSON file naming the owner, the reach and the moments of this bridge.",
    )
    parser.add_argument(
        "--voice-options",
        help="JSON file of the agent's voice call settings. Without it the "
        "agent takes no part in voice calls.",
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
        options_the_application_can_serve(
            load_bridge_options(arguments.bridge_options),
            bot_token,
            lambda note: log(arguments.agent_name, note),
        ),
        arguments.voice_options,
    ).run(bot_token, log_handler=None)


if __name__ == "__main__":
    main()
