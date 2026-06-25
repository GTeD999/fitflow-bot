from __future__ import annotations

import json
import logging

import anthropic
from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_

from db.models.workout_plan import WorkoutPlan, PlanDay
from db.models.exercise import Exercise
from db.models.user import User
from db.models.ai_usage import AIUsageLog
from bot.states.ai_plan import AIPlanStates
from services.feature_flags import get_flag
from core.config import settings
import difflib

logger = logging.getLogger(__name__)
router = Router()

_CLAUDE_IN_PER_TOKEN = 0.80 / 1_000_000   # claude-haiku-4-5
_CLAUDE_OUT_PER_TOKEN = 4.0 / 1_000_000

_GOALS = {
    "lose_weight": "🔥 Похудение",
    "gain_muscle": "💪 Набор массы",
    "strength": "🏋️ Увеличение силы",
    "keep_fit": "⚡ Поддержать форму",
}

_LEVELS = {
    "beginner": "🌱 Новичок",
    "intermediate": "📈 Средний",
    "advanced": "🔥 Продвинутый",
}

_EQUIPMENT = {
    "gym": "🏋️ Полный зал",
    "home": "🏠 Гантели / турник",
    "bodyweight": "🤸 Только своё тело",
}

_PROMPT = """\
Ты профессиональный фитнес-тренер. Создай детальный план тренировок на основе параметров пользователя.

Параметры:
- Цель: {goal}
- Уровень подготовки: {level}
- Дней тренировок в неделю: {days}
- Оборудование: {equipment}

Верни ТОЛЬКО валидный JSON без пояснений:
{{
  "plan_name": "Название плана",
  "days": [
    {{
      "day_name": "День 1 — Грудь и трицепс",
      "exercises": [
        {{"name": "Жим штанги лёжа", "sets": 4, "reps": 8}},
        {{"name": "Жим гантелей под углом", "sets": 3, "reps": 10}}
      ]
    }}
  ]
}}

Правила:
- Названия упражнений строго на русском языке
- Количество тренировочных дней = {days}
- Упражнения только с доступным оборудованием: {equipment}
- Для похудения: 12-15 повторений, суперсеты, кардио-элементы
- Для набора массы: 8-12 повторений, базовые упражнения
- Для силы: 3-6 повторений, тяжёлые базовые движения
- Для новичков: простые упражнения, 3 подхода, базовые движения
- Для продвинутых: сложные упражнения, периодизация, 4-5 подходов
- В каждый день включи 4-6 упражнений
"""


def _parse_json_response(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:-1])
    return json.loads(text)


async def _generate_plan(goal: str, level: str, days: int, equipment: str) -> tuple[dict, dict]:
    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
    response = await client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=3000,
        messages=[{"role": "user", "content": _PROMPT.format(
            goal=_GOALS[goal],
            level=_LEVELS[level],
            days=days,
            equipment=_EQUIPMENT[equipment],
        )}],
    )
    usage = {
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
    }
    return _parse_json_response(response.content[0].text), usage


async def _refine_plan(current_plan: dict, user_request: str) -> tuple[dict, dict]:
    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
    content = (
        "Ты профессиональный фитнес-тренер. Вот текущий план тренировок пользователя в формате JSON:\n\n"
        + json.dumps(current_plan, ensure_ascii=False)
        + f"\n\nПользователь хочет внести следующие изменения: {user_request}\n\n"
        "Верни ТОЛЬКО обновлённый валидный JSON в том же формате "
        "(plan_name, days[day_name, exercises[name, sets, reps]]). "
        "Вноси только запрошенные изменения, остальное сохрани."
    )
    response = await client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=3000,
        messages=[{"role": "user", "content": content}],
    )
    usage = {
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
    }
    return _parse_json_response(response.content[0].text), usage


async def _match_exercises(session: AsyncSession, exercises: list[dict], user_id: int) -> list[dict]:
    all_ex = (await session.execute(
        select(Exercise).where(
            or_(Exercise.created_by_user_id == None, Exercise.created_by_user_id == user_id)
        )
    )).scalars().all()

    name_map = {e.name.lower(): e for e in all_ex}
    result = []

    for item in exercises:
        raw = item["name"]
        key = raw.lower()
        sets = item.get("sets", 3)
        reps = item.get("reps", 10)

        if key in name_map:
            ex = name_map[key]
            result.append({"exercise_id": ex.id, "exercise_name": ex.name,
                           "sets": sets, "reps": reps, "custom": False})
            continue

        close = difflib.get_close_matches(key, name_map.keys(), n=1, cutoff=0.55)
        if close:
            ex = name_map[close[0]]
            result.append({"exercise_id": ex.id, "exercise_name": ex.name,
                           "sets": sets, "reps": reps, "custom": False, "original_name": raw})
        else:
            result.append({"exercise_id": None, "exercise_name": raw,
                           "sets": sets, "reps": reps, "custom": True})

    return result


