import base64
import io
import json

import pytest

from voice.speech import speech_service
from voice.speech.speech_output import SpeechOutput, SpokenTracker
from voice.speech.speech_service import (
    ElevenLabsSpeech,
    GeminiSpeech,
    SpeechRefused,
    whole_samples,
)

SECRET = "super-secret-key"


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self.body = io.BytesIO(body)

    def read1(self, size):
        return self.body.read(size)

    def readline(self):
        return self.body.readline()


class FakeConnection:
    requests = []
    response = None

    def __init__(self, host, timeout):
        self.host = host

    def request(self, method, path, body, headers):
        FakeConnection.requests.append(
            (self.host, method, path, json.loads(body), headers)
        )

    def getresponse(self):
        return FakeConnection.response

    def close(self):
        return None


@pytest.fixture
def fake_http(monkeypatch):
    FakeConnection.requests = []
    monkeypatch.setattr(speech_service.http.client, "HTTPSConnection", FakeConnection)
    return FakeConnection


@pytest.fixture
def key_file(tmp_path):
    path = tmp_path / "key"
    path.write_text(SECRET + "\n")
    return str(path)


def sse_event(pcm):
    payload = {
        "candidates": [
            {
                "content": {
                    "parts": [{"inlineData": {"data": base64.b64encode(pcm).decode()}}]
                }
            }
        ]
    }
    return b"data: " + json.dumps(payload).encode() + b"\n\n"


def elevenlabs(key_file):
    return ElevenLabsSpeech(key_file, "voice-1", "flash-model", "pt", 3)


def test_elevenlabs_streams_pcm_with_the_key_in_a_header_only(fake_http, key_file):
    fake_http.response = FakeResponse(200, b"\x01\x02\x03\x04")
    pcm = b"".join(elevenlabs(key_file).stream_pcm("oi gente"))
    host, method, path, body, headers = fake_http.requests[0]
    assert pcm == b"\x01\x02\x03\x04"
    assert (host, method) == ("api.elevenlabs.io", "POST")
    assert path == (
        "/v1/text-to-speech/voice-1/stream?output_format=pcm_24000"
        "&optimize_streaming_latency=3"
    )
    assert body == {
        "text": "oi gente",
        "model_id": "flash-model",
        "language_code": "pt",
    }
    assert headers["xi-api-key"] == SECRET
    assert SECRET not in path and SECRET not in json.dumps(body)


def test_gemini_streams_the_chosen_voice(fake_http, key_file):
    fake_http.response = FakeResponse(
        200, sse_event(b"\x01\x00\x02\x00") + b"\n" + sse_event(b"\x03\x00")
    )
    speech = GeminiSpeech(key_file, "Leda", "tts-model")
    pcm = list(speech.stream_pcm("oi"))
    _, _, path, body, headers = fake_http.requests[0]
    assert b"".join(pcm) == b"\x01\x00\x02\x00\x03\x00"
    assert path == "/v1beta/models/tts-model:streamGenerateContent?alt=sse"
    voice = body["generationConfig"]["speechConfig"]["voiceConfig"][
        "prebuiltVoiceConfig"
    ]
    assert voice == {"voiceName": "Leda"}
    assert headers["x-goog-api-key"] == SECRET


def test_a_refusing_service_raises_without_the_key_or_the_body(fake_http, key_file):
    fake_http.response = FakeResponse(429, SECRET.encode())
    with pytest.raises(SpeechRefused) as failure:
        list(elevenlabs(key_file).stream_pcm("oi"))
    assert "429" in str(failure.value)
    assert SECRET not in str(failure.value)


def test_a_missing_key_file_is_refused_without_a_request(fake_http, tmp_path):
    speech = elevenlabs(str(tmp_path / "absent"))
    with pytest.raises(SpeechRefused):
        list(speech.stream_pcm("oi"))
    assert fake_http.requests == []


def test_an_empty_key_file_is_refused(fake_http, tmp_path):
    empty = tmp_path / "empty"
    empty.write_text("\n")
    with pytest.raises(SpeechRefused):
        list(elevenlabs(str(empty)).stream_pcm("oi"))


def test_audio_chunks_are_cut_on_whole_samples():
    chunks = [b"\x01\x02\x03", b"\x04\x05", b"\x06"]
    assert list(whole_samples(iter(chunks))) == [b"\x01\x02", b"\x03\x04", b"\x05\x06"]


def test_each_service_names_its_voice_for_the_filler_clips(key_file):
    assert elevenlabs(key_file).identity != GeminiSpeech(key_file, "Leda", "m").identity


class RecordingProcess:
    def __init__(self):
        self.stdin = io.BytesIO()
        self.terminated = False

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0


class RecordingAvatar:
    def __init__(self):
        self.process = RecordingProcess()

    def open_stream(self, sample_rate):
        return self.process


def test_the_spoken_text_follows_the_playback_position():
    moment = [0.0]
    tracker = SpokenTracker(lambda: moment[0])
    tracker.begin("primeira frase aqui")
    tracker.add_audio(2.0)
    tracker.begin("segunda frase vai aqui")
    tracker.add_audio(2.0)
    assert tracker.spoken_so_far() == ""
    moment[0] = 1.2
    assert tracker.spoken_so_far() == "primeira..."
    moment[0] = 2.2
    assert tracker.spoken_so_far() == "primeira frase aqui"
    moment[0] = 9.0
    assert tracker.spoken_so_far() == "primeira frase aqui segunda frase vai aqui"


def test_cancelling_stops_the_stream_and_reports_what_was_said():
    moment = [0.0]
    avatar = RecordingAvatar()
    output = SpeechOutput(avatar, 24000, lambda: moment[0])
    output.open()
    assert output.say("uma frase", [b"\x00\x00" * 24000])
    moment[0] = 5.0
    assert output.cancel() == "uma frase"
    assert avatar.process.terminated
    assert output.write(b"\x00\x00") is False


def test_a_broken_stream_cancels_the_output():
    class ClosedPipe:
        def write(self, data):
            raise BrokenPipeError

        def flush(self):
            return None

    class BrokenProcess(RecordingProcess):
        def __init__(self):
            super().__init__()
            self.stdin = ClosedPipe()

    class BrokenAvatar:
        def open_stream(self, sample_rate):
            return BrokenProcess()

    output = SpeechOutput(BrokenAvatar(), 24000)
    output.open()
    assert output.write(b"\x00\x00") is False
    assert output.cancelled.is_set()
