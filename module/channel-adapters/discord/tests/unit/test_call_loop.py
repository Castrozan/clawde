import threading
import time

from voice.avatar_contract import BotLeft, CannotHear, Joined, SpeechStarted
from voice.speech.filler import FillerClips, write_wave
from voice_test_support import (
    PCM_PIECE,
    WAIT_SECONDS,
    CallRig,
    FakeGate,
    FakeSession,
    FakeSpeech,
    SteppedRandom,
    utterance,
)

FRIEND = 11
OTHER = 12


def events_then_wait_for_the_answer(rig, *events):
    for event in events:
        yield event
    rig.wait_for_the_answer()


def test_a_sentence_with_her_name_gets_a_spoken_answer():
    rig = CallRig()
    rig.run(
        events_then_wait_for_the_answer(rig, utterance(FRIEND, "Monstro, tudo bem?"))
    )
    stream = rig.avatar.streams[0]
    assert stream.audio.getvalue() == PCM_PIECE * 4
    assert rig.speech.spoken == ["Oi, tudo bem?", "Que bom te ouvir."]
    assert "Latest, from friend: Monstro, tudo bem?" in rig.session.prompts[0]
    assert "You were named." in rig.session.prompts[0]
    assert rig.gate.named == 1
    assert rig.notes.said_lines == rig.speech.spoken


def test_talk_between_others_gets_no_answer():
    rig = CallRig()
    rig.run(
        [
            utterance(FRIEND, "viu o jogo ontem"),
            utterance(OTHER, "vi sim, foi bom"),
            utterance(FRIEND, "foi mesmo"),
        ]
    )
    assert rig.session.prompts == []
    assert rig.avatar.streams == []
    assert len(rig.notes.heard_lines) == 3


def test_lines_not_answered_ride_the_next_turn():
    rig = CallRig()
    rig.run(
        events_then_wait_for_the_answer(
            rig,
            utterance(FRIEND, "primeira conversa", "Ana"),
            utterance(OTHER, "segunda conversa", "Beto"),
            utterance(FRIEND, "Monstro, e você?", "Ana"),
        )
    )
    prompt = rig.session.prompts[0]
    assert "Heard since your last turn:" in prompt
    assert prompt.index("Ana: primeira conversa") < prompt.index(
        "Beto: segunda conversa"
    )
    assert prompt.endswith("You were named.")


def test_a_muted_character_stays_silent_even_when_named():
    rig = CallRig(gate=FakeGate(muted=True))
    rig.run([utterance(FRIEND, "Monstro, fala algo")])
    assert rig.session.prompts == []


def test_a_bot_voice_is_never_answered():
    rig = CallRig()
    heard = utterance(FRIEND, "Monstro, fala algo")
    rig.run([type(heard)(heard.user_id, "bot", True, heard.text, 0, 1)])
    assert rig.session.prompts == []


def test_a_bot_voice_is_answered_when_bots_are_to_be_heard():
    rig = CallRig(hear_bots=True)
    heard = utterance(FRIEND, "Monstro, fala algo")
    rig.run(
        events_then_wait_for_the_answer(
            rig, type(heard)(heard.user_id, "bot", True, heard.text, 0, 1)
        )
    )
    assert "Latest, from bot: Monstro, fala algo" in rig.session.prompts[0]


def test_new_speech_stops_the_answer_and_the_next_turn_hears_about_it():
    session = FakeSession(("Primeira frase longa aqui. ", "Segunda frase."))
    session.hold_after_first_piece = True
    rig = CallRig(session=session)

    def events():
        yield utterance(FRIEND, "Monstro, conta uma história")
        rig.avatar.streams[0].wrote.wait(WAIT_SECONDS)
        yield SpeechStarted(OTHER)
        rig.loop.current.finished.wait(WAIT_SECONDS)
        yield utterance(OTHER, "Monstro, esquece")
        rig.wait_for_the_answer()

    rig.run(events())
    first_stream = rig.avatar.streams[0]
    assert first_stream.terminated.is_set()
    assert session.interrupted.is_set()
    assert "Segunda frase." not in rig.speech.spoken
    assert "interrupted before you said anything" in rig.session.prompts[1] or (
        "You were cut off" in rig.session.prompts[1]
    )


