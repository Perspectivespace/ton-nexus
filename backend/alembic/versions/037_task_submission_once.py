"""Один игрок — одна открытая или одобренная заявка на задание

Revision ID: 037
Revises: 036
Create Date: 2026-12-29

Частичный уникальный индекс (task_id, user_id) WHERE status IN ('pending', 'approved').
После отказа (rejected) повторная сдача по-прежнему разрешена.

Дубли в уже существующих данных (тестовая база могла накопить повторные сдачи):
- в группе pending/approved одного игрока на одно задание оставляем одну строку:
  сначала одобренную с меньшим id, иначе заявку на проверке с меньшим id;
- лишние pending → rejected (денег по ним ещё не было);
- лишние approved → duplicate: статус меняется, строки журнала баланса и сами
  выплаты не удаляются и не откатываются;
- filled_slots у затронутых заданий пересчитывается по оставшимся approved;
  если задание стало completed только из-за раздутого счётчика, возвращаем active.
Миграции 001–006 и уже влитые не трогаем.
"""

from __future__ import annotations

from collections import defaultdict

from alembic import op
import sqlalchemy as sa

revision = "037"
down_revision = "036"
branch_labels = None
depends_on = None

INDEX_NAME = "uq_task_submissions_open_user"
DUP_NOTE = "Дубль заявки: у игрока уже есть выполнение этого задания. Выплата по журналу не откатывалась."


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("task_submissions"):
        return

    rows = bind.execute(
        sa.text(
            "SELECT id, task_id, user_id, status FROM task_submissions "
            "WHERE status IN ('pending', 'approved') "
            "ORDER BY task_id, user_id, id"
        )
    ).fetchall()
    groups: dict[tuple[int, int], list[tuple[int, str]]] = defaultdict(list)
    for sid, task_id, user_id, status in rows:
        groups[(int(task_id), int(user_id))].append((int(sid), str(status)))

    affected_tasks: set[int] = set()
    for (task_id, _user_id), items in groups.items():
        if len(items) < 2:
            continue
        approved = [sid for sid, st in items if st == "approved"]
        pending = [sid for sid, st in items if st == "pending"]
        keep = approved[0] if approved else pending[0]
        for sid, st in items:
            if sid == keep:
                continue
            if st == "pending":
                bind.execute(
                    sa.text(
                        "UPDATE task_submissions SET status = 'rejected', "
                        "reject_reason = 'duplicate', review_note = :note WHERE id = :id"
                    ),
                    {"note": DUP_NOTE, "id": sid},
                )
            else:
                bind.execute(
                    sa.text(
                        "UPDATE task_submissions SET status = 'duplicate', "
                        "review_note = :note WHERE id = :id"
                    ),
                    {"note": DUP_NOTE, "id": sid},
                )
            affected_tasks.add(task_id)

    for task_id in affected_tasks:
        filled = bind.execute(
            sa.text(
                "SELECT COUNT(*) FROM task_submissions "
                "WHERE task_id = :tid AND status = 'approved'"
            ),
            {"tid": task_id},
        ).scalar()
        bind.execute(
            sa.text("UPDATE tasks SET filled_slots = :filled WHERE id = :tid"),
            {"filled": int(filled or 0), "tid": task_id},
        )
        bind.execute(
            sa.text(
                "UPDATE tasks SET status = 'active' "
                "WHERE id = :tid AND status = 'completed' AND filled_slots < total_slots"
            ),
            {"tid": task_id},
        )

    existing = {ix["name"] for ix in insp.get_indexes("task_submissions")}
    if INDEX_NAME not in existing:
        op.create_index(
            INDEX_NAME,
            "task_submissions",
            ["task_id", "user_id"],
            unique=True,
            sqlite_where=sa.text("status IN ('pending', 'approved')"),
            postgresql_where=sa.text("status IN ('pending', 'approved')"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("task_submissions"):
        return
    existing = {ix["name"] for ix in insp.get_indexes("task_submissions")}
    if INDEX_NAME in existing:
        op.drop_index(INDEX_NAME, table_name="task_submissions")
