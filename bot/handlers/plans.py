from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_, func, update
from db.models.workout_plan import WorkoutPlan, PlanDay
from db.models.workout import Workout
from db.models.exercise import Exercise
from db.models.user import User
from bot.states.plan import PlanCreationStates
from core.constants import FREE_LIMITS
from core.config import settings
from services.feature_flags import get_flag


async def _voice_plan_available(session: AsyncSession) -> bool:
    if not settings.openai_api_key:
        return False
    return await get_flag(session, "ai_voice_plan_enabled", default=True)


async def _ai_plan_available(session: AsyncSession) -> bool:
    if not settings.openai_api_key:
        return False
    return await get_flag(session, "ai_plan_builder_enabled", default=True)

router = Router()

EXERCISES_PER_PAGE = 10
CATEGORIES = ["Грудь", "Спина", "Ноги", "Плечи", "Бицепс", "Трицепс", "Кор", "Кардио"]
SETS_OPTIONS = [1, 2, 3, 4, 5, 6]
REPS_OPTIONS = [5, 6, 8, 10, 12, 15, 20]
DEFAULT_SETS = 3
DEFAULT_REPS = 10


async def _get_user(session: AsyncSession, telegram_id: int) -> User | None:
    r = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return r.scalar_one_or_none()


# ─── Просмотр планов ───────────────────────────────────────────

@router.message(F.text == "📋 Мой план")
async def show_plans(message: Message, session: AsyncSession):
    user = await _get_user(session, message.from_user.id)
    if not user:
        await message.answer("Сначала пройди регистрацию — /start")
        return

    plans = (await session.execute(
        select(WorkoutPlan)
        .where(WorkoutPlan.user_id == user.id)
        .order_by(WorkoutPlan.created_at.desc())
    )).scalars().all()

    voice_ok = await _voice_plan_available(session)
    ai_ok = await _ai_plan_available(session)

    kb = InlineKeyboardBuilder()
    if not plans:
        kb.row(InlineKeyboardButton(text="➕ Создать план", callback_data="create_plan"))
        if ai_ok:
            kb.row(InlineKeyboardButton(text="🤖 Создать AI-план", callback_data="ai_plan_start"))
        if voice_ok:
            kb.row(InlineKeyboardButton(text="🎙 Создать голосом", callback_data="voice_plan_start"))
        await message.answer("У тебя пока нет планов тренировок. Создай первый! 👇",
                             reply_markup=kb.as_markup())
        return

    for plan in plans:
        label = f"{'✅ ' if plan.is_active else ''}{plan.title}"
        kb.button(text=label, callback_data=f"pview_{plan.id}")
    kb.adjust(1)
    kb.row(InlineKeyboardButton(text="➕ Создать новый план", callback_data="create_plan"))
    if ai_ok:
        kb.row(InlineKeyboardButton(text="🤖 Создать AI-план", callback_data="ai_plan_start"))
    if voice_ok:
        kb.row(InlineKeyboardButton(text="🎙 Создать голосом", callback_data="voice_plan_start"))

    text = "📋 <b>Твои планы тренировок</b>\n\n"
    for i, plan in enumerate(plans, 1):
        active = " — активный" if plan.is_active else ""
        text += f"{i}. {plan.title}{active}\n"
    await message.answer(text, parse_mode="HTML", reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("pview_"))
async def view_plan(callback: CallbackQuery, session: AsyncSession):
    plan_id = int(callback.data.split("_")[1])
    plan = await session.get(WorkoutPlan, plan_id)
    if not plan:
        await callback.answer("План не найден", show_alert=True)
        return

    days = (await session.execute(
        select(PlanDay).where(PlanDay.plan_id == plan_id).order_by(PlanDay.day_number)
    )).scalars().all()

    text = f"📋 <b>{plan.title}</b>\n\n"
    if days:
        for day in days:
            text += f"<b>День {day.day_number}: {day.day_name}</b>\n"
            for ex in (day.exercises or []):
                text += f"  • {ex['exercise_name']} — {ex['sets']}×{ex['reps']}\n"
            text += "\n"
    else:
        text += "Дней пока нет.\n"

    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить день", callback_data=f"addday_{plan_id}")
    kb.button(text="🏋️ Тренироваться", callback_data=f"wo_plan_{plan_id}")
    if not plan.is_active:
        kb.button(text="✅ Сделать активным", callback_data=f"setactive_{plan_id}")
    kb.button(text="🗑 Удалить план", callback_data=f"delplan_{plan_id}")
    kb.adjust(1)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb.as_markup())


