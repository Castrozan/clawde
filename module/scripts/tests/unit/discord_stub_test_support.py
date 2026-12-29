import sys
import types


class StubDiscordException(Exception):
    pass


class StubDiscordHTTPException(StubDiscordException):
    pass


class StubDiscordNotFound(StubDiscordHTTPException):
    pass


class StubDiscordFile:
    def __init__(self, path):
        self.path = path


class StubButton:
    def __init__(self, label, custom_id, disabled, style):
        self.label = label
        self.custom_id = custom_id
        self.disabled = disabled
        self.style = style


class StubView:
    def __init__(self, timeout):
        self.children = []

    def add_item(self, item):
        self.children.append(item)

    def stop(self):
        return None


def install_discord_stub():
    discord_stub = types.ModuleType("discord")
    discord_stub.Client = type("Client", (), {})
    discord_stub.Message = object
    discord_stub.Intents = type(
        "Intents", (), {"default": staticmethod(lambda: object())}
    )
    discord_stub.DiscordException = StubDiscordException
    discord_stub.HTTPException = StubDiscordHTTPException
    discord_stub.NotFound = StubDiscordNotFound
    discord_stub.File = StubDiscordFile
    discord_stub.Interaction = object
    discord_stub.InteractionType = types.SimpleNamespace(component="component")
    discord_stub.ButtonStyle = types.SimpleNamespace(primary=1, secondary=2)
    discord_stub.ui = types.SimpleNamespace(View=StubView, Button=StubButton)
    discord_stub.app_commands = types.ModuleType("discord.app_commands")
    discord_stub.app_commands.CommandTree = object
    discord_stub.app_commands.Command = object
    sys.modules["discord"] = discord_stub
    sys.modules["discord.app_commands"] = discord_stub.app_commands
    return discord_stub
