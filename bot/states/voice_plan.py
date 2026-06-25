from aiogram.fsm.state import State, StatesGroup


class VoicePlanStates(StatesGroup):
    recording = State()
    confirming = State()
