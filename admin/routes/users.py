from fastapi import APIRouter, Request, Query, Depends
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from db.session import get_session
from db.models.user import User

router = APIRouter()
templates = Jinja2Templates(directory="admin/templates")


@router.get("")
async def users_list(
    request: Request,
    search: str = Query(default=""),
    session: AsyncSession = Depends(get_session),
):
    query = select(User).order_by(User.created_at.desc())
    if search:
        query = query.where(
            or_(
                User.username.ilike(f"%{search}%"),
                User.first_name.ilike(f"%{search}%"),
            )
        )
    result = await session.execute(query.limit(100))
    users = result.scalars().all()

    return templates.TemplateResponse("users.html", {
        "request": request,
        "users": users,
        "search": search,
    })
