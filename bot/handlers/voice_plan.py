from __future__ import annotations

import difflib
import json
import logging

from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_

from openai import AsyncOpenAI

from db.models.workout_plan import WorkoutPlan, PlanDay
from db.models.exercise import Exercise
from db.models.user import User
from db.models.ai_usage import AIUsageLog
from bot.states.voice_plan import VoicePlanStates
from services.feature_flags import get_flag
from core.config import settings

# Цены API (USD)
_WHISPER_PER_SEC = 0.006 / 60
_GPT4O_MINI_IN_PER_TOKEN = 0.15 / 1_000_000
_GPT4O_MINI_OUT_PER_TOKEN = 0.60 / 1_000_000

logger = logging.getLogger(__name__)
router = Router()


async def _get_user(session: AsyncSession, telegram_id: int) -> User | None:
    r = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return r.scalar_one_or_none()


# ─── Транскрипция через Whisper ────────────────────────────────

async def _transcribe(bot: Bot, voice) -> str:
    file_info = await bot.get_file(voice.file_id)
    buf = await bot.download_file(file_info.file_path)
    buf.seek(0)
    buf.name = "voice.ogg"

    client = AsyncOpenAI(api_key=settings.openai_api_key)
    result = await client.audio.transcriptions.create(
        model="whisper-1",
        file=buf,
        language="ru",
    )
    return result.text.strip()


# ─── Парсинг плана через Claude ────────────────────────────────

_PROMPT = """\
Ты фитнес-ассистент. Разбери транскрипцию голосового сообщения пользователя и \
создай структуру плана тренировок.

Транскрипция: "{text}"

Верни ТОЛЬКО валидный JSON, без пояснений и markdown:
{{
  "plan_name": "название плана",
  "days": [
    {{
      "day_name": "День 1 — Грудь",
      "exercises": [
        {{"name": "Жим штанги лёжа", "sets": 3, "reps": 10}}
      ]
    }}
  ]
}}

Правила:
- Если название плана не указано — придумай подходящее по контексту
- Если подходы/повторения не указаны — используй 3 подхода и 10 повторений
- Названия упражнений — на русском, как сказано
- Если структуру не удалось понять — верни {{"error": "не удалось распознать план"}}
"""


async def _parse_plan(transcript: str) -> tuple[dict, dict]:
    """Returns (parsed_plan, usage_info)."""
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    response = await client.chat.completions.create(
        model="gpt-4o-mini",
        max_tokens=2048,
        messages=[{"role": "user", "content": _PROMPT.format(text=transcript)}],
        response_format={"type": "json_object"},
    )
    text = response.choices[0].message.content.strip()
    usage = {
        "input_tokens": response.usage.prompt_tokens,
        "output_tokens": response.usage.completion_tokens,
    }
    return json.loads(text), usage


async def _log_usage(
    session: AsyncSession,
    user_id: int,
    whisper_duration_sec: float,
    claude_usage: dict,
) -> None:
    whisper_cost = whisper_duration_sec * _WHISPER_PER_SEC
    claude_cost = (
        claude_usage["input_tokens"] * _GPT4O_MINI_IN_PER_TOKEN
        + claude_usage["output_tokens"] * _GPT4O_MINI_OUT_PER_TOKEN
    )
    log = AIUsageLog(
        user_id=user_id,
        feature="voice_plan",
        whisper_duration_sec=round(whisper_duration_sec, 1),
        whisper_cost_usd=round(whisper_cost, 6),
        claude_input_tokens=claude_usage["input_tokens"],
        claude_output_tokens=claude_usage["output_tokens"],
        claude_cost_usd=round(claude_cost, 6),
        total_cost_usd=round(whisper_cost + claude_cost, 6),
    )
    session.add(log)
    await session.commit()


# ─── Сопоставление упражнений с БД ────────────────────────────

async def _match_exercises(session: AsyncSession, exercises: list[dict], user_id: int) -> list[dict]:
    all_ex = (await session.execute(
        select(Exercise).where(
            or_(Exercise.created_by_user_id == None, Exercise.created_by_user_id == user_id)
        )
    )).scalars().all()

    name_map = {e.name.lower(): e for e in all_ex}
    result = []

    for item in exercises:
        raw = item["name"]
        key = raw.lower()
        sets = item.get("sets", 3)
        reps = item.get("reps", 10)

        if key in name_map:
            ex = name_map[key]
            result.append({"exercise_id": ex.id, "exercise_name": ex.name,
                           "sets": sets, "reps": reps, "custom": False})
            continue

        close = difflib.get_close_matches(key, name_map.keys(), n=1, cutoff=0.55)
        if close:
            ex = name_map[close[0]]
            result.append({"exercise_id": ex.id, "exercise_name": ex.name,
                           "sets": sets, "reps": reps, "custom": False, "original_name": raw})
        else:
            result.append({"exercise_id": None, "exercise_name": raw,
                           "sets": sets, "reps": reps, "custom": True})

    return result


# ─── Превью распознанного плана ────────────────────────────────

