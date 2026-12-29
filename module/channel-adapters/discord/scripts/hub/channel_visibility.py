import discord


async def channels_visible_to_bot(client, owner_id: int, report) -> list:
    channels = {}
    for guild in client.guilds:
        for channel in guild.text_channels:
            permissions = channel.permissions_for(guild.me)
            if permissions.view_channel and permissions.read_message_history:
                channels[channel.id] = channel
    for channel in client.private_channels:
        channels[channel.id] = channel
    try:
        owner = await client.fetch_user(owner_id)
        owner_channel = owner.dm_channel or await owner.create_dm()
        channels[owner_channel.id] = owner_channel
    except discord.HTTPException as failure:
        report(f"cannot reach the owner's direct messages: {failure}")
    return list(channels.values())
