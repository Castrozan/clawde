from channel_message.inbound_context import prompt_with_discord_message_context
from channel_message.inbound_media import prompt_for_message_with_media
from hub.hub_log import log


def mentions_bot(message, bot_user_id: int) -> bool:
    return any(mentioned.id == bot_user_id for mentioned in message.mentions)


async def build_message_body(
    message, bot_name: str, bot_user_id: int, state_directory: str
) -> str:
    content = await prompt_for_message_with_media(
        message, state_directory, lambda note: log(f"{bot_name} {note}")
    )
    return prompt_with_discord_message_context(
        message, content, mentions_bot(message, bot_user_id)
    )
