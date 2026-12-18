# START AI
"""A10. Безопасность и данные: синтетические demo.csv/demo1.csv, ожидаемые различия rules/rules2, .gitignore, отсутствие секретов и рабочих данных."""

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

        rules2_path = CODE_DIR / "config" / "rules2.json"
        rules2 = json.loads(rules2_path.read_text(encoding="utf-8"))
        rule2 = rules2["rules"]["bank_transactions"]

        # Ожидаемые различия демонстрационных правил:
        # rules.json — с заголовком и warning у loyaltyProgram;
        # rules2.json — без заголовка, позиционные index и error у loyaltyProgram.
        self.assertTrue(rule["dialect"]["hasHeader"])
        self.assertFalse(rule2["dialect"]["hasHeader"])
        self.assertEqual(rule["header"]["columnOrder"], "any")
        self.assertEqual(rule2["header"]["columnOrder"], "strict")
        self.assertTrue(rule["dialect"].get("skipEmptyRows", False))
        self.assertEqual(rule["dialect"].get("stopAtMarker"), "Итого к оплате")
        self.assertFalse(rule2["dialect"].get("skipEmptyRows", False))
        self.assertIsNone(rule2["dialect"].get("stopAtMarker"))
        self.assertTrue(all("index" in col for col in rule2["columns"]))
        loyalty_severity = {
            "rules.json": next(
                chk["severity"]
                for col in rule["columns"]
                if col["name"] == "loyaltyProgram"
                for chk in col["checks"]
                if chk["type"] == "enum"
            ),
            "rules2.json": next(
                chk["severity"]
                for col in rule2["columns"]
                if col["name"] == "loyaltyProgram"
                for chk in col["checks"]
                if chk["type"] == "enum"
            ),
        }
        self.assertEqual(
            loyalty_severity,
            {"rules.json": "warning", "rules2.json": "error"},
        )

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

        demo1 = CODE_DIR / "data" / "demo1.csv"
        self.assertTrue(demo1.exists())
        with open(demo1, "r", encoding="cp1251", newline="") as fh:
            demo1_rows = list(csv.reader(fh, delimiter=";"))
        self.assertEqual(len(demo1_rows), 100)
        self.assertEqual(demo1_rows[0], demo_header)
        self.assertEqual(len(demo1_rows[0]), 21)
        demo1_data = demo1_rows[1:97]
        self.assertEqual(len(demo1_data), 96)
        for row in demo1_data:
            self.assertEqual(len(row), 21)
        footer = demo1_rows[97:]
        self.assertEqual(len(footer), 3)
        self.assertTrue(all(not any(cell.strip() for cell in row) for row in footer[:2]))
        self.assertTrue(any(cell.strip().startswith("Итого к оплате") for cell in footer[2]))
        demo1_text = demo1.read_text(encoding="cp1251")
        for marker in ("Пример Трейд", "Тест-Маркет", "Тестоград", "ТестБонус"):
            self.assertIn(marker, demo1_text)

        work_data = ROOT_DIR / "data" / "test.csv"
        if work_data.exists():
            with open(work_data, "r", encoding="cp1251", newline="") as fh:
                work_rows = list(csv.reader(fh, delimiter=";"))
            self.assertEqual(work_rows[0], demo_header)
            published_texts = {
                "demo.csv": DEMO_CSV.read_text(encoding="utf-8-sig"),
                "demo1.csv": demo1_text,
            }
            for col_idx in (3, 4, 6, 8):
                values = {
                    row[col_idx].strip()
                    for row in work_rows[1:]
                    if col_idx < len(row) and row[col_idx].strip()
                }
                for name, text in published_texts.items():
                    for value in values:
                        self.assertNotIn(
                            value,
                            text,
                            f"Значение рабочей колонки {col_idx} попало в {name}",
                        )

    def test_gitignore_and_no_secrets_in_published_files(self) -> None:
        gitignore = (CODE_DIR / ".gitignore").read_text(encoding="utf-8")
        for pattern in ("data/test.csv", "reports/", "*.tmp", "__pycache__/"):
            self.assertIn(pattern, gitignore)
        self.assertFalse((CODE_DIR / "data" / "test.csv").exists())
        data_files = sorted(p.name for p in (CODE_DIR / "data").iterdir() if p.is_file())
        self.assertEqual(data_files, ["demo.csv", "demo1.csv"])

        for path in CODE_DIR.rglob("*"):
            if path.is_file() and (path.name == ".env" or path.name.startswith(".env.")):
                self.fail(f"Найден файл окружения: {path}")

        secret_re = re.compile(
            r"(?i)(api[_-]?key|secret|password|passwd)\s*[:=]\s*['\"][^'\"]+['\"]"
        )
        for path, encoding in (
            (DEMO_CSV, "utf-8-sig"),
            (CODE_DIR / "data" / "demo1.csv", "cp1251"),
        ):
            text = path.read_text(encoding=encoding)
            self.assertIsNone(secret_re.search(text), f"Секрет в {path.name}")
            self.assertNotIn("@", text, f"Символ @ в {path.name}")
        for config_path in (
            RULES_JSON,
            CODE_DIR / "config" / "rules2.json",
        ):
            config_text = config_path.read_text(encoding="utf-8-sig")
            self.assertIsNone(
                secret_re.search(config_text),
                f"Секрет в {config_path.name}",
            )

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
