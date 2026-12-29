import re

from hub.hub_errors import HubError

ANSWER_ME = "me"
ANSWER_EVERYONE = "everyone"


def normalize_answer(text: str) -> str:
    stripped = text.strip().lower()
    if stripped in (ANSWER_ME, ANSWER_EVERYONE):
        return stripped
    identifiers = [part for part in re.split(r"[,\s]+", stripped) if part]
    if not identifiers or not all(part.isdigit() for part in identifiers):
        raise HubError("answer must be me, everyone or a list of Discord ids")
    return ",".join(identifiers)


def audience_allows(answer: str, owner_id: int, author_id: int) -> bool:
    if answer == ANSWER_EVERYONE:
        return True
    if answer == ANSWER_ME:
        return author_id == owner_id
    return str(author_id) in answer.split(",")
