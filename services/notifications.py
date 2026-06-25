from aiogram import Bot
import logging

logger = logging.getLogger(__name__)


async def send_message(bot: Bot, telegram_id: int, text: str, parse_mode: str = "HTML"):
    try:
        await bot.send_message(chat_id=telegram_id, text=text, parse_mode=parse_mode)
    except Exception as e:
        logger.warning(f"Failed to send message to {telegram_id}: {e}")
