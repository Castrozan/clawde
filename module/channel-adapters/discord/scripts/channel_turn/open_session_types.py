from dataclasses import dataclass


class OpenSessionFailure(Exception):
    pass


class OpenSessionDisabled(OpenSessionFailure):
    pass


@dataclass(frozen=True)
class OpenThreadSpecification:
    developer_instructions: str
    model: str
    working_directory: str


@dataclass(frozen=True)
class OpenTurnResult:
    text: str
    status: str

    @property
    def interrupted(self) -> bool:
        return self.status == "interrupted"

    @property
    def succeeded(self) -> bool:
        return self.status == "completed"
