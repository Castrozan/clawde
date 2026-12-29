from typing import Protocol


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
    def __init__(self, mute, engine, named_answer_gain: float):
        self.mute = mute
        self.engine = engine
        self.named_answer_gain = named_answer_gain

    def silenced_for(self, speaker_id: int) -> bool:
        return self.mute is not None and self.mute.silences(speaker_id)

    def admits_an_unprompted_line(self, guild_id: int) -> bool:
        if self.engine is None or self.mute is None or self.mute.is_muted():
            return False
        return self.engine.energy.allows_a_moment(guild_id)

    def note_named_answer(self, guild_id: int) -> None:
        if self.engine is not None:
            self.engine.energy.gain(guild_id, self.named_answer_gain)

    def note_spoken(self, guild_id: int, channel_id: int, line_number: int) -> None:
        if self.engine is not None:
            energy = self.engine.options.moments.energy
            self.engine.energy.spend(guild_id, energy.speak_cost)
