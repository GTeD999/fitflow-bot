"""Nutrition API: profile, calculator, meal plans, food log."""
from __future__ import annotations

import json
import logging
from datetime import date, datetime
from typing import Optional

import anthropic
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from db.models.nutrition import FoodLogEntry, MealPlan, NutritionProfile
from db.models.user import User
from db.session import get_session
from services.feature_flags import get_flag
from webapp.api import current_user, _enforce_ai_limit, _log_ai_usage

logger = logging.getLogger(__name__)
router = APIRouter()


# ─── Calculator (Mifflin-St Jeor + activity + goal) ──────────

_ACTIVITY = {
    "sedentary":   1.20,
    "light":       1.375,
    "moderate":    1.55,
    "active":      1.725,
    "very_active": 1.90,
}

_GOAL_KCAL_DELTA = {
    "lose":     -0.20,
    "maintain": 0.00,
    "gain":     +0.15,
}

_GOAL_PROTEIN_PER_KG = {
    "lose":     2.2,
    "maintain": 1.8,
    "gain":     2.0,
}

_FAT_FRACTION = 0.25  # 25% of calories from fat


def calc_targets(
    sex: str,
    age: int,
    height_cm: int,
    weight_kg: float,
    activity: str,
    goal: str,
) -> dict:
    weight_kg = max(35.0, min(250.0, float(weight_kg)))
    height_cm = max(100, min(250, int(height_cm)))
    age = max(10, min(100, int(age)))

    if sex == "female":
        bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age - 161
    else:
        bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age + 5

    mult = _ACTIVITY.get(activity, _ACTIVITY["moderate"])
    tdee = bmr * mult

    delta = _GOAL_KCAL_DELTA.get(goal, 0.0)
    target_kcal = max(1200, round(tdee * (1 + delta) / 10) * 10)

    protein_per_kg = _GOAL_PROTEIN_PER_KG.get(goal, 1.8)
    protein_g = round(weight_kg * protein_per_kg)

    fat_kcal = target_kcal * _FAT_FRACTION
    fat_g = round(fat_kcal / 9)

    carbs_kcal = target_kcal - protein_g * 4 - fat_g * 9
    carbs_g = max(0, round(carbs_kcal / 4))

    water_ml = max(1500, round(weight_kg * 35 / 50) * 50)

    return {
        "bmr": round(bmr),
        "tdee": round(tdee),
        "target_calories": int(target_kcal),
        "target_protein_g": int(protein_g),
        "target_fat_g": int(fat_g),
        "target_carbs_g": int(carbs_g),
        "target_water_ml": int(water_ml),
    }


# ─── Schemas ─────────────────────────────────────────────────


class CalcBody(BaseModel):
    sex: str = "male"
    age: int = 30
    height_cm: int = 175
    weight_kg: float = 75.0
    activity: str = "moderate"
    goal: str = "maintain"


class ProfileBody(BaseModel):
    sex: Optional[str] = None
    age: Optional[int] = None
    height_cm: Optional[int] = None
    weight_kg: Optional[float] = None
    activity: Optional[str] = None
    goal: Optional[str] = None
    target_calories: Optional[int] = None
    target_protein_g: Optional[int] = None
    target_fat_g: Optional[int] = None
    target_carbs_g: Optional[int] = None
    target_water_ml: Optional[int] = None


class MealPlanBody(BaseModel):
    title: str
    meals: list[dict]
    is_active: Optional[bool] = None


class LogEntryBody(BaseModel):
    log_date: Optional[str] = None  # YYYY-MM-DD
    meal_name: str = ""
    item_name: str
    weight_g: float = 0.0
    calories: float = 0.0
    protein_g: float = 0.0
    fat_g: float = 0.0
    carbs_g: float = 0.0
    source: str = "manual"


class LogFromPlanBody(BaseModel):
    plan_id: int
    meal_index: int
    log_date: Optional[str] = None  # YYYY-MM-DD


# ─── Profile ─────────────────────────────────────────────────


