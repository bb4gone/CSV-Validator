# START AI
"""A10. Безопасность и данные: синтетический demo.csv, .gitignore, отсутствие секретов и рабочих данных."""

from __future__ import annotations

import csv
import json
import re
import subprocess
import unittest
from pathlib import Path

from tests.helpers import CODE_DIR, DEMO_CSV, ROOT_DIR, RULES_JSON


class A10SecurityDataTest(unittest.TestCase):
    def test_demo_and_config_synthetic_structure(self) -> None:
        config = json.loads(RULES_JSON.read_text(encoding="utf-8"))
        rule = config["rules"]["bank_transactions"]
        self.assertEqual(len(rule["columns"]), 21)

        with open(DEMO_CSV, "r", encoding="utf-8-sig", newline="") as fh:
            demo_rows = list(csv.reader(fh, delimiter=";"))
        demo_header = demo_rows[0]
        self.assertEqual(len(demo_header), 21)
        self.assertEqual(len(set(demo_header)), 21)
        self.assertEqual(len(demo_rows), 22)
        for row in demo_rows[1:]:
            self.assertIn(len(row), (20, 21, 22))
        # Демо-файл содержит типовые ошибочные строки, а не только идеальные данные.
        self.assertEqual(sum(1 for row in demo_rows[1:] if len(row) == 20), 1)
        self.assertEqual(sum(1 for row in demo_rows[1:] if len(row) == 22), 1)

        work_data = ROOT_DIR / "data" / "test.csv"
        if not work_data.exists():
            self.skipTest("Рабочие данные отсутствуют локально — сверка значений не требуется")
        with open(work_data, "r", encoding="cp1251", newline="") as fh:
            work_rows = list(csv.reader(fh, delimiter=";"))
        self.assertEqual(work_rows[0], demo_header)
        demo_text = DEMO_CSV.read_text(encoding="utf-8-sig")
        for col_idx in (3, 4, 6, 8):
            values = {
                row[col_idx].strip()
                for row in work_rows[1:]
                if col_idx < len(row) and row[col_idx].strip()
            }
            for value in values:
                self.assertNotIn(value, demo_text, f"Значение рабочей колонки {col_idx} попало в demo.csv")

    def test_gitignore_and_no_secrets_in_published_files(self) -> None:
        gitignore = (CODE_DIR / ".gitignore").read_text(encoding="utf-8")
        for pattern in ("data/test.csv", "reports/", "*.tmp", "__pycache__/"):
            self.assertIn(pattern, gitignore)
        self.assertFalse((CODE_DIR / "data" / "test.csv").exists())
        data_files = sorted(p.name for p in (CODE_DIR / "data").iterdir() if p.is_file())
        self.assertEqual(data_files, ["demo.csv"])

        for path in CODE_DIR.rglob("*"):
            if path.is_file() and (path.name == ".env" or path.name.startswith(".env.")):
                self.fail(f"Найден файл окружения: {path}")

        secret_re = re.compile(
            r"(?i)(api[_-]?key|secret|password|passwd)\s*[:=]\s*['\"][^'\"]+['\"]"
        )
        demo_text = DEMO_CSV.read_text(encoding="utf-8-sig")
        self.assertIsNone(secret_re.search(demo_text))
        self.assertNotIn("@", demo_text)
        config_text = RULES_JSON.read_text(encoding="utf-8-sig")
        self.assertIsNone(secret_re.search(config_text))

    def test_git_history_has_no_work_data(self) -> None:
        try:
            proc = subprocess.run(
                ["git", "-C", str(CODE_DIR), "rev-parse", "--is-inside-work-tree"],
                capture_output=True,
                text=True,
            )
        except FileNotFoundError:
            self.skipTest("git недоступен")
        if proc.returncode != 0 or proc.stdout.strip() != "true":
            self.skipTest(
                "Git-репозиторий ещё не инициализирован — ручная проверка истории перед публикацией"
            )
        for args in (
            ["ls-files"],
            ["log", "--all", "--name-only", "--pretty=format:"],
        ):
            out = subprocess.run(
                ["git", "-C", str(CODE_DIR), *args],
                capture_output=True,
                text=True,
            ).stdout.replace("\\", "/")
            self.assertNotIn("data/test.csv", out)


if __name__ == "__main__":
    unittest.main()
# END AI
