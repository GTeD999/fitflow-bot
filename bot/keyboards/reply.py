from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, WebAppInfo
from aiogram.utils.keyboard import ReplyKeyboardBuilder
from core.config import settings


def main_menu() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    webapp_url = f"{settings.webhook_host}/webapp/?v=3" if settings.webhook_host else None
    if webapp_url:
        builder.row(KeyboardButton(text="🚀 Открыть FitFlow App", web_app=WebAppInfo(url=webapp_url)))
    builder.row(
        KeyboardButton(text="🏋️ Начать тренировку"),
        KeyboardButton(text="📋 Мой план"),
    )
    builder.row(
        KeyboardButton(text="📊 Статистика"),
        KeyboardButton(text="💎 Подписка"),
    )
    return builder.as_markup(resize_keyboard=True)
