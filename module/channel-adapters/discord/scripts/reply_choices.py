import types

import discord

CHOICE_IDENTIFIER_PREFIX = "clawde-choice:"
CHOICE_LIMIT = 5
CHOICE_LABEL_LIMIT = 80


def view_offering(choices, chosen: str | None = None) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for position, label in enumerate(choices[:CHOICE_LIMIT]):
        view.add_item(
            discord.ui.Button(
                label=label[:CHOICE_LABEL_LIMIT],
                custom_id=f"{CHOICE_IDENTIFIER_PREFIX}{position}",
                disabled=chosen is not None,
                style=(
                    discord.ButtonStyle.primary
                    if label == chosen
                    else discord.ButtonStyle.secondary
                ),
            )
        )
    view.stop()
    return view


def offered_choices(message) -> list[tuple[str, str]]:
    return [
        (component.custom_id, component.label)
        for row in message.components
        for component in row.children
        if str(component.custom_id).startswith(CHOICE_IDENTIFIER_PREFIX)
    ]


def chosen_label(interaction) -> str | None:
    if interaction.type != discord.InteractionType.component:
        return None
    return dict(offered_choices(interaction.message)).get(
        interaction.data.get("custom_id")
    )


def message_choosing(interaction, label: str, agent_user):
    return types.SimpleNamespace(
        id=interaction.id,
        channel=interaction.channel,
        guild=interaction.guild,
        author=interaction.user,
        content=label,
        clean_content=label,
        mentions=[agent_user],
        attachments=[],
        stickers=[],
        poll=None,
        embeds=[],
        reference=types.SimpleNamespace(message_id=interaction.message.id),
        add_reaction=interaction.message.add_reaction,
    )
