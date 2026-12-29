import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Person:
    user_id: int
    name: str


@dataclass(frozen=True)
class Moment:
    kind: str
    guild_id: int
    guild_name: str
    channel_id: int
    channel_name: str
    people: tuple[Person, ...]
    detail: str
    ids: tuple[tuple[str, int], ...] = ()


def moment_envelope(moment: Moment) -> str:
    return json.dumps(
        {
            "source": "moment",
            "kind": moment.kind,
            "chat_id": str(moment.channel_id),
            "channel_name": moment.channel_name,
            "guild_id": str(moment.guild_id),
            "guild_name": moment.guild_name,
            "people": [
                {"user_id": str(person.user_id), "name": person.name}
                for person in moment.people
            ],
            **{name: str(value) for name, value in moment.ids},
            "is_dm": False,
            "is_bot_mentioned": False,
            "content": moment.detail,
        },
        ensure_ascii=False,
    )