def _format_preview(parsed: dict) -> str:
    lines = [f"📋 <b>План: «{parsed['plan_name']}»</b>"]
    for day in parsed["days"]:
        lines.append(f"\n<b>{day['day_name']}</b>")
        for ex in day["exercises"]:
            icon = "⚠️" if ex.get("custom") else "✅"
            orig = f" <i>→ распознано как «{ex.get('original_name')}»</i>" if ex.get("original_name") else ""
            lines.append(f"  {icon} {ex['exercise_name']} — {ex['sets']}×{ex['reps']}{orig}")
    has_custom = any(e.get("custom") for d in parsed["days"] for e in d["exercises"])
    if has_custom:
        lines.append("\n<i>⚠️ — будет создано как своё упражнение</i>")
    return "\n".join(lines)


def _recording_keyboard() -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="✅ Готово — разобрать план", callback_data="voice_plan_done"))
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="voice_plan_cancel"))
    return kb


# ─── Начало ────────────────────────────────────────────────────

MAX_VOICE_MESSAGES = 5


@router.callback_query(F.data == "voice_plan_start")
async def voice_plan_start(callback: CallbackQuery, state: FSMContext, session: AsyncSession, subscription_tier: str = "free"):
    # Проверяем флаг из БД
    if not await get_flag(session, "ai_voice_plan_enabled", default=True):
        await callback.answer("Функция временно недоступна", show_alert=True)
        return

    if subscription_tier == "free":
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="💎 Оформить PRO — 350 ⭐", callback_data="buy:pro"))
        await callback.answer()
        await callback.message.edit_text(
            "🔒 <b>Создание плана голосом — функция PRO</b>\n\n"
            "Оформи подписку и создавай планы голосом:\n"
            "• Надиктуй план за 30 секунд\n"
            "• Бот сам разберёт упражнения, подходы и повторения\n"
            "• Поддержка нескольких голосовых",
            parse_mode="HTML",
            reply_markup=kb.as_markup()
        )
        return

    if not settings.openai_api_key:
        await callback.answer("Функция временно недоступна, попробуй позже", show_alert=True)
        return

    await state.clear()
    await state.set_state(VoicePlanStates.recording)
    await state.update_data(voice_transcripts=[], voice_count=0)

    await callback.message.edit_text(
        "🎙 <b>Создание плана голосом</b>\n\n"
        "Запиши голосовые — по одному на каждый день или всё сразу.\n\n"
        "<b>Шаблон:</b>\n"
        "<i>«День первый — грудь. Жим штанги лёжа три подхода по десять. "
        "Разводка с гантелями три по двенадцать.»</i>\n\n"
        "<i>«День второй — ноги. Приседания четыре подхода по восемь. "
        "Жим ногами три по пятнадцать.»</i>\n\n"
        "Отправляй голосовые, когда закончишь — нажми «Готово».",
        parse_mode="HTML",
        reply_markup=_recording_keyboard().as_markup()
    )


# ─── Приём голосовых ──────────────────────────────────────────

