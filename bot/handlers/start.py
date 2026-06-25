from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from core.config import settings
from db.models.user import User
from bot.keyboards.reply import main_menu

router = Router()


def _webapp_inline_keyboard() -> InlineKeyboardMarkup | None:
    if not settings.webhook_host:
        return None
    url = f"{settings.webhook_host}/webapp/?v=3"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Открыть FitFlow App", web_app=WebAppInfo(url=url))]
        ]
    )


@router.message(CommandStart())
async def cmd_start(message: Message, session: AsyncSession):
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()

    if user and user.is_onboarded:
        await message.answer(
            f"С возвращением, {message.from_user.first_name}! 💪\n\n"
            "Открой приложение кнопкой ниже или через меню рядом с полем ввода.",
            reply_markup=main_menu(),
        )
        kb = _webapp_inline_keyboard()
        if kb:
            await message.answer("Запустить FitFlow:", reply_markup=kb)
    else:
        if not user:
            user = User(
                telegram_id=message.from_user.id,
                username=message.from_user.username,
                first_name=message.from_user.first_name,
            )
            session.add(user)
            await session.commit()

        from bot.keyboards.inline import onboarding_start_keyboard
        await message.answer(
            f"Привет, {message.from_user.first_name}! Я FitFlow — твой персональный тренер 💪\n\n"
            "Давай составим план тренировок под тебя. Это займёт минуту.",
            reply_markup=onboarding_start_keyboard(),
        )


@router.message(Command("app"))
async def cmd_app(message: Message):
    kb = _webapp_inline_keyboard()
    if not kb:
        await message.answer("WebApp временно недоступен.")
        return
    await message.answer(
        "Нажми кнопку ниже, чтобы открыть FitFlow как Mini App 👇\n"
        "(Не открывай ссылку в браузере — иначе авторизация Telegram не пройдёт.)",
        reply_markup=kb,
    )
    await message.answer(
        "Также можно открыть приложение через нижнее меню.",
        reply_markup=main_menu(),
    )


@router.message(F.text == "🚀 Открыть FitFlow App")
async def open_app_text(message: Message):
    kb = _webapp_inline_keyboard()
    if kb:
        await message.answer("Открой Mini App кнопкой ниже:", reply_markup=kb)
