import base64
import http.client
import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

SAMPLE_RATE = 24000
SAMPLE_WIDTH_BYTES = 2
CHUNK_BYTES = 4096
REQUEST_TIMEOUT_SECONDS = 30
ELEVENLABS_HOST = "api.elevenlabs.io"
GEMINI_HOST = "generativelanguage.googleapis.com"


class SpeechRefused(Exception):
    pass


class SpeechService(Protocol):
    sample_rate: int
    identity: str

    def stream_pcm(self, text: str) -> Iterator[bytes]: ...


def read_secret(path: str) -> str:
    try:
        with open(path) as secret_file:
            secret = secret_file.read().strip()
    except OSError as failure:
        raise SpeechRefused(f"cannot read the speech key file: {failure.strerror}")
    if not secret:
        raise SpeechRefused("the speech key file is empty")
    return secret


def post_stream(host: str, path: str, headers: dict, body: dict, read_chunk):
    connection = http.client.HTTPSConnection(host, timeout=REQUEST_TIMEOUT_SECONDS)
    try:
        connection.request(
            "POST",
            path,
            json.dumps(body),
            {"content-type": "application/json", **headers},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise SpeechRefused(f"{host} answered {response.status}")
        yield from read_chunk(response)
    except OSError as failure:
        raise SpeechRefused(f"{host} unreachable: {failure}")
    finally:
        connection.close()


def whole_samples(chunks: Iterator[bytes]) -> Iterator[bytes]:
    carried = b""
    for chunk in chunks:
        data = carried + chunk
        keep = len(data) - len(data) % SAMPLE_WIDTH_BYTES
        carried = data[keep:]
        if keep:
            yield data[:keep]


def raw_chunks(response) -> Iterator[bytes]:
    while True:
        chunk = response.read1(CHUNK_BYTES)
        if not chunk:
            return
        yield chunk


def server_sent_audio(response) -> Iterator[bytes]:
    while True:
        line = response.readline()
        if not line:
            return
        if not line.startswith(b"data:"):
            continue
        try:
            payload = json.loads(line[5:])
        except ValueError:
            continue
        for candidate in payload.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                encoded = (part.get("inlineData") or {}).get("data")
                if encoded:
                    yield base64.b64decode(encoded)


@dataclass(frozen=True)
class ElevenLabsSpeech:
    key_file: str
    voice_identifier: str
    model: str
    language: str
    latency_optimization: int
    sample_rate: int = SAMPLE_RATE

    @property
    def identity(self) -> str:
        return f"elevenlabs:{self.voice_identifier}:{self.model}"

    def stream_pcm(self, text: str) -> Iterator[bytes]:
        path = (
            f"/v1/text-to-speech/{self.voice_identifier}/stream"
            f"?output_format=pcm_{self.sample_rate}"
            f"&optimize_streaming_latency={self.latency_optimization}"
        )
        body = {"text": text, "model_id": self.model, "language_code": self.language}
        headers = {"xi-api-key": read_secret(self.key_file)}
        return whole_samples(
            post_stream(ELEVENLABS_HOST, path, headers, body, raw_chunks)
        )


@dataclass(frozen=True)
class GeminiSpeech:
    key_file: str
    voice_name: str
    model: str
    sample_rate: int = SAMPLE_RATE

    @property
    def identity(self) -> str:
        return f"gemini:{self.voice_name}:{self.model}"

    def stream_pcm(self, text: str) -> Iterator[bytes]:
        path = f"/v1beta/models/{self.model}:streamGenerateContent?alt=sse"
        body = {
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": self.voice_name}
                    }
                },
            },
        }
        headers = {"x-goog-api-key": read_secret(self.key_file)}
        return whole_samples(
            post_stream(GEMINI_HOST, path, headers, body, server_sent_audio)
        )
