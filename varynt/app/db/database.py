import json
import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator

from sqlalchemy import DateTime, Float, String, Text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import get_settings

_settings = get_settings()

engine = create_async_engine(_settings.database_url, echo=False)
_Session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class LeadRecord(Base):
    __tablename__ = "leads"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    company: Mapped[str | None] = mapped_column(String(100), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(50))
    tier: Mapped[str] = mapped_column(String(10))
    score: Mapped[float] = mapped_column(Float)
    scoring_breakdown: Mapped[str] = mapped_column(Text)
    ai_response: Mapped[str] = mapped_column(Text)
    next_action: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with _Session() as session:
        yield session


async def save_lead(session: AsyncSession, lead_id: str, lead_input, result) -> LeadRecord:
    record = LeadRecord(
        id=lead_id,
        name=lead_input.name,
        email=lead_input.email,
        phone=lead_input.phone,
        company=lead_input.company,
        message=lead_input.message,
        source=lead_input.source.value,
        tier=result["classification"].tier.value,
        score=result["classification"].score,
        scoring_breakdown=json.dumps(result["classification"].breakdown.model_dump()),
        ai_response=result["personalized_response"],
        next_action=result["next_action"],
    )
    session.add(record)
    await session.commit()
    return record
