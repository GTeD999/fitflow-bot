"""
Заполнение таблицы exercises.
Запуск: PYTHONPATH=/opt/fitflow python3 scripts/seed_exercises.py
"""
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy import delete
from db.base import Base
from db.models.exercise import Exercise

EXERCISES = [
    # ─── Грудь ────────────────────────────────────────────────
    {"category": "Грудь", "name": "Жим штанги лёжа",                 "muscle_groups": "грудь,трицепс,передние дельты",   "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Грудь", "name": "Жим гантелей лёжа",               "muscle_groups": "грудь,трицепс",                   "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Грудь", "name": "Жим штанги на наклонной",         "muscle_groups": "верхняя грудь,трицепс,дельты",    "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Грудь", "name": "Жим гантелей на наклонной",       "muscle_groups": "верхняя грудь,трицепс",           "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Грудь", "name": "Жим штанги на обратной наклонной","muscle_groups": "нижняя грудь,трицепс",            "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Грудь", "name": "Разводка гантелей лёжа",          "muscle_groups": "грудь",                           "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Грудь", "name": "Разводка гантелей на наклонной",  "muscle_groups": "верхняя грудь",                   "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Грудь", "name": "Кроссовер верхний блок",          "muscle_groups": "нижняя грудь",                    "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Грудь", "name": "Кроссовер нижний блок",           "muscle_groups": "верхняя грудь",                   "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Грудь", "name": "Жим в тренажёре",                 "muscle_groups": "грудь,трицепс",                   "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Грудь", "name": "Пуловер с гантелью",              "muscle_groups": "грудь,широчайшие",                "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Грудь", "name": "Жим штанги в Смите лёжа",        "muscle_groups": "грудь,трицепс",                   "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Грудь", "name": "Отжимания от пола",               "muscle_groups": "грудь,трицепс,дельты",           "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 15},
    {"category": "Грудь", "name": "Отжимания широким хватом",        "muscle_groups": "грудь",                           "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 12},
    {"category": "Грудь", "name": "Отжимания на брусьях",            "muscle_groups": "нижняя грудь,трицепс",            "equipment": "home", "difficulty": "intermediate"},

    # ─── Спина ────────────────────────────────────────────────
    {"category": "Спина", "name": "Становая тяга",                    "muscle_groups": "поясница,ягодицы,трапеции,широчайшие", "equipment": "gym",  "difficulty": "advanced", "sets_default": 4, "reps_default": 5},
    {"category": "Спина", "name": "Тяга штанги в наклоне",            "muscle_groups": "широчайшие,ромбовидные,бицепс",  "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Спина", "name": "Тяга гантели в наклоне",           "muscle_groups": "широчайшие,ромбовидные,бицепс",  "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Спина", "name": "Тяга верхнего блока широким хватом","muscle_groups": "широчайшие,бицепс",             "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Спина", "name": "Тяга верхнего блока узким хватом", "muscle_groups": "широчайшие,бицепс",              "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Спина", "name": "Тяга горизонтального блока",       "muscle_groups": "широчайшие,ромбовидные",         "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Спина", "name": "Подтягивания широким хватом",      "muscle_groups": "широчайшие,бицепс",              "equipment": "home", "difficulty": "intermediate"},
    {"category": "Спина", "name": "Подтягивания узким хватом",        "muscle_groups": "широчайшие,бицепс",              "equipment": "home", "difficulty": "intermediate"},
    {"category": "Спина", "name": "Шраги со штангой",                 "muscle_groups": "трапеции",                       "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Спина", "name": "Шраги с гантелями",                "muscle_groups": "трапеции",                       "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Спина", "name": "Гиперэкстензия",                   "muscle_groups": "поясница,ягодицы",               "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Спина", "name": "Тяга Т-грифа",                     "muscle_groups": "широчайшие,ромбовидные",         "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Спина", "name": "Тяга к поясу в тренажёре",         "muscle_groups": "широчайшие,ромбовидные",         "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Спина", "name": "Пуловер на верхнем блоке",         "muscle_groups": "широчайшие",                     "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Спина", "name": "Тяга к лицу (face pull)",          "muscle_groups": "задние дельты,ромбовидные",      "equipment": "gym",  "difficulty": "beginner"},

    # ─── Ноги ─────────────────────────────────────────────────
    {"category": "Ноги", "name": "Приседания со штангой",             "muscle_groups": "квадрицепсы,ягодицы,бицепс бедра", "equipment": "gym",  "difficulty": "intermediate", "sets_default": 4, "reps_default": 8},
    {"category": "Ноги", "name": "Приседания в Смите",                "muscle_groups": "квадрицепсы,ягодицы",             "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Ноги", "name": "Жим ногами",                        "muscle_groups": "квадрицепсы,ягодицы",             "equipment": "gym",  "difficulty": "beginner", "sets_default": 4, "reps_default": 12},
    {"category": "Ноги", "name": "Выпады со штангой",                 "muscle_groups": "квадрицепсы,ягодицы,бицепс бедра","equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Ноги", "name": "Выпады с гантелями",                "muscle_groups": "квадрицепсы,ягодицы",             "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Ноги", "name": "Болгарские сплит-приседания",       "muscle_groups": "квадрицепсы,ягодицы",             "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Ноги", "name": "Румынская тяга",                    "muscle_groups": "бицепс бедра,ягодицы,поясница",   "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Ноги", "name": "Сгибания ног лёжа",                 "muscle_groups": "бицепс бедра",                    "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Ноги", "name": "Сгибания ног стоя",                 "muscle_groups": "бицепс бедра",                    "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Ноги", "name": "Разгибания ног",                    "muscle_groups": "квадрицепсы",                     "equipment": "gym",  "difficulty": "beginner", "sets_default": 3, "reps_default": 15},
    {"category": "Ноги", "name": "Ягодичный мостик со штангой",       "muscle_groups": "ягодицы,бицепс бедра",            "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Ноги", "name": "Тяга ногой назад в блоке",          "muscle_groups": "ягодицы",                         "equipment": "gym",  "difficulty": "beginner", "sets_default": 3, "reps_default": 15},
    {"category": "Ноги", "name": "Икры стоя в тренажёре",             "muscle_groups": "икры",                            "equipment": "gym",  "difficulty": "beginner", "sets_default": 4, "reps_default": 20},
    {"category": "Ноги", "name": "Икры сидя в тренажёре",             "muscle_groups": "камбаловидная",                   "equipment": "gym",  "difficulty": "beginner", "sets_default": 4, "reps_default": 20},
    {"category": "Ноги", "name": "Приседания сумо",                   "muscle_groups": "приводящие,ягодицы,квадрицепсы",  "equipment": "gym",  "difficulty": "beginner"},

    # ─── Плечи ────────────────────────────────────────────────
    {"category": "Плечи", "name": "Жим штанги стоя (военный жим)",   "muscle_groups": "дельты,трицепс",                  "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Плечи", "name": "Жим гантелей сидя",               "muscle_groups": "дельты,трицепс",                  "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Плечи", "name": "Жим Арнольда",                    "muscle_groups": "дельты,трицепс",                  "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Плечи", "name": "Разводка гантелей в стороны",     "muscle_groups": "средние дельты",                  "equipment": "gym",  "difficulty": "beginner", "sets_default": 4, "reps_default": 15},
    {"category": "Плечи", "name": "Разводка гантелей в наклоне",     "muscle_groups": "задние дельты",                   "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Плечи", "name": "Тяга штанги к подбородку",        "muscle_groups": "дельты,трапеции",                 "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Плечи", "name": "Подъём гантелей перед собой",     "muscle_groups": "передние дельты",                 "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Плечи", "name": "Жим штанги за голову",            "muscle_groups": "дельты,трицепс",                  "equipment": "gym",  "difficulty": "advanced"},
    {"category": "Плечи", "name": "Разводка в тренажёре (бабочка)",  "muscle_groups": "задние дельты",                   "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Плечи", "name": "Тяга к лицу с верхнего блока",    "muscle_groups": "задние дельты,ромбовидные",       "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Плечи", "name": "Жим в Смите стоя",                "muscle_groups": "дельты,трицепс",                  "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Плечи", "name": "Подъём гантелей в стороны сидя",  "muscle_groups": "средние дельты",                  "equipment": "gym",  "difficulty": "beginner"},

    # ─── Бицепс ───────────────────────────────────────────────
    {"category": "Бицепс", "name": "Сгибания со штангой стоя",       "muscle_groups": "бицепс",                          "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Бицепс", "name": "Сгибания с гантелями попеременно","muscle_groups": "бицепс",                          "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Бицепс", "name": "Молотки с гантелями",             "muscle_groups": "бицепс,плечевая мышца",           "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Бицепс", "name": "Сгибания на скамье Скотта",       "muscle_groups": "бицепс",                          "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Бицепс", "name": "Сгибания на нижнем блоке",        "muscle_groups": "бицепс",                          "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Бицепс", "name": "Обратные сгибания со штангой",    "muscle_groups": "плечелучевая,бицепс",             "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Бицепс", "name": "Концентрированные сгибания",      "muscle_groups": "бицепс",                          "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Бицепс", "name": "Подтягивания обратным хватом",    "muscle_groups": "бицепс,широчайшие",               "equipment": "home", "difficulty": "intermediate"},

    # ─── Трицепс ──────────────────────────────────────────────
    {"category": "Трицепс", "name": "Жим штанги узким хватом",        "muscle_groups": "трицепс,грудь",                   "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Трицепс", "name": "Французский жим со штангой лёжа","muscle_groups": "трицепс",                          "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Трицепс", "name": "Французский жим с гантелью",     "muscle_groups": "трицепс",                          "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Трицепс", "name": "Разгибания на верхнем блоке",    "muscle_groups": "трицепс",                          "equipment": "gym",  "difficulty": "beginner", "sets_default": 3, "reps_default": 15},
    {"category": "Трицепс", "name": "Разгибания обратным хватом",     "muscle_groups": "трицепс",                          "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Трицепс", "name": "Отжимания на брусьях",           "muscle_groups": "трицепс,нижняя грудь",             "equipment": "home", "difficulty": "intermediate"},
    {"category": "Трицепс", "name": "Отжимания от скамьи сзади",      "muscle_groups": "трицепс",                          "equipment": "none", "difficulty": "beginner"},
    {"category": "Трицепс", "name": "Кикбэки с гантелью",             "muscle_groups": "трицепс",                          "equipment": "gym",  "difficulty": "beginner"},

    # ─── Кор ──────────────────────────────────────────────────
    {"category": "Кор", "name": "Скручивания",                        "muscle_groups": "пресс",                            "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 20},
    {"category": "Кор", "name": "Подъём ног лёжа",                    "muscle_groups": "пресс,сгибатели бедра",            "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 15},
    {"category": "Кор", "name": "Планка",                             "muscle_groups": "кор,пресс",                        "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 60},
    {"category": "Кор", "name": "Боковая планка",                     "muscle_groups": "боковой пресс,кор",                "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 30},
    {"category": "Кор", "name": "Русский твист",                      "muscle_groups": "боковой пресс",                    "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 20},
    {"category": "Кор", "name": "Велосипед",                          "muscle_groups": "пресс,боковой пресс",              "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 20},
    {"category": "Кор", "name": "Подъём ног в висе",                  "muscle_groups": "пресс,сгибатели бедра",            "equipment": "gym",  "difficulty": "intermediate", "sets_default": 3, "reps_default": 12},
    {"category": "Кор", "name": "Скручивания на блоке",               "muscle_groups": "пресс",                            "equipment": "gym",  "difficulty": "beginner"},
    {"category": "Кор", "name": "Горная лесенка",                     "muscle_groups": "кор,пресс",                        "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 30},

    # ─── Кардио ───────────────────────────────────────────────
    {"category": "Кардио", "name": "Бурпи",                           "muscle_groups": "всё тело",                         "equipment": "none", "difficulty": "intermediate", "sets_default": 3, "reps_default": 10},
    {"category": "Кардио", "name": "Прыжки на ящик",                  "muscle_groups": "ноги,ягодицы",                     "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Кардио", "name": "Трастеры с гантелями",            "muscle_groups": "всё тело",                         "equipment": "gym",  "difficulty": "intermediate"},
    {"category": "Кардио", "name": "Скакалка",                        "muscle_groups": "икры,кардио",                      "equipment": "none", "difficulty": "beginner", "sets_default": 3, "reps_default": 60},
    {"category": "Кардио", "name": "Приседания с прыжком",            "muscle_groups": "квадрицепсы,ягодицы",              "equipment": "none", "difficulty": "intermediate"},
]


async def seed():
    from core.config import settings
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        await session.execute(delete(Exercise))
        await session.commit()

        for data in EXERCISES:
            ex = Exercise(
                name=data["name"],
                category=data["category"],
                muscle_groups=data["muscle_groups"],
                equipment=data["equipment"],
                difficulty=data["difficulty"],
                sets_default=data.get("sets_default", 3),
                reps_default=data.get("reps_default", 10),
            )
            session.add(ex)
        await session.commit()

    await engine.dispose()
    print(f"✅ Seeded {len(EXERCISES)} exercises")


if __name__ == "__main__":
    asyncio.run(seed())
