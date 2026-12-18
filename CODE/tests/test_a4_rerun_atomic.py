# START AI
"""A4. Повторный запуск, детерминизм, атомарная замена и исключение отчёта из входов."""

from __future__ import annotations

import copy
import hashlib
import os
import tempfile
import unittest
from pathlib import Path

from tests.helpers import (
    DEMO_CSV,
    RULES_JSON,
    base_rule,
    column,
    issues,
    read_jsonl,
    run_cli,
    summaries,
    validate_args,
    write_config,
    write_text,
)
from validator.models import Limits, make_issue
from validator.report import ReportWriteError, ReportWriter


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _strip_elapsed(records: list[dict]) -> list[dict]:
    result = copy.deepcopy(records)
    for rec in result:
        if rec.get("type") == "summary":
            rec.pop("elapsed_ms", None)
    return result


class A4RerunAtomicTest(unittest.TestCase):
    def test_rerun_produces_identical_report_and_keeps_input(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            report = tmp / "demo.jsonl"
            before_hash = _sha256(DEMO_CSV)
            args = validate_args(RULES_JSON, "bank_transactions", [DEMO_CSV], report)

            proc1 = run_cli(*args)
            self.assertEqual(proc1.returncode, 1, proc1.stderr)
            first = read_jsonl(report)

            write_text(report, "SENTINEL")
            proc2 = run_cli(*args)
            self.assertEqual(proc2.returncode, 1, proc2.stderr)
            second = read_jsonl(report)

            self.assertEqual(_strip_elapsed(first), _strip_elapsed(second))
            self.assertEqual(first[0]["run_id"], second[0]["run_id"])
            self.assertEqual(len(issues(first)), len(issues(second)))
            self.assertEqual(_sha256(DEMO_CSV), before_hash)
            self.assertEqual([p.name for p in tmp.iterdir()], [report.name])

    def test_report_inside_input_dir_is_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            config = write_config(
                tmp,
                {"r": base_rule([column("code", required=True, checks=[{"type": "regex", "pattern": "^\\d+$"}])])},
            )
            in_dir = tmp / "data"
            a = write_text(in_dir / "a.csv", "code\n1\n")
            b = write_text(in_dir / "b.csv", "code\n2\n")
            report = in_dir / "report.csv"
            write_text(report, "NOT A CSV\n")
            proc = run_cli(*validate_args(config, "r", [in_dir], report))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            records = read_jsonl(report)
            meta = records[0]
            expected_inputs = sorted(
                [os.path.normpath(str(a)), os.path.normpath(str(b))],
                key=lambda p: os.path.normcase(os.path.abspath(p)),
            )
            self.assertEqual(meta["inputs"], expected_inputs)
            self.assertEqual(len(summaries(records, "file")), 2)
            leftovers = [
                p.name
                for p in in_dir.iterdir()
                if p.name.startswith(".report.csv.") and p.name.endswith(".tmp")
            ]
            self.assertEqual(leftovers, [])

    def test_report_replacement_failure_removes_tmp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            target_dir = tmp / "target.jsonl"
            target_dir.mkdir()
            writer = ReportWriter(str(target_dir), "jsonl", Limits(), {"type": "meta"})
            writer.open()
            writer.start_file("f.csv")
            writer.add_issue(
                make_issue("f.csv", row=0, line=0, check="reader", code="emptyFile", severity="error")
            )
            writer.end_file(1)
            with self.assertRaises(ReportWriteError):
                writer.finish_run(1)
            self.assertTrue(target_dir.is_dir())
            self.assertEqual(list(target_dir.iterdir()), [])
            leftovers = [p for p in tmp.iterdir() if p != target_dir]
            self.assertEqual(leftovers, [])

    def test_report_abort_removes_tmp_and_not_target(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            target = tmp / "aborted.jsonl"
            writer = ReportWriter(str(target), "jsonl", Limits(), {"type": "meta"})
            writer.open()
            writer.start_file("f.csv")
            writer.abort()
            self.assertFalse(target.exists())
            self.assertEqual(list(tmp.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
# END AI
