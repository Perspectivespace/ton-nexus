"""Релизы стенда: номер, sha и заметки «Что нового» (services/releases.py)."""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Release(Base):
    __tablename__ = "releases"
    __table_args__ = (
        UniqueConstraint("number", name="uq_releases_number"),
        UniqueConstraint("sha", name="uq_releases_sha"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    deployed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sha: Mapped[str] = mapped_column(String(40), nullable=False)
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pr_title: Mapped[str | None] = mapped_column(String(240), nullable=True)
    notes_ru: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    notes_en: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
