from datetime import datetime
from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from db.session import get_session
from db.models.app_setting import AppSetting
from db.models.ai_usage import AIUsageLog
from db.models.user import User
from services.feature_flags import bust_flag_cache

router = APIRouter()
templates = Jinja2Templates(directory="admin/templates")

_FEATURES = {
    "voice_plan":     "🎙 Создание плана голосом",
    "plan_builder":   "🤖 AI-генератор плана тренировок",
    "meal_plan":      "🥗 AI-генератор плана питания",
    "workout_advice": "💡 AI-советник после тренировки",
}


async def _get_or_default(session: AsyncSession, key: str, default: str = "true") -> AppSetting:
    r = await session.execute(select(AppSetting).where(AppSetting.key == key))
    s = r.scalar_one_or_none()
    if not s:
        s = AppSetting(key=key, value=default, updated_at=datetime.utcnow())
        session.add(s)
        await session.commit()
        await session.refresh(s)
    return s


@router.get("")
async def ai_page(request: Request, session: AsyncSession = Depends(get_session)):
    # Флаги
    flags = {}
    for feature_key in _FEATURES:
        s = await _get_or_default(session, f"ai_{feature_key}_enabled")
        flags[feature_key] = s.value == "true"

    # Общая статистика
    total_cost = (await session.execute(
        select(func.sum(AIUsageLog.total_cost_usd))
    )).scalar() or 0.0

    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_cost = (await session.execute(
        select(func.sum(AIUsageLog.total_cost_usd))
        .where(AIUsageLog.created_at >= month_start)
    )).scalar() or 0.0

    total_calls = (await session.execute(
        select(func.count(AIUsageLog.id))
    )).scalar() or 0

    month_calls = (await session.execute(
        select(func.count(AIUsageLog.id))
        .where(AIUsageLog.created_at >= month_start)
    )).scalar() or 0

    # Последние 30 записей с именем пользователя
    rows = (await session.execute(
        select(AIUsageLog, User.username, User.first_name)
        .outerjoin(User, User.id == AIUsageLog.user_id)
        .order_by(AIUsageLog.created_at.desc())
        .limit(30)
    )).all()

    logs = [
        {
            "id": log.id,
            "created_at": log.created_at.strftime("%d.%m %H:%M"),
            "user": username or first_name or f"id:{log.user_id}",
            "feature": log.feature,
            "whisper_sec": round(log.whisper_duration_sec or 0, 1),
            "whisper_cost": round(log.whisper_cost_usd or 0, 4),
            "claude_in": log.claude_input_tokens or 0,
            "claude_out": log.claude_output_tokens or 0,
            "claude_cost": round(log.claude_cost_usd or 0, 4),
            "total": round(log.total_cost_usd, 4),
        }
        for log, username, first_name in rows
    ]

    return templates.TemplateResponse("ai.html", {
        "request": request,
        "flags": flags,
        "features": _FEATURES,
        "total_cost": round(total_cost, 4),
        "month_cost": round(month_cost, 4),
        "total_calls": total_calls,
        "month_calls": month_calls,
        "logs": logs,
    })


@router.post("/toggle")
async def toggle_feature(
    feature: str = Form(...),
    session: AsyncSession = Depends(get_session),
):
    key = f"ai_{feature}_enabled"
    s = await _get_or_default(session, key)
    s.value = "false" if s.value == "true" else "true"
    s.updated_at = datetime.utcnow()
    await session.commit()
    bust_flag_cache(key)
    return RedirectResponse("/admin/ai", status_code=303)