async def _log_usage(session: AsyncSession, user_id: int, usage: dict) -> None:
    cost = (
        usage["input_tokens"] * _CLAUDE_IN_PER_TOKEN
        + usage["output_tokens"] * _CLAUDE_OUT_PER_TOKEN
    )
    log = AIUsageLog(
        user_id=user_id,
        feature="ai_plan",
        whisper_duration_sec=0,
        whisper_cost_usd=0,
        claude_input_tokens=usage["input_tokens"],
        claude_output_tokens=usage["output_tokens"],
        claude_cost_usd=round(cost, 6),
        total_cost_usd=round(cost, 6),
    )
    session.add(log)
    await session.commit()


def _format_preview(parsed: dict) -> str:
    lines = [f"📋 <b>Plan: «{parsed['plan_name']}»</b>"]
    for day in parsed["days"]:
        lines.append(f"\n<b>{day['day_name']}</b>")
        for ex in day["exercises"]:
            icon = "⚠️" if ex.get("custom") else "✅"
            lines.append(f"  {icon} {ex['exercise_name']} — {ex['sets']}×{ex['reps']}")
    has_custom = any(e.get("custom") for d in parsed["days"] for e in d["exercises"])
    if has_custom:
        lines.append("\n<i>⚠️ — будет создано как своё упражнение</i>")
    return "\n".join(lines)


def _plan_keyboard() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="✅ Создать план", callback_data="ai_plan_confirm"))
    kb.row(InlineKeyboardButton(text="✏️ Уточнить план", callback_data="ai_plan_refine"))
    kb.row(InlineKeyboardButton(text="🔄 Сгенерировать заново", callback_data="ai_plan_regen"))
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="ai_plan_cancel"))
    return kb


# ─── Старт ────────────────────────────────────────────────────

