import asyncio
import os
import shutil
import tempfile

import discord
from discord.http import Route

from channel_message.outbound_reply import ReplyAttachmentSplit, send_reply
from hub.discord_route import split_request_path
from hub.hub_errors import HubError
from hub.hub_log import log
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


class ReferencingChannel:
    def __init__(self, channel, reference):
        self.channel = channel
        self.reference = reference
        self.referenced = False

    async def send(self, content=None, **options):
        if not self.referenced:
            self.referenced = True
            options["reference"] = self.reference
        return await self.channel.send(content, **options)


class BotConnection(discord.Client):
    def __init__(self, bot_name: str, state_directory: str, intake):
        super().__init__(
            intents=discord.Intents.all(),
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=True
            ),
        )
        self.bot_name = bot_name
        self.state_directory = state_directory
        self.intake = intake

    async def on_ready(self) -> None:
        log(f"{self.bot_name} connected as {self.user.id}")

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

    def guild_ids(self) -> list[int]:
        return [guild.id for guild in self.guilds]

    async def call(self, method: str, path: str, body):
        route = split_request_path(path)
        options = {}
        if body is not None:
            options["json"] = body
        if route.query:
            options["params"] = route.query
        try:
            return await self.http.request(
                Route(method, route.template, **route.parameters), **options
            )
        except discord.HTTPException as failure:
            raise HubError(
                f"discord answered {failure.status}: {failure.text}",
                {
                    "status": failure.status,
                    "code": failure.code,
                    "message": failure.text,
                },
            ) from failure

    async def send(
        self, channel_id: int, text: str, files: list, choices: list, reply_to
    ) -> list[str]:
        try:
            channel = await self.fetch_channel(channel_id)
        except discord.HTTPException as failure:
            raise HubError(
                f"channel {channel_id} not reachable: {failure.text}"
            ) from failure
        if reply_to is not None:
            channel = ReferencingChannel(
                channel,
                discord.MessageReference(
                    message_id=reply_to, channel_id=channel_id, fail_if_not_exists=False
                ),
            )
        notes = []
        upload_directory = tempfile.mkdtemp(
            prefix="outgoing-", dir=self.state_directory
        )
        try:
            paths = []
            for position, (name, data) in enumerate(files):
                path = os.path.join(
                    upload_directory, f"{position}-{os.path.basename(name)}"
                )
                with open(path, "wb") as handle:
                    handle.write(data)
                paths.append(path)
            await send_reply(
                channel,
                ReplyAttachmentSplit(text, paths, []),
                notes.append,
                choices=choices,
            )
        finally:
            shutil.rmtree(upload_directory, ignore_errors=True)
        return notes

    async def react(self, channel_id: int, message_id: int, emoji: str) -> None:
        channel = await self.fetch_channel(channel_id)
        try:
            await channel.get_partial_message(message_id).add_reaction(emoji)
        except discord.HTTPException as failure:
            raise HubError(f"reaction refused: {failure.text}") from failure
