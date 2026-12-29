import asyncio
import json
import os

from hub.hub_log import log

STREAM_LIMIT_BYTES = 128 * 1024 * 1024
SOCKET_MODE = 0o600
DIRECTORY_MODE = 0o700


def scrub_secrets(text: str, secrets: list[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    return text


def encode_answer(answer: dict, secrets: list[str]) -> bytes:
    text = json.dumps(answer, ensure_ascii=False, default=str)
    return (scrub_secrets(text, secrets) + "\n").encode()


async def serve_connection(reader, writer, handler, secrets) -> None:
    try:
        while True:
            line = await reader.readline()
            if not line:
                return
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise ValueError("request must be an object")
                answer = await handler(request)
            except ValueError as failure:
                answer = {"ok": False, "error": f"bad request: {failure}"}
            except Exception as failure:
                log(f"request failed: {type(failure).__name__}")
                answer = {"ok": False, "error": f"hub failed: {failure}"}
            writer.write(encode_answer(answer, secrets()))
            await writer.drain()
    except (ConnectionError, asyncio.LimitOverrunError):
        return
    finally:
        writer.close()


async def serve_unix_socket(path: str, handler, secrets):
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=DIRECTORY_MODE, exist_ok=True)
    if os.path.exists(path):
        os.unlink(path)
    previous_mask = os.umask(0o177)
    try:
        server = await asyncio.start_unix_server(
            lambda reader, writer: serve_connection(reader, writer, handler, secrets),
            path=path,
            limit=STREAM_LIMIT_BYTES,
        )
    finally:
        os.umask(previous_mask)
    os.chmod(path, SOCKET_MODE)
    return server
