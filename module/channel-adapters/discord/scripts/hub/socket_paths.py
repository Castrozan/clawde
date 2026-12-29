import os

OPERATOR_SOCKET_FILE_NAME = "operator.sock"


def operator_socket_path(socket_directory: str) -> str:
    return os.path.join(socket_directory, OPERATOR_SOCKET_FILE_NAME)


def bot_socket_path(socket_directory: str, bot_name: str) -> str:
    return os.path.join(socket_directory, f"bot-{bot_name}.sock")
