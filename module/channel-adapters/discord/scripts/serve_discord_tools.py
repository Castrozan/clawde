import argparse
import os
import sys

from channel_access import allowed_channel_identifiers, load_access_document
from channel_turn.execution import CHANNEL_IDENTIFIER_ENVIRONMENT_VARIABLE


def channels_the_tools_may_touch(
    current_channel_identifier: str, access_document: dict
) -> set[str]:
    if current_channel_identifier:
        return {current_channel_identifier}
    return allowed_channel_identifiers(access_document)


def build_tool_server_environment(
    inherited_environment: dict[str, str],
    bot_token: str,
    tool_names: str,
    channel_identifiers: set[str],
) -> dict[str, str]:
    kept_environment = {
        name: value
        for name, value in inherited_environment.items()
        if not name.startswith("DISCORD_")
    }
    return {
        **kept_environment,
        "DISCORD_BOT_TOKEN": bot_token,
        "DISCORD_TOOLSETS": "all",
        "DISCORD_MCP_TOOLS": tool_names,
        "DISCORD_MCP_ALLOWED_CHANNELS": ",".join(sorted(channel_identifiers)),
        "DISCORD_MCP_ALLOWED_MENTIONS": "users",
    }


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="serve-discord-tools",
        description="Serve the Discord tools one clawde agent was given, limited to "
        "the channel of the message it is answering, or to its allowed channels "
        "when it runs outside a channel turn.",
    )
    parser.add_argument("--server", required=True)
    parser.add_argument("--token-file", required=True)
    parser.add_argument("--state-directory", required=True)
    parser.add_argument("--tools", required=True)
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    channel_identifiers = channels_the_tools_may_touch(
        os.environ.get(CHANNEL_IDENTIFIER_ENVIRONMENT_VARIABLE, ""),
        load_access_document(arguments.state_directory),
    )
    if not channel_identifiers:
        sys.exit(
            "No channel is allowed for this agent, and the Discord tool server "
            "treats an empty list as every channel, so it was not started."
        )
    with open(arguments.token_file) as token_file:
        bot_token = token_file.read().strip()
    if not bot_token:
        sys.exit(f"{arguments.token_file} holds no Discord bot token.")
    os.execve(
        arguments.server,
        [arguments.server],
        build_tool_server_environment(
            dict(os.environ), bot_token, arguments.tools, channel_identifiers
        ),
    )


if __name__ == "__main__":
    main()
