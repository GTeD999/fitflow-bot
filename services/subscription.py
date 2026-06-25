from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from datetime import datetime, timedelta
from db.models.subscription import Subscription
from core.constants import SubscriptionTier


async def get_active_subscription(session: AsyncSession, user_id: int) -> Subscription | None:
    result = await session.execute(
        select(Subscription)
        .where(Subscription.user_id == user_id)
        .where(Subscription.is_active == True)
        .where(Subscription.expires_at > datetime.utcnow())
        .order_by(Subscription.expires_at.desc())
    )
    return result.scalar_one_or_none()


async def activate_subscription(
    session: AsyncSession,
    user_id: int,
    tier: SubscriptionTier,
    charge_id: str | None = None,
    stars: int | None = None,
    is_gift: bool = False,
    months: int = 1,
) -> Subscription:
    # Деактивировать предыдущую активную подписку
    await session.execute(
        update(Subscription)
        .where(Subscription.user_id == user_id)
        .where(Subscription.is_active == True)
        .values(is_active=False)
    )

    sub = Subscription(
        user_id=user_id,
        tier=tier.value,
        is_active=True,
        is_gift=is_gift,
        started_at=datetime.utcnow(),
        expires_at=datetime.utcnow() + timedelta(days=30 * months),
        telegram_payment_charge_id=charge_id,
        stars_amount=stars,
    )
    session.add(sub)
    await session.commit()
    return sub


async def deactivate_expired(session: AsyncSession):
    await session.execute(
        update(Subscription)
        .where(Subscription.is_active == True)
        .where(Subscription.expires_at < datetime.utcnow())
        .values(is_active=False)
    )
    await session.commit()
