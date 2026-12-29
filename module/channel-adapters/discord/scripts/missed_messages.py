import datetime

import discord
from channel_access import allowed_channel_identifiers, direct_messages_are_disabled
from moments.bridge_options import Reach
from moments.reach_channels import channels_in_reach

CATCH_UP_WINDOW = datetime.timedelta(hours=12)
CATCH_UP_LIMIT_PER_CHANNEL = 20
CATCH_UP_LIMIT = 30


async def open_channel(client, channel_identifier: int):
    return client.get_channel(channel_identifier) or await client.fetch_channel(
        channel_identifier
    )


async def channels_to_catch_up(
    client, access_document: dict, report, reach: Reach = Reach()
) -> list:
    channels = channels_in_reach(client, reach)
    known = {channel.id for channel in channels}
    for channel_identifier in sorted(allowed_channel_identifiers(access_document)):
        if int(channel_identifier) in known:
            continue
        try:
            channels.append(await open_channel(client, int(channel_identifier)))
        except (discord.HTTPException, ValueError) as failure:
            report(f"cannot catch up on channel {channel_identifier}: {failure}")
    if direct_messages_are_disabled(access_document):
        return channels
    for author_identifier in access_document.get("allowFrom") or []:
        try:
            author = await client.fetch_user(int(author_identifier))
            channels.append(author.dm_channel or await author.create_dm())
        except (discord.HTTPException, ValueError) as failure:
            report(f"cannot catch up on direct messages: {failure}")
    return channels


async def messages_missed_in(channel, ledger) -> list:
    cursor = ledger.cursor(channel.id)
    newest_message_identifier = getattr(channel, "last_message_id", None)
    if cursor is None:
        ledger.advance_cursor(channel.id, newest_message_identifier or 0)
        return []
    if newest_message_identifier is not None and newest_message_identifier <= cursor:
        return []
    oldest_allowed = discord.utils.utcnow() - CATCH_UP_WINDOW
    return [
        message
        async for message in channel.history(limit=CATCH_UP_LIMIT_PER_CHANNEL)
        if message.id > cursor and message.created_at >= oldest_allowed
    ]


async def missed_in_channels(channels: list, ledger, report) -> list:
    missed = []
    for channel in channels:
        try:
            missed += await messages_missed_in(channel, ledger)
        except discord.HTTPException as failure:
            report(f"cannot read what was missed in {channel.id}: {failure}")
    missed.sort(key=lambda message: message.id)
    if len(missed) > CATCH_UP_LIMIT:
        report(f"skipped {len(missed) - CATCH_UP_LIMIT} older missed messages")
    return missed[-CATCH_UP_LIMIT:]


async def missed_messages(
    client, access_document: dict, ledger, report, reach: Reach = Reach()
) -> list:
    channels = await channels_to_catch_up(client, access_document, report, reach)
    return await missed_in_channels(channels, ledger, report)
