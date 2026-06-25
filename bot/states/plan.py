from aiogram.fsm.state import State, StatesGroup


class PlanCreationStates(StatesGroup):
    entering_name = State()
    entering_day_name = State()
    browsing_exercises = State()
    selecting_sets_reps = State()
    searching_exercise = State()
    adding_custom_name = State()
