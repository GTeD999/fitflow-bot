from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

router = Router()


@router.message(F.text == "🤖 AI-тренер")
@router.message(Command("coach"))
async def cmd_coach(message: Message, state: FSMContext, session: AsyncSession):
    # TODO: Phase 6 — проверить лимит для Free, передать профиль + последние тренировки в Claude
    await message.answer(
        "🤖 AI-тренер\n\nЗадай любой вопрос про тренировки, питание или восстановление."
    )


@router.message(F.text, flags={"coach_mode": True})
async def handle_coach_question(message: Message, session: AsyncSession):
    # TODO: Phase 6 — вызов services.ai.ask_coach
    pass
