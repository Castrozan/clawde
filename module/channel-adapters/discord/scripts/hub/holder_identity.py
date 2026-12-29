from dataclasses import asdict, dataclass

from hub.hub_errors import HubError

PANE_HARNESSES = ("claude", "codex")
OPENCODE_HARNESS = "opencode"
OPENCODE_SESSION_PREFIX = "ses_"
POSITION_ENVIRONMENT_VARIABLES = ("REX_BLOCK", "HERDR_PANE_ID")
OPENCODE_ENVIRONMENT_VARIABLE = "OPENCODE_SESSION_ID"


@dataclass(frozen=True)
class Holder:
    harness: str
    session: str
    pane: str
    machine: str
    name: str

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(document: dict) -> "Holder":
        try:
            return Holder(
                harness=str(document["harness"]),
                session=str(document["session"]),
                pane=str(document["pane"]),
                machine=str(document["machine"]),
                name=str(document["name"]),
            )
        except (KeyError, TypeError) as failure:
            raise HubError("holder is incomplete") from failure

    def label(self) -> str:
        return f"{self.name}@{self.machine}"

    def key(self) -> tuple:
        return (self.machine, self.harness, self.pane or self.session)


def opencode_holder(session: str, machine: str) -> Holder:
    return Holder(OPENCODE_HARNESS, session, "", machine, session)


def holder_from_listing(entry: dict, machine: str) -> Holder:
    return Holder(
        harness=entry["harness"],
        session=str(entry.get("sessionId", "")),
        pane=entry["paneId"],
        machine=machine,
        name=entry["name"],
    )


def deliverable_listing_entries(sessions: list[dict]) -> list[dict]:
    return [
        entry
        for entry in sessions
        if entry.get("harness") in PANE_HARNESSES and entry.get("paneId")
    ]


def resolve_calling_holder(
    environment: dict, sessions: list[dict], machine: str
) -> Holder:
    opencode_session = environment.get(OPENCODE_ENVIRONMENT_VARIABLE)
    if opencode_session:
        return opencode_holder(opencode_session, machine)
    own_positions = [
        environment[name]
        for name in POSITION_ENVIRONMENT_VARIABLES
        if environment.get(name)
    ]
    for entry in deliverable_listing_entries(sessions):
        if entry["paneId"] in own_positions:
            return holder_from_listing(entry, machine)
    raise HubError(
        "this session is not in a2a list and is not OpenCode, so it cannot hold a bot"
    )


def resolve_session_reference(
    reference: str, sessions: list[dict], machine: str
) -> Holder:
    if reference.startswith(OPENCODE_SESSION_PREFIX):
        return opencode_holder(reference, machine)
    matches = [
        entry
        for entry in deliverable_listing_entries(sessions)
        if reference in (entry["name"], entry["paneId"], entry.get("sessionId"))
    ]
    if len(matches) != 1:
        raise HubError(f"{len(matches)} sessions match {reference!r}")
    return holder_from_listing(matches[0], machine)
