from datetime import datetime, timedelta
import json
import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from db.models.workout_plan import WorkoutPlan, PlanDay
from db.models.workout import Workout, WorkoutSet
from db.models.user import User
from db.models.ai_usage import AIUsageLog
from bot.states.workout import WorkoutStates
from core.constants import FREE_LIMITS
from core.config import settings
from services.feature_flags import get_flag

logger = logging.getLogger(__name__)

_GPT4O_MINI_IN = 0.15 / 1_000_000
_GPT4O_MINI_OUT = 0.60 / 1_000_000

router = Router()


async def _get_user(session: AsyncSession, telegram_id: int) -> User | None:
    r = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return r.scalar_one_or_none()


# ─── Выбор плана и дня ─────────────────────────────────────────

@router.message(F.text == "🏋️ Начать тренировку")
@router.message(Command("workout"))
async def start_workout_menu(message: Message, session: AsyncSession):
    user = await _get_user(session, message.from_user.id)
    if not user:
        await message.answer("Сначала пройди регистрацию — /start")
        return

    plans = (await session.execute(
        select(WorkoutPlan)
        .where(WorkoutPlan.user_id == user.id)
        .order_by(WorkoutPlan.is_active.desc(), WorkoutPlan.created_at.desc())
    )).scalars().all()

    if not plans:
        kb = InlineKeyboardBuilder()
        kb.button(text="📋 Создать план", callback_data="create_plan")
        await message.answer("Сначала создай план тренировок! 👇", reply_markup=kb.as_markup())
        return

    kb = InlineKeyboardBuilder()
    for plan in plans:
        label = f"{'⭐ ' if plan.is_active else ''}{plan.title}"
        kb.button(text=label, callback_data=f"wo_plan_{plan.id}")
    kb.adjust(1)
    await message.answer("Выбери план:", reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("wo_plan_"))
