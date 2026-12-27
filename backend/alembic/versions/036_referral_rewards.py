"""Реферальные награды и поля настройки referral_reward

Revision ID: 036
Revises: 035
Create Date: 2026-12-27

Таблица referral_rewards: пригласивший, приглашённый (UNIQUE), целевой уровень,
сумма, время выдачи. Старые миграции 001–006 не трогаем.

Настройка referral_reward: если в базе ещё старое неиспользуемое умолчание
{"ton": "0.04"} без target_level — ставим новое {"ton": "0.05", "target_level": 3}.
Если владелец уже менял сумму, её не трогаем и только дописываем target_level = 3.
"""

from __future__ import annotations

import json

from alembic import op
import sqlalchemy as sa

revision = "036"
down_revision = "035"
branch_labels = None
depends_on = None

OLD_UNUSED = {"ton": "0.04"}
NEW_DEFAULT = {"ton": "0.05", "target_level": 3}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("referral_rewards"):
        op.create_table(
            "referral_rewards",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("inviter_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("invitee_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("target_level", sa.Integer(), nullable=False),
            sa.Column("amount_ton", sa.Numeric(18, 8), nullable=False),
            sa.Column("awarded_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("invitee_id", name="uq_referral_rewards_invitee_id"),
        )
        op.create_index("ix_referral_rewards_inviter_id", "referral_rewards", ["inviter_id"])

    if not insp.has_table("economy_settings"):
        return
    row = bind.execute(sa.text("SELECT id, value_json FROM economy_settings WHERE key = 'referral_reward'")).first()
    if row is None:
        return
    try:
        value = json.loads(row[1])
    except (TypeError, ValueError):
        return
    if not isinstance(value, dict):
        return
    ton = str(value.get("ton", "")).strip()
    if value == OLD_UNUSED or (ton == "0.04" and "target_level" not in value and set(value) <= {"ton"}):
        new_value = dict(NEW_DEFAULT)
    else:
        new_value = dict(value)
        if "target_level" not in new_value:
            new_value["target_level"] = 3
        if "ton" not in new_value:
            new_value["ton"] = NEW_DEFAULT["ton"]
        if new_value == value:
            return
    bind.execute(
        sa.text("UPDATE economy_settings SET value_json = :v WHERE id = :id"),
        {"v": json.dumps(new_value, ensure_ascii=False), "id": row[0]},
    )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("economy_settings"):
        row = bind.execute(sa.text("SELECT id, value_json FROM economy_settings WHERE key = 'referral_reward'")).first()
        if row is not None:
            try:
                value = json.loads(row[1])
            except (TypeError, ValueError):
                value = None
            if isinstance(value, dict) and value == NEW_DEFAULT:
                bind.execute(
                    sa.text("UPDATE economy_settings SET value_json = :v WHERE id = :id"),
                    {"v": json.dumps(OLD_UNUSED, ensure_ascii=False), "id": row[0]},
                )
            elif isinstance(value, dict) and "target_level" in value:
                trimmed = {k: v for k, v in value.items() if k != "target_level"}
                bind.execute(
                    sa.text("UPDATE economy_settings SET value_json = :v WHERE id = :id"),
                    {"v": json.dumps(trimmed, ensure_ascii=False), "id": row[0]},
                )
    if not insp.has_table("referral_rewards"):
        return
    op.drop_index("ix_referral_rewards_inviter_id", table_name="referral_rewards")
    op.drop_table("referral_rewards")
