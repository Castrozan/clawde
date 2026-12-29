def channels_in_reach(client, reach) -> list:
    channels = {}
    if reach.all_channels:
        for guild in client.guilds:
            visible = [
                *guild.text_channels,
                *guild.voice_channels,
                *guild.stage_channels,
                *guild.threads,
            ]
            for channel in visible:
                permissions = channel.permissions_for(guild.me)
                if permissions.view_channel and permissions.read_message_history:
                    channels[channel.id] = channel
    if reach.direct_messages:
        for channel in client.private_channels:
            channels[channel.id] = channel
    return list(channels.values())
