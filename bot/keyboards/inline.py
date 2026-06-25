from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from core.constants import Goal, Level, Equipment, GOAL_LABELS, LEVEL_LABELS, EQUIPMENT_LABELS


def onboarding_start_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Начать →", callback_data="start_onboarding")
    return builder.as_markup()


def goal_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for goal in Goal:
        builder.button(text=GOAL_LABELS[goal], callback_data=f"goal:{goal.value}")
    builder.adjust(2)
    return builder.as_markup()


def level_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for level in Level:
        builder.button(text=LEVEL_LABELS[level], callback_data=f"level:{level.value}")
    builder.adjust(1)
    return builder.as_markup()


def equipment_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for eq in Equipment:
        builder.button(text=EQUIPMENT_LABELS[eq], callback_data=f"equipment:{eq.value}")
    builder.adjust(1)
    return builder.as_markup()


def days_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for days in [2, 3, 4, 5, 6]:
        builder.button(text=f"{days} дня/дней", callback_data=f"days:{days}")
    builder.adjust(3)
    return builder.as_markup()


def subscription_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="PRO — 350 ⭐", callback_data="buy:pro")
    builder.button(text="TEAM — 1300 ⭐", callback_data="buy:team")
    builder.adjust(1)
    return builder.as_markup()


def plan_day_keyboard(plan_id: int, current_week: int, current_day: int, total_weeks: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if current_day > 1:
        builder.button(text="◀️", callback_data=f"plan:{plan_id}:{current_week}:{current_day - 1}")
    builder.button(text=f"Нед. {current_week}, День {current_day}", callback_data="noop")
    if current_day < 7:
        builder.button(text="▶️", callback_data=f"plan:{plan_id}:{current_week}:{current_day + 1}")
    builder.button(text="🏋️ Начать тренировку", callback_data=f"start_day:{plan_id}:{current_week}:{current_day}")
    builder.adjust(3, 1)
    return builder.as_markup()
