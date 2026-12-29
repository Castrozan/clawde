import asyncio

import discord

from hub.channel_visibility import channels_visible_to_bot
from hub.discord_actions import DiscordActions
from hub.event_reports import (
    member_report,
    member_update_report,
    reaction_report,
    scheduled_report,
    voice_report,
)
from hub.hub_log import log
from missed_messages import missed_in_channels
from reply_choices import (
    chosen_label,
    message_choosing,
    offered_choices,
    view_offering,
)

TOKEN_POLL_SECONDS = 5


async def read_token_when_present(token_file: str) -> str:
    while True:
        try:
            with open(token_file) as handle:
                token = handle.read().strip()
        except OSError:
            token = ""
        if token:
            return token
        await asyncio.sleep(TOKEN_POLL_SECONDS)


class BotConnection(DiscordActions, discord.Client):
    def __init__(self, bot_name: str, state_directory: str, intake, events):
        super().__init__(
            intents=discord.Intents.all(),
            allowed_mentions=discord.AllowedMentions.all(),
        )
        self.bot_name = bot_name
        self.state_directory = state_directory
        self.intake = intake
        self.events = events
        self.catching_up = asyncio.Lock()

    async def on_ready(self) -> None:
        log(f"{self.bot_name} connected as {self.user.id}")
        await self.catch_up_missed_messages()

    async def on_resumed(self) -> None:
        await self.catch_up_missed_messages()

    async def catch_up_missed_messages(self) -> None:
        if self.intake.store.seat_of(self.bot_name) is None:
            return

        def report(note: str) -> None:
            log(f"{self.bot_name} {note}")

        async with self.catching_up:
            channels = await channels_visible_to_bot(self, self.intake.owner_id, report)
            missed = await missed_in_channels(
                channels, self.intake.ledgers[self.bot_name], report
            )
            if missed:
                log(f"{self.bot_name} catching up on {len(missed)} missed messages")
            for message in missed:
                await self.intake.on_message(self.bot_name, self.user.id, message)

    async def on_message(self, message) -> None:
        await self.intake.on_message(self.bot_name, self.user.id, message)

    async def on_interaction(self, interaction) -> None:
        label = chosen_label(interaction)
        if label is None:
            return
        choice = message_choosing(interaction, label, self.user)
        labels = [offered for _, offered in offered_choices(interaction.message)]
        await interaction.response.edit_message(view=view_offering(labels, label))
        await self.intake.on_message(self.bot_name, self.user.id, choice)

    async def report_event(self, report) -> None:
        await self.events.on_event(self.bot_name, self.user.id, report)

    async def on_voice_state_update(self, member, before, after) -> None:
        await self.report_event(voice_report(member, before, after))

    async def report_reaction(self, payload, added: bool) -> None:
        channel = self.get_channel(payload.channel_id)
        member = getattr(payload, "member", None)
        await self.report_event(
            reaction_report(
                payload,
                added,
                str(member) if member else f"user {payload.user_id}",
                bool(member and member.bot),
                getattr(channel, "name", None) or str(payload.channel_id),
            )
        )

    async def on_raw_reaction_add(self, payload) -> None:
        await self.report_reaction(payload, True)

    async def on_raw_reaction_remove(self, payload) -> None:
        await self.report_reaction(payload, False)

    async def on_member_join(self, member) -> None:
        await self.report_event(member_report("joined", member))

    async def on_member_remove(self, member) -> None:
        await self.report_event(member_report("left", member))

    async def on_member_update(self, before, after) -> None:
        await self.report_event(member_update_report(before, after))

    async def on_scheduled_event_create(self, event) -> None:
        await self.report_event(scheduled_report("created", event))

    async def on_scheduled_event_update(self, before, after) -> None:
        await self.report_event(scheduled_report("updated", after))

    async def on_scheduled_event_delete(self, event) -> None:
        await self.report_event(scheduled_report("deleted", event))

    async def on_scheduled_event_user_add(self, event, user) -> None:
        await self.report_event(scheduled_report("joined", event, user))

    async def on_scheduled_event_user_remove(self, event, user) -> None:
        await self.report_event(scheduled_report("left", event, user))
