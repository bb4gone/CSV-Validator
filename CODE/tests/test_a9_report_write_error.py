# START AI
"""A9. Ошибка записи отчёта: недоступный каталог/цель, код 2, tmp удалён, вход не тронут."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from tests.helpers import (
    base_rule,
    column,
    run_cli,
    validate_args,
    write_config,
    write_text,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class A9ReportWriteErrorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.config = write_config(
            self.tmp,
            {
                "r": base_rule(
                    [
                        column(
                            "code",
                            required=True,
                            checks=[{"type": "regex", "pattern": "^\\d+$"}],
                        )
                    ]
                )
            },
        )
        self.data = write_text(self.tmp / "in.csv", "code\n1\n2\n")
        self.data_hash = _sha256(self.data)

    def tearDown(self) -> None:
        self._td.cleanup()

    def _tmp_files(self) -> list[Path]:
        return [
            p
            for p in self.tmp.rglob("*")
            if p.is_file() and p.name.startswith(".") and p.name.endswith(".tmp")
        ]

    def test_report_parent_blocked_by_file(self) -> None:
        blocker = write_text(self.tmp / "blocker", "not a directory")
        report = blocker / "report.jsonl"
        proc = run_cli(*validate_args(self.config, "r", [self.data], report))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("reportWriteError", proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertTrue(blocker.is_file())
        self.assertFalse(report.exists())
        self.assertEqual(self._tmp_files(), [])
        self.assertEqual(_sha256(self.data), self.data_hash)

    def test_report_target_is_directory_removes_tmp(self) -> None:
        target_dir = self.tmp / "target.jsonl"
        target_dir.mkdir()
        proc = run_cli(*validate_args(self.config, "r", [self.data], target_dir))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("reportWriteError", proc.stderr)
        self.assertTrue(target_dir.is_dir())
        self.assertEqual(list(target_dir.iterdir()), [])
        self.assertEqual(self._tmp_files(), [])
        self.assertEqual(_sha256(self.data), self.data_hash)
        remaining = sorted(p.name for p in self.tmp.iterdir())
        self.assertEqual(remaining, ["in.csv", "rules.json", "target.jsonl"])


if __name__ == "__main__":
    unittest.main()
# END AI