def test_an_unfinished_sentence_waits_for_the_rest():
    rig = CallRig()

    def events():
        yield utterance(FRIEND, "Monstro, eu acho que")
        yield SpeechStarted(FRIEND)
        assert rig.session.prompts == []
        yield utterance(FRIEND, "esse jogo de ontem foi muito ruim mesmo")
        rig.wait_for_the_answer()

    rig.run(events())
    assert len(rig.session.prompts) == 1
    assert "Monstro, eu acho que" in rig.session.prompts[0]
    assert "esse jogo de ontem" in rig.session.prompts[0]


def test_an_unfinished_sentence_with_no_rest_is_answered():
    rig = CallRig()
    rig.loop.parts.unfinished_seconds = 0.02
    rig.run(events_then_wait_for_the_answer(rig, utterance(FRIEND, "Monstro, e")))
    assert len(rig.session.prompts) == 1


def test_speech_that_starts_while_nothing_is_answering_changes_nothing():
    rig = CallRig()
    rig.run([SpeechStarted(FRIEND), Joined()])
    assert rig.avatar.streams == []
    assert rig.session.prompts == []


def test_a_quiet_room_with_energy_gets_an_unprompted_line():
    rig = CallRig(gate=FakeGate(admits=True))

    def events():
        yield utterance(FRIEND, "e aí pessoal")
        yield utterance(OTHER, "tudo certo")
        rig.session.asked.wait(WAIT_SECONDS)
        rig.wait_for_the_answer()

    rig.run(events())
    assert "answer exactly [silencio]" in rig.session.prompts[0]
    assert rig.gate.spoken == [1]


def test_a_quiet_room_without_energy_gets_nothing():
    rig = CallRig(gate=FakeGate(admits=False))

    def events():
        yield utterance(FRIEND, "e aí pessoal")
        yield utterance(OTHER, "tudo certo")
        time.sleep(0.3)

    rig.run(events())
    assert rig.session.prompts == []


def test_the_silence_marker_is_not_spoken():
    rig = CallRig(session=FakeSession(("[silencio]",)))
    rig.run(events_then_wait_for_the_answer(rig, utterance(FRIEND, "Monstro, oi")))
    assert rig.speech.spoken == []
    assert rig.avatar.streams[0].audio.getvalue() == b""


def test_a_say_command_is_spoken_without_asking_the_model():
    rig = CallRig()

    def events():
        rig.loop.say("Boa noite, galera. Voltei.")
        rig.loop.current.finished.wait(WAIT_SECONDS)
        return
        yield

    rig.run(events())
    assert rig.session.prompts == []
    assert rig.speech.spoken == ["Boa noite, galera.", "Voltei."]


def filler_with_two_clips(tmp_path, chance, random_source):
    speech = FakeSpeech()
    clips = FillerClips(
        str(tmp_path / "filler"), ("tsc", "hmpf"), speech, chance, random_source
    )
    clips.ensure()
    return clips


def test_a_filler_plays_when_the_answer_is_slow(tmp_path):
    clips = filler_with_two_clips(tmp_path, 1.0, SteppedRandom([0.0]))
    rig = CallRig(session=FakeSession(delay=0.4), filler=clips, filler_delay=0.05)
    rig.run(events_then_wait_for_the_answer(rig, utterance(FRIEND, "Monstro, oi")))
    stream = rig.avatar.streams[0]
    assert stream.writes[0] != PCM_PIECE
    assert stream.writes[0] in {
        clip_pcm for clip_pcm in (_pcm_of(clip.path) for clip in clips.clips)
    }
    assert any("filler=True" in line for line in rig.logs)


def _pcm_of(path):
    from voice.speech.filler import read_wave_pcm

    return read_wave_pcm(path)


def test_no_filler_plays_when_the_answer_is_fast(tmp_path):
    clips = filler_with_two_clips(tmp_path, 1.0, SteppedRandom([0.0]))
    rig = CallRig(session=FakeSession(delay=0.0), filler=clips, filler_delay=0.5)
    rig.run(events_then_wait_for_the_answer(rig, utterance(FRIEND, "Monstro, oi")))
    assert rig.avatar.streams[0].writes[0] == PCM_PIECE
    assert any("filler=False" in line for line in rig.logs)


def test_a_filler_is_not_played_before_every_answer(tmp_path):
    clips = filler_with_two_clips(tmp_path, 0.5, SteppedRandom([0.9]))
    rig = CallRig(session=FakeSession(delay=0.2), filler=clips, filler_delay=0.01)
    rig.run(events_then_wait_for_the_answer(rig, utterance(FRIEND, "Monstro, oi")))
    assert rig.avatar.streams[0].writes[0] == PCM_PIECE


def test_the_same_filler_never_plays_twice_in_a_row(tmp_path):
    clips = filler_with_two_clips(tmp_path, 1.0, SteppedRandom([0.0] * 6))
    picked = [clips.pick().phrase for _ in range(6)]
    assert all(first != second for first, second in zip(picked, picked[1:]))


def test_a_single_filler_is_never_repeated_back_to_back(tmp_path):
    speech = FakeSpeech()
    clips = FillerClips(str(tmp_path), ("tsc",), speech, 1.0, SteppedRandom([0.0, 0.0]))
    clips.ensure()
    assert clips.pick() is not None
    assert clips.pick() is None


def test_filler_clips_are_made_once_and_reused(tmp_path):
    speech = FakeSpeech()
    clips = FillerClips(str(tmp_path), ("tsc", "hmpf"), speech, 1.0, SteppedRandom([]))
    assert clips.ensure() == 2
    asked = len(speech.spoken)
    assert clips.ensure() == 0
    assert len(speech.spoken) == asked


def test_a_changed_voice_makes_new_clips(tmp_path):
    first = FakeSpeech()
    second = FakeSpeech()
    second.identity = "fake:other"
    FillerClips(str(tmp_path), ("tsc",), first, 1.0, SteppedRandom([])).ensure()
    assert (
        FillerClips(str(tmp_path), ("tsc",), second, 1.0, SteppedRandom([])).ensure()
        == 1
    )


def test_the_loop_stops_when_the_hearing_ends():
    rig = CallRig()
    finished = threading.Event()

    def run():
        rig.run([])
        finished.set()

    threading.Thread(target=run, daemon=True).start()
    assert finished.wait(WAIT_SECONDS)
    assert rig.loop.stopped.is_set()


def test_a_deaf_avatar_is_admitted_once_in_the_text_chat():
    rig = CallRig(session=FakeSession(reply_pieces=["Não estou ouvindo vocês."]))
    rig.run([CannotHear("no transcription"), CannotHear("no transcription")])
    deadline = time.monotonic() + WAIT_SECONDS
    while not rig.posted and time.monotonic() < deadline:
        time.sleep(0.005)
    time.sleep(0.05)
    assert rig.posted == [(6, "Não estou ouvindo vocês.")]
    assert len(rig.session.prompts) == 1
    assert "cannot be transcribed" in rig.session.prompts[0]
    assert rig.speech.spoken == []


def test_the_loop_ends_when_the_bot_is_gone():
    rig = CallRig()
    rig.run([BotLeft(), Joined()])
    assert rig.loop.stopped.is_set()


def test_write_wave_round_trips_pcm(tmp_path):
    from voice.speech.filler import read_wave_pcm

    path = str(tmp_path / "clip.wav")
    write_wave(path, PCM_PIECE, 24000)
    assert read_wave_pcm(path) == PCM_PIECE


def test_no_filler_plays_before_an_unasked_line(tmp_path):
    clips = filler_with_two_clips(tmp_path, 1.0, SteppedRandom([0.0]))
    rig = CallRig(session=FakeSession(delay=0.2), filler=clips, filler_delay=0.01)
    rig.loop.begin_answer("quip", None)
    rig.loop.current.finished.wait(5)
    assert any("filler=False" in line for line in rig.logs)
