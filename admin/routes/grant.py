from fastapi import APIRouter, Request, Form, Depends
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from db.session import get_session
from db.models.user import User
from services.subscription import activate_subscription
from core.constants import SubscriptionTier

router = APIRouter()
templates = Jinja2Templates(directory="admin/templates")


@router.get("")
async def grant_form(request: Request):
    return templates.TemplateResponse("grant.html", {"request": request, "message": None, "error": None})


@router.post("")
async def grant_subscription(
    request: Request,
    telegram_id: int = Form(...),
    tier: str = Form(...),
    months: int = Form(default=1),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        select(User).where(User.telegram_id == telegram_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        return templates.TemplateResponse("grant.html", {
            "request": request,
            "message": None,
            "error": f"Пользователь с Telegram ID {telegram_id} не найден",
        })

    try:
        tier_enum = SubscriptionTier(tier)
    except ValueError:
        return templates.TemplateResponse("grant.html", {
            "request": request,
            "message": None,
            "error": f"Неверный тариф: {tier}",
        })

    await activate_subscription(
        session=session,
        user_id=user.id,
        tier=tier_enum,
        is_gift=True,
        months=months,
    )

    return templates.TemplateResponse("grant.html", {
        "request": request,
        "message": f"✅ Подписка {tier_enum.value.upper()} на {months} мес. выдана пользователю @{user.username or telegram_id}",
        "error": None,
    })