# ─── Создание плана ────────────────────────────────────────────

@router.callback_query(F.data == "create_plan")
async def create_plan_start(callback: CallbackQuery, state: FSMContext, session: AsyncSession, subscription_tier: str = "free"):
    if subscription_tier == "free":
        user = await _get_user(session, callback.from_user.id)
        if user:
            count = (await session.execute(
                select(func.count(WorkoutPlan.id)).where(WorkoutPlan.user_id == user.id)
            )).scalar() or 0
            if count >= FREE_LIMITS["max_plans"]:
                kb = InlineKeyboardBuilder()
                kb.button(text="💎 Оформить PRO — 350 ⭐", callback_data="buy:pro")
                await callback.answer()
                await callback.message.edit_text(
                    "🔒 <b>Лимит исчерпан</b>\n\n"
                    f"В бесплатной версии можно создать только <b>{FREE_LIMITS['max_plans']} план</b>.\n\n"
                    "Оформи <b>PRO</b> — безлимитные планы и тренировки!",
                    parse_mode="HTML",
                    reply_markup=kb.as_markup()
                )
                return

    await state.clear()
    await state.set_state(PlanCreationStates.entering_name)
    await callback.message.edit_text(
        "Введи название плана:\n\n"
        "Например: <i>Сплит на массу</i>, <i>Full Body 3×</i>, <i>Руки и плечи</i>",
        parse_mode="HTML"
    )


@router.message(PlanCreationStates.entering_name)
async def plan_name_entered(message: Message, state: FSMContext, session: AsyncSession):
    name = message.text.strip()
    if len(name) < 2:
        await message.answer("Слишком короткое название, попробуй ещё раз.")
        return

    user = await _get_user(session, message.from_user.id)
    plan = WorkoutPlan(user_id=user.id, title=name, weeks=4, is_active=False)
    session.add(plan)
    await session.commit()
    await session.refresh(plan)

    await state.update_data(plan_id=plan.id, day_count=0, builder_user_id=user.id)
    await state.set_state(PlanCreationStates.entering_day_name)
    await message.answer(
        f"✅ План <b>{name}</b> создан!\n\n"
        "Теперь добавь первый тренировочный день.\n"
        "Введи его название — например: <i>Ноги</i>, <i>Грудь и трицепс</i>",
        parse_mode="HTML"
    )


# ─── Добавление дня ────────────────────────────────────────────

@router.callback_query(F.data.startswith("addday_"))
async def add_day_callback(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    suffix = callback.data[len("addday_"):]
    user = await _get_user(session, callback.from_user.id)
    if suffix != "more":
        plan_id = int(suffix)
        days_existing = (await session.execute(
            select(PlanDay).where(PlanDay.plan_id == plan_id)
        )).scalars().all()
        await state.update_data(plan_id=plan_id, day_count=len(days_existing), builder_user_id=user.id)

    await state.set_state(PlanCreationStates.entering_day_name)
    await callback.message.edit_text(
        "Введи название дня:\n"
        "Например: <i>Спина и бицепс</i>, <i>Ноги</i>, <i>Плечи</i>",
        parse_mode="HTML"
    )


@router.message(PlanCreationStates.entering_day_name)
async def day_name_entered(message: Message, state: FSMContext, session: AsyncSession):
    day_name = message.text.strip()
    data = await state.get_data()
    day_count = data.get("day_count", 0) + 1

    if not data.get("builder_user_id"):
        user = await _get_user(session, message.from_user.id)
        await state.update_data(builder_user_id=user.id)

    await state.update_data(
        current_day_name=day_name,
        current_day_exercises=[],
        day_count=day_count,
        exercise_category=None,
        exercise_page=0,
    )
    await state.set_state(PlanCreationStates.browsing_exercises)
    await _show_categories(message, state)


# ─── Категории упражнений ──────────────────────────────────────

async def _show_categories(event: Message | CallbackQuery, state: FSMContext):
    data = await state.get_data()
    added = data.get("current_day_exercises", [])
    day_name = data.get("current_day_name", "")

    kb = InlineKeyboardBuilder()
    for i in range(0, len(CATEGORIES), 3):
        chunk = CATEGORIES[i:i + 3]
        kb.row(*[InlineKeyboardButton(text=c, callback_data=f"exgroup_{c}") for c in chunk])

    kb.row(
        InlineKeyboardButton(text="🔍 Поиск", callback_data="exsearch"),
        InlineKeyboardButton(text="➕ Своё упражнение", callback_data="excustom"),
    )

    if added:
        kb.row(InlineKeyboardButton(
            text=f"✅ Готово  ({len(added)} упр.)",
            callback_data="exdone"
        ))

    count_note = f" | добавлено: {len(added)}" if added else ""
    text = f"💪 <b>День: {day_name}</b>{count_note}\n\n"
    if added:
        for ex in added:
            text += f"• {ex['exercise_name']} — {ex['sets']}×{ex['reps']}\n"
        text += "\n"
    text += "Выбери группу мышц:"

    markup = kb.as_markup()
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, parse_mode="HTML", reply_markup=markup)
    else:
        await event.answer(text, parse_mode="HTML", reply_markup=markup)


