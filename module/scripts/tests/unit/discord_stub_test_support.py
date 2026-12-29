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
    discord_stub.app_commands = types.ModuleType("discord.app_commands")
    discord_stub.app_commands.CommandTree = object
    discord_stub.app_commands.Command = object
    sys.modules["discord"] = discord_stub
    sys.modules["discord.app_commands"] = discord_stub.app_commands
    return discord_stub
