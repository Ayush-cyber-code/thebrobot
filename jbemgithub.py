import logging

import modbot.events  # noqa: F401
import modbot.general  # noqa: F401
import modbot.moderation  # noqa: F401
import modbot.tickets  # noqa: F401
from modbot.app import bot
from modbot.settings import TOKEN, handler, validate_settings


def main() -> None:
    validate_settings()
    bot.run(TOKEN, log_handler=handler, log_level=logging.INFO)


if __name__ == "__main__":
    main()