@router.callback_query(PlanCreationStates.browsing_exercises, F.data.startswith("exgroup_"))
async def select_category(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    category = callback.data[len("exgroup_"):]
    await state.update_data(exercise_category=category, exercise_page=0)
    await _show_category_exercises(callback, state, session, category, page=0)


@router.callback_query(PlanCreationStates.browsing_exercises, F.data == "exback")
async def back_to_categories(callback: CallbackQuery, state: FSMContext):
    await state.update_data(exercise_category=None, exercise_page=0)
    await _show_categories(callback, state)


# ─── Список упражнений в категории ─────────────────────────────

async def _load_exercises(session: AsyncSession, category: str, user_id: int | None) -> list[dict]:
    q = select(Exercise).where(Exercise.category == category)
    q = q.where(or_(Exercise.created_by_user_id == None, Exercise.created_by_user_id == user_id))
    rows = (await session.execute(q.order_by(Exercise.name))).scalars().all()
    return [{"id": e.id, "name": e.name, "muscle_groups": e.muscle_groups} for e in rows]


async def _show_category_exercises(
    event: Message | CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    category: str,
    page: int = 0,
):
    data = await state.get_data()
    added_ids = {ex["exercise_id"] for ex in data.get("current_day_exercises", [])}
    day_name = data.get("current_day_name", "")
    user_id = data.get("builder_user_id")

    cache_key = f"_excache_{category}"
    exercises = data.get(cache_key)
    if exercises is None:
        exercises = await _load_exercises(session, category, user_id)
        await state.update_data(**{cache_key: exercises})

    total = len(exercises)
    total_pages = max(1, (total + EXERCISES_PER_PAGE - 1) // EXERCISES_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    page_items = exercises[page * EXERCISES_PER_PAGE: (page + 1) * EXERCISES_PER_PAGE]

    kb = InlineKeyboardBuilder()
    for ex in page_items:
        mark = "✅ " if ex["id"] in added_ids else ""
        kb.row(InlineKeyboardButton(
            text=f"{mark}{ex['name']}",
            callback_data=f"exadd_{ex['id']}"
        ))

    # Navigation
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"expage_{page - 1}"))
    if total_pages > 1:
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"expage_{page + 1}"))
    if nav:
        kb.row(*nav)

    kb.row(
        InlineKeyboardButton(text="🔍 Поиск", callback_data="exsearch"),
        InlineKeyboardButton(text="➕ Своё", callback_data="excustom"),
    )
    kb.row(InlineKeyboardButton(text="← К категориям", callback_data="exback"))

    added = data.get("current_day_exercises", [])
    if added:
        kb.row(InlineKeyboardButton(
            text=f"✅ Готово  ({len(added)} упр.)",
            callback_data="exdone"
        ))

    count_note = f" | добавлено: {len(added)}" if added else ""
    text = (
        f"💪 <b>{category}</b> — {day_name}{count_note}\n"
        f"Упражнений: {total}\n\n"
        "Выбери упражнение:"
    )

    markup = kb.as_markup()
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, parse_mode="HTML", reply_markup=markup)
    else:
        await event.answer(text, parse_mode="HTML", reply_markup=markup)

    await state.update_data(exercise_page=page)


@router.callback_query(PlanCreationStates.browsing_exercises, F.data == "noop")
async def noop(callback: CallbackQuery):
    await callback.answer()


