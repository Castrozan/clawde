import contextlib
import importlib.util
import itertools
import json
import pathlib
import sys
import threading
import types

from discord_stub_test_support import install_discord_stub

install_discord_stub()

DISCORD_SCRIPTS_DIRECTORY = (
    pathlib.Path(__file__).resolve().parents[4]
    / "channel-adapters"
    / "discord"
    / "scripts"
)


def load_bridge_module():
    specification = importlib.util.spec_from_file_location(
        "bridge", DISCORD_SCRIPTS_DIRECTORY / "bridge.py"
    )
    module = importlib.util.module_from_spec(specification)
    sys.modules["bridge"] = module
    specification.loader.exec_module(module)
    return module


bridge = load_bridge_module()
from channel_message.channel_history import read_earlier_messages  # noqa: E402, F401
from hub.hub_operations import HubOperations  # noqa: E402
from hub.recent_message_channels import NoSeats, RecentMessageChannels  # noqa: E402

message_identifiers = itertools.count(991)


class StubAttachment:
    def __init__(self, filename, content_type, size, payload):
        self.filename = filename
        self.content_type = content_type
        self.size = size
        self.payload = payload
        self.url = "https://cdn.discordapp.example/file"

    async def save(self, destination_path):
        with open(destination_path, "wb") as destination_file:
            destination_file.write(self.payload)


class PostedMessage:
    def __init__(self, channel, content, files):
        self.id = next(message_identifiers)
        self.channel = channel
        self.posted = (content, files)

    async def edit(self, content):
        self.channel.edits.append(content)

    async def delete(self):
        self.channel.deleted.append(self.posted[0])
        self.channel.sent.remove(self.posted)


class RecordingChannel:
    def __init__(self):
        self.id = 640612380338028606
        self.sent = []
        self.edits = []
        self.deleted = []
        self.posts = {}
        self.said = []

    @contextlib.asynccontextmanager
    async def typing(self):
        yield

    async def send(self, content, files=None, silent=False):
        post = PostedMessage(self, content, files)
        self.posts[post.id] = post
        self.sent.append(post.posted)
        return post

    async def history(self, limit, before):
        earlier = [message for message in self.said if message.id < before.id]
        for message in list(reversed(earlier))[:limit]:
            yield message

    def get_partial_message(self, message_id):
        return self.posts[message_id]


class StubAuthor:
    def __init__(self):
        self.id = 284143065877184512
        self.bot = False


class StubMessage:
    def __init__(self, channel, clean_content="", attachments=(), stickers=()):
        self.id = next(message_identifiers)
        self.reactions = []
        self.channel = channel
        self.author = StubAuthor()
        self.clean_content = clean_content
        self.content = clean_content
        self.attachments = list(attachments)
        self.stickers = list(stickers)
        self.poll = None
        self.embeds = []
        self.mentions = []
        self.reference = None
        self.guild = object()

    async def add_reaction(self, emoji):
        self.reactions.append(emoji)


def write_launch_config(tmp_path, one_shot_turn_command):
    launch_config_path = tmp_path / "launch-config" / "monster.json"
    launch_config_path.parent.mkdir(parents=True, exist_ok=True)
    launch_config_path.write_text(
        json.dumps(
            {
                "declared_harness": "codex",
                "harness_one_shot_turn_commands": {"codex": one_shot_turn_command},
            }
        )
    )
    return launch_config_path


def build_client(tmp_path, one_shot_turn_command):
    launch_config_path = write_launch_config(tmp_path, one_shot_turn_command)
    workspace_directory = tmp_path / "workspace"
    workspace_directory.mkdir()
    state_directory = tmp_path / "state"
    client = bridge.AgentBridgeClient.__new__(bridge.AgentBridgeClient)
    client.agent_name = "monster"
    client.launch_config_path = str(launch_config_path)
    client.workspace_directory = str(workspace_directory)
    client.state_directory = str(state_directory)
    client.daily_session_rotation = False
    client.sandbox = None
    client.access_document_reader = lambda: {
        "groups": {"640612380338028606": {"requireMention": False, "allowFrom": []}}
    }
    client.conversations = bridge.Conversations(False, 1)
    client.shows_progress = False
    client.harness_record_guard = threading.Lock()
    client.ledger = bridge.MessageLedger(str(state_directory))
    client.is_caught_up = True
    client.unfinished_at_start = client.ledger.unfinished_messages()
    client.user = types.SimpleNamespace(id=7001)
    client.recent_messages = RecentMessageChannels("monster")
    client.permanent_holder = "monster"
    client.hub_socket_path = None
    client.hub_server = None
    client.hub_operations = HubOperations(
        NoSeats(), client.recent_messages, {"monster": client}, lambda bot: None
    )
    return client, workspace_directory
