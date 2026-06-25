from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from db.models.workout import Workout, WorkoutSet
from db.models.exercise import Exercise
from db.models.user import User

router = Router()


async def _get_user(session: AsyncSession, telegram_id: int) -> User | None:
    r = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return r.scalar_one_or_none()


@router.message(F.text == "📊 Статистика")
@router.message(Command("stats"))
async def cmd_stats(message: Message, session: AsyncSession):
    user = await _get_user(session, message.from_user.id)
    if not user:
        await message.answer("Сначала пройди регистрацию — /start")
        return

    total_workouts = (await session.execute(
        select(func.count(Workout.id))
        .where(Workout.user_id == user.id)
        .where(Workout.is_completed == True)
    )).scalar() or 0

    total_sets = (await session.execute(
        select(func.count(WorkoutSet.id))
        .join(Workout, Workout.id == WorkoutSet.workout_id)
        .where(Workout.user_id == user.id)
    )).scalar() or 0

    total_volume = (await session.execute(
        select(func.sum(Workout.total_volume_kg))
        .where(Workout.user_id == user.id)
        .where(Workout.is_completed == True)
    )).scalar() or 0.0

    text = (
        "📊 <b>Твоя статистика</b>\n\n"
        f"Тренировок завершено: <b>{total_workouts}</b>\n"
        f"Подходов выполнено: <b>{total_sets}</b>\n"
        f"Общий объём: <b>{total_volume:.1f} кг</b>\n"
    )

    kb = InlineKeyboardBuilder()
    if total_workouts > 0:
        kb.button(text="📈 Прогресс по упражнениям", callback_data="stats_progress")

    await message.answer(text, parse_mode="HTML", reply_markup=kb.as_markup() if total_workouts > 0 else None)


# ─── Прогресс по упражнениям ───────────────────────────────────

@router.callback_query(F.data == "stats_progress")
async def show_progress_list(callback: CallbackQuery, session: AsyncSession):
    user = await _get_user(session, callback.from_user.id)
    if not user:
        await callback.answer("Сначала пройди регистрацию", show_alert=True)
        return

    exercise_ids = (await session.execute(
        select(WorkoutSet.exercise_id)
        .join(Workout, Workout.id == WorkoutSet.workout_id)
        .where(Workout.user_id == user.id)
        .where(WorkoutSet.exercise_id != None)
        .distinct()
    )).scalars().all()

    if not exercise_ids:
        await callback.answer("Нет данных о тренировках", show_alert=True)
        return

    exercises = (await session.execute(
        select(Exercise)
        .where(Exercise.id.in_(exercise_ids))
        .order_by(Exercise.category, Exercise.name)
    )).scalars().all()

    kb = InlineKeyboardBuilder()
    for ex in exercises:
        kb.button(text=ex.name, callback_data=f"stats_ex_{ex.id}")
    kb.adjust(1)

    await callback.message.edit_text(
        "📈 <b>Прогресс по упражнениям</b>\n\nВыбери упражнение:",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


@router.callback_query(F.data.startswith("stats_ex_"))
async def show_exercise_history(callback: CallbackQuery, session: AsyncSession):
    ex_id = int(callback.data.split("_")[2])
    user = await _get_user(session, callback.from_user.id)
    if not user:
        await callback.answer()
        return

    ex = await session.get(Exercise, ex_id)
    if not ex:
        await callback.answer("Упражнение не найдено", show_alert=True)
        return

    # Последние 10 тренировок с этим упражнением
    recent_workouts = (await session.execute(
        select(Workout.id, Workout.started_at)
        .join(WorkoutSet, WorkoutSet.workout_id == Workout.id)
        .where(Workout.user_id == user.id)
        .where(WorkoutSet.exercise_id == ex_id)
        .where(Workout.is_completed == True)
        .group_by(Workout.id, Workout.started_at)
        .order_by(Workout.started_at.desc())
        .limit(10)
    )).all()

    if not recent_workouts:
        await callback.answer("Нет данных", show_alert=True)
        return

    workout_ids = [r.id for r in recent_workouts]
    workout_dates = {r.id: r.started_at for r in recent_workouts}

    all_sets = (await session.execute(
        select(WorkoutSet)
        .where(WorkoutSet.workout_id.in_(workout_ids))
        .where(WorkoutSet.exercise_id == ex_id)
        .order_by(WorkoutSet.workout_id, WorkoutSet.set_number)
    )).scalars().all()

    # Группируем по тренировке
    grouped: dict[int, list] = {}
    for s in all_sets:
        grouped.setdefault(s.workout_id, []).append(s)

    # Строим текст в хронологическом порядке (reversed = от старых к новым)
    lines = [f"📈 <b>{ex.name}</b>\n"]
    first_best_weight = None
    last_best_weight = None

    for wo_id in reversed(workout_ids):
        sets = grouped.get(wo_id, [])
        if not sets:
            continue
        date_str = workout_dates[wo_id].strftime("%d.%m")
        weights = [s.weight_kg for s in sets if s.weight_kg]
        if weights:
            best_w = max(weights)
            best_set = max(sets, key=lambda s: (s.weight_kg or 0) * (s.reps or 0))
            arrow = ""
            if last_best_weight is not None:
                if best_w > last_best_weight:
                    arrow = " ↑"
                elif best_w < last_best_weight:
                    arrow = " ↓"
            if first_best_weight is None:
                first_best_weight = best_w
            last_best_weight = best_w
            lines.append(f"<code>{date_str}</code>  {len(sets)} подх.  💪 {best_w:.1f} кг × {best_set.reps} повт.{arrow}")
        else:
            avg_reps = int(sum(s.reps for s in sets if s.reps) / max(len(sets), 1))
            lines.append(f"<code>{date_str}</code>  {len(sets)} подх.  {avg_reps} повт. (без веса)")

    # Итог: прогресс
    if first_best_weight is not None and last_best_weight is not None and first_best_weight != last_best_weight:
        diff = last_best_weight - first_best_weight
        sign = "+" if diff > 0 else ""
        lines.append(f"\n<b>Прогресс за период: {sign}{diff:.1f} кг</b> {'🔥' if diff > 0 else '📉'}")

    kb = InlineKeyboardBuilder()
    kb.button(text="← Назад к списку", callback_data="stats_progress")

    await callback.message.edit_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )
