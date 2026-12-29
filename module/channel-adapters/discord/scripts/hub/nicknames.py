from hub.hub_errors import HubError


async def apply_nickname(connection, nickname: str) -> tuple[dict, list[str]]:
    previous = {}
    refusals = []
    for guild_id in connection.guild_ids():
        try:
            member = await connection.call(
                "GET", f"/guilds/{guild_id}/members/{connection.user.id}", None
            )
            await connection.call(
                "PATCH", f"/guilds/{guild_id}/members/@me", {"nick": nickname}
            )
        except HubError as refusal:
            refusals.append(f"guild {guild_id}: {refusal}")
            continue
        previous[str(guild_id)] = member.get("nick")
    return previous, refusals


async def restore_nicknames(connection, previous: dict) -> list[str]:
    refusals = []
    for guild_id, nickname in previous.items():
        try:
            await connection.call(
                "PATCH", f"/guilds/{guild_id}/members/@me", {"nick": nickname}
            )
        except HubError as refusal:
            refusals.append(f"guild {guild_id}: {refusal}")
    return refusals
