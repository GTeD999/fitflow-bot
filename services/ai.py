import anthropic
import json
from core.config import settings

client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)

PLAN_SYSTEM_PROMPT = """Ты опытный персональный тренер. Составляй планы тренировок строго в формате JSON.
Структура ответа:
{
  "title": "название плана",
  "weeks": 4,
  "days": [
    {
      "week": 1,
      "day": 1,
      "name": "День ног",
      "exercises": [
        {"name": "Приседания со штангой", "sets": 4, "reps": 10, "rest_sec": 90}
      ]
    }
  ]
}
Отвечай ТОЛЬКО валидным JSON без пояснений и markdown."""

COACH_SYSTEM_PROMPT = """Ты опытный персональный тренер. Отвечай кратко и по делу на русском языке.
Максимум 300 слов. Без лишних вступлений."""


async def generate_workout_plan(user_profile: dict) -> dict:
    response = await client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=PLAN_SYSTEM_PROMPT,
        messages=[{
            "role": "user",
            "content": (
                f"Составь план тренировок на {user_profile.get('weeks', 4)} недели.\n"
                f"Профиль: {json.dumps(user_profile, ensure_ascii=False)}"
            ),
        }],
    )
    return json.loads(response.content[0].text)


async def ask_coach(question: str, user_profile: dict, recent_workouts: list) -> str:
    context = (
        f"Профиль спортсмена: {json.dumps(user_profile, ensure_ascii=False)}\n"
        f"Последние тренировки: {json.dumps(recent_workouts, ensure_ascii=False)}"
    )
    response = await client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1024,
        system=COACH_SYSTEM_PROMPT,
        messages=[
            {"role": "user", "content": f"{context}\n\nВопрос: {question}"},
        ],
    )
    return response.content[0].text
