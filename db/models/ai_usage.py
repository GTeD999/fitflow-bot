from datetime import datetime
from sqlalchemy import Integer, String, Float, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from db.base import Base


class AIUsageLog(Base):
    __tablename__ = "ai_usage_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    feature: Mapped[str] = mapped_column(String(64), nullable=False)

    whisper_duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    whisper_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)

    claude_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    claude_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    claude_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)

    total_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
