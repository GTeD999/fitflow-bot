from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base


class NutritionProfile(Base):
    __tablename__ = "nutrition_profiles"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), primary_key=True
    )

    sex: Mapped[str] = mapped_column(String(8), nullable=False, default="male")
    age: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    height_cm: Mapped[int] = mapped_column(Integer, nullable=False, default=175)
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False, default=75.0)

    activity: Mapped[str] = mapped_column(String(16), nullable=False, default="moderate")
    goal: Mapped[str] = mapped_column(String(16), nullable=False, default="maintain")

    target_calories: Mapped[int] = mapped_column(Integer, nullable=False, default=2200)
    target_protein_g: Mapped[int] = mapped_column(Integer, nullable=False, default=140)
    target_fat_g: Mapped[int] = mapped_column(Integer, nullable=False, default=70)
    target_carbs_g: Mapped[int] = mapped_column(Integer, nullable=False, default=250)
    target_water_ml: Mapped[int] = mapped_column(Integer, nullable=False, default=2500)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class MealPlan(Base):
    __tablename__ = "meal_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )

    title: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # JSON: [
    #   {
    #     "name": "Завтрак",
    #     "time": "08:00",
    #     "items": [
    #       {"name": "Овсянка", "weight_g": 60, "kcal": 230, "p": 8, "f": 4, "c": 40}
    #     ]
    #   }
    # ]
    meals: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class FoodLogEntry(Base):
    __tablename__ = "food_log_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )

    log_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    meal_name: Mapped[str] = mapped_column(String(64), nullable=False, default="")

    item_name: Mapped[str] = mapped_column(String(128), nullable=False)
    weight_g: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    calories: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    protein_g: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fat_g: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    carbs_g: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
