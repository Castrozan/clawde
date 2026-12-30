from voice.speech.speech_text import SentenceSplitter, is_silence, speakable


def test_sentences_come_out_as_soon_as_they_are_complete():
    splitter = SentenceSplitter()
    assert splitter.feed("Oi, tudo ") == []
    assert splitter.feed("bem? Eu es") == ["Oi, tudo bem?"]
    assert splitter.feed("tou aqui. E você") == ["Eu estou aqui."]
    assert splitter.finish() == ["E você"]


def test_a_new_line_ends_a_sentence():
    splitter = SentenceSplitter()
    assert splitter.feed("primeira\nsegunda") == ["primeira"]
    assert splitter.finish() == ["segunda"]


def test_nothing_is_left_after_finishing_an_empty_tail():
    splitter = SentenceSplitter()
    splitter.feed("Pronto. ")
    assert splitter.finish() == []


def test_links_markdown_and_emoji_are_never_spoken():
    text = "**Olha** isso: https://example.com/x e `código` 😀🎉 fim"
    assert speakable(text) == "Olha isso: e código fim"


def test_the_silence_marker_is_recognised():
    assert is_silence("[silencio]")
    assert is_silence("  [SILENCIO] ")
    assert is_silence("[silêncio]")
    assert is_silence("[ವೇ]")
    assert not is_silence("silêncio total")
    assert not is_silence("[riso] tá bom")


def test_a_stage_direction_is_never_spoken():
    assert speakable("[voz baixa] Vai lá, amigo.") == "Vai lá, amigo."