async def select_plan_day(callback: CallbackQuery, session: AsyncSession):
    plan_id = int(callback.data.split("_")[2])

    days = (await session.execute(
        select(PlanDay).where(PlanDay.plan_id == plan_id).order_by(PlanDay.day_number)
    )).scalars().all()

    plan = await session.get(WorkoutPlan, plan_id)

    if not days:
        kb = InlineKeyboardBuilder()
        kb.button(text="➕ Добавить день", callback_data=f"addday_{plan_id}")
        await callback.message.edit_text(
            f"В плане «{plan.title}» нет тренировочных дней.",
            reply_markup=kb.as_markup()
        )
        return

    kb = InlineKeyboardBuilder()
    for day in days:
        ex_count = len(day.exercises or [])
        kb.button(
            text=f"День {day.day_number}: {day.day_name}  ({ex_count} упр.)",
            callback_data=f"wo_day_{day.id}"
        )
    kb.adjust(1)
    await callback.message.edit_text(
        f"📋 <b>{plan.title}</b>\n\nВыбери день тренировки:",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


@router.callback_query(F.data.startswith("wo_day_"))
async def start_workout_session(callback: CallbackQuery, state: FSMContext, session: AsyncSession, subscription_tier: str = "free"):
    day_id = int(callback.data.split("_")[2])
    day = await session.get(PlanDay, day_id)

    if not day or not day.exercises:
        await callback.answer("В этом дне нет упражнений!", show_alert=True)
        return

    user = await _get_user(session, callback.from_user.id)

    if subscription_tier == "free" and user:
        week_start = (datetime.utcnow() - timedelta(days=datetime.utcnow().weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        workouts_this_week = (await session.execute(
            select(func.count(Workout.id))
            .where(Workout.user_id == user.id)
            .where(Workout.started_at >= week_start)
        )).scalar() or 0

        if workouts_this_week >= FREE_LIMITS["max_workouts_per_week"]:
            kb = InlineKeyboardBuilder()
            kb.button(text="💎 Оформить PRO — 350 ⭐", callback_data="buy:pro")
            await callback.answer()
            await callback.message.edit_text(
                "🔒 <b>Лимит тренировок на этой неделе</b>\n\n"
                f"В бесплатной версии — <b>{FREE_LIMITS['max_workouts_per_week']} тренировки в неделю</b>.\n"
                f"Использовано: {workouts_this_week}/{FREE_LIMITS['max_workouts_per_week']}\n\n"
                "Оформи <b>PRO</b> — безлимитные тренировки!",
                parse_mode="HTML",
                reply_markup=kb.as_markup()
            )
            return

    workout = Workout(
        user_id=user.id,
        plan_id=day.plan_id,
        plan_day_id=day_id,
        is_completed=False,
    )
    session.add(workout)
    await session.commit()
    await session.refresh(workout)

    await state.set_state(WorkoutStates.active)
    await state.update_data(
        workout_id=workout.id,
        user_id=user.id,
        exercises=day.exercises,
        exercise_idx=0,
        set_num=1,
        total_volume=0.0,
    )

    await callback.message.edit_text(
        f"🏋️ <b>Тренировка начата!</b>\n"
        f"День: <b>{day.day_name}</b>\n"
        f"Упражнений: {len(day.exercises)}",
        parse_mode="HTML"
    )
    await _show_exercise(callback.message, state, session)


# ─── Ход тренировки ────────────────────────────────────────────

async def _get_prev_result(session: AsyncSession, user_id: int, exercise_id: int, current_workout_id: int) -> str:
    """Возвращает строку с результатом прошлой тренировки для данного упражнения."""
    last = (await session.execute(
        select(Workout.id, Workout.started_at)
        .join(WorkoutSet, WorkoutSet.workout_id == Workout.id)
        .where(Workout.user_id == user_id)
        .where(WorkoutSet.exercise_id == exercise_id)
        .where(Workout.is_completed == True)
        .where(Workout.id != current_workout_id)
        .group_by(Workout.id, Workout.started_at)
        .order_by(Workout.started_at.desc())
        .limit(1)
    )).first()

    if not last:
        return ""

    sets = (await session.execute(
        select(WorkoutSet)
        .where(WorkoutSet.workout_id == last.id)
        .where(WorkoutSet.exercise_id == exercise_id)
        .order_by(WorkoutSet.set_number)
    )).scalars().all()

    if not sets:
        return ""

    date_str = last.started_at.strftime("%d.%m")
    weights = [s.weight_kg for s in sets if s.weight_kg]
    if weights:
        best = max(sets, key=lambda s: (s.weight_kg or 0) * (s.reps or 0))
        return f"\n📊 <i>Прошлый раз ({date_str}): {best.weight_kg:.1f} кг × {best.reps} повт.</i>"
    else:
        avg_reps = int(sum(s.reps for s in sets if s.reps) / len(sets))
        return f"\n📊 <i>Прошлый раз ({date_str}): {avg_reps} повт. (без веса)</i>"


async def _show_exercise(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    exercises = data["exercises"]
    idx = data["exercise_idx"]
    set_num = data["set_num"]
    ex = exercises[idx]
    workout_id = data["workout_id"]
    user_id = data.get("user_id")

    prev = ""
    ex_id = ex.get("exercise_id")
    if ex_id and user_id:
        prev = await _get_prev_result(session, user_id, ex_id, workout_id)

    kb = InlineKeyboardBuilder()
    kb.button(text=f"✅ Подход {set_num} выполнен", callback_data="set_done")
    kb.button(text="⏭ Пропустить упражнение", callback_data="skip_exercise")
    kb.button(text="🛑 Завершить тренировку", callback_data="finish_workout")
    kb.adjust(1)

    progress = f"{idx + 1}/{len(exercises)}"
    await message.answer(
        f"💪 <b>{ex['exercise_name']}</b>  [{progress}]\n\n"
        f"Подход <b>{set_num}</b> из <b>{ex['sets']}</b>\n"
        f"Целевые повторения: <b>{ex['reps']}</b>"
        f"{prev}",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


@router.callback_query(WorkoutStates.active, F.data == "set_done")
async def set_done(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_reply_markup(reply_markup=None)
    await state.set_state(WorkoutStates.entering_weight)

    kb = InlineKeyboardBuilder()
    kb.button(text="Без веса (с весом тела)", callback_data="weight_0")

    await callback.message.answer(
        "Введи вес (кг):\nНапример: <code>80</code> или <code>22.5</code>",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


@router.callback_query(WorkoutStates.entering_weight, F.data == "weight_0")
async def weight_zero(callback: CallbackQuery, state: FSMContext):
    await state.update_data(current_weight=0.0)
    await state.set_state(WorkoutStates.entering_reps)
    await callback.message.edit_text("Сколько повторений сделал?")


@router.message(WorkoutStates.entering_weight)
async def weight_entered(message: Message, state: FSMContext):
    try:
        weight = float(message.text.strip().replace(",", "."))
        if not 0 <= weight <= 1000:
            raise ValueError
    except ValueError:
        await message.answer("Введи число — например: <code>60</code> или <code>22.5</code>", parse_mode="HTML")
        return

    await state.update_data(current_weight=weight)
    await state.set_state(WorkoutStates.entering_reps)
    await message.answer("Сколько повторений сделал?")


@router.message(WorkoutStates.entering_reps)
async def reps_entered(message: Message, state: FSMContext, session: AsyncSession):
    try:
        reps = int(message.text.strip())
        if not 1 <= reps <= 200:
            raise ValueError
    except ValueError:
        await message.answer("Введи целое число (1–200)")
        return

    data = await state.get_data()
    exercises = data["exercises"]
    idx = data["exercise_idx"]
    set_num = data["set_num"]
    weight = data["current_weight"]
    total_volume = data["total_volume"]
    workout_id = data["workout_id"]
    ex = exercises[idx]

    ws = WorkoutSet(
        workout_id=workout_id,
        exercise_id=ex["exercise_id"],
        set_number=set_num,
        weight_kg=weight if weight > 0 else None,
        reps=reps,
        is_completed=True,
    )
    session.add(ws)
    await session.commit()

    total_volume += weight * reps
    weight_str = f"{weight} кг × " if weight > 0 else ""
    await message.answer(f"✅ Подход {set_num}: {weight_str}{reps} повт.")

    if set_num < ex["sets"]:
        await state.update_data(set_num=set_num + 1, total_volume=total_volume)
        await state.set_state(WorkoutStates.active)
        await _show_exercise(message, state, session)
    else:
        next_idx = idx + 1
        if next_idx < len(exercises):
            await state.update_data(exercise_idx=next_idx, set_num=1, total_volume=total_volume)
            await state.set_state(WorkoutStates.active)
            next_ex = exercises[next_idx]
            await message.answer(
                f"Упражнение завершено! 💪\nСледующее: <b>{next_ex['exercise_name']}</b>",
                parse_mode="HTML"
            )
            await _show_exercise(message, state, session)
        else:
            await state.update_data(total_volume=total_volume)
            await _finish_workout(message, state, session)


@router.callback_query(WorkoutStates.active, F.data == "skip_exercise")
async def skip_exercise(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    exercises = data["exercises"]
    next_idx = data["exercise_idx"] + 1

    await callback.message.edit_reply_markup(reply_markup=None)

    if next_idx < len(exercises):
        await state.update_data(exercise_idx=next_idx, set_num=1)
        await callback.message.answer(
            f"⏭ Пропущено. Следующее: <b>{exercises[next_idx]['exercise_name']}</b>",
            parse_mode="HTML"
        )
        await _show_exercise(callback.message, state, session)
    else:
        await _finish_workout(callback.message, state, session)


@router.callback_query(WorkoutStates.active, F.data == "finish_workout")
async def finish_workout_early(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    await callback.message.edit_reply_markup(reply_markup=None)
    await _finish_workout(callback.message, state, session)


async def _finish_workout(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    workout_id = data["workout_id"]
    total_volume = data.get("total_volume", 0.0)
    exercises = data["exercises"]

    workout = await session.get(Workout, workout_id)
    if workout:
        workout.is_completed = True
        workout.finished_at = datetime.utcnow()
        workout.total_volume_kg = round(total_volume, 1)
        await session.commit()

    sets_done = (await session.execute(
        select(WorkoutSet).where(WorkoutSet.workout_id == workout_id)
    )).scalars().all()

    await state.clear()

    from bot.keyboards.reply import main_menu

    text = "🏆 <b>Тренировка завершена!</b>\n\n"
    text += f"Упражнений в плане: {len(exercises)}\n"
    text += f"Подходов записано: {len(sets_done)}\n"
    if total_volume > 0:
        text += f"Общий объём: <b>{total_volume:.1f} кг</b>\n"

    await message.answer(text, parse_mode="HTML", reply_markup=main_menu())

    # AI-советник: рекомендации для следующей тренировки
    if sets_done and settings.openai_api_key:
        try:
            ai_enabled = await get_flag(session, "ai_workout_advice_enabled", default=True)
            if ai_enabled:
                advice = await _generate_workout_advice(session, sets_done, exercises, workout_id)
                if advice:
                    await message.answer(advice, parse_mode="HTML")
        except Exception as e:
            logger.error(f"Workout advice error: {e}")


async def _generate_workout_advice(
    session: AsyncSession,
    sets_done: list,
    exercises: list,
    workout_id: int,
) -> str | None:
    from openai import AsyncOpenAI

    sets_summary = []
    by_exercise: dict[str, list] = {}
    for s in sets_done:
        name = next((e["exercise_name"] for e in exercises if e["exercise_id"] == s.exercise_id), f"id:{s.exercise_id}")
        by_exercise.setdefault(name, []).append({"weight": s.weight_kg, "reps": s.reps_done})

    for name, sets in by_exercise.items():
        best = max(sets, key=lambda x: (x["weight"] or 0) * (x["reps"] or 0))
        sets_summary.append(f"- {name}: {len(sets)} подходов, лучший {best['weight'] or 0} кг × {best['reps'] or 0} повт.")

    if not sets_summary:
        return None

    prompt = (
        "Ты фитнес-тренер. Пользователь только что завершил тренировку. "
        "Дай КОНКРЕТНЫЕ рекомендации по весам для следующей тренировки — "
        "увеличить, оставить или снизить. Ответ строго на русском, без воды, 3-5 пунктов.\n\n"
        "Результаты тренировки:\n" + "\n".join(sets_summary)
    )

    client = AsyncOpenAI(api_key=settings.openai_api_key)
    response = await client.chat.completions.create(
        model="gpt-4o-mini",
        max_tokens=400,
        messages=[{"role": "user", "content": prompt}],
    )
    advice_text = response.choices[0].message.content.strip()
    usage = response.usage

    # Логируем
    workout = await session.get(Workout, workout_id)
    if workout:
        cost = usage.prompt_tokens * _GPT4O_MINI_IN + usage.completion_tokens * _GPT4O_MINI_OUT
        session.add(AIUsageLog(
            user_id=workout.user_id,
            feature="workout_advice",
            whisper_duration_sec=0,
            whisper_cost_usd=0,
            claude_input_tokens=usage.prompt_tokens,
            claude_output_tokens=usage.completion_tokens,
            claude_cost_usd=round(cost, 6),
            total_cost_usd=round(cost, 6),
        ))
        await session.commit()

    return f"🤖 <b>Рекомендации AI для следующей тренировки:</b>\n\n{advice_text}"
