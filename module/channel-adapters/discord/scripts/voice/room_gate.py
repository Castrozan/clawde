from typing import Protocol

VOICE_QUIP_KIND = "voice_quip"
VOICE_LINE_MESSAGE_BASE = 1 << 62


class RoomGate(Protocol):
    def silenced_for(self, speaker_id: int) -> bool: ...

    def admits_an_unprompted_line(self, guild_id: int) -> bool: ...

    def note_named_answer(self, guild_id: int) -> None: ...

    def note_spoken(self, guild_id: int, channel_id: int, line_number: int) -> None: ...


class NoMomentsGate:
    def silenced_for(self, speaker_id: int) -> bool:
        return False

    def admits_an_unprompted_line(self, guild_id: int) -> bool:
        return False

    def note_named_answer(self, guild_id: int) -> None:
        return None

    def note_spoken(self, guild_id: int, channel_id: int, line_number: int) -> None:
        return None


class MomentsRoomGate:
    def __init__(self, engine, mute, energy, named_answer_gain: float):
        self.engine = engine
        self.mute = mute
        self.energy = energy
        self.named_answer_gain = named_answer_gain

    def silenced_for(self, speaker_id: int) -> bool:
        return self.mute.silences(speaker_id)

    def admits_an_unprompted_line(self, guild_id: int) -> bool:
        return self.engine.admits(VOICE_QUIP_KIND, guild_id)

    def note_named_answer(self, guild_id: int) -> None:
        self.energy.gain(guild_id, self.named_answer_gain)

    def note_spoken(self, guild_id: int, channel_id: int, line_number: int) -> None:
        self.engine.note_spoken(
            guild_id, channel_id, VOICE_LINE_MESSAGE_BASE + line_number
        )
