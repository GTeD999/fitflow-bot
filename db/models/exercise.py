from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from db.base import Base


class Exercise(Base):
    __tablename__ = "exercises"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(256), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    muscle_groups: Mapped[str] = mapped_column(String(512), nullable=False)
    equipment: Mapped[str] = mapped_column(String(32), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(32), nullable=False)

    category: Mapped[str] = mapped_column(String(64), nullable=False, server_default="Другое")

    sets_default: Mapped[int] = mapped_column(Integer, default=3)
    reps_default: Mapped[int] = mapped_column(Integer, default=10)

    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
