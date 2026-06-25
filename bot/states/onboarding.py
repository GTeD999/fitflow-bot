from aiogram.fsm.state import State, StatesGroup


class OnboardingStates(StatesGroup):
    choosing_goal = State()
    choosing_level = State()
    choosing_equipment = State()
    choosing_days = State()
    confirming_profile = State()
    waiting_plan_generation = State()
