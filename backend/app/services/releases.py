"""Релизы стенда: разбор коммита, запись после успешного деплоя, заметки игрокам.

Номер +1 только на новое успешное обновление (новый sha). Повтор того же sha,
«уже актуален» и откат номер не двигают. Сброс города таблицу не трогает.
"""

from __future__ import annotations

import html
import json
import logging
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.economy import EconomySetting
from app.models.release import Release
from app.services.economy import get_setting

logger = logging.getLogger(__name__)

PENDING_KEY = "pending_release_notes"
NOTES_MAX = 800
NOTES_LINES_MAX = 12
LINE_MAX = 160
TITLE_MAX = 240
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
MERGE_RE = re.compile(r"^Merge pull request #(\d+)\b", re.I)
PR_NUM_RE = re.compile(r"#(\d+)")
FROM_BRANCH_RE = re.compile(r"\s+from\s+\S+/\S+", re.I)
TAG_RE = re.compile(r"<[^>]*>")
MSK = ZoneInfo("Europe/Moscow")


def strip_repo_branch(text: str) -> str:
    """Убрать «from owner/branch» и похожие хвосты. Игрокам и в сообщения деплоеру."""
    s = FROM_BRANCH_RE.sub("", text or "")
    s = re.sub(r"https?://github\.com/\S+", "", s, flags=re.I)
    s = re.sub(r"\bPerspectivespace/[\w./-]+", "", s, flags=re.I)
    return " ".join(s.split()).strip()


def parse_commit(subject: str, body: str = "") -> dict[str, Any]:
    """Номер PR из subject, заголовок — первая непустая строка тела merge-коммита.

    Для не-merge — безопасный fallback: вычищенный subject без репо и ветки.
    """
    subject = (subject or "").strip()
    body = body or ""
    pr_number: int | None = None
    m = MERGE_RE.match(subject) or PR_NUM_RE.search(subject)
    if m:
        pr_number = int(m.group(1))

    title = ""
    lines = body.splitlines()
    # git %B включает subject первой строкой; %b — только тело.
    if lines and lines[0].strip() == subject:
        lines = lines[1:]
    for line in lines:
        if line.strip():
            title = line.strip()
            break
    if not title:
        rest = MERGE_RE.sub("", subject)
        rest = PR_NUM_RE.sub("", rest, count=1)
        title = rest.strip(" :-")
    title = strip_repo_branch(title)[:TITLE_MAX]
    if not title:
        title = "обновление"
    label = f"#{pr_number} {title}" if pr_number else title
    return {"pr_number": pr_number, "pr_title": title, "label": label}


def clean_notes(raw: str | None) -> str:
    """Плоский текст без HTML, лимит длины и числа строк."""
    text = TAG_RE.sub("", raw or "")
    text = html.unescape(text)
    text = TAG_RE.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for line in text.split("\n"):
        item = " ".join(line.split()).strip()
        if not item:
            continue
        lines.append(item[:LINE_MAX])
        if len(lines) >= NOTES_LINES_MAX:
            break
    out = "\n".join(lines)
    return out[:NOTES_MAX]


def notes_items(text: str) -> list[str]:
    return [ln for ln in (text or "").split("\n") if ln.strip()]


def pick_notes(notes_ru: str, notes_en: str, lang: str) -> str:
    ru = (notes_ru or "").strip()
    en = (notes_en or "").strip()
    if lang == "en":
        return en or ru
    return ru or en


def format_day(dt: datetime | None) -> str:
    if dt is None:
        dt = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local = dt.astimezone(MSK)
    return local.strftime("%d.%m.%Y")


def player_view(row: Release, lang: str) -> dict[str, Any] | None:
    notes = pick_notes(row.notes_ru, row.notes_en, lang)
    items = notes_items(notes)
    if not items:
        return None
    return {"number": row.number, "date": format_day(row.deployed_at), "items": items}


def deployer_view(row: Release) -> dict[str, Any]:
    return {
        "number": row.number,
        "date": format_day(row.deployed_at),
        "sha": row.sha,
        "pr_number": row.pr_number,
        "pr_title": row.pr_title,
        "notes_ru": row.notes_ru,
        "notes_en": row.notes_en,
        "label": (f"#{row.pr_number} {row.pr_title}" if row.pr_number else (row.pr_title or "")).strip(),
    }


async def latest(session: AsyncSession) -> Release | None:
    return await session.scalar(select(Release).order_by(Release.number.desc()).limit(1))


async def by_sha(session: AsyncSession, sha: str) -> Release | None:
    return await session.scalar(select(Release).where(Release.sha == sha))


async def list_with_notes(session: AsyncSession) -> list[Release]:
    rows = (await session.scalars(select(Release).order_by(Release.number.desc()))).all()
    return [r for r in rows if notes_items(r.notes_ru) or notes_items(r.notes_en)]


async def load_pending_notes(session: AsyncSession) -> dict[str, str]:
    try:
        raw = await get_setting(session, PENDING_KEY) or {}
    except KeyError:
        raw = {}
    if not isinstance(raw, dict):
        return {"notes_ru": "", "notes_en": ""}
    return {
        "notes_ru": clean_notes(str(raw.get("notes_ru") or "")),
        "notes_en": clean_notes(str(raw.get("notes_en") or "")),
    }


