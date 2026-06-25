from aiogram import Bot
from aiogram.types import LabeledPrice
from core.constants import SubscriptionTier, SUBSCRIPTION_PRICES

SUBSCRIPTION_DESCRIPTIONS = {
    SubscriptionTier.PRO: "Безлимитные планы, тренировки и AI-тренер на 30 дней",
    SubscriptionTier.TEAM: "Всё из PRO + до 5 участников команды на 30 дней",
}


async def send_subscription_invoice(bot: Bot, chat_id: int, tier: SubscriptionTier):
    price = SUBSCRIPTION_PRICES[tier]
    title = f"FitFlow {tier.value.upper()}"

    await bot.send_invoice(
        chat_id=chat_id,
        title=title,
        description=SUBSCRIPTION_DESCRIPTIONS[tier],
        payload=f"subscription:{tier.value}",
        currency="XTR",
        prices=[LabeledPrice(label=title, amount=price)],
    )
