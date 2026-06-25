from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Optional

import anthropic
from aiogram import Bot
from aiogram.types import LabeledPrice
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.constants import FREE_LIMITS, SUBSCRIPTION_PRICES, SubscriptionTier
from db.models.exercise import Exercise
from db.models.subscription import Subscription
from db.models.user import User
from db.models.workout import Workout, WorkoutSet
from db.models.workout_plan import PlanDay, WorkoutPlan
from db.models.ai_usage import AIUsageLog
from db.session import get_session
from services.feature_flags import get_flag
from webapp.auth import validate_init_data

logger = logging.getLogger(__name__)
router = APIRouter()

_CLAUDE_IN = 0.80 / 1_000_000   # claude-haiku-4-5
_CLAUDE_OUT = 4.0 / 1_000_000


async def _log_ai_usage(
    session: AsyncSession,
    user_id: int,
    feature: str,
    input_tokens: int,
    output_tokens: int,
) -> float:
    cost = input_tokens * _CLAUDE_IN + output_tokens * _CLAUDE_OUT
    cost = round(cost, 6)
    session.add(AIUsageLog(
        user_id=user_id,
        feature=feature,
        whisper_duration_sec=0,
        whisper_cost_usd=0,
        claude_input_tokens=input_tokens,
        claude_output_tokens=output_tokens,
        claude_cost_usd=cost,
        total_cost_usd=cost,
    ))
    await session.commit()
    return cost


# ─── Auth dependency ─────────────────────────────────────────


