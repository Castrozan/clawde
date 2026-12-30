import re

SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|\n+")
URL = re.compile(r"https?://\S+|www\.\S+")
MARKDOWN_MARKS = re.compile(r"[*_`#>~|\[\]]+")
EMOJI = re.compile(
    "[\U0001f000-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff\ufe0f\u200d]"
)
SPACES = re.compile(r"\s+")
SILENCE_MARKER = "[silencio]"
MARKER_ALONE = re.compile(r"\[[^\[\]]*\]")
STAGE_DIRECTION = re.compile(r"\[[^\[\]]*\](?!\()")


def speakable(text: str) -> str:
    if is_silence(text):
        return SILENCE_MARKER
    without_directions = STAGE_DIRECTION.sub("", text)
    without_links = URL.sub("", without_directions)
    without_marks = MARKDOWN_MARKS.sub("", without_links)
    without_emoji = EMOJI.sub("", without_marks)
    return SPACES.sub(" ", without_emoji).strip()


def is_silence(text: str) -> bool:
    return MARKER_ALONE.fullmatch(text.strip()) is not None


class SentenceSplitter:
    def __init__(self):
        self.pending = ""

    def feed(self, piece: str) -> list[str]:
        self.pending += piece
        parts = SENTENCE_END.split(self.pending)
        self.pending = parts.pop()
        return [sentence for sentence in map(speakable, parts) if sentence]

    def finish(self) -> list[str]:
        rest, self.pending = speakable(self.pending), ""
        return [rest] if rest else []
