import asyncio
import os

from hub.command_parsing import parse_command
from hub.command_requests import build_request
from hub.command_runner import CommandResult
from hub.hub_operations import HubOperations
from hub.voice_calls import VoiceCalls
from voice.avatar_contract import AvatarRefused


def request_for(tokens):
    return build_request(
        parse_command(tokens), {}, lambda *_: CommandResult(0, "", ""), "machine"
    )


class FakeAvatar:
    def __init__(self):
        self.calls = []
        self.refuse = False

    def refusing(self, name, *arguments):
        self.calls.append((name, *arguments))
        if self.refuse:
            raise AvatarRefused(f"{name} refused")
        return f"{name} done"

    def join(self, channel_id):
        return self.refusing("join", channel_id)

    def leave(self):
        return self.refusing("leave")

    def play(self, clip_path):
        return self.refusing("play", clip_path)

    def status(self):
        return self.refusing("status")


class FakeCallRuntime:
    def __init__(self):
        self.started = []
        self.stopped = 0
        self.spoken = []
        self.active = False

    def start(self, channel_id):
        self.started.append(channel_id)
        self.active = True

    def stop(self):
        self.stopped += 1
        self.active = False

    def in_call(self):
        return self.active

    def say(self, text):
        self.spoken.append(text)


def voice_operations(tmp_path):
    avatar, runtime = FakeAvatar(), FakeCallRuntime()
    calls = VoiceCalls(avatar, runtime, str(tmp_path))
    operations = HubOperations(None, None, {}, lambda bot: None, calls)
    return operations, avatar, runtime


def handle(operations, tokens, bound_bot="monster"):
    return asyncio.run(operations.handle(request_for(tokens), bound_bot))


def test_join_enters_the_call_and_starts_the_loop(tmp_path):
    operations, avatar, runtime = voice_operations(tmp_path)
    answer = handle(operations, ["voice", "join", "998"])
    assert answer["ok"] is True
    assert avatar.calls == [("join", 998)]
    assert runtime.started == [998]


def test_leave_stops_the_loop_and_the_avatar(tmp_path):
    operations, avatar, runtime = voice_operations(tmp_path)
    handle(operations, ["voice", "join", "998"])
    handle(operations, ["voice", "leave"])
    assert runtime.stopped == 1
    assert avatar.calls[-1] == ("leave",)


def test_say_is_spoken_only_inside_a_call(tmp_path):
    operations, _, runtime = voice_operations(tmp_path)
    refused = handle(operations, ["voice", "say", "oi"])
    assert refused["ok"] is False
    handle(operations, ["voice", "join", "998"])
    assert handle(operations, ["voice", "say", "oi"])["ok"] is True
    assert runtime.spoken == ["oi"]


def test_a_clip_inside_the_workspace_is_played(tmp_path):
    operations, avatar, _ = voice_operations(tmp_path)
    clip = tmp_path / "clips" / "a.wav"
    clip.parent.mkdir()
    clip.write_bytes(b"RIFF")
    answer = handle(operations, ["voice", "play", str(clip)])
    assert answer["ok"] is True
    assert avatar.calls == [("play", os.path.realpath(clip))]


def test_a_clip_outside_the_workspace_is_refused(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"RIFF")
    operations, avatar, _ = voice_operations(workspace)
    answer = handle(operations, ["voice", "play", str(outside)])
    assert answer["ok"] is False
    assert avatar.calls == []


def test_a_link_out_of_the_workspace_is_refused(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"RIFF")
    (workspace / "link.wav").symlink_to(outside)
    operations, avatar, _ = voice_operations(workspace)
    answer = handle(operations, ["voice", "play", str(workspace / "link.wav")])
    assert answer["ok"] is False
    assert avatar.calls == []


def test_a_missing_clip_is_refused(tmp_path):
    operations, _, _ = voice_operations(tmp_path)
    answer = handle(operations, ["voice", "play", str(tmp_path / "none.wav")])
    assert answer["ok"] is False


def test_an_avatar_failure_reaches_the_agent_as_an_error(tmp_path):
    operations, avatar, _ = voice_operations(tmp_path)
    avatar.refuse = True
    answer = handle(operations, ["voice", "join", "998"])
    assert answer["ok"] is False
    assert "refused" in answer["error"]


def test_voice_is_refused_when_it_is_not_enabled():
    operations = HubOperations(None, None, {}, lambda bot: None)
    answer = handle(operations, ["voice", "status"])
    assert answer["ok"] is False
    assert "not enabled" in answer["error"]


def test_voice_is_refused_on_a_socket_not_bound_to_one_bot(tmp_path):
    operations, avatar, _ = voice_operations(tmp_path)
    answer = handle(operations, ["voice", "status"], bound_bot=None)
    assert answer["ok"] is False
    assert avatar.calls == []
