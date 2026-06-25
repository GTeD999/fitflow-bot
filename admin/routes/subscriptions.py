from fastapi import APIRouter, Request, Depends
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from db.session import get_session
from db.models.subscription import Subscription
from db.models.user import User

router = APIRouter()
templates = Jinja2Templates(directory="admin/templates")


@router.get("")
async def subscriptions_list(
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        select(Subscription, User)
        .join(User, User.id == Subscription.user_id)
        .order_by(Subscription.created_at.desc())
        .limit(200)
    )
    rows = result.all()

    return templates.TemplateResponse("subscriptions.html", {
        "request": request,
        "rows": rows,
    })