async def save_pending_notes(session: AsyncSession, notes_ru: str, notes_en: str) -> dict[str, str]:
    data = {"notes_ru": clean_notes(notes_ru), "notes_en": clean_notes(notes_en)}
    row = await session.scalar(select(EconomySetting).where(EconomySetting.key == PENDING_KEY))
    payload = json.dumps(data, ensure_ascii=False)
    if row is None:
        session.add(EconomySetting(key=PENDING_KEY, value_json=payload, description="Черновик «Что нового» для следующего релиза"))
    else:
        row.value_json = payload
    await session.commit()
    return data


async def clear_pending_notes(session: AsyncSession) -> None:
    row = await session.scalar(select(EconomySetting).where(EconomySetting.key == PENDING_KEY))
    if row is not None:
        row.value_json = json.dumps({"notes_ru": "", "notes_en": ""}, ensure_ascii=False)


async def record_success(
    session: AsyncSession,
    *,
    sha: str,
    subject: str,
    body: str = "",
    notes_ru: str | None = None,
    notes_en: str | None = None,
    deployed_at: datetime | None = None,
) -> tuple[Release, bool]:
    """Записать успешный релиз. Тот же sha — вернуть существующий, номер не растёт.

    Возвращает (строка, created).
    """
    sha = (sha or "").strip().lower()
    if not SHA_RE.match(sha):
        raise ValueError("bad sha")
    existing = await by_sha(session, sha)
    if existing:
        return existing, False

    parsed = parse_commit(subject, body)
    pending = await load_pending_notes(session)
    ru = clean_notes(notes_ru) if notes_ru is not None else pending["notes_ru"]
    en = clean_notes(notes_en) if notes_en is not None else pending["notes_en"]
    last_n = await session.scalar(select(func.max(Release.number)))
    number = int(last_n or 0) + 1
    row = Release(
        number=number,
        deployed_at=deployed_at or datetime.now(timezone.utc),
        sha=sha,
        pr_number=parsed["pr_number"],
        pr_title=parsed["pr_title"],
        notes_ru=ru,
        notes_en=en,
    )
    session.add(row)
    await clear_pending_notes(session)
    await session.commit()
    await session.refresh(row)
    return row, True


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _git_head(app_dir: Path) -> str | None:
    try:
        head = (app_dir / ".git" / "HEAD").read_text().strip()
    except OSError:
        return None
    if not head.startswith("ref: "):
        return head or None
    ref = head[5:]
    try:
        ref_file = app_dir / ".git" / ref
        if ref_file.exists():
            return ref_file.read_text().strip() or None
        packed = app_dir / ".git" / "packed-refs"
        if packed.exists():
            for line in packed.read_text().splitlines():
                if line.endswith(" " + ref):
                    return line.split(" ", 1)[0]
    except OSError:
        return None
    return None


def read_commit_message(app_dir: Path, sha: str) -> tuple[str, str]:
    """subject и body через git log. Нет git — пустые строки, разбор пойдёт по subject из файла деплоя."""
    try:
        out = subprocess.run(
            ["git", "-c", f"safe.directory={app_dir}", "-C", str(app_dir), "log", "-1", "--format=%s%n%b", sha],
            check=False,
            capture_output=True,
            text=True,
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "", ""
    if out.returncode != 0:
        return "", ""
    text = out.stdout or ""
    first, _, rest = text.partition("\n")
    return first.strip(), rest


async def catch_up_from_deploy(session: AsyncSession) -> Release | None:
    """Если стенд уже на sha из deployed-test.json, а строки релиза ещё нет — записать.

    Нужен для первого выката этой задачи: установленный runner ещё старый и CLI не зовёт.
    Пока health не прошёл, runner не пишет deployed-*.json, поэтому откат номер не создаёт.
    """
    app_dir = Path(settings.deploy_test_app_dir)
    spool = Path(settings.deploy_spool_dir)
    deployed = _read_json(spool / "deployed-test.json") or {}
    sha = str(deployed.get("commit") or "").strip().lower()
    head = (_git_head(app_dir) or "").strip().lower()
    if not sha or not SHA_RE.match(sha) or not head:
        return None
    if not (head == sha or head.startswith(sha) or sha.startswith(head)):
        return None
    full = head if len(head) >= len(sha) else sha
    existing = await by_sha(session, full)
    if existing:
        return existing
    # sha в таблице может быть короче/длиннее — сверим префикс
    rows = (await session.scalars(select(Release))).all()
    for row in rows:
        if row.sha.startswith(full) or full.startswith(row.sha):
            return row
    subject = str(deployed.get("subject") or "")
    body = ""
    git_subject, git_body = read_commit_message(app_dir, full)
    if git_subject:
        subject = git_subject
        body = git_body
    try:
        row, _created = await record_success(session, sha=full[:40], subject=subject, body=body)
        return row
    except Exception:
        logger.exception("[releases] catch-up failed")
        await session.rollback()
        return None
