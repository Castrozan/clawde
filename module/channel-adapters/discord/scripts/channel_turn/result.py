import json
from dataclasses import dataclass


@dataclass(frozen=True)
class ChannelTurnResult:
    reply: str = ""
    failure: str | None = None
    discarded_reply_reason: str | None = None
    timed_out: bool = False
    stopped: bool = False
    choices: tuple[str, ...] = ()

    @property
    def succeeded(self) -> bool:
        return self.failure is None


def completed_channel_turn(reply: str) -> ChannelTurnResult:
    if not reply.strip():
        return ChannelTurnResult()
    try:
        envelope = json.loads(reply)
    except ValueError:
        return ChannelTurnResult(discarded_reply_reason="reply is not a JSON envelope")
    if not isinstance(envelope, dict) or set(envelope) - {"buttons"} != {
        "action",
        "text",
    }:
        return ChannelTurnResult(discarded_reply_reason="invalid reply envelope fields")
    action, text = envelope["action"], envelope["text"]
    if not isinstance(action, str) or not isinstance(text, str):
        return ChannelTurnResult(discarded_reply_reason="invalid reply envelope types")
    buttons = envelope.get("buttons", [])
    if not isinstance(buttons, list) or not all(
        isinstance(button, str) for button in buttons
    ):
        return ChannelTurnResult(discarded_reply_reason="invalid reply buttons")
    if action == "silence" and text == "":
        return ChannelTurnResult()
    if action == "reply" and text.strip():
        return ChannelTurnResult(
            reply=text.strip(),
            choices=tuple(filter(None, map(str.strip, buttons))),
        )
    return ChannelTurnResult(discarded_reply_reason="invalid reply action or text")