def _profile_dict(profile: NutritionProfile | None) -> dict | None:
    if not profile:
        return None
    return {
        "sex": profile.sex,
        "age": profile.age,
        "height_cm": profile.height_cm,
        "weight_kg": profile.weight_kg,
        "activity": profile.activity,
        "goal": profile.goal,
        "target_calories": profile.target_calories,
        "target_protein_g": profile.target_protein_g,
        "target_fat_g": profile.target_fat_g,
        "target_carbs_g": profile.target_carbs_g,
        "target_water_ml": profile.target_water_ml,
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
    }


async def _get_or_create_profile(session: AsyncSession, user: User) -> NutritionProfile:
    res = await session.execute(
        select(NutritionProfile).where(NutritionProfile.user_id == user.id)
    )
    profile = res.scalar_one_or_none()
    if profile:
        return profile

    profile = NutritionProfile(user_id=user.id)
    session.add(profile)
    await session.commit()
    await session.refresh(profile)
    return profile


@router.get("/profile")
async def get_profile(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(
        select(NutritionProfile).where(NutritionProfile.user_id == user.id)
    )
    profile = res.scalar_one_or_none()
    return {"profile": _profile_dict(profile)}


@router.put("/profile")
async def put_profile(
    body: ProfileBody,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    profile = await _get_or_create_profile(session, user)
    data = body.model_dump(exclude_none=True)
    for field, value in data.items():
        setattr(profile, field, value)
    await session.commit()
    await session.refresh(profile)
    return {"profile": _profile_dict(profile)}


@router.post("/calc")
async def post_calc(body: CalcBody):
    return calc_targets(
        sex=body.sex,
        age=body.age,
        height_cm=body.height_cm,
        weight_kg=body.weight_kg,
        activity=body.activity,
        goal=body.goal,
    )


# ─── Meal plans ──────────────────────────────────────────────


def _meal_plan_dict(p: MealPlan) -> dict:
    return {
        "id": p.id,
        "title": p.title,
        "is_active": p.is_active,
        "meals": p.meals or [],
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def _normalize_meals(raw: list[dict]) -> list[dict]:
    out: list[dict] = []
    for m in raw or []:
        items_in = m.get("items") or []
        items: list[dict] = []
        for it in items_in:
            name = (it.get("name") or "").strip()
            if not name:
                continue
            items.append({
                "name": name,
                "weight_g": float(it.get("weight_g") or 0),
                "kcal": float(it.get("kcal") or it.get("calories") or 0),
                "p": float(it.get("p") or it.get("protein_g") or 0),
                "f": float(it.get("f") or it.get("fat_g") or 0),
                "c": float(it.get("c") or it.get("carbs_g") or 0),
            })
        out.append({
            "name": (m.get("name") or "Приём пищи").strip(),
            "time": (m.get("time") or "").strip(),
            "items": items,
        })
    return out


@router.get("/plans")
async def list_plans(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(
        select(MealPlan).where(MealPlan.user_id == user.id).order_by(MealPlan.id.desc())
    )
    return [_meal_plan_dict(p) for p in res.scalars().all()]


@router.post("/plans")
async def create_plan(
    body: MealPlanBody,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    title = (body.title or "").strip()
    if not title:
        raise HTTPException(400, "Название плана не может быть пустым")
    meals = _normalize_meals(body.meals)
    if not meals:
        raise HTTPException(400, "Добавь хотя бы один приём пищи")

    if body.is_active:
        await session.execute(
            select(MealPlan)
            .where(MealPlan.user_id == user.id, MealPlan.is_active == True)
        )
        existing = (await session.execute(
            select(MealPlan).where(MealPlan.user_id == user.id, MealPlan.is_active == True)
        )).scalars().all()
        for p in existing:
            p.is_active = False

    plan = MealPlan(user_id=user.id, title=title, meals=meals, is_active=bool(body.is_active))
    session.add(plan)
    await session.commit()
    await session.refresh(plan)
    return _meal_plan_dict(plan)


@router.put("/plans/{plan_id}")
async def update_plan(
    plan_id: int,
    body: MealPlanBody,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(
        select(MealPlan).where(MealPlan.id == plan_id, MealPlan.user_id == user.id)
    )
    plan = res.scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "План не найден")

    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(400, "Название плана не может быть пустым")
        plan.title = title

    if body.meals is not None:
        meals = _normalize_meals(body.meals)
        if not meals:
            raise HTTPException(400, "Добавь хотя бы один приём пищи")
        plan.meals = meals

    if body.is_active is not None:
        if body.is_active:
            others = (await session.execute(
                select(MealPlan).where(
                    MealPlan.user_id == user.id,
                    MealPlan.id != plan.id,
                    MealPlan.is_active == True,
                )
            )).scalars().all()
            for p in others:
                p.is_active = False
        plan.is_active = body.is_active

    await session.commit()
    await session.refresh(plan)
    return _meal_plan_dict(plan)


@router.delete("/plans/{plan_id}")
async def delete_plan(
    plan_id: int,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(
        select(MealPlan).where(MealPlan.id == plan_id, MealPlan.user_id == user.id)
    )
    plan = res.scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "План не найден")
    await session.delete(plan)
    await session.commit()
    return {"ok": True}


@router.post("/plans/{plan_id}/activate")
async def activate_plan(
    plan_id: int,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(
        select(MealPlan).where(MealPlan.id == plan_id, MealPlan.user_id == user.id)
    )
    plan = res.scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "План не найден")

    others = (await session.execute(
        select(MealPlan).where(
            MealPlan.user_id == user.id,
            MealPlan.id != plan.id,
            MealPlan.is_active == True,
        )
    )).scalars().all()
    for p in others:
        p.is_active = False
    plan.is_active = True
    await session.commit()
    return {"ok": True}


# ─── Food log ────────────────────────────────────────────────


def _parse_date(raw: str | None) -> date:
    if not raw:
        return date.today()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise HTTPException(400, "Неверная дата (нужен формат YYYY-MM-DD)")


def _log_dict(e: FoodLogEntry) -> dict:
    return {
        "id": e.id,
        "log_date": e.log_date.isoformat(),
        "meal_name": e.meal_name,
        "item_name": e.item_name,
        "weight_g": e.weight_g,
        "calories": e.calories,
        "protein_g": e.protein_g,
        "fat_g": e.fat_g,
        "carbs_g": e.carbs_g,
        "source": e.source,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


@router.get("/log")
async def get_log(
    log_date: Optional[str] = Query(None, alias="date"),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    d = _parse_date(log_date)
    res = await session.execute(
        select(FoodLogEntry)
        .where(FoodLogEntry.user_id == user.id, FoodLogEntry.log_date == d)
        .order_by(FoodLogEntry.created_at)
    )
    entries = res.scalars().all()

    totals = {"calories": 0.0, "protein_g": 0.0, "fat_g": 0.0, "carbs_g": 0.0}
    for e in entries:
        totals["calories"] += e.calories or 0
        totals["protein_g"] += e.protein_g or 0
        totals["fat_g"] += e.fat_g or 0
        totals["carbs_g"] += e.carbs_g or 0
    for k in totals:
        totals[k] = round(totals[k], 1)

    profile_res = await session.execute(
        select(NutritionProfile).where(NutritionProfile.user_id == user.id)
    )
    profile = profile_res.scalar_one_or_none()

    plan_res = await session.execute(
        select(MealPlan).where(MealPlan.user_id == user.id, MealPlan.is_active == True).limit(1)
    )
    active_plan = plan_res.scalar_one_or_none()

    return {
        "date": d.isoformat(),
        "entries": [_log_dict(e) for e in entries],
        "totals": totals,
        "targets": _profile_dict(profile),
        "active_plan": _meal_plan_dict(active_plan) if active_plan else None,
    }


@router.post("/log")
async def add_log(
    body: LogEntryBody,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    name = (body.item_name or "").strip()
    if not name:
        raise HTTPException(400, "Название блюда обязательно")

    d = _parse_date(body.log_date)
    entry = FoodLogEntry(
        user_id=user.id,
        log_date=d,
        meal_name=(body.meal_name or "").strip(),
        item_name=name,
        weight_g=float(body.weight_g or 0),
        calories=float(body.calories or 0),
        protein_g=float(body.protein_g or 0),
        fat_g=float(body.fat_g or 0),
        carbs_g=float(body.carbs_g or 0),
        source=body.source or "manual",
    )
    session.add(entry)
    await session.commit()
    await session.refresh(entry)
    return _log_dict(entry)


@router.delete("/log/{entry_id}")
async def delete_log(
    entry_id: int,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(
        select(FoodLogEntry).where(
            FoodLogEntry.id == entry_id, FoodLogEntry.user_id == user.id
        )
    )
    entry = res.scalar_one_or_none()
    if not entry:
        raise HTTPException(404, "Запись не найдена")
    await session.delete(entry)
    await session.commit()
    return {"ok": True}


@router.delete("/log")
async def clear_day(
    log_date: Optional[str] = Query(None, alias="date"),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    d = _parse_date(log_date)
    await session.execute(
        delete(FoodLogEntry)
        .where(FoodLogEntry.user_id == user.id, FoodLogEntry.log_date == d)
    )
    await session.commit()
    return {"ok": True}


@router.post("/log/from-plan")
async def log_meal_from_plan(
    body: LogFromPlanBody,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(
        select(MealPlan).where(MealPlan.id == body.plan_id, MealPlan.user_id == user.id)
    )
    plan = res.scalar_one_or_none()
    if not plan:
        raise HTTPException(404, "План не найден")

    meals = plan.meals or []
    if body.meal_index < 0 or body.meal_index >= len(meals):
        raise HTTPException(400, "Неверный индекс приёма пищи")

    meal = meals[body.meal_index]
    items = meal.get("items") or []
    if not items:
        raise HTTPException(400, "В этом приёме пищи нет блюд")

    d = _parse_date(body.log_date)
    created: list[FoodLogEntry] = []
    for it in items:
        e = FoodLogEntry(
            user_id=user.id,
            log_date=d,
            meal_name=meal.get("name") or "",
            item_name=it.get("name") or "Блюдо",
            weight_g=float(it.get("weight_g") or 0),
            calories=float(it.get("kcal") or 0),
            protein_g=float(it.get("p") or 0),
            fat_g=float(it.get("f") or 0),
            carbs_g=float(it.get("c") or 0),
            source="plan",
        )
        session.add(e)
        created.append(e)

    await session.commit()
    for e in created:
        await session.refresh(e)
    return {"created": [_log_dict(e) for e in created]}


# ─── AI meal plan generation ─────────────────────────────────


_DIET_LABELS = {
    "balanced":     "Сбалансированно",
    "high_protein": "Высокобелковая",
    "low_carb":     "Низкоуглеводная",
    "keto":         "Кето",
    "vegetarian":   "Вегетарианская",
    "vegan":        "Веганская",
    "mediterranean":"Средиземноморская",
}

_NUTR_GOAL_LABELS = {
    "lose":     "снижение веса",
    "maintain": "поддержание формы",
    "gain":     "набор мышечной массы",
}


class AIGenerateMealPlanBody(BaseModel):
    diet: str = "balanced"
    meals_per_day: int = 4
    exclude: Optional[str] = None  # "Не люблю грибы, аллергия на орехи"
    target_calories: Optional[int] = None
    target_protein_g: Optional[int] = None
    target_fat_g: Optional[int] = None
    target_carbs_g: Optional[int] = None


@router.post("/plans/ai-generate")
async def ai_generate_meal_plan(
    body: AIGenerateMealPlanBody,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    if not await get_flag(session, "ai_meal_plan_enabled", default=True):
        raise HTTPException(503, "AI-генератор питания временно отключён администратором")

    await _enforce_ai_limit(session, user)

    profile_res = await session.execute(
        select(NutritionProfile).where(NutritionProfile.user_id == user.id)
    )
    profile = profile_res.scalar_one_or_none()

    target_kcal    = body.target_calories  or (profile.target_calories  if profile else 2200)
    target_protein = body.target_protein_g or (profile.target_protein_g if profile else 140)
    target_fat     = body.target_fat_g     or (profile.target_fat_g     if profile else 70)
    target_carbs   = body.target_carbs_g   or (profile.target_carbs_g   if profile else 250)
    goal_human     = _NUTR_GOAL_LABELS.get(profile.goal if profile else "maintain", "поддержание формы")

    meals_n = max(2, min(6, int(body.meals_per_day or 4)))
    diet_label = _DIET_LABELS.get(body.diet, "Сбалансированно")
    exclude = (body.exclude or "").strip()

    logger.info(
        "ai_meal_plan: user=%s diet=%s meals=%s kcal=%s p=%s f=%s c=%s",
        user.telegram_id, body.diet, meals_n, target_kcal, target_protein, target_fat, target_carbs,
    )

    prompt = (
        "Ты профессиональный диетолог. Составь рацион на день, попав в целевые БЖУ.\n\n"
        f"Цель: {goal_human}.\n"
        f"Стиль: {diet_label}.\n"
        f"Цели за день: {target_kcal} ккал, белки {target_protein} г, жиры {target_fat} г, углеводы {target_carbs} г.\n"
        f"Количество приёмов пищи: {meals_n}.\n"
        + (f"Учти ограничения и нелюбимое: {exclude}.\n" if exclude else "")
        + "\nВерни ТОЛЬКО валидный JSON без комментариев и markdown:\n"
        "{\n"
        '  "title": "Краткое название плана (например: 2200 ккал · набор массы)",\n'
        '  "meals": [\n'
        "    {\n"
        '      "name": "Завтрак",\n'
        '      "time": "08:00",\n'
        '      "items": [\n'
        '        {"name": "Овсянка на молоке", "weight_g": 250, "kcal": 320, "p": 12, "f": 8, "c": 50}\n'
        "      ]\n"
        "    }\n"
        "  ]\n"
        "}\n\n"
        "Правила:\n"
        f"1. Ровно {meals_n} приёмов пищи (Завтрак, Обед, Ужин и при необходимости перекусы).\n"
        "2. У каждого приёма 2–4 блюда с реалистичными порциями.\n"
        "3. Все названия блюд — на русском языке.\n"
        f"4. Сумма всех блюд должна примерно совпасть с {target_kcal} ккал (±5%) и КБЖУ.\n"
        "5. weight_g — масса блюда в граммах целым числом.\n"
        "6. kcal/p/f/c — числа без единиц.\n"
        "7. time — реалистичное время приёма пищи в формате HH:MM."
    )

    client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, timeout=90.0)
    try:
        response = await client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=3000,
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.APIStatusError as e:
        logger.exception("ai_meal_plan: Anthropic API error")
        raise HTTPException(502, f"AI provider error: {e.status_code}")
    except Exception:
        logger.exception("ai_meal_plan: Anthropic call failed")
        raise HTTPException(502, "AI provider unavailable")

    text = response.content[0].text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:-1])

    try:
        plan_data = json.loads(text)
    except json.JSONDecodeError:
        logger.error("ai_meal_plan: failed to parse JSON, raw=%r", text[:500])
        raise HTTPException(502, "Не удалось распарсить ответ AI")

    raw_meals = plan_data.get("meals") or []
    meals = _normalize_meals(raw_meals)
    if not meals:
        raise HTTPException(502, "AI вернул пустой план")

    title = (plan_data.get("title") or f"AI-план {target_kcal} ккал").strip()

    in_tok = response.usage.input_tokens
    out_tok = response.usage.output_tokens
    try:
        cost = await _log_ai_usage(session, user.id, "ai_meal_plan", in_tok, out_tok)
        logger.info(
            "ai_meal_plan: usage logged user=%s in=%s out=%s cost=$%s",
            user.telegram_id, in_tok, out_tok, cost,
        )
    except Exception:
        logger.exception("ai_meal_plan: failed to write AI usage log")

    return {
        "plan": {"title": title, "meals": meals},
        "targets": {
            "calories": target_kcal,
            "protein_g": target_protein,
            "fat_g": target_fat,
            "carbs_g": target_carbs,
        },
        "usage": {"input_tokens": in_tok, "output_tokens": out_tok},
    }
