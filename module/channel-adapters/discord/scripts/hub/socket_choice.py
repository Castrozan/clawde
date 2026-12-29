from hub.hub_errors import HubError

BOT_SOCKET_VARIABLE = "DISCORD_HUB_SOCKET"
OPERATOR_SOCKET_VARIABLE = "DISCORD_HUB_OPERATOR_SOCKET"
HOST_VARIABLE = "DISCORD_HUB_HOST"
MACHINE_VARIABLE = "DISCORD_MACHINE"


def choose_socket(environment: dict) -> str:
    chosen = environment.get(BOT_SOCKET_VARIABLE) or environment.get(
        OPERATOR_SOCKET_VARIABLE
    )
    if not chosen:
        raise HubError(
            f"set {BOT_SOCKET_VARIABLE} or {OPERATOR_SOCKET_VARIABLE} to a hub socket"
        )
    return chosen
