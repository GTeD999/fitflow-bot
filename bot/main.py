import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import (
    BotCommand,
    MenuButtonWebApp,
    MenuButtonCommands,
    WebAppInfo,
)
from core.config import settings
from bot.handlers import register_all_handlers
from bot.middlewares.subscription import SubscriptionMiddleware
from bot.middlewares.db import DbSessionMiddleware
from db.session import AsyncSessionFactory

logger = logging.getLogger(__name__)


async def setup_bot(bot: Bot):
    await bot.set_my_commands([
        BotCommand(command="start",     description="Начать"),
        BotCommand(command="app",       description="Открыть FitFlow App"),
        BotCommand(command="plan",      description="Мой план тренировок"),
        BotCommand(command="stats",     description="Моя статистика"),
        BotCommand(command="coach",     description="Спросить AI-коуча"),
        BotCommand(command="exercises", description="Библиотека упражнений"),
    ])

    if settings.webhook_host:
        url = f"{settings.webhook_host}/webapp/?v=3"
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="FitFlow", web_app=WebAppInfo(url=url)),
            )
            logger.info("Default menu button set to WebApp: %s", url)
        except Exception as e:
            logger.warning("Failed to set WebApp menu button: %s — fallback to commands", e)
            await bot.set_chat_menu_button(menu_button=MenuButtonCommands())


async def main():
    logging.basicConfig(
        level=logging.DEBUG if settings.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    bot = Bot(token=settings.bot_token)
    storage = RedisStorage.from_url(settings.redis_url)
    dp = Dispatcher(storage=storage)

    dp.update.middleware(DbSessionMiddleware(session_pool=AsyncSessionFactory))
    dp.message.middleware(SubscriptionMiddleware())
    dp.callback_query.middleware(SubscriptionMiddleware())

    register_all_handlers(dp)

    await setup_bot(bot)

    logger.info("Bot starting...")
    await dp.start_polling(bot, skip_updates=True)


if __name__ == "__main__":
    asyncio.run(main())
