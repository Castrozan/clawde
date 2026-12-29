from dataclasses import dataclass, field

from hub.hub_errors import HubError

COMMON_OPTIONS = ("--bot", "--host")
VERB_OPTIONS = {
    "seats": (),
    "take": ("--answer", "--name", "--hear", "--events"),
    "free": (),
    "give": ("--answer",),
    "reply": ("--file", "--choice"),
    "say": ("--file", "--choice"),
    "react": (),
    "call": (),
    "mute": (),
    "relay": (),
    "voice": (),
}
TEXT_VERBS = ("reply", "say", "voice")
MINIMUM_WORDS = {
    "seats": 0,
    "take": 1,
    "free": 1,
    "give": 2,
    "reply": 1,
    "say": 1,
    "react": 2,
    "call": 2,
    "mute": 0,
    "relay": 0,
    "voice": 1,
}
USAGE = """usage: discord [--bot BOT] [--host HOST] VERB ...
  seats
  take BOT [--answer me|everyone|IDS] [--name NAME] [--hear mentions|all]
       [--events voice,reactions,members,scheduled]
  free BOT
  give BOT SESSION [--answer me|everyone|IDS]
  reply ID TEXT... [--file PATH]... [--choice LABEL]...
  say CHANNEL TEXT... [--file PATH]... [--choice LABEL]...
  react ID EMOJI
  call METHOD PATH [JSON]
  mute [on|off]
  voice join CHANNEL | leave | say TEXT... | play FILE | status"""


@dataclass
class ParsedCommand:
    verb: str
    words: list[str]
    options: dict[str, list[str]] = field(default_factory=dict)

    def option(self, name: str) -> str | None:
        values = self.options.get(name)
        return values[-1] if values else None

    def option_values(self, name: str) -> list[str]:
        return self.options.get(name, [])


def parse_command(tokens: list[str]) -> ParsedCommand:
    leading_options, remaining = take_leading_options(tokens)
    if not remaining:
        raise HubError(USAGE)
    verb = remaining[0]
    if verb not in VERB_OPTIONS:
        raise HubError(f"unknown verb {verb!r}\n{USAGE}")
    known = COMMON_OPTIONS + VERB_OPTIONS[verb]
    words, options = separate_options(remaining[1:], known, verb in TEXT_VERBS)
    for name, values in leading_options.items():
        options.setdefault(name, []).extend(values)
    if len(words) < MINIMUM_WORDS[verb]:
        raise HubError(f"too few arguments for {verb}\n{USAGE}")
    return ParsedCommand(verb, words, options)


def take_leading_options(tokens: list[str]) -> tuple[dict, list[str]]:
    options: dict[str, list[str]] = {}
    position = 0
    while position < len(tokens) and tokens[position] in COMMON_OPTIONS:
        if position + 1 >= len(tokens):
            raise HubError(f"{tokens[position]} needs a value")
        options.setdefault(tokens[position], []).append(tokens[position + 1])
        position += 2
    return options, tokens[position:]


def separate_options(
    tokens: list[str], known: tuple[str, ...], unknown_dashes_are_text: bool
) -> tuple[list[str], dict[str, list[str]]]:
    words: list[str] = []
    options: dict[str, list[str]] = {}
    position = 0
    while position < len(tokens):
        token = tokens[position]
        name, equals, inline_value = token.partition("=")
        if token == "--":
            words.extend(tokens[position + 1 :])
            break
        if token in known:
            if position + 1 >= len(tokens):
                raise HubError(f"{token} needs a value")
            options.setdefault(token, []).append(tokens[position + 1])
            position += 2
            continue
        if equals and name in known:
            options.setdefault(name, []).append(inline_value)
        elif token.startswith("--") and len(token) > 2 and not unknown_dashes_are_text:
            raise HubError(f"unknown option {token}\n{USAGE}")
        else:
            words.append(token)
        position += 1
    return words, options


def join_text(words: list[str]) -> str:
    return " ".join(words)
