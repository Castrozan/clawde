from types import SimpleNamespace
from voice.answer_decision import (
    DecisionOptions,
    HeardLine,
    RoomMemory,
    decide_on_line,
    decide_on_quiet,
    says_a_name,
    trails_off,
)
from voice.room_gate import MomentsRoomGate, NoMomentsGate

OPTIONS = DecisionOptions(
    names=("Monster", "Monstro"),
    follow_up_seconds=8,
    short_words=6,
    crowd_people=3,
    crowd_window_seconds=4,
    quiet_seconds=2.5,
    minimum_people=2,
)
OWNER = 1
FRIEND = 2
OTHER = 3
THIRD = 4
FOURTH = 5


class GateStub:
    def __init__(self, muted=False, admits=True):
        self.muted = muted
        self.admits = admits
        self.gains = []
        self.spoken = []

    def silenced_for(self, speaker_id):
        return self.muted and speaker_id != OWNER

    def admits_an_unprompted_line(self, guild_id):
        return self.admits

    def note_named_answer(self, guild_id):
        self.gains.append(guild_id)

    def note_spoken(self, guild_id, channel_id, line_number):
        self.spoken.append((guild_id, channel_id, line_number))


def line(speaker, text, at):
    return HeardLine(speaker, f"person-{speaker}", text, at)


def hear_and_decide(gate, memory, heard, people_present=2):
    memory.hear(heard)
    return decide_on_line(OPTIONS, gate, memory, heard, people_present)


def test_a_sentence_with_her_name_is_answered():
    decision = hear_and_decide(
        GateStub(), RoomMemory(), line(FRIEND, "ei Monstro, vem cá", 10)
    )
    assert (decision.answer, decision.reason) == (True, "named")


def test_a_name_is_found_without_accents_or_case():
    assert says_a_name("MONSTER, escuta", OPTIONS.names)
    assert says_a_name("o monstro, né?", OPTIONS.names)


def test_a_name_inside_another_word_is_not_her_name():
    assert not says_a_name("monstruoso demais", OPTIONS.names)
    assert not says_a_name("monsters inc", OPTIONS.names)


def test_every_line_is_answered_when_one_person_is_alone_with_her():
    text = "então ontem eu fui lá no mercado e encontrei um velho amigo"

    decision = hear_and_decide(GateStub(), RoomMemory(), line(FRIEND, text, 10), 1)

    assert (decision.answer, decision.reason) == (True, "alone")


def test_a_muted_person_alone_with_her_gets_no_answer():
    decision = hear_and_decide(
        GateStub(muted=True), RoomMemory(), line(FRIEND, "e aí", 10), 1
    )

    assert not decision.answer


def test_an_unknown_number_of_people_does_not_count_as_alone():
    decision = hear_and_decide(GateStub(), RoomMemory(), line(FRIEND, "e aí", 10), None)

    assert not decision.answer


def test_talk_between_others_gets_no_answer():
    memory = RoomMemory()
    gate = GateStub()
    first = hear_and_decide(gate, memory, line(FRIEND, "viu o jogo ontem", 10))
    second = hear_and_decide(gate, memory, line(OTHER, "vi sim, foi bom", 12))
    assert not first.answer
    assert not second.answer


def test_a_short_reply_from_the_person_she_answered_gets_a_follow_up():
    memory = RoomMemory()
    memory.answered(FRIEND, 20)
    decision = hear_and_decide(GateStub(), memory, line(FRIEND, "sério mesmo", 24))
    assert (decision.answer, decision.reason) == (True, "follow_up")


def test_any_line_from_the_person_she_answered_follows_up():
    memory = RoomMemory()
    memory.answered(FRIEND, 20)
    text = "então ontem eu fui lá no mercado e encontrei um velho amigo"
    decision = hear_and_decide(GateStub(), memory, line(FRIEND, text, 24))
    assert (decision.answer, decision.reason) == (True, "follow_up")


def test_someone_else_joins_with_a_short_line_or_a_question():
    long_line = "então ontem eu fui lá no mercado e encontrei um velho amigo"
    for text, answered in (
        ("é isso", True),
        (f"{long_line}, acredita?", True),
        (long_line, False),
    ):
        memory = RoomMemory()
        memory.answered(FRIEND, 20)
        decision = hear_and_decide(GateStub(), memory, line(OTHER, text, 24))
        assert decision.answer is answered


def test_a_line_that_trails_off_is_unfinished():
    for text in ("Monster, eu acho que", "eu fui lá e...", "olha,", "É pra."):
        assert trails_off(text)
    for text in ("Tudo bem?", "Por que?", "Me conta uma piada", "É.", ""):
        assert not trails_off(text)


