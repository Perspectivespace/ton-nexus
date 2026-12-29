"""Релизы стенда: номер, sha, заметки «Что нового»

Revision ID: 038
Revises: 037
Create Date: 2026-12-29

Таблица releases: номер (+1 на успешное обновление), дата, sha,
номер и заголовок PR (только деплоеру), notes_ru и notes_en.
Миграции 001–006 и уже влитые не трогаем.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "038"
down_revision = "037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("releases"):
        return
    op.create_table(
        "releases",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sha", sa.String(40), nullable=False),
        sa.Column("pr_number", sa.Integer(), nullable=True),
        sa.Column("pr_title", sa.String(240), nullable=True),
        sa.Column("notes_ru", sa.Text(), nullable=False, server_default=""),
        sa.Column("notes_en", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("number", name="uq_releases_number"),
        sa.UniqueConstraint("sha", name="uq_releases_sha"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("releases"):
        op.drop_table("releases")
