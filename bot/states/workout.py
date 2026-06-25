from aiogram.fsm.state import State, StatesGroup


class WorkoutStates(StatesGroup):
    active = State()
    entering_weight = State()
    entering_reps = State()
    resting = State()
    completed = State()