@router.callback_query(PlanCreationStates.browsing_exercises, F.data.startswith("expage_"))
async def exercises_page(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    page = int(callback.data.split("_")[1])
    data = await state.get_data()
    category = data.get("exercise_category", "")
    await _show_category_exercises(callback, state, session, category, page=page)


# ─── Поиск упражнений ──────────────────────────────────────────

@router.callback_query(PlanCreationStates.browsing_exercises, F.data == "exsearch")
async def start_search(callback: CallbackQuery, state: FSMContext):
    await state.set_state(PlanCreationStates.searching_exercise)
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="← Назад к категориям", callback_data="exback"))
    await callback.message.edit_text(
        "🔍 <b>Поиск упражнения</b>\n\n"
        "Введи часть названия упражнения:",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


@router.callback_query(PlanCreationStates.searching_exercise, F.data == "exback")
async def search_back_to_categories(callback: CallbackQuery, state: FSMContext):
    await state.set_state(PlanCreationStates.browsing_exercises)
    await state.update_data(exercise_category=None)
    await _show_categories(callback, state)


@router.message(PlanCreationStates.searching_exercise)
async def handle_search_query(message: Message, state: FSMContext, session: AsyncSession):
    query = message.text.strip()
    if len(query) < 2:
        await message.answer("Введи хотя бы 2 символа для поиска.")
        return

    data = await state.get_data()
    user_id = data.get("builder_user_id")
    added_ids = {ex["exercise_id"] for ex in data.get("current_day_exercises", [])}

    q = (
        select(Exercise)
        .where(Exercise.name.ilike(f"%{query}%"))
        .where(or_(Exercise.created_by_user_id == None, Exercise.created_by_user_id == user_id))
        .order_by(Exercise.name)
        .limit(20)
    )
    results = (await session.execute(q)).scalars().all()

    await state.set_state(PlanCreationStates.browsing_exercises)
    await state.update_data(exercise_category=None)

    if not results:
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="➕ Добавить как своё упражнение", callback_data="excustom"))
        kb.row(InlineKeyboardButton(text="← К категориям", callback_data="exback"))
        await message.answer(
            f"По запросу «{query}» ничего не найдено.\n\nМожешь добавить своё упражнение:",
            reply_markup=kb.as_markup()
        )
        return

    kb = InlineKeyboardBuilder()
    for ex in results:
        mark = "✅ " if ex.id in added_ids else ""
        kb.row(InlineKeyboardButton(text=f"{mark}{ex.name}", callback_data=f"exadd_{ex.id}"))
    kb.row(
        InlineKeyboardButton(text="🔍 Новый поиск", callback_data="exsearch"),
        InlineKeyboardButton(text="← К категориям", callback_data="exback"),
    )
    await message.answer(
        f"🔍 По запросу «{query}» найдено {len(results)} упр.:",
        reply_markup=kb.as_markup()
    )


# ─── Своё упражнение ───────────────────────────────────────────

