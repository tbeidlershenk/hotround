import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)

import sys
import os
import signal
from disnake.ext import commands
import asyncio
from util.configuration import get_bool, load_config_into_env, verify_config
from util.database import Database
from logger import logger


def connect_to_discord() -> bool:
    """Whether the bot should log in to Discord. Disable to run without a bot token."""
    return get_bool("connect_to_discord", default=True)


async def idle_until_signalled() -> None:
    """
    Blocks until the process is asked to stop. As PID 1 in a container Python ignores
    SIGTERM unless it is handled, so without this an idling container can only be SIGKILLed.
    """
    shutdown = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, shutdown.set)
    await shutdown.wait()


class HotRoundBot(commands.InteractionBot):
    def __init__(self, **options):
        super().__init__(**options)
        self.database = Database(os.getenv("db_connection"))

    async def on_ready(self):
        logger.info(f"Logged in as {self.user}")


async def main():
    bot = HotRoundBot()
    bot.load_extension("exts.ratings", package="exts")
    bot.load_extension("exts.status", package="exts")
    bot.load_extension("exts.links", package="exts")
    bot.load_extension("exts.help", package="exts")

    try:
        if connect_to_discord():
            await bot.start(os.getenv("bot_token"))
        else:
            # Stay up instead of exiting, so the container can run without Discord credentials.
            logger.info("connect_to_discord is disabled, idling without a Discord connection")
            await idle_until_signalled()
    except InterruptedError:
        pass
    except BaseException:
        pass
    finally:
        logger.info("Logging out of session...")
        await bot.close()


if __name__ == "__main__":
    if len(sys.argv) == 2:
        config_file_path = sys.argv[1]
        load_config_into_env(config_file_path)
    required_config = [
        "db_path",
        "db_file_name",
        "db_connection",
        "kaggle_dataset",
        "KAGGLE_USERNAME",
        "KAGGLE_KEY",
    ]
    if connect_to_discord():
        required_config.append("bot_token")
    verify_config(required_config)
    db_path = os.getenv("db_path")
    db_file_name = os.getenv("db_file_name")

    if not os.path.exists(db_path + db_file_name):
        raise ValueError(f"No db file at path: {db_path + db_file_name}.")

    asyncio.run(main())
