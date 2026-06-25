from enum import Enum


class Goal(str, Enum):
    MASS = "mass"
    WEIGHT_LOSS = "weight_loss"
    RELIEF = "relief"
    STRENGTH = "strength"


class Level(str, Enum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class Equipment(str, Enum):
    GYM = "gym"
    HOME = "home"
    NONE = "none"


class SubscriptionTier(str, Enum):
    FREE = "free"
    PRO = "pro"
    TEAM = "team"


SUBSCRIPTION_PRICES = {
    SubscriptionTier.PRO: 350,
    SubscriptionTier.TEAM: 1300,
}

FREE_LIMITS = {
    "max_plans": 1,
    "max_workouts_per_week": 3,
    "max_ai_questions_per_day": 5,
}

GOAL_LABELS = {
    Goal.MASS: "💪 Набор массы",
    Goal.WEIGHT_LOSS: "🔥 Похудение",
    Goal.RELIEF: "✂️ Рельеф",
    Goal.STRENGTH: "🏋️ Сила",
}

LEVEL_LABELS = {
    Level.BEGINNER: "🌱 Новичок",
    Level.INTERMEDIATE: "⚡ Средний",
    Level.ADVANCED: "🔥 Продвинутый",
}

EQUIPMENT_LABELS = {
    Equipment.GYM: "🏋️ Тренажёрный зал",
    Equipment.HOME: "🏠 Дома с инвентарём",
    Equipment.NONE: "🤸 Без инвентаря",
}
