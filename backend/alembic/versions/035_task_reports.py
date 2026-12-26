"""Жалобы игроков на задания

Revision ID: 035
Revises: 034
Create Date: 2026-12-26

Таблица task_reports: задание, жалобщик, причина, комментарий, статус разбора,
кто и когда разобрал, привязка к карточке в закрытом чате. Один игрок — одна
жалоба на задание. Идемпотентна.
"""

from alembic import op
import sqlalchemy as sa

revision = "035"
down_revision = "034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if insp.has_table("task_reports"):
        return
    op.create_table(
        "task_reports",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reporter_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("resolved_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("chat_id", sa.BigInteger(), nullable=True),
        sa.Column("chat_message_id", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("task_id", "reporter_id", name="uq_task_reports_task_reporter"),
    )
    op.create_index("ix_task_reports_task_id", "task_reports", ["task_id"])
    op.create_index("ix_task_reports_reporter_id", "task_reports", ["reporter_id"])
    op.create_index("ix_task_reports_status", "task_reports", ["status"])
    op.create_index("ix_task_reports_chat_message_id", "task_reports", ["chat_message_id"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("task_reports"):
        return
    op.drop_index("ix_task_reports_chat_message_id", table_name="task_reports")
    op.drop_index("ix_task_reports_status", table_name="task_reports")
    op.drop_index("ix_task_reports_reporter_id", table_name="task_reports")
    op.drop_index("ix_task_reports_task_id", table_name="task_reports")
    op.drop_table("task_reports")