async def current_user(
    x_init_data: str = Header("", alias="X-Init-Data"),
    session: AsyncSession = Depends(get_session),
) -> User:
    validated = validate_init_data(x_init_data, settings.bot_token)
    if not validated:
        raise HTTPException(401, "Invalid initData")

    tg_user = validated.get("user") or {}
    telegram_id = tg_user.get("id")
    if not telegram_id:
        raise HTTPException(401, "No user in initData")

    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()
    if not user:
        user = User(
            telegram_id=telegram_id,
            username=tg_user.get("username"),
            first_name=tg_user.get("first_name"),
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
    return user


async def subscription_tier(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> str:
    result = await session.execute(
        select(Subscription).where(
            Subscription.user_id == user.id,
            Subscription.is_active == True,
            or_(Subscription.expires_at == None, Subscription.expires_at > datetime.utcnow()),
        ).order_by(Subscription.id.desc()).limit(1)
    )
    sub = result.scalar_one_or_none()
    return sub.tier if sub else "free"


# ─── Free-tier limits ────────────────────────────────────────


async def _count_user_plans(session: AsyncSession, user_id: int) -> int:
    res = await session.execute(
        select(func.count(WorkoutPlan.id)).where(WorkoutPlan.user_id == user_id)
    )
    return int(res.scalar_one() or 0)


async def _count_workouts_this_week(session: AsyncSession, user_id: int) -> int:
    now = datetime.utcnow()
    week_start = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    res = await session.execute(
        select(func.count(Workout.id))
        .where(Workout.user_id == user_id)
        .where(Workout.started_at >= week_start)
    )
    return int(res.scalar_one() or 0)


async def _count_ai_calls_today(session: AsyncSession, user_id: int) -> int:
    now = datetime.utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    res = await session.execute(
        select(func.count(AIUsageLog.id))
        .where(AIUsageLog.user_id == user_id)
        .where(AIUsageLog.created_at >= day_start)
    )
    return int(res.scalar_one() or 0)


def _limit_payload(kind: str, used: int, limit: int) -> dict:
    return {
        "code": "free_limit",
        "kind": kind,
        "used": used,
        "limit": limit,
        "tier": "free",
    }


async def _enforce_plan_limit(session: AsyncSession, user: User) -> None:
    tier = await subscription_tier(user, session)
    if tier != "free":
        return
    used = await _count_user_plans(session, user.id)
    limit = FREE_LIMITS["max_plans"]
    if used >= limit:
        raise HTTPException(
            status_code=402,
            detail=_limit_payload("plans", used, limit),
        )


async def _enforce_workout_limit(session: AsyncSession, user: User) -> None:
    tier = await subscription_tier(user, session)
    if tier != "free":
        return
    used = await _count_workouts_this_week(session, user.id)
    limit = FREE_LIMITS["max_workouts_per_week"]
    if used >= limit:
        raise HTTPException(
            status_code=402,
            detail=_limit_payload("workouts_week", used, limit),
        )


async def _enforce_ai_limit(session: AsyncSession, user: User) -> None:
    tier = await subscription_tier(user, session)
    if tier != "free":
        return
    used = await _count_ai_calls_today(session, user.id)
    limit = FREE_LIMITS["max_ai_questions_per_day"]
    if used >= limit:
        raise HTTPException(
            status_code=402,
            detail=_limit_payload("ai_today", used, limit),
        )


# ─── Pydantic schemas ─────────────────────────────────────────


class UpdateProfileBody(BaseModel):
    goal: Optional[str] = None
    level: Optional[str] = None
    equipment: Optional[str] = None
    days_per_week: Optional[int] = None


class AIGenerateBody(BaseModel):
    goal: str
    level: str
    days: int
    equipment: str


class AIRefineBody(BaseModel):
    current_plan: dict
    request: str


class ConfirmPlanBody(BaseModel):
    plan_name: str
    days: list[dict]


class UpdatePlanBody(BaseModel):
    plan_name: Optional[str] = None
    days: Optional[list[dict]] = None
    is_active: Optional[bool] = None


class StartWorkoutBody(BaseModel):
    plan_day_id: int


class UpdateSetsBody(BaseModel):
    sets: list[dict]


# ─── Profile ─────────────────────────────────────────────────


@router.get("/me")
async def get_me(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    tier = await subscription_tier(user, session)
    return {
        "id": user.id,
        "telegram_id": user.telegram_id,
        "first_name": user.first_name,
        "username": user.username,
        "goal": user.goal,
        "level": user.level,
        "equipment": user.equipment,
        "days_per_week": user.days_per_week,
        "is_onboarded": user.is_onboarded,
        "tier": tier,
        "created_at": user.created_at.isoformat(),
    }


@router.put("/me")
async def update_me(body: UpdateProfileBody, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    user.is_onboarded = True
    await session.commit()
    return {"ok": True}


_TIER_DESCRIPTIONS = {
    SubscriptionTier.PRO: "Безлимитные планы, тренировки и AI-тренер на 30 дней",
    SubscriptionTier.TEAM: "Всё из PRO + до 5 участников команды на 30 дней",
}


class CreateInvoiceBody(BaseModel):
    tier: str = "pro"


@router.post("/payments/invoice")
async def create_invoice_link(
    body: CreateInvoiceBody,
    user: User = Depends(current_user),
):
    try:
        tier = SubscriptionTier(body.tier)
    except ValueError:
        raise HTTPException(400, "Unknown tier")

    price = SUBSCRIPTION_PRICES.get(tier)
    if not price:
        raise HTTPException(400, "Tier is not purchasable")

    title = f"FitFlow {tier.value.upper()}"
    description = _TIER_DESCRIPTIONS.get(tier, title)

    bot = Bot(settings.bot_token)
    try:
        link = await bot.create_invoice_link(
            title=title,
            description=description,
            payload=f"subscription:{tier.value}",
            currency="XTR",
            prices=[LabeledPrice(label=f"{title} — 30 дней", amount=price)],
        )
    except Exception:
        logger.exception("create_invoice_link: failed")
        raise HTTPException(502, "Не удалось создать счёт. Попробуй ещё раз.")
    finally:
        await bot.session.close()

    return {"invoice_link": link, "tier": tier.value, "stars": price}


@router.get("/limits")
async def get_limits(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    tier = await subscription_tier(user, session)
    is_pro = tier != "free"

    plans_used = await _count_user_plans(session, user.id)
    workouts_used = await _count_workouts_this_week(session, user.id)
    ai_used = await _count_ai_calls_today(session, user.id)

    def _slot(used: int, free_limit: int) -> dict:
        return {
            "used": used,
            "limit": None if is_pro else free_limit,
            "remaining": None if is_pro else max(0, free_limit - used),
        }

    return {
        "tier": tier,
        "is_pro": is_pro,
        "plans": _slot(plans_used, FREE_LIMITS["max_plans"]),
        "workouts_week": _slot(workouts_used, FREE_LIMITS["max_workouts_per_week"]),
        "ai_today": _slot(ai_used, FREE_LIMITS["max_ai_questions_per_day"]),
    }


# ─── Plans ───────────────────────────────────────────────────


@router.get("/plans")
async def get_plans(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    plans_result = await session.execute(
        select(WorkoutPlan).where(WorkoutPlan.user_id == user.id).order_by(WorkoutPlan.created_at.desc())
    )
    plans = plans_result.scalars().all()

    result = []
    for plan in plans:
        days_result = await session.execute(
            select(PlanDay).where(PlanDay.plan_id == plan.id).order_by(PlanDay.day_number)
        )
        days = days_result.scalars().all()
        result.append({
            "id": plan.id,
            "title": plan.title,
            "weeks": plan.weeks,
            "is_active": plan.is_active,
            "created_at": plan.created_at.isoformat(),
            "days_count": len(days),
            "days": [
                {
                    "id": d.id,
                    "day_name": d.day_name,
                    "day_number": d.day_number,
                    "exercises": d.exercises,
                }
                for d in days
            ],
        })
    return result


@router.delete("/plans/{plan_id}")
async def delete_plan(plan_id: int, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        select(WorkoutPlan).where(WorkoutPlan.id == plan_id, WorkoutPlan.user_id == user.id)
    )
    plan = result.scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "Plan not found")
    await session.delete(plan)
    await session.commit()
    return {"ok": True}


@router.post("/plans/ai-generate")
async def ai_generate_plan(
    body: AIGenerateBody,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    _GOALS = {"lose_weight": "🔥 Похудение", "gain_muscle": "💪 Набор массы", "strength": "🏋️ Увеличение силы", "keep_fit": "⚡ Поддержать форму"}
    _LEVELS = {"beginner": "🌱 Новичок", "intermediate": "📈 Средний", "advanced": "🔥 Продвинутый"}
    _EQUIPMENT = {"gym": "🏋️ Полный зал", "home": "🏠 Гантели / турник", "bodyweight": "🤸 Только своё тело"}

    logger.info(
        "ai_generate_plan: user=%s goal=%s level=%s days=%s equipment=%s",
        user.telegram_id, body.goal, body.level, body.days, body.equipment,
    )

    if not await get_flag(session, "ai_plan_builder_enabled", default=True):
        raise HTTPException(503, "AI-генератор временно отключён администратором")

    await _enforce_ai_limit(session, user)
    await _enforce_plan_limit(session, user)

    prompt = f"""Ты профессиональный фитнес-тренер. Создай детальный план тренировок.

Параметры:
- Цель: {_GOALS.get(body.goal, body.goal)}
- Уровень: {_LEVELS.get(body.level, body.level)}
- Дней в неделю: {body.days}
- Оборудование: {_EQUIPMENT.get(body.equipment, body.equipment)}

Верни ТОЛЬКО валидный JSON:
{{
  "plan_name": "Название плана",
  "days": [
    {{
      "day_name": "День 1 — Грудь и трицепс",
      "exercises": [
        {{"name": "Жим штанги лёжа", "sets": 4, "reps": 8}},
        {{"name": "Жим гантелей под углом", "sets": 3, "reps": 10}}
      ]
    }}
  ]
}}

Правила: названия упражнений на русском, {body.days} дней, 4-6 упражнений на день."""

    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, timeout=90.0)
    try:
        response = await client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=3000,
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.APIStatusError as e:
        logger.exception("ai_generate_plan: Anthropic API error")
        raise HTTPException(502, f"AI provider error: {e.status_code}")
    except Exception:
        logger.exception("ai_generate_plan: Anthropic call failed")
        raise HTTPException(502, "AI provider unavailable")

    text = response.content[0].text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:-1])

    try:
        plan_data = json.loads(text)
    except json.JSONDecodeError:
        logger.error("ai_generate_plan: failed to parse JSON, raw=%r", text[:500])
        raise HTTPException(502, "Не удалось распарсить ответ AI")

    in_tok = response.usage.input_tokens
    out_tok = response.usage.output_tokens
    try:
        cost = await _log_ai_usage(session, user.id, "ai_plan", in_tok, out_tok)
        logger.info(
            "ai_generate_plan: usage logged user=%s in=%s out=%s cost=$%s",
            user.telegram_id, in_tok, out_tok, cost,
        )
    except Exception:
        logger.exception("ai_generate_plan: failed to write AI usage log")

    return {
        "plan": plan_data,
        "usage": {"input_tokens": in_tok, "output_tokens": out_tok},
    }


@router.post("/plans/ai-refine")
async def ai_refine_plan(
    body: AIRefineBody,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    if not await get_flag(session, "ai_plan_builder_enabled", default=True):
        raise HTTPException(503, "AI-генератор временно отключён администратором")

    await _enforce_ai_limit(session, user)

    content = (
        "Ты профессиональный фитнес-тренер. Вот текущий план тренировок в формате JSON:\n\n"
        + json.dumps(body.current_plan, ensure_ascii=False)
        + f"\n\nПользователь хочет изменить: {body.request}\n\n"
        "Верни ТОЛЬКО обновлённый валидный JSON в том же формате (plan_name, days[day_name, exercises[name, sets, reps]]). "
        "Вноси только запрошенные изменения."
    )
    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, timeout=90.0)
    try:
        response = await client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=3000,
            messages=[{"role": "user", "content": content}],
        )
    except anthropic.APIStatusError as e:
        logger.exception("ai_refine_plan: Anthropic API error")
        raise HTTPException(502, f"AI provider error: {e.status_code}")
    except Exception:
        logger.exception("ai_refine_plan: Anthropic call failed")
        raise HTTPException(502, "AI provider unavailable")

    text = response.content[0].text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:-1])

    try:
        plan_data = json.loads(text)
    except json.JSONDecodeError:
        logger.error("ai_refine_plan: failed to parse JSON, raw=%r", text[:500])
        raise HTTPException(502, "Не удалось распарсить ответ AI")

    in_tok = response.usage.input_tokens
    out_tok = response.usage.output_tokens
    try:
        cost = await _log_ai_usage(session, user.id, "ai_refine", in_tok, out_tok)
        logger.info(
            "ai_refine_plan: usage logged user=%s in=%s out=%s cost=$%s",
            user.telegram_id, in_tok, out_tok, cost,
        )
    except Exception:
        logger.exception("ai_refine_plan: failed to write AI usage log")

    return {"plan": plan_data}


