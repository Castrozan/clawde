from voice.answer_decision import HeardLine

REASON_SENTENCES = {
    "named": "You were named.",
    "follow_up": (
        "This came soon after your last line, without your name. If it continues "
        "your conversation, answer it; if it is for somebody else, answer exactly "
        "[silencio]."
    ),
    "alone": (
        "Only this person is in the call with you, so the line is for you. "
        "If they are plainly talking to somebody else, answer exactly [silencio]."
    ),
    "quip": (
        "Nobody has spoken for a few seconds. Say something short only if it fits; "
        "otherwise answer exactly [silencio]."
    ),
}
INTERRUPTED_BEFORE_SPEAKING = "You were interrupted before you said anything."


def cut_off_sentence(spoken: str) -> str:
    if not spoken:
        return INTERRUPTED_BEFORE_SPEAKING
    return f'You were cut off after saying: "{spoken}"'


def call_prompt(reason: str, pending: list[HeardLine], cut_off: str | None) -> str:
    lines = ["[voice call]"]
    if cut_off:
        lines.append(cut_off)
    if reason == "quip":
        earlier, latest = pending, None
    else:
        earlier, latest = pending[:-1], pending[-1] if pending else None
    if earlier:
        lines.append("Heard since your last turn:")
        lines.extend(f"{line.name}: {line.text}" for line in earlier)
    if latest is not None:
        lines.append(f"Latest, from {latest.name}: {latest.text}")
    lines.append(REASON_SENTENCES[reason])
    return "\n".join(lines)


SUMMARY_PROMPT = (
    "[voice call ended] Summarise the call in at most three short lines, in the "
    "language it was held in, for your own memory: what was talked about, what "
    "was promised, and the mood. Plain text only."
)

CANNOT_HEAR_PROMPT = (
    "[voice call] Your hearing has failed: nobody's speech cannot be transcribed "
    "right now. Say so once, in one short sentence in your own voice, to be "
    "written in the call's text chat. Do not claim to have heard anything."
)
