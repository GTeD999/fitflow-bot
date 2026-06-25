from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, InlineQuery, InlineQueryResultArticle, InputTextMessageContent
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from db.models.exercise import Exercise
import hashlib

router = Router()


@router.message(Command("exercises"))
async def cmd_exercises(message: Message, session: AsyncSession):
    # TODO: Phase 6 — показать фильтры по мышечным группам и инвентарю
    await message.answer("📚 Библиотека упражнений\n\nИспользуй @fitflow_bot <название> для быстрого поиска")


@router.inline_query()
async def inline_exercise_search(query: InlineQuery, session: AsyncSession):
    search = query.query.strip()
    if not search:
        await query.answer([], cache_time=0)
        return

    result = await session.execute(
        select(Exercise).where(
            or_(
                Exercise.name.ilike(f"%{search}%"),
                Exercise.name_en.ilike(f"%{search}%"),
            )
        ).limit(10)
    )
    exercises = result.scalars().all()

    results = [
        InlineQueryResultArticle(
            id=hashlib.md5(f"{ex.id}".encode()).hexdigest(),
            title=ex.name,
            description=f"{ex.muscle_groups} | {ex.difficulty}",
            input_message_content=InputTextMessageContent(
                message_text=f"*{ex.name}*\n\n{ex.description or ''}\n\n"
                             f"Мышцы: {ex.muscle_groups}\nИнвентарь: {ex.equipment}",
                parse_mode="Markdown",
            ),
        )
        for ex in exercises
    ]
    await query.answer(results, cache_time=60)
