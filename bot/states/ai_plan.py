from aiogram.fsm.state import StatesGroup, State


class AIPlanStates(StatesGroup):
    goal = State()
    level = State()
    days = State()
    equipment = State()
    confirming = State()
    refining = State()