@router.message(VoicePlanStates.recording, F.voice)
async def handle_voice(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    count = data.get("voice_count", 0) + 1

    if count > MAX_VOICE_MESSAGES:
        await message.answer(
            f"⚠️ Максимум {MAX_VOICE_MESSAGES} голосовых за раз. "
            "Нажми «Готово» чтобы разобрать план.",
            reply_markup=_recording_keyboard().as_markup()
        )
        return

    status = await message.answer(f"🔄 Распознаю голосовое {count}/{MAX_VOICE_MESSAGES}...")

    try:
        text = await _transcribe(bot, message.voice)
    except Exception as e:
        logger.error(f"Whisper error: {e}")
        await status.edit_text("❌ Не удалось распознать. Попробуй ещё раз.")
        return

    if not text:
        await status.edit_text("❌ Речь не распознана. Говори чётче и ближе к микрофону.")
        return

    transcripts = data.get("voice_transcripts", [])
    transcripts.append(text)
    total_duration = data.get("total_whisper_sec", 0) + (message.voice.duration or 0)
    await state.update_data(voice_transcripts=transcripts, voice_count=count, total_whisper_sec=total_duration)

    await status.edit_text(
        f"✅ <b>Голосовое {count} распознано:</b>\n"
        f"<i>«{text}»</i>\n\n"
        "Отправь ещё голосовое или нажми «Готово».",
        parse_mode="HTML",
        reply_markup=_recording_keyboard().as_markup()
    )


# ─── Разбор плана ─────────────────────────────────────────────

@router.callback_query(VoicePlanStates.recording, F.data == "voice_plan_done")
async def process_voice_plan(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    transcripts = data.get("voice_transcripts", [])

    if not transcripts:
        await callback.answer("Сначала отправь хотя бы одно голосовое!", show_alert=True)
        return

    await callback.message.edit_text("🧠 Анализирую план, подожди секунду...")

    full_text = " ".join(transcripts)

    try:
        parsed, claude_usage = await _parse_plan(full_text)
    except Exception as e:
        logger.error(f"Claude parse error: {e}")
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="🎙 Попробовать снова", callback_data="voice_plan_retry"))
        kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="voice_plan_cancel"))
        await callback.message.edit_text(
            "❌ Не удалось разобрать план.\n\n"
            "Попробуй говорить чётче по структуре:\n"
            "<i>«День первый — грудь. Жим штанги три подхода по десять...»</i>",
            parse_mode="HTML",
            reply_markup=kb.as_markup()
        )
        return

    if "error" in parsed:
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="🎙 Попробовать снова", callback_data="voice_plan_retry"))
        kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="voice_plan_cancel"))
        await callback.message.edit_text(
            f"❌ {parsed['error']}\n\n"
            "Говори по шаблону:\n"
            "<i>«День первый — грудь. Жим штанги три подхода по десять...»</i>",
            parse_mode="HTML",
            reply_markup=kb.as_markup()
        )
        return

    user = await _get_user(session, callback.from_user.id)
    for day in parsed["days"]:
        day["exercises"] = await _match_exercises(session, day["exercises"], user.id)

    # Логируем использование API
    total_whisper_sec = data.get("total_whisper_sec", 0)
    try:
        await _log_usage(session, user.id, total_whisper_sec, claude_usage)
    except Exception as e:
        logger.error(f"Failed to log AI usage: {e}")

    await state.update_data(voice_parsed=parsed, voice_transcript=full_text)
    await state.set_state(VoicePlanStates.confirming)

    preview = _format_preview(parsed)
    short_text = full_text[:250] + "…" if len(full_text) > 250 else full_text
    preview += f"\n\n<b>Транскрипция:</b>\n<i>«{short_text}»</i>"

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="✅ Создать план", callback_data="voice_plan_confirm"))
    kb.row(InlineKeyboardButton(text="🎙 Записать заново", callback_data="voice_plan_retry"))
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="voice_plan_cancel"))

    await callback.message.edit_text(preview, parse_mode="HTML", reply_markup=kb.as_markup())


# ─── Повтор ───────────────────────────────────────────────────

@router.callback_query(F.data == "voice_plan_retry")
async def voice_plan_retry(callback: CallbackQuery, state: FSMContext):
    await state.set_state(VoicePlanStates.recording)
    await state.update_data(voice_transcripts=[], voice_count=0, voice_parsed=None)

    await callback.message.edit_text(
        "🎙 <b>Запишем заново</b>\n\n"
        "Опиши план голосовыми по шаблону:\n"
        "<i>«День первый — грудь. Жим штанги три подхода по десять...»</i>",
        parse_mode="HTML",
        reply_markup=_recording_keyboard().as_markup()
    )


# ─── Подтверждение и сохранение ──────────────────────────────

@router.callback_query(VoicePlanStates.confirming, F.data == "voice_plan_confirm")
async def voice_plan_confirm(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    parsed = data.get("voice_parsed")
    user = await _get_user(session, callback.from_user.id)

    if not parsed or not user:
        await callback.answer("Что-то пошло не так", show_alert=True)
        await state.clear()
        return

    plan = WorkoutPlan(user_id=user.id, title=parsed["plan_name"], weeks=4, is_active=True)
    session.add(plan)
    await session.flush()

    for day_idx, day_data in enumerate(parsed["days"], 1):
        exercises = []
        for ex_data in day_data["exercises"]:
            ex_id = ex_data.get("exercise_id")
            if ex_id is None:
                custom = Exercise(
                    name=ex_data["exercise_name"],
                    muscle_groups="Другое",
                    equipment="none",
                    difficulty="beginner",
                    category="Другое",
                    sets_default=ex_data.get("sets", 3),
                    reps_default=ex_data.get("reps", 10),
                    created_by_user_id=user.id,
                )
                session.add(custom)
                await session.flush()
                ex_id = custom.id

            exercises.append({
                "exercise_id": ex_id,
                "exercise_name": ex_data["exercise_name"],
                "sets": ex_data.get("sets", 3),
                "reps": ex_data.get("reps", 10),
            })

        session.add(PlanDay(
            plan_id=plan.id,
            week_number=1,
            day_number=day_idx,
            day_name=day_data["day_name"],
            exercises=exercises,
        ))

    await session.commit()
    await state.clear()

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="📋 Открыть план", callback_data=f"pview_{plan.id}"))
    kb.row(InlineKeyboardButton(text="🏋️ Тренироваться", callback_data=f"wo_plan_{plan.id}"))

    await callback.message.edit_text(
        f"🎉 <b>План «{plan.title}»</b> создан!\n\n"
        f"Тренировочных дней: {len(parsed['days'])}\n\n"
        "Начинай тренироваться! 💪",
        parse_mode="HTML",
        reply_markup=kb.as_markup()
    )


# ─── Отмена ───────────────────────────────────────────────────

@router.callback_query(F.data == "voice_plan_cancel")
async def voice_plan_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("Отменено.")
