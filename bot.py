import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config import Config
from handlers import routers
from storage import SQLiteDB, Repository


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    config = Config.from_env()

    bot = Bot(token=config.bot_token)
    dp = Dispatcher(storage=MemoryStorage())

    db = SQLiteDB(config.db_path)   # или config.db_path / config.db_path
    db.init()
    repo = Repository(db)
    dp["repo"] = repo
    

    for item in routers:
        dp.include_router(item)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())