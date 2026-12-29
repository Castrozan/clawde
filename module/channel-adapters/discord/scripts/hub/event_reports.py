from dataclasses import dataclass

NO_CHANNEL_NAME = "(server-wide)"


@dataclass(frozen=True)
class EventReport:
    kind: str
    what: str
    actor_id: int
    actor_name: str
    actor_is_bot: bool
    channel_id: int
    channel_name: str
    guild_id: int | None
    extra_ids: tuple[tuple[str, int], ...] = ()

    def describe(self) -> str:
        identifiers = [f"user {self.actor_id}", f"channel {self.channel_id}"]
        identifiers.append(f"guild {self.guild_id}")
        identifiers += [f"{name} {value}" for name, value in self.extra_ids]
        return "\n".join(
            [
                f"event: {self.kind}",
                f"what: {self.what}",
                f"who: {self.actor_name}",
                "ids: " + ", ".join(identifiers),
            ]
        )


def channel_parts(channel) -> tuple[int, str]:
    if channel is None:
        return 0, NO_CHANNEL_NAME
    return channel.id, getattr(channel, "name", None) or str(channel.id)


def guild_identifier(subject) -> int | None:
    guild = getattr(subject, "guild", None)
    return guild.id if guild is not None else None


def voice_report(member, before, after) -> EventReport | None:
    before_id, _ = channel_parts(before.channel)
    after_id, _ = channel_parts(after.channel)
    if before_id == after_id:
        return None
    channel_id, channel_name = channel_parts(after.channel or before.channel)
    if before.channel is None:
        what = f"joined voice channel {channel_name}"
    elif after.channel is None:
        what = f"left voice channel {channel_name}"
    else:
        what = f"moved from voice channel {before.channel.name} to {channel_name}"
    return EventReport(
        "voice",
        what,
        member.id,
        str(member),
        member.bot,
        channel_id,
        channel_name,
        guild_identifier(member),
    )


def reaction_report(
    payload, added: bool, actor_name: str, actor_is_bot: bool, channel_name: str
) -> EventReport:
    verb = "added" if added else "removed"
    return EventReport(
        "reactions",
        f"{verb} reaction {payload.emoji} on message {payload.message_id}",
        payload.user_id,
        actor_name,
        actor_is_bot,
        payload.channel_id,
        channel_name,
        payload.guild_id,
        (("message", payload.message_id),),
    )


def member_report(action: str, member) -> EventReport:
    return EventReport(
        "members",
        f"{action} the server",
        member.id,
        str(member),
        member.bot,
        0,
        NO_CHANNEL_NAME,
        guild_identifier(member),
    )


def member_update_report(before, after) -> EventReport | None:
    changes = []
    if before.nick != after.nick:
        changes.append(f"nickname {before.nick!r} to {after.nick!r}")
    before_roles = {role.id for role in before.roles}
    after_roles = {role.id for role in after.roles}
    if before_roles != after_roles:
        gained = sorted(after_roles - before_roles)
        lost = sorted(before_roles - after_roles)
        changes.append(f"roles gained {gained} lost {lost}")
    if not changes:
        return None
    return EventReport(
        "members",
        "changed: " + "; ".join(changes),
        after.id,
        str(after),
        after.bot,
        0,
        NO_CHANNEL_NAME,
        guild_identifier(after),
    )


def scheduled_report(action: str, event, person=None) -> EventReport:
    channel_id, channel_name = channel_parts(getattr(event, "channel", None))
    if person is not None:
        actor_id, actor_name, actor_is_bot = person.id, str(person), person.bot
    else:
        actor_id = event.creator_id or 0
        actor_name = str(event.creator) if event.creator else f"user {actor_id}"
        actor_is_bot = bool(getattr(event.creator, "bot", False))
    return EventReport(
        "scheduled",
        f"{action} scheduled event {event.name!r}",
        actor_id,
        actor_name,
        actor_is_bot,
        channel_id,
        channel_name,
        guild_identifier(event),
        (("scheduled event", event.id),),
    )