def _normalize_exercises(raw_exercises: list[dict]) -> list[dict]:
    out: list[dict] = []
    for ex in raw_exercises or []:
        name = (ex.get("exercise_name") or ex.get("name") or "").strip()
        if not name:
            continue
        try:
            sets = max(1, int(ex.get("sets") or 3))
        except (TypeError, ValueError):
            sets = 3
        try:
            reps = max(1, int(ex.get("reps") or 10))
        except (TypeError, ValueError):
            reps = 10
        out.append({
            "exercise_id": ex.get("exercise_id"),
            "exercise_name": name,
            "sets": sets,
            "reps": reps,
        })
    return out


@router.post("/plans")
async def confirm_plan(body: ConfirmPlanBody, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    title = (body.plan_name or "").strip()
    if not title:
        raise HTTPException(400, "Название плана не может быть пустым")
    if not body.days:
        raise HTTPException(400, "Добавь хотя бы один день в плане")

    await _enforce_plan_limit(session, user)

    plan = WorkoutPlan(user_id=user.id, title=title, weeks=4, is_active=True)
    session.add(plan)
    await session.flush()

    for idx, day_data in enumerate(body.days, 1):
        day_name = (day_data.get("day_name") or f"День {idx}").strip()
        exercises = _normalize_exercises(day_data.get("exercises") or [])
        if not exercises:
            raise HTTPException(400, f"День {idx} ({day_name}): добавь хотя бы одно упражнение")
        session.add(PlanDay(
            plan_id=plan.id,
            week_number=1,
            day_number=idx,
            day_name=day_name,
            exercises=exercises,
        ))

    await session.commit()
    return {"id": plan.id, "title": plan.title}


@router.put("/plans/{plan_id}")
async def update_plan(
    plan_id: int,
    body: UpdatePlanBody,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    plan_res = await session.execute(
        select(WorkoutPlan).where(WorkoutPlan.id == plan_id, WorkoutPlan.user_id == user.id)
    )
    plan = plan_res.scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "Plan not found")

    if body.plan_name is not None:
        new_title = body.plan_name.strip()
        if not new_title:
            raise HTTPException(400, "Название плана не может быть пустым")
        plan.title = new_title

    if body.is_active is not None:
        if body.is_active:
            others = await session.execute(
                select(WorkoutPlan).where(
                    WorkoutPlan.user_id == user.id,
                    WorkoutPlan.id != plan.id,
                    WorkoutPlan.is_active == True,
                )
            )
            for p in others.scalars().all():
                p.is_active = False
        plan.is_active = body.is_active

    if body.days is not None:
        if not body.days:
            raise HTTPException(400, "Добавь хотя бы один день в плане")

        existing = await session.execute(
            select(PlanDay).where(PlanDay.plan_id == plan.id)
        )
        for d in existing.scalars().all():
            await session.delete(d)
        await session.flush()

        for idx, day_data in enumerate(body.days, 1):
            day_name = (day_data.get("day_name") or f"День {idx}").strip()
            exercises = _normalize_exercises(day_data.get("exercises") or [])
            if not exercises:
                raise HTTPException(400, f"День {idx} ({day_name}): добавь хотя бы одно упражнение")
            session.add(PlanDay(
                plan_id=plan.id,
                week_number=1,
                day_number=idx,
                day_name=day_name,
                exercises=exercises,
            ))

    await session.commit()
    return {"id": plan.id, "title": plan.title, "is_active": plan.is_active}


@router.post("/plans/{plan_id}/activate")
async def activate_plan(
    plan_id: int,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(
        select(WorkoutPlan).where(WorkoutPlan.id == plan_id, WorkoutPlan.user_id == user.id)
    )
    plan = res.scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "Plan not found")

    others = await session.execute(
        select(WorkoutPlan).where(
            WorkoutPlan.user_id == user.id,
            WorkoutPlan.id != plan.id,
            WorkoutPlan.is_active == True,
        )
    )
    for p in others.scalars().all():
        p.is_active = False
    plan.is_active = True

    await session.commit()
    return {"ok": True}


# ─── Workouts ────────────────────────────────────────────────


@router.get("/workouts/recent")
async def get_recent_workouts(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        select(Workout).where(Workout.user_id == user.id, Workout.is_completed == True)
        .order_by(Workout.finished_at.desc()).limit(10)
    )
    workouts = result.scalars().all()

    items = []
    for w in workouts:
        plan_name = None
        day_name = None
        if w.plan_id:
            pr = await session.execute(select(WorkoutPlan).where(WorkoutPlan.id == w.plan_id))
            p = pr.scalar_one_or_none()
            if p:
                plan_name = p.title
        if w.plan_day_id:
            dr = await session.execute(select(PlanDay).where(PlanDay.id == w.plan_day_id))
            d = dr.scalar_one_or_none()
            if d:
                day_name = d.day_name

        sets_result = await session.execute(
            select(func.count(WorkoutSet.id)).where(
                WorkoutSet.workout_id == w.id, WorkoutSet.is_completed == True
            )
        )
        sets_count = sets_result.scalar_one()

        items.append({
            "id": w.id,
            "plan_name": plan_name,
            "day_name": day_name,
            "started_at": w.started_at.isoformat(),
            "finished_at": w.finished_at.isoformat() if w.finished_at else None,
            "total_volume_kg": w.total_volume_kg,
            "sets_count": sets_count,
        })
    return items


@router.post("/workouts/start")
async def start_workout(body: StartWorkoutBody, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    day_result = await session.execute(select(PlanDay).where(PlanDay.id == body.plan_day_id))
    day = day_result.scalar_one_or_none()
    if not day:
        raise HTTPException(404, "Plan day not found")

    plan_result = await session.execute(select(WorkoutPlan).where(WorkoutPlan.id == day.plan_id))
    plan = plan_result.scalar_one_or_none()
    if not plan or plan.user_id != user.id:
        raise HTTPException(403, "Access denied")

    await _enforce_workout_limit(session, user)

    workout = Workout(
        user_id=user.id,
        plan_id=plan.id,
        plan_day_id=day.id,
        started_at=datetime.utcnow(),
    )
    session.add(workout)
    await session.commit()
    await session.refresh(workout)

    return {
        "workout_id": workout.id,
        "day_name": day.day_name,
        "exercises": day.exercises,
    }


@router.get("/workouts/{workout_id}")
async def get_workout(workout_id: int, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        select(Workout).where(Workout.id == workout_id, Workout.user_id == user.id)
    )
    workout = result.scalar_one_or_none()
    if not workout:
        raise HTTPException(404, "Workout not found")

    sets_result = await session.execute(
        select(WorkoutSet).where(WorkoutSet.workout_id == workout_id).order_by(WorkoutSet.set_number)
    )
    sets = sets_result.scalars().all()

    return {
        "id": workout.id,
        "is_completed": workout.is_completed,
        "total_volume_kg": workout.total_volume_kg,
        "sets": [
            {"id": s.id, "exercise_id": s.exercise_id, "set_number": s.set_number,
             "weight_kg": s.weight_kg, "reps": s.reps, "is_completed": s.is_completed}
            for s in sets
        ],
    }


@router.put("/workouts/{workout_id}/sets")
async def update_sets(workout_id: int, body: UpdateSetsBody, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        select(Workout).where(Workout.id == workout_id, Workout.user_id == user.id)
    )
    workout = result.scalar_one_or_none()
    if not workout:
        raise HTTPException(404, "Workout not found")

    # Delete existing sets and re-insert
    existing = await session.execute(select(WorkoutSet).where(WorkoutSet.workout_id == workout_id))
    for s in existing.scalars().all():
        await session.delete(s)

    for set_data in body.sets:
        session.add(WorkoutSet(
            workout_id=workout_id,
            exercise_id=set_data.get("exercise_id") or 0,
            set_number=set_data["set_number"],
            weight_kg=set_data.get("weight_kg"),
            reps=set_data.get("reps"),
            is_completed=set_data.get("is_completed", False),
        ))

    await session.commit()
    return {"ok": True}


@router.post("/workouts/{workout_id}/complete")
async def complete_workout(workout_id: int, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        select(Workout).where(Workout.id == workout_id, Workout.user_id == user.id)
    )
    workout = result.scalar_one_or_none()
    if not workout:
        raise HTTPException(404, "Workout not found")

    sets_result = await session.execute(
        select(WorkoutSet).where(WorkoutSet.workout_id == workout_id, WorkoutSet.is_completed == True)
    )
    sets = sets_result.scalars().all()

    total_volume = sum(
        (s.weight_kg or 0) * (s.reps or 0) for s in sets
    )

    workout.is_completed = True
    workout.finished_at = datetime.utcnow()
    workout.total_volume_kg = total_volume
    await session.commit()

    return {"ok": True, "total_volume_kg": total_volume, "sets_done": len(sets)}


# ─── Stats ───────────────────────────────────────────────────


@router.get("/stats")
async def get_stats(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    total_workouts = (await session.execute(
        select(func.count(Workout.id)).where(Workout.user_id == user.id, Workout.is_completed == True)
    )).scalar_one()

    total_volume = (await session.execute(
        select(func.coalesce(func.sum(Workout.total_volume_kg), 0))
        .where(Workout.user_id == user.id, Workout.is_completed == True)
    )).scalar_one()

    week_ago = datetime.utcnow() - timedelta(days=7)
    week_workouts = (await session.execute(
        select(func.count(Workout.id)).where(
            Workout.user_id == user.id,
            Workout.is_completed == True,
            Workout.finished_at >= week_ago,
        )
    )).scalar_one()

    total_sets = (await session.execute(
        select(func.count(WorkoutSet.id)).where(
            WorkoutSet.workout_id.in_(
                select(Workout.id).where(Workout.user_id == user.id, Workout.is_completed == True)
            ),
            WorkoutSet.is_completed == True,
        )
    )).scalar_one()

    return {
        "total_workouts": total_workouts,
        "total_volume_kg": round(float(total_volume), 1),
        "week_workouts": week_workouts,
        "total_sets": total_sets,
    }


# ─── Exercises ───────────────────────────────────────────────


@router.get("/exercises")
async def get_exercises(category: str = "", session: AsyncSession = Depends(get_session)):
    q = select(Exercise).where(Exercise.created_by_user_id == None)
    if category:
        q = q.where(Exercise.category == category)
    result = await session.execute(q.limit(100))
    exercises = result.scalars().all()
    return [
        {
            "id": e.id,
            "name": e.name,
            "category": e.category,
            "muscle_groups": e.muscle_groups,
            "equipment": e.equipment,
            "difficulty": e.difficulty,
            "sets_default": e.sets_default,
            "reps_default": e.reps_default,
        }
        for e in exercises
    ]
