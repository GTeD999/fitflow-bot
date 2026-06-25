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
async def payments_list(
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        select(Subscription, User)
        .join(User, User.id == Subscription.user_id)
        .where(Subscription.is_gift == False)
        .where(Subscription.telegram_payment_charge_id.isnot(None))
        .order_by(Subscription.created_at.desc())
        .limit(200)
    )
    rows = result.all()

    return templates.TemplateResponse("payments.html", {
        "request": request,
        "rows": rows,
    })