@router.callback_query(F.data == "ai_plan_start")
async def ai_plan_start(callback: CallbackQuery, state: FSMContext, session: AsyncSession, subscription_tier: str = "free"):
    if not await get_flag(session, "ai_plan_builder_enabled", default=True):
        await callback.answer("Функция временно недоступна", show_alert=True)
        return

    if subscription_tier == "free":
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="💎 Оформить PRO — 350 ⭐", callback_data="buy:pro"))
        await callback.answer()
        await callback.message.edit_text(
            "🔒 <b>AI-генератор планов — функция PRO</b>\n\n"
            "Оформи подписку и получи персональный план:\n"
            "• Бот задаст несколько вопросов\n"
            "• AI создаст план под твои цели и уровень\n"
            "• После тренировок — рекомендации по весам",
            parse_mode="HTML",
            reply_markup=kb.as_markup()
        )
        return

    if not settings.anthropic_api_key:
        await callback.answer("Функция временно недоступна, попробуй позже", show_alert=True)
        return

    await state.clear()
    await state.set_state(AIPlanStates.goal)

    kb = InlineKeyboardBuilder()
    for key, label in _GOALS.items():
        kb.row(InlineKeyboardButton(text=label, callback_data=f"aig_{key}"))
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="ai_plan_cancel"))

    await callback.answer()
    await callback.message.edit_text(
        "🤖 <b>AI-генератор плана тренировок</b>\n\n"
        "Отвечу на несколько вопросов и создам план специально для тебя.\n\n"
        "<b>Какова твоя цель?</b>",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


# ─── Шаг 1: Цель ─────────────────────────────────────────────

@router.callback_query(AIPlanStates.goal, F.data.startswith("aig_"))
async def ai_plan_goal(callback: CallbackQuery, state: FSMContext):
    goal = callback.data[4:]
    await state.update_data(goal=goal)
    await state.set_state(AIPlanStates.level)

    kb = InlineKeyboardBuilder()
    for key, label in _LEVELS.items():
        kb.row(InlineKeyboardButton(text=label, callback_data=f"ail_{key}"))
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="ai_plan_cancel"))

    await callback.answer()
    await callback.message.edit_text(
        f"Цель: <b>{_GOALS[goal]}</b>\n\n"
        "<b>Какой у тебя уровень подготовки?</b>",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


# ─── Шаг 2: Уровень ──────────────────────────────────────────

@router.callback_query(AIPlanStates.level, F.data.startswith("ail_"))
async def ai_plan_level(callback: CallbackQuery, state: FSMContext):
    level = callback.data[4:]
    await state.update_data(level=level)
    await state.set_state(AIPlanStates.days)

    kb = InlineKeyboardBuilder()
    for d in [2, 3, 4, 5]:
        kb.button(text=f"{d} дня" if d < 5 else "5 дней", callback_data=f"aid_{d}")
    kb.adjust(4)
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="ai_plan_cancel"))

    data = await state.get_data()
    await callback.answer()
    await callback.message.edit_text(
        f"Цель: <b>{_GOALS[data['goal']]}</b>\n"
        f"Уровень: <b>{_LEVELS[level]}</b>\n\n"
        "<b>Сколько дней в неделю готов тренироваться?</b>",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


# ─── Шаг 3: Дни ──────────────────────────────────────────────

@router.callback_query(AIPlanStates.days, F.data.startswith("aid_"))
async def ai_plan_days(callback: CallbackQuery, state: FSMContext):
    days = int(callback.data[4:])
    await state.update_data(days=days)
    await state.set_state(AIPlanStates.equipment)

    kb = InlineKeyboardBuilder()
    for key, label in _EQUIPMENT.items():
        kb.row(InlineKeyboardButton(text=label, callback_data=f"aie_{key}"))
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="ai_plan_cancel"))

    data = await state.get_data()
    await callback.answer()
    await callback.message.edit_text(
        f"Цель: <b>{_GOALS[data['goal']]}</b>\n"
        f"Уровень: <b>{_LEVELS[data['level']]}</b>\n"
        f"Дней: <b>{days}</b>\n\n"
        "<b>Какое оборудование доступно?</b>",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


# ─── Шаг 4: Оборудование → генерация ──────────────────────

@router.callback_query(AIPlanStates.equipment, F.data.startswith("aie_"))
async def ai_plan_equipment(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    equipment = callback.data[4:]
    data = await state.get_data()
    goal = data["goal"]
    level = data["level"]
    days = data["days"]

    await callback.answer()
    await callback.message.edit_text(
        f"Цель: <b>{_GOALS[goal]}</b>\n"
        f"Уровень: <b>{_LEVELS[level]}</b>\n"
        f"Дней: <b>{days}</b>\n"
        f"Оборудование: <b>{_EQUIPMENT[equipment]}</b>\n\n"
        "🧠 <b>Генерирую персональный план...</b>\n"
        "<i>Обычно занимает 10–15 секунд</i>",
        parse_mode="HTML",
    )

    try:
        parsed, usage = await _generate_plan(goal, level, days, equipment)
    except Exception as e:
        logger.error(f"AI plan generation error: {e}")
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="🔄 Попробовать снова", callback_data="ai_plan_start"))
        await callback.message.edit_text(
            "❌ Не удалось сгенерировать план. Попробуй ещё раз.",
            reply_markup=kb.as_markup()
        )
        return

    user_result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
    user = user_result.scalar_one_or_none()

    for day in parsed["days"]:
        day["exercises"] = await _match_exercises(session, day["exercises"], user.id)

    try:
        await _log_usage(session, user.id, usage)
    except Exception as e:
        logger.error(f"Failed to log AI plan usage: {e}")

    await state.update_data(ai_parsed=parsed, equipment=equipment)
    await state.set_state(AIPlanStates.confirming)

    preview = _format_preview(parsed)
    await callback.message.edit_text(preview, parse_mode="HTML", reply_markup=_plan_keyboard().as_markup())


# ─── Уточнение плана ─────────────────────────────────────────

