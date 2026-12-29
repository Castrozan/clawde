import asyncio
import contextlib
from collections.abc import AsyncIterator

import discord

SECONDS_BEFORE_PROGRESS = 15
SECONDS_BETWEEN_UPDATES = 5
STEP_DESCRIPTIONS = {
    "command": "Running a command",
    "files": "Working with files",
    "web": "Searching the web",
    "tool": "Using a tool",
}


def describe_progress(steps: list[str], seconds: int) -> str:
    if not steps:
        return f"-# Thinking ({seconds}s)"
    activity = STEP_DESCRIPTIONS.get(steps[-1], "Working")
    return f"-# {activity}, step {len(steps)} ({seconds}s)"


async def is_set_within(event: asyncio.Event, seconds: float) -> bool:
    try:
        await asyncio.wait_for(event.wait(), seconds)
    except TimeoutError:
        return False
    return True


async def keep_progress_posted(message, running_turn, ledger, finished) -> None:
    posted = None
    pause = SECONDS_BEFORE_PROGRESS
    while not await is_set_within(finished, pause):
        pause = SECONDS_BETWEEN_UPDATES
        seconds = running_turn.seconds_running()
        if seconds is None:
            continue
        description = describe_progress(running_turn.steps(), seconds)
        if posted is None:
            posted = await message.channel.send(description, silent=True)
            ledger.remember_progress(message.id, posted.id)
        else:
            await posted.edit(content=description)


async def remove_progress(channel, message_id: int, ledger, report) -> None:
    progress_id = ledger.progress_of(message_id)
    if progress_id is None:
        return
    try:
        await channel.get_partial_message(progress_id).delete()
    except discord.NotFound:
        pass
    except discord.HTTPException as failure:
        report(f"cannot remove the progress of {message_id}: {failure}")
        return
    ledger.forget_progress(message_id)


@contextlib.asynccontextmanager
async def progress_shown(message, running_turn, ledger, report) -> AsyncIterator[None]:
    finished = asyncio.Event()
    posting = asyncio.create_task(
        keep_progress_posted(message, running_turn, ledger, finished)
    )
    try:
        yield
    finally:
        finished.set()
        try:
            await posting
        except discord.HTTPException as failure:
            report(f"cannot show the progress of {message.id}: {failure}")
        await remove_progress(message.channel, message.id, ledger, report)
