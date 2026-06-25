from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.types import Message, PreCheckoutQuery, SuccessfulPayment, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime
from db.models.user import User
from services.subscription import activate_subscription, get_active_subscription
from services.payments import send_subscription_invoice
from core.constants import SubscriptionTier
from bot.keyboards.reply import main_menu
from bot.keyboards.inline import subscription_keyboard

router = Router()

TIER_LABELS = {
    "pro": "PRO 💎",
    "team": "TEAM 👥",
    "free": "Free",
}


@router.message(F.text == "💎 Подписка")
@router.message(Command("subscribe"))
async def cmd_subscribe(message: Message, session: AsyncSession):
    result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
    user = result.scalar_one_or_none()

    if not user:
        await message.answer("Сначала пройди регистрацию — /start")
        return

    sub = await get_active_subscription(session, user.id)

    if sub:
        days_left = (sub.expires_at - datetime.utcnow()).days
        tier_label = TIER_LABELS.get(sub.tier, sub.tier.upper())
        expires_str = sub.expires_at.strftime("%d.%m.%Y")
        gift_note = " 🎁 (подарок)" if sub.is_gift else ""

        text = (
            f"💎 <b>FitFlow Premium</b>\n\n"
            f"✅ Активная подписка: <b>{tier_label}</b>{gift_note}\n"
            f"Действует до: <b>{expires_str}</b> (осталось {days_left} дн.)\n\n"
            f"Продлить подписку:\n"
            f"<b>PRO — 350 ⭐ в месяц</b>\n"
            f"• Безлимитные планы и тренировки\n\n"
        )
    else:
        text = (
            "💎 <b>FitFlow Premium</b>\n\n"
            "У тебя нет активной подписки.\n\n"
            "<b>PRO — 350 ⭐ в месяц</b>\n"
            "• Безлимитные планы и тренировки\n\n"
        )

    await message.answer(text, parse_mode="HTML", reply_markup=subscription_keyboard())


@router.callback_query(F.data == "buy:pro")
async def buy_pro(callback: CallbackQuery, bot: Bot):
    await callback.answer()
    await send_subscription_invoice(bot, callback.from_user.id, SubscriptionTier.PRO)


@router.callback_query(F.data == "buy:team")
async def buy_team(callback: CallbackQuery, bot: Bot):
    await callback.answer()
    await send_subscription_invoice(bot, callback.from_user.id, SubscriptionTier.TEAM)


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def successful_payment(message: Message, session: AsyncSession):
    payment: SuccessfulPayment = message.successful_payment
    payload_parts = payment.invoice_payload.split(":")
    tier = SubscriptionTier(payload_parts[1])

    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one()
    await activate_subscription(
        session=session,
        user_id=user.id,
        tier=tier,
        charge_id=payment.telegram_payment_charge_id,
        stars=payment.total_amount,
    )
    tier_label = TIER_LABELS.get(tier.value, tier.value.upper())
    await message.answer(
        f"✅ Подписка <b>{tier_label}</b> активирована на 30 дней!",
        parse_mode="HTML",
        reply_markup=main_menu(),
    )