@router.callback_query(AIPlanStates.confirming, F.data == "ai_plan_refine")
async def ai_plan_refine_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AIPlanStates.refining)
    await callback.answer()

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="ai_plan_cancel"))

    await callback.message.edit_text(
        "✏️ <b>Напишите, что хотите изменить в плане:</b>\n\n"
        "<i>Например: «добавь кардио в конец каждой тренировки», «убери день груди», «замени приседания на жим ногами»</i>",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


@router.message(AIPlanStates.refining)
async def ai_plan_refine_message(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    current_plan = data.get("ai_parsed")

    processing_msg = await message.answer(
        "🧠 <b>Уточняю план по вашим пожеланиям...</b>",
        parse_mode="HTML"
    )

    try:
        parsed, usage = await _refine_plan(current_plan, message.text)
    except Exception as e:
        logger.error(f"AI plan refine error: {e}")
        await processing_msg.edit_text("❌ Не удалось уточнить план. Попробуй ещё раз.")
        return

    user_result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
    user = user_result.scalar_one_or_none()

    for day in parsed["days"]:
        day["exercises"] = await _match_exercises(session, day["exercises"], user.id)

    try:
        await _log_usage(session, user.id, usage)
    except Exception as e:
        logger.error(f"Failed to log AI plan refine usage: {e}")

    await state.update_data(ai_parsed=parsed)
    await state.set_state(AIPlanStates.confirming)

    preview = _format_preview(parsed)
    await processing_msg.edit_text(preview, parse_mode="HTML", reply_markup=_plan_keyboard().as_markup())


# ─── Перегенерация ────────────────────────────────────────────

@router.callback_query(F.data == "ai_plan_regen")
async def ai_plan_regen(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    goal = data.get("goal")
    level = data.get("level")
    days = data.get("days")
    equipment = data.get("equipment")

    if not all([goal, level, days, equipment]):
        await callback.answer()
        kb = InlineKeyboardBuilder()
        for key, label in _GOALS.items():
            kb.row(InlineKeyboardButton(text=label, callback_data=f"aig_{key}"))
        kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="ai_plan_cancel"))
        await state.set_state(AIPlanStates.goal)
        await callback.message.edit_text(
            "🤖 <b>AI-генератор плана</b>\n\n<b>Какова твоя цель?</b>",
            parse_mode="HTML",
            reply_markup=kb.as_markup()
        )
        return

    await callback.answer()
    await callback.message.edit_text(
        "🧠 <b>Генерирую новый вариант плана...</b>",
        parse_mode="HTML",
    )

    try:
        parsed, usage = await _generate_plan(goal, level, days, equipment)
    except Exception as e:
        logger.error(f"AI plan regen error: {e}")
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="🔄 Попробовать снова", callback_data="ai_plan_regen"))
        await callback.message.edit_text(
            "❌ Не удалось сгенерировать. Попробуй ещё раз.",
            reply_markup=kb.as_markup()
        )
        return

    user_result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
    user = user_result.scalar_one_or_none()

    for day in parsed["days"]:
        day["exercises"] = await _match_exercises(session, day["exercises"], user.id)

    try:
        await _log_usage(session, user.id, usage)
    except Exception as e:
        logger.error(f"Failed to log AI plan regen usage: {e}")

    await state.update_data(ai_parsed=parsed)
    await state.set_state(AIPlanStates.confirming)

    preview = _format_preview(parsed)
    await callback.message.edit_text(preview, parse_mode="HTML", reply_markup=_plan_keyboard().as_markup())


# ─── Подтверждение и сохранение ──────────────────────────────

@router.callback_query(AIPlanStates.confirming, F.data == "ai_plan_confirm")
async def ai_plan_confirm(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    parsed = data.get("ai_parsed")

    user_result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
    user = user_result.scalar_one_or_none()

    if not parsed or not user:
        await callback.answer("Что-то пошло не так", show_alert=True)
        await state.clear()
        return

    plan = WorkoutPlan(user_id=user.id, title=parsed["plan_name"], weeks=4, is_active=True)
    session.add(plan)
    await session.flush()

    for day_idx, day_data in enumerate(parsed["days"], 1):
        exercises = []
        for ex_data in day_data["exercises"]:
            ex_id = ex_data.get("exercise_id")
            if ex_id is None:
                custom = Exercise(
                    name=ex_data["exercise_name"],
                    muscle_groups="Другое",
                    equipment="none",
                    difficulty="beginner",
                    category="Другое",
                    sets_default=ex_data.get("sets", 3),
                    reps_default=ex_data.get("reps", 10),
                    created_by_user_id=user.id,
                )
                session.add(custom)
                await session.flush()
                ex_id = custom.id

            exercises.append({
                "exercise_id": ex_id,
                "exercise_name": ex_data["exercise_name"],
                "sets": ex_data.get("sets", 3),
                "reps": ex_data.get("reps", 10),
            })

        session.add(PlanDay(
            plan_id=plan.id,
            week_number=1,
            day_number=day_idx,
            day_name=day_data["day_name"],
            exercises=exercises,
        ))

    await session.commit()
    await state.clear()

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="📋 Открыть план", callback_data=f"pview_{plan.id}"))
    kb.row(InlineKeyboardButton(text="🏋️ Тренироваться", callback_data=f"wo_plan_{plan.id}"))

    await callback.message.edit_text(
        f"🎉 <b>Персональный план «{plan.title}»</b> создан!\n\n"
        f"Тренировочных дней: {len(parsed['days'])}\n\n"
        "После первой тренировки AI подскажет оптимальные веса для следующего занятия. 💪",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


# ─── Отмена ───────────────────────────────────────────────────

@router.callback_query(F.data == "ai_plan_cancel")
async def ai_plan_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("Отменено.")