def test_a_follow_up_after_the_window_is_not_answered():
    memory = RoomMemory()
    memory.answered(FRIEND, 20)
    assert not hear_and_decide(GateStub(), memory, line(FRIEND, "é isso", 29)).answer


def test_three_people_talking_at_once_keep_her_quiet_unless_named():
    memory = RoomMemory()
    gate = GateStub()
    memory.answered(FRIEND, 10)
    hear_and_decide(gate, memory, line(OTHER, "hahaha", 12))
    hear_and_decide(gate, memory, line(THIRD, "olha isso", 12.5))
    crowded = hear_and_decide(gate, memory, line(FOURTH, "pois é", 13))
    named = hear_and_decide(gate, memory, line(FOURTH, "monstro, e você?", 13.5))
    assert (crowded.answer, crowded.reason) == (False, "crowded")
    assert named.answer


def test_a_muted_room_stays_silent_even_when_named():
    decision = hear_and_decide(
        GateStub(muted=True), RoomMemory(), line(FRIEND, "monstro, fala", 10)
    )
    assert (decision.answer, decision.reason) == (False, "muted")


def test_the_owner_is_answered_while_muted():
    decision = hear_and_decide(
        GateStub(muted=True), RoomMemory(), line(OWNER, "monstro, fala", 10)
    )
    assert decision.answer


def memory_with_a_chat(at):
    memory = RoomMemory()
    memory.hear(line(FRIEND, "e aí", at))
    memory.hear(line(OTHER, "tudo bem", at + 1))
    return memory


def test_a_quiet_room_with_people_and_energy_allows_a_quip():
    decision = decide_on_quiet(OPTIONS, GateStub(), memory_with_a_chat(10), 5, 3, 14)
    assert (decision.answer, decision.reason) == (True, "quip")


def test_a_room_that_is_still_talking_gets_no_quip():
    decision = decide_on_quiet(OPTIONS, GateStub(), memory_with_a_chat(10), 5, 3, 12)
    assert not decision.answer


def test_a_quip_needs_two_people_in_the_call():
    decision = decide_on_quiet(OPTIONS, GateStub(), memory_with_a_chat(10), 5, 1, 20)
    assert (decision.answer, decision.reason) == (False, "too_few_people")


def test_a_quip_needs_energy_and_no_mute():
    decision = decide_on_quiet(
        OPTIONS, GateStub(admits=False), memory_with_a_chat(10), 5, 3, 20
    )
    assert (decision.answer, decision.reason) == (False, "no_energy_or_muted")


def test_one_quiet_stretch_is_considered_only_once():
    memory = memory_with_a_chat(10)
    gate = GateStub(admits=False)
    decide_on_quiet(OPTIONS, gate, memory, 5, 3, 20)
    gate.admits = True
    again = decide_on_quiet(OPTIONS, gate, memory, 5, 3, 25)
    assert (again.answer, again.reason) == (False, "already_considered")


def test_without_the_moments_nothing_unprompted_is_said():
    gate = NoMomentsGate()
    assert not gate.silenced_for(FRIEND)
    assert not decide_on_quiet(OPTIONS, gate, memory_with_a_chat(10), 5, 3, 20).answer


def test_the_moments_gate_asks_mute_and_energy_and_spends_it():
    class Mute:
        def __init__(self):
            self.muted = False

        def silences(self, author_identifier):
            return author_identifier == FRIEND

        def is_muted(self):
            return self.muted

    class Energy:
        def __init__(self):
            self.gained = []
            self.spent = []
            self.allows = True

        def allows_a_moment(self, guild_id):
            return self.allows

        def gain(self, guild_id, amount):
            self.gained.append((guild_id, amount))

        def spend(self, guild_id, amount):
            self.spent.append((guild_id, amount))

    class Engine:
        def __init__(self, energy):
            self.energy = energy
            self.options = SimpleNamespace(
                moments=SimpleNamespace(energy=SimpleNamespace(speak_cost=2))
            )

    mute, energy = Mute(), Energy()
    gate = MomentsRoomGate(mute, Engine(energy), 0.5)
    assert gate.silenced_for(FRIEND) and not gate.silenced_for(OWNER)
    assert gate.admits_an_unprompted_line(5)
    gate.note_named_answer(5)
    gate.note_spoken(5, 6, 1)
    assert energy.gained == [(5, 0.5)]
    assert energy.spent == [(5, 2)]
    energy.allows = False
    assert not gate.admits_an_unprompted_line(5)
    energy.allows = True
    mute.muted = True
    assert not gate.admits_an_unprompted_line(5)


def test_the_moments_gate_without_moments_stays_silent_and_unmuting():
    gate = MomentsRoomGate(None, None, 0.5)
    assert not gate.silenced_for(FRIEND)
    assert not gate.admits_an_unprompted_line(5)
    gate.note_named_answer(5)
    gate.note_spoken(5, 6, 1)
