"""CLI: записать успешный релиз после health-check деплоя.

Запуск из каталога backend:
  python -m app.record_release --sha SHA --subject SUBJECT [--body BODY]

Печатает одну JSON-строку: number, date, label, created.
Тот же sha повторно номер не увеличивает.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from app.db.session import SessionLocal
from app.services import releases as rel


async def _run(sha: str, subject: str, body: str) -> dict:
    async with SessionLocal() as session:
        row, created = await rel.record_success(session, sha=sha, subject=subject, body=body)
        view = rel.deployer_view(row)
        view["created"] = created
        return view


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Record a successful Neon Nexus release")
    p.add_argument("--sha", required=True)
    p.add_argument("--subject", default="")
    p.add_argument("--body", default="")
    args = p.parse_args(argv)
    try:
        data = asyncio.run(_run(args.sha, args.subject, args.body))
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(data, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
