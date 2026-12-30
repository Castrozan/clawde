import asyncio
from collections.abc import Callable

import discord
from channel_message.polls import describe_polls

EARLIER_MESSAGE_LIMIT = 15
EARLIER_MESSAGE_CHARACTER_LIMIT = 500
HISTORY_TIMEOUT_SECONDS = 5


def describe_earlier_message(message, own_user_id: int) -> dict:
    described = {
        "message_id": str(message.id),
        "at": message.created_at.isoformat(timespec="seconds"),
        "user_id": str(message.author.id),
        "name": message.author.display_name,
        "content": message.content[:EARLIER_MESSAGE_CHARACTER_LIMIT],
    }
    if message.author.id == own_user_id:
        described["you"] = True
    if message.attachments:
        described["attachments"] = [file.filename for file in message.attachments]
    if polls := describe_polls(message):
        described["polls"] = polls
    return described


async def read_earlier_messages(
    channel,
    seen_message_id: int | None,
    newest_message_id: int,
    own_user_id: int,
    may_read_author: Callable[[int], bool],
) -> list[dict]:
    newest_first = [
        message
        async for message in channel.history(
            limit=EARLIER_MESSAGE_LIMIT, before=discord.Object(newest_message_id)
        )
    ]
    return [
        describe_earlier_message(message, own_user_id)
        for message in reversed(newest_first)
        if (seen_message_id is None and message.author.id == own_user_id)
        or (
            (seen_message_id is None or message.id > seen_message_id)
            and message.author.id != own_user_id
            and may_read_author(message.author.id)
        )
    ]


def earlier_messages_reader(
    channel,
    newest_message_id: int,
    own_user_id: int,
    may_read_author: Callable[[int], bool],
    report: Callable[[str], None],
) -> Callable[[int | None], list[dict]]:
    loop = asyncio.get_running_loop()

    def read_since(seen_message_id: int | None) -> list[dict]:
        reading = asyncio.run_coroutine_threadsafe(
            read_earlier_messages(
                channel,
                seen_message_id,
                newest_message_id,
                own_user_id,
                may_read_author,
            ),
            loop,
        )
        try:
            return reading.result(HISTORY_TIMEOUT_SECONDS)
        except (discord.HTTPException, TimeoutError) as failure:
            reading.cancel()
            report(f"cannot read earlier messages: {failure!r}")
            return []

    return read_since
