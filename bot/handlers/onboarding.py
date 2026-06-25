from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from bot.states.onboarding import OnboardingStates
from bot.keyboards.inline import goal_keyboard, level_keyboard, equipment_keyboard, days_keyboard
from db.models.user import User

router = Router()


@router.callback_query(F.data == "start_onboarding")
async def start_onboarding(callback: CallbackQuery, state: FSMContext):
    await state.set_state(OnboardingStates.choosing_goal)
    await callback.message.edit_text(
        "Какая твоя цель? 🎯",
        reply_markup=goal_keyboard(),
    )


@router.callback_query(OnboardingStates.choosing_goal, F.data.startswith("goal:"))
async def choose_goal(callback: CallbackQuery, state: FSMContext):
    goal = callback.data.split(":")[1]
    await state.update_data(goal=goal)
    await state.set_state(OnboardingStates.choosing_level)
    await callback.message.edit_text(
        "Какой у тебя уровень подготовки? 💪",
        reply_markup=level_keyboard(),
    )


@router.callback_query(OnboardingStates.choosing_level, F.data.startswith("level:"))
async def choose_level(callback: CallbackQuery, state: FSMContext):
    level = callback.data.split(":")[1]
    await state.update_data(level=level)
    await state.set_state(OnboardingStates.choosing_equipment)
    await callback.message.edit_text(
        "Где будешь тренироваться? 🏋️",
        reply_markup=equipment_keyboard(),
    )


@router.callback_query(OnboardingStates.choosing_equipment, F.data.startswith("equipment:"))
async def choose_equipment(callback: CallbackQuery, state: FSMContext):
    equipment = callback.data.split(":")[1]
    await state.update_data(equipment=equipment)
    await state.set_state(OnboardingStates.choosing_days)
    await callback.message.edit_text(
        "Сколько дней в неделю готов тренироваться? 📅",
        reply_markup=days_keyboard(),
    )


@router.callback_query(OnboardingStates.choosing_days, F.data.startswith("days:"))
async def choose_days(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    days = int(callback.data.split(":")[1])
    data = await state.get_data()

    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one()
    user.goal = data["goal"]
    user.level = data["level"]
    user.equipment = data["equipment"]
    user.days_per_week = days
    user.is_onboarded = True
    await session.commit()

    await state.clear()

    from bot.keyboards.reply import main_menu
    await callback.message.edit_text(
        f"Отлично! Профиль сохранён ✅\n\n"
        f"Цель: {data['goal']} | Уровень: {data['level']} | "
        f"Инвентарь: {data['equipment']} | Дней в неделю: {days}"
    )
    await callback.message.answer(
        "Выбери раздел в меню 👇",
        reply_markup=main_menu(),
    )
