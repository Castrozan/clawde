import discord
from discord import app_commands

REFUSAL = "Only the operator can use this command."
OWNER_REFUSAL = "Only the owner can use this command."


def is_operator(access_document: dict, user_identifier: int) -> bool:
    operators = access_document.get("allowFrom") or []
    return str(user_identifier) in {str(operator) for operator in operators}


def register_slash_commands(client) -> app_commands.CommandTree:
    operator_actions = {
        "stop": (
            "Stop the reply being written now",
            lambda interaction: client.stop_current_turn(str(interaction.channel_id)),
        ),
        "new": (
            "Start a fresh conversation",
            lambda interaction: client.start_new_conversation(
                str(interaction.channel_id)
            ),
        ),
        "status": (
            "Show what this agent is doing",
            lambda interaction: client.describe_status(
                str(interaction.channel_id), interaction.guild_id
            ),
        ),
    }
    owner_actions = {
        "mute": (
            "Stop every moment and every message but the owner's",
            lambda interaction: client.change_mute_from_command(True),
        ),
        "unmute": (
            "Let moments and messages start turns again",
            lambda interaction: client.change_mute_from_command(False),
        ),
    }
    tree = app_commands.CommandTree(client)
    for name, (description, action) in operator_actions.items():
        tree.add_command(
            app_commands.Command(
                name=name,
                description=description,
                callback=operator_command(client, action),
            )
        )
    for name, (description, action) in owner_actions.items():
        tree.add_command(
            app_commands.Command(
                name=name,
                description=description,
                callback=owner_command(client, action),
            )
        )
    return tree


def command_restricted_to(permitted_for, refusal: str):
    def restrict(client, action):
        async def respond(interaction: discord.Interaction) -> None:
            await interaction.response.defer(ephemeral=True, thinking=True)
            permitted = permitted_for(client, interaction.user.id)
            answer = await action(interaction) if permitted else refusal
            await interaction.followup.send(answer, ephemeral=True)

        return respond

    return restrict


operator_command = command_restricted_to(
    lambda client, user_identifier: is_operator(
        client.access_document_reader(), user_identifier
    ),
    REFUSAL,
)
owner_command = command_restricted_to(
    lambda client, user_identifier: client.user_is_the_owner(user_identifier),
    OWNER_REFUSAL,
)
