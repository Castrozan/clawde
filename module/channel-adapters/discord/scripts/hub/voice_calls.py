import asyncio
import os

from hub.hub_errors import HubError
from voice.avatar_contract import AvatarRefused


class VoiceCalls:
    def __init__(self, avatar, call_runtime, workspace_directory: str):
        self.avatar = avatar
        self.call_runtime = call_runtime
        self.workspace_directory = os.path.realpath(workspace_directory)

    async def handle(self, request: dict) -> dict:
        action = request.get("action")
        handler = getattr(self, f"action_{action}", None)
        if handler is None:
            raise HubError(f"unknown voice action {action!r}")
        try:
            return await asyncio.to_thread(handler, request)
        except AvatarRefused as failure:
            raise HubError(str(failure)) from failure

    def action_join(self, request: dict) -> dict:
        outcome = self.avatar.join(request["channel"])
        self.call_runtime.start(request["channel"])
        return {"joined": request["channel"], "avatar": outcome}

    def action_leave(self, request: dict) -> dict:
        self.call_runtime.stop()
        return {"left": True, "avatar": self.avatar.leave()}

    def action_say(self, request: dict) -> dict:
        if not self.call_runtime.in_call():
            raise HubError("not in a call, join one first")
        self.call_runtime.say(request["text"])
        return {"said": True}

    def action_play(self, request: dict) -> dict:
        clip_path = self.clip_inside_the_workspace(request["path"])
        return {"played": clip_path, "avatar": self.avatar.play(clip_path)}

    def action_status(self, request: dict) -> dict:
        return {
            "in_call": self.call_runtime.in_call(),
            "avatar": self.avatar.status(),
        }

    def clip_inside_the_workspace(self, path: str) -> str:
        resolved = os.path.realpath(path)
        inside = os.path.commonpath([resolved, self.workspace_directory])
        if inside != self.workspace_directory:
            raise HubError("a clip to play must be inside the agent's workspace")
        if not os.path.isfile(resolved):
            raise HubError(f"no file at {path}")
        return resolved
