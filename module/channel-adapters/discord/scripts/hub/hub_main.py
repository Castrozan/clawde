import argparse
import asyncio
import os

import discord
from hub.event_intake import EventIntake
from hub.bot_connection import BotConnection
from hub.bot_start import keep_bot_connected
from hub.command_runner import run_command
from hub.hub_config import load_hub_config
from hub.hub_database import prepare_database
from hub.hub_log import log
from hub.hub_operations import HubOperations
from hub.message_body import build_message_body
from hub.message_intake import MessageIntake
from hub.message_queue import MessageQueue
from hub.pending_delivery import PendingDelivery
from hub.reply_chain import ReplyChain
from hub.seat_liveness import bots_with_lost_holders, listed_holders
from hub.seat_release import release_seat
from hub.seat_store import SeatStore
from hub.socket_forwarded_bot import SocketForwardedBot
from hub.socket_paths import bot_socket_path, operator_socket_path
from hub.socket_server import serve_unix_socket
from hub.typing_indicators import TypingIndicators
from message_ledger import MessageLedger

LIVENESS_INTERVAL_SECONDS = 30
ASLEEP_REACTION = "\N{SLEEPING SYMBOL}"


async def run_hub(config_path: str) -> None:
    config = load_hub_config(config_path)
    database_path = prepare_database(config.state_directory)
    store = SeatStore(database_path)
    queue = MessageQueue(database_path)
    chain = ReplyChain(database_path, config.bot_reply_limit)
    bot_directories = {
        bot.name: os.path.join(config.state_directory, "bots", bot.name)
        for bot in config.bots
    }
    ledgers = {
        name: MessageLedger(directory) for name, directory in bot_directories.items()
    }
    token_bots = [bot for bot in config.bots if bot.token_file is not None]
    connections = {}

    async def show_typing(bot, channel_id):
        await connections[bot].call("POST", f"/channels/{channel_id}/typing", None)

    async def mark_asleep(bot, channel_id, message_id):
        await connections[bot].react(channel_id, message_id, ASLEEP_REACTION)

    typing = TypingIndicators(show_typing)
    delivery = PendingDelivery(
        store, queue, ledgers, config.owner_id, config.machine, run_command, typing
    )
    background_tasks = set()

    def trigger_delivery(bot: str) -> None:
        task = asyncio.ensure_future(delivery.deliver(bot))
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)

    async def build_body(message, bot, bot_user_id):
        return await build_message_body(message, bot, bot_user_id, bot_directories[bot])

    intake = MessageIntake(
        config.owner_id,
        store,
        queue,
        chain,
        ledgers,
        build_body,
        delivery.deliver,
        typing,
        mark_asleep,
    )
    events = EventIntake(config.owner_id, store, queue, delivery.deliver)

    def open_connection(bot, intents):
        connection = BotConnection(
            bot.name, bot_directories[bot.name], intake, events, intents
        )
        connections[bot.name] = connection
        return connection

    for bot in config.bots:
        if bot.socket is not None:
            connections[bot.name] = SocketForwardedBot(bot.name, bot.socket)
        else:
            open_connection(bot, discord.Intents.all())
    operations = HubOperations(store, queue, connections, trigger_delivery)
    tokens = {}

    async def operator_handler(request):
        return await operations.handle(request)

    def bot_handler_for(name):
        async def handler(request):
            return await operations.handle(request, name)

        return handler

    def secrets():
        return list(tokens.values())

    servers = [
        await serve_unix_socket(
            operator_socket_path(config.socket_directory), operator_handler, secrets
        )
    ]
    for bot in config.bots:
        servers.append(
            await serve_unix_socket(
                bot_socket_path(config.socket_directory, bot.name),
                bot_handler_for(bot.name),
                secrets,
            )
        )

    async def watch_holders():
        while True:
            await asyncio.sleep(LIVENESS_INTERVAL_SECONDS)
            seats = store.all_seats()
            listed = await asyncio.to_thread(
                listed_holders, seats, run_command, config.machine
            )
            for bot in bots_with_lost_holders(store, listed):
                log(f"{bot} holder is gone, freeing the seat")
                await release_seat(store, connections[bot], bot)
            for bot in ledgers:
                await delivery.deliver(bot)

    log(f"serving {len(config.bots)} bots")
    await asyncio.gather(
        watch_holders(),
        *(keep_bot_connected(bot, open_connection, tokens) for bot in token_bots),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    arguments = parser.parse_args()
    asyncio.run(run_hub(arguments.config))


if __name__ == "__main__":
    main()
