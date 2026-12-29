"""Парсинг subject для deploy-runner: та же функция, что зовёт runner через venv python."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

from app.services.releases import parse_commit

RUNNER = Path(__file__).resolve().parents[2] / "scripts" / "deploy-runner.sh"
SUBJECT = "Merge pull request #257 from Perspectivespace/cursor/owner-calc-guide-load-7639"
BODY = "Фикс `/owner-calc`: загрузка настроек экономики"


class DeploySubjectTest(unittest.TestCase):
    def test_runner_calls_parse_commit(self):
        text = RUNNER.read_text(encoding="utf-8")
        self.assertIn("parse_commit", text)
        self.assertIn("from app.services.releases import parse_commit", text)
        self.assertNotIn("обновлён до ${J_TO:0:7}: $J_SUBJECT", text)
        self.assertIn("уже актуален", text)
        self.assertNotIn("TON Nexus · $TARGET", text)

    def test_fallback_python_in_runner_hides_repo(self):
        snippet = r"""
import re,sys
s=sys.argv[1]; b=sys.argv[2] if len(sys.argv)>2 else ""
s=re.sub(r"\s+from\s+\S+/\S+","",s)
m=re.search(r"#(\d+)", s)
title=""
for line in b.splitlines():
    if line.strip():
        title=line.strip(); break
title=re.sub(r"\s+from\s+\S+/\S+","", title)
if m and title:
    print("#%s %s" % (m.group(1), title))
elif m:
    print("#%s обновление" % m.group(1))
else:
    print(s.strip() or "обновление")
"""
        out = subprocess.check_output(["python3", "-c", snippet, SUBJECT, BODY], text=True).strip()
        self.assertEqual(out, "#257 Фикс `/owner-calc`: загрузка настроек экономики")
        self.assertNotIn("Perspectivespace", out)
        parsed = parse_commit(SUBJECT, BODY)
        self.assertEqual(parsed["label"], out)