@router.callback_query(PlanCreationStates.browsing_exercises, F.data == "excustom")
async def start_custom_exercise(callback: CallbackQuery, state: FSMContext):
    await state.set_state(PlanCreationStates.adding_custom_name)
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="← Назад", callback_data="excustomback"))
    await callback.message.edit_text(
        "➕ <b>Своё упражнение</b>\n\n"
        "Введи название упражнения:",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


@router.callback_query(PlanCreationStates.adding_custom_name, F.data == "excustomback")
async def custom_exercise_back(callback: CallbackQuery, state: FSMContext):
    await state.set_state(PlanCreationStates.browsing_exercises)
    await _show_categories(callback, state)


@router.message(PlanCreationStates.adding_custom_name)
async def custom_name_entered(message: Message, state: FSMContext, session: AsyncSession):
    name = message.text.strip()
    if len(name) < 2:
        await message.answer("Слишком короткое название, попробуй ещё раз.")
        return

    data = await state.get_data()
    user_id = data.get("builder_user_id")
    if not user_id:
        user = await _get_user(session, message.from_user.id)
        user_id = user.id
        await state.update_data(builder_user_id=user_id)

    ex = Exercise(
        name=name,
        muscle_groups="Другое",
        equipment="none",
        difficulty="beginner",
        category="Другое",
        sets_default=DEFAULT_SETS,
        reps_default=DEFAULT_REPS,
        created_by_user_id=user_id,
    )
    session.add(ex)
    await session.commit()
    await session.refresh(ex)

    await state.update_data(
        pending_exercise={"exercise_id": ex.id, "exercise_name": ex.name, "muscle_groups": "Другое"},
        pending_sets=DEFAULT_SETS,
        pending_reps=DEFAULT_REPS,
    )
    await state.set_state(PlanCreationStates.selecting_sets_reps)
    await _show_sets_reps(message, state)


# ─── Выбор упражнения ──────────────────────────────────────────

@router.callback_query(PlanCreationStates.browsing_exercises, F.data.startswith("exadd_"))
async def select_exercise(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    ex_id = int(callback.data.split("_")[1])
    data = await state.get_data()
    current = data.get("current_day_exercises", [])

    if ex_id in {e["exercise_id"] for e in current}:
        current = [e for e in current if e["exercise_id"] != ex_id]
        await state.update_data(current_day_exercises=current)
        await callback.answer("Убрано из плана")
        category = data.get("exercise_category")
        if category:
            await _show_category_exercises(callback, state, session, category, page=data.get("exercise_page", 0))
        else:
            await _show_categories(callback, state)
        return

    ex = await session.get(Exercise, ex_id)
    await state.update_data(
        pending_exercise={"exercise_id": ex_id, "exercise_name": ex.name, "muscle_groups": ex.muscle_groups},
        pending_sets=DEFAULT_SETS,
        pending_reps=DEFAULT_REPS,
    )
    await state.set_state(PlanCreationStates.selecting_sets_reps)
    await _show_sets_reps(callback, state)


# ─── Подходы и повторения (inline-кнопки) ─────────────────────

async def _show_sets_reps(event: Message | CallbackQuery, state: FSMContext):
    data = await state.get_data()
    pending = data["pending_exercise"]
    sets = data.get("pending_sets", DEFAULT_SETS)
    reps = data.get("pending_reps", DEFAULT_REPS)

    kb = InlineKeyboardBuilder()

    # Строка подходов
    kb.row(*[
        InlineKeyboardButton(
            text=f"[{s}]" if s == sets else str(s),
            callback_data=f"srsets_{s}"
        )
        for s in SETS_OPTIONS
    ])

    # Строка повторений
    kb.row(*[
        InlineKeyboardButton(
            text=f"[{r}]" if r == reps else str(r),
            callback_data=f"srreps_{r}"
        )
        for r in REPS_OPTIONS
    ])

    kb.row(InlineKeyboardButton(text=f"✅ Добавить: {sets}×{reps}", callback_data="srconfirm"))
    kb.row(InlineKeyboardButton(text="← Назад", callback_data="srback"))

    text = (
        f"💪 <b>{pending['exercise_name']}</b>\n"
        f"Мышцы: {pending.get('muscle_groups', '')}\n\n"
        f"Подходы:  {' '.join(f'[{s}]' if s == sets else str(s) for s in SETS_OPTIONS)}\n"
        f"Повторения: {' '.join(f'[{r}]' if r == reps else str(r) for r in REPS_OPTIONS)}\n\n"
        "Выбери нужные значения и нажми «Добавить»"
    )

    markup = kb.as_markup()
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, parse_mode="HTML", reply_markup=markup)
    else:
        await event.answer(text, parse_mode="HTML", reply_markup=markup)


@router.callback_query(PlanCreationStates.selecting_sets_reps, F.data.startswith("srsets_"))
async def pick_sets(callback: CallbackQuery, state: FSMContext):
    sets = int(callback.data.split("_")[1])
    await state.update_data(pending_sets=sets)
    await callback.answer()
    await _show_sets_reps(callback, state)


@router.callback_query(PlanCreationStates.selecting_sets_reps, F.data.startswith("srreps_"))
async def pick_reps(callback: CallbackQuery, state: FSMContext):
    reps = int(callback.data.split("_")[1])
    await state.update_data(pending_reps=reps)
    await callback.answer()
    await _show_sets_reps(callback, state)


@router.callback_query(PlanCreationStates.selecting_sets_reps, F.data == "srconfirm")
async def confirm_exercise(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    pending = data["pending_exercise"]
    sets = data.get("pending_sets", DEFAULT_SETS)
    reps = data.get("pending_reps", DEFAULT_REPS)

    exercises = data.get("current_day_exercises", [])
    exercises.append({
        "exercise_id": pending["exercise_id"],
        "exercise_name": pending["exercise_name"],
        "sets": sets,
        "reps": reps,
    })
    # Сбросить кеш категории чтобы обновились галочки
    category = data.get("exercise_category")
    update_data = {
        "current_day_exercises": exercises,
        "pending_exercise": None,
        "pending_sets": None,
        "pending_reps": None,
    }
    if category:
        update_data[f"_excache_{category}"] = None
    await state.update_data(**update_data)
    await state.set_state(PlanCreationStates.browsing_exercises)
    await callback.answer(f"✅ {pending['exercise_name']} добавлено")

    if category:
        await _show_category_exercises(callback, state, session, category, page=data.get("exercise_page", 0))
    else:
        await _show_categories(callback, state)


@router.callback_query(PlanCreationStates.selecting_sets_reps, F.data == "srback")
async def sets_reps_back(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    await state.update_data(pending_exercise=None, pending_sets=None, pending_reps=None)
    await state.set_state(PlanCreationStates.browsing_exercises)
    data = await state.get_data()
    category = data.get("exercise_category")
    if category:
        await _show_category_exercises(callback, state, session, category, page=data.get("exercise_page", 0))
    else:
        await _show_categories(callback, state)


# ─── Сохранение дня ────────────────────────────────────────────

@router.callback_query(PlanCreationStates.browsing_exercises, F.data == "exdone")
async def exercises_done(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    exercises = data.get("current_day_exercises", [])

    if not exercises:
        await callback.answer("Добавь хотя бы одно упражнение!", show_alert=True)
        return

    plan_id = data["plan_id"]
    day_name = data["current_day_name"]
    day_count = data.get("day_count", 1)

    session.add(PlanDay(
        plan_id=plan_id,
        week_number=1,
        day_number=day_count,
        day_name=day_name,
        exercises=exercises,
    ))
    await session.commit()

    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить ещё день", callback_data="addday_more")
    kb.button(text="✅ Сохранить план", callback_data="plan_finish")
    kb.adjust(1)

    lines = [f"✅ <b>День {day_count}: {day_name}</b> сохранён!\n\nУпражнения:"]
    for ex in exercises:
        lines.append(f"  • {ex['exercise_name']} — {ex['sets']}×{ex['reps']}")
    lines.append("\nДобавить ещё один день или сохранить план?")
    await callback.message.edit_text("\n".join(lines), parse_mode="HTML", reply_markup=kb.as_markup())


@router.callback_query(F.data == "plan_finish")
async def plan_finish(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    plan_id = data.get("plan_id")
    if not plan_id:
        await state.clear()
        await callback.answer("Что-то пошло не так", show_alert=True)
        return

    plan = await session.get(WorkoutPlan, plan_id)
    plan.is_active = True
    await session.commit()

    days = (await session.execute(
        select(PlanDay).where(PlanDay.plan_id == plan_id)
    )).scalars().all()
    await state.clear()

    kb = InlineKeyboardBuilder()
    kb.button(text="📋 Открыть план", callback_data=f"pview_{plan_id}")
    kb.button(text="🏋️ Тренироваться", callback_data=f"wo_plan_{plan_id}")
    kb.adjust(1)
    await callback.message.edit_text(
        f"🎉 <b>План «{plan.title}»</b> готов!\n\n"
        f"Тренировочных дней: {len(days)}\n\nНачинай тренироваться! 💪",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


# ─── Активация / удаление ──────────────────────────────────────

@router.callback_query(F.data.startswith("setactive_"))
async def set_active_plan(callback: CallbackQuery, session: AsyncSession):
    plan_id = int(callback.data.split("_")[1])
    user = await _get_user(session, callback.from_user.id)
    all_plans = (await session.execute(
        select(WorkoutPlan).where(WorkoutPlan.user_id == user.id)
    )).scalars().all()
    for p in all_plans:
        p.is_active = (p.id == plan_id)
    await session.commit()
    await callback.answer("✅ План активирован!")
    callback.data = f"pview_{plan_id}"
    await view_plan(callback, session)


@router.callback_query(F.data.startswith("delplan_"))
async def delete_plan(callback: CallbackQuery):
    plan_id = int(callback.data.split("_")[1])
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Да, удалить", callback_data=f"delconfirm_{plan_id}")
    kb.button(text="Отмена", callback_data=f"pview_{plan_id}")
    kb.adjust(2)
    await callback.message.edit_text("Удалить план? Все дни будут удалены.", reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("delconfirm_"))
async def delete_plan_confirmed(callback: CallbackQuery, session: AsyncSession):
    plan_id = int(callback.data.split("_")[1])

    # Обнуляем ссылки на план в истории тренировок (FK constraint)
    await session.execute(
        update(Workout)
        .where(Workout.plan_id == plan_id)
        .values(plan_id=None, plan_day_id=None)
    )

    days = (await session.execute(select(PlanDay).where(PlanDay.plan_id == plan_id))).scalars().all()
    for d in days:
        await session.delete(d)

    plan = await session.get(WorkoutPlan, plan_id)
    if plan:
        await session.delete(plan)

    await session.commit()
    await callback.message.edit_text("🗑 План удалён.")
