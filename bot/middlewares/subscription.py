from typing import Callable, Dict, Any, Awaitable
from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession
from services.subscription import get_active_subscription
from sqlalchemy import select
from db.models.user import User


class SubscriptionMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[Message, Dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: Dict[str, Any],
    ) -> Any:
        session: AsyncSession = data.get("session")
        user_id = event.from_user.id if event.from_user else None

        if session and user_id:
            result = await session.execute(
                select(User).where(User.telegram_id == user_id)
            )
            user = result.scalar_one_or_none()
            if user:
                sub = await get_active_subscription(session, user.id)
                data["subscription"] = sub
                data["subscription_tier"] = sub.tier if sub else "free"
            else:
                data["subscription"] = None
                data["subscription_tier"] = "free"

        return await handler(event, data)
