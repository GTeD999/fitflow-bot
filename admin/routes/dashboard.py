from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from fastapi import Depends
from db.session import get_session
from db.models.user import User
from db.models.subscription import Subscription
from datetime import datetime

router = APIRouter()
templates = Jinja2Templates(directory="admin/templates")


@router.get("")
async def dashboard(request: Request, session: AsyncSession = Depends(get_session)):
    total_users = (await session.execute(select(func.count(User.id)))).scalar()

    active_subs = (await session.execute(
        select(func.count(Subscription.id))
        .where(Subscription.is_active == True)
        .where(Subscription.expires_at > datetime.utcnow())
    )).scalar()

    pro_subs = (await session.execute(
        select(func.count(Subscription.id))
        .where(Subscription.tier == "pro")
        .where(Subscription.is_active == True)
    )).scalar()

    team_subs = (await session.execute(
        select(func.count(Subscription.id))
        .where(Subscription.tier == "team")
        .where(Subscription.is_active == True)
    )).scalar()

    revenue = (await session.execute(
        select(func.sum(Subscription.stars_amount))
        .where(Subscription.is_gift == False)
    )).scalar() or 0

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "stats": {
            "total_users": total_users,
            "active_subscriptions": active_subs,
            "pro_subscribers": pro_subs,
            "team_subscribers": team_subs,
            "total_revenue_stars": revenue,
        },
    })
