import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError
from aiogram.fsm.storage.memory import MemoryStorage

from bot.handlers import build_router
from config import Config
from database.db import DatabaseManager
from services.expense_service import ExpenseService
from services.formatters import TextFormatter


async def run_bot() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    config = Config.from_env()

    db = DatabaseManager(config.db_path)
    service = ExpenseService(db)
    formatter = TextFormatter(config.currency)

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(build_router(service, formatter))

    retry_delay = 3
    try:
        while True:
            try:
                await bot.delete_webhook(drop_pending_updates=True)
                retry_delay = 3
                await dp.start_polling(bot)
                break
            except (TelegramNetworkError, OSError) as exc:
                logging.warning(
                    "сетевая ошибка (%s), повторное подключение через %s сек",
                    exc,
                    retry_delay,
                )
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 30)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(run_bot())
