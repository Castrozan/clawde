import datetime
import sys
import types


class StubDiscordException(Exception):
    pass


class StubDiscordHTTPException(StubDiscordException):
    pass


class StubDiscordNotFound(StubDiscordHTTPException):
    pass


def utcnow_for_stub():
    return datetime.datetime.now(datetime.timezone.utc)


class StubMessageReference:
    def __init__(self, **fields):
        self.fields = fields


class StubRoute:
    def __init__(self, method, path, **parameters):
        self.method = method
        self.path = path
        self.parameters = parameters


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
    discord_stub.Object = lambda identifier: types.SimpleNamespace(id=identifier)
    discord_stub.Intents = type(
        "Intents", (), {"default": staticmethod(lambda: types.SimpleNamespace())}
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
    discord_stub.MessageReference = StubMessageReference
    discord_stub.http = types.ModuleType("discord.http")
    discord_stub.http.Route = StubRoute
    discord_stub.utils = types.SimpleNamespace(
        utcnow=utcnow_for_stub, time_snowflake=lambda moment: 10**18
    )
    sys.modules["discord.http"] = discord_stub.http
    sys.modules["discord"] = discord_stub
    sys.modules["discord.app_commands"] = discord_stub.app_commands
    return discord_stub
