from aiogram import Dispatcher
from bot.handlers import start, onboarding, plans, workout, stats, payments, exercises, voice_plan, ai_plan


def register_all_handlers(dp: Dispatcher):
    dp.include_router(start.router)
    dp.include_router(onboarding.router)
    dp.include_router(voice_plan.router)
    dp.include_router(ai_plan.router)
    dp.include_router(plans.router)
    dp.include_router(workout.router)
    dp.include_router(stats.router)
    dp.include_router(payments.router)
    dp.include_router(exercises.router)
