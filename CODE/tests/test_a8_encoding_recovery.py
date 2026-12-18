# START AI
"""A8. Кодировка и восстановление: cp1251, битые байты, NUL, maxFieldSize, многострочные поля, fileUnreadable."""

from __future__ import annotations

import tempfile
import unittest
from collections import Counter
from pathlib import Path

from tests.helpers import (
    base_rule,
    code_counts,
    column,
    find_issues,
    issues,
    read_jsonl,
    run_cli,
    summaries,
    validate_args,
    write_bytes,
    write_config,
    write_text,
)
from validator.checks import RunContext, ValidatorEngine
from validator.config import load_config
from validator.models import Limits
from validator.report import ReportWriter


class A8EncodingRecoveryTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self) -> None:
        self._td.cleanup()

    def _run(self, rule: dict, path: Path, name: str):
        config = write_config(self.tmp, {"r": rule}, name=f"{name}.json")
        report = self.tmp / f"{name}.jsonl"
        proc = run_cli(*validate_args(config, "r", [path], report))
        return proc, read_jsonl(report)

    def test_cp1251_valid(self) -> None:
        rule = base_rule(
            [
                column(
                    "name",
                    header=["Имя"],
                    required=True,
                    checks=[{"type": "enum", "values": ["Иван", "Мария"]}],
                )
            ],
            dialect={"encoding": "cp1251"},
        )
        data = write_bytes(self.tmp / "cp1251.csv", "Имя\nИван\nМария\n".encode("cp1251"))
        proc, records = self._run(rule, data, "cp1251")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(issues(records), [])
        self.assertEqual(code_counts(records).get("encodingReplacement", 0), 0)
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_checked"], 2)
        self.assertEqual(fs["warnings"], 0)

    def test_broken_bytes_one_encodingReplacement_and_continue(self) -> None:
        rule = base_rule(
            [
                column(
                    "code",
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$"}],
                )
            ]
        )
        data = write_bytes(
            self.tmp / "broken.csv", b"code\n1\n2\n3\xff\n4\n"
        )
        proc, records = self._run(rule, data, "broken")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        enc = find_issues(records, code="encodingReplacement")
        self.assertEqual(len(enc), 1)
        self.assertEqual(enc[0]["severity"], "warning")
        self.assertEqual(enc[0]["row"], 0)
        self.assertIsNone(enc[0]["column"])
        self.assertEqual(enc[0]["details"]["replacements"], 1)
        self.assertEqual(enc[0]["details"]["first_line"], 4)
        self.assertEqual(enc[0]["line"], 4)

        pm = find_issues(records, code="patternMismatch")
        self.assertEqual(len(pm), 1)
        self.assertEqual(pm[0]["row"], 3)
        self.assertEqual(pm[0]["line"], 4)
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_checked"], 4)
        self.assertEqual(fs["errors"], 1)
        self.assertEqual(fs["warnings"], 1)

    def test_nul_byte_removed_and_warned(self) -> None:
        rule = base_rule(
            [
                column(
                    "code",
                    required=True,
                    checks=[{"type": "regex", "pattern": "^ABC$"}],
                )
            ]
        )
        data = write_bytes(self.tmp / "nulbyte.csv", b"code\nAB\x00C\nXYZ\n")
        proc, records = self._run(rule, data, "nulbyte")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        nul = find_issues(records, code="nullByte")
        self.assertEqual(len(nul), 1)
        self.assertEqual(nul[0]["severity"], "warning")
        self.assertEqual(nul[0]["row"], 1)
        self.assertEqual(nul[0]["line"], 2)
        self.assertEqual(nul[0]["details"]["count"], 1)
        pm = find_issues(records, code="patternMismatch")
        self.assertEqual(len(pm), 1)
        self.assertEqual(pm[0]["row"], 2)
        self.assertEqual(pm[0]["value"], "XYZ")
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_checked"], 2)
        self.assertEqual(fs["warnings"], 1)

    def test_max_field_size_parse_error_and_continue(self) -> None:
        rule = base_rule(
            [
                column(
                    "code",
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$"}],
                )
            ],
            dialect={"maxFieldSize": 10},
        )
        data = write_bytes(
            self.tmp / "bigfield.csv",
            b"code\n12345\n" + b"X" * 50 + b"\n67890\noops\n",
        )
        proc, records = self._run(rule, data, "bigfield")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        pe = find_issues(records, code="parseError")
        self.assertEqual(len(pe), 1)
        self.assertEqual(pe[0]["row"], 2)
        self.assertEqual(pe[0]["line"], 3)
        self.assertIsNone(pe[0]["column"])
        self.assertEqual(pe[0]["details"]["reason"], "fieldTooLong")
        pm = find_issues(records, code="patternMismatch")
        self.assertEqual(len(pm), 1)
        self.assertEqual(pm[0]["row"], 4)
        self.assertEqual(pm[0]["line"], 5)
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_total"], 4)
        self.assertEqual(fs["records_checked"], 3)
        self.assertEqual(fs["errors"], 2)

    def test_multiline_quoted_field_line_numbers(self) -> None:
        rule = base_rule(
            [
                column(
                    "id",
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$"}],
                ),
                column("text", checks=[{"type": "string", "minLength": 1}]),
                column(
                    "num",
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$"}],
                ),
            ]
        )
        content = 'id;text;num\n1;"line1\nline2";BAD1\n2;"ok";BAD2\n'
        data = write_text(self.tmp / "multiline.csv", content)
        proc, records = self._run(rule, data, "multiline")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        pm = find_issues(records, code="patternMismatch")
        self.assertEqual([(e["row"], e["line"]) for e in pm], [(1, 2), (2, 4)])
        self.assertEqual([e["value"] for e in pm], ["BAD1", "BAD2"])
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_checked"], 2)

    def test_unreadable_file_engine_emits_fileUnreadable(self) -> None:
        config_path = write_config(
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
            name="unreadable.json",
        )
        rule = load_config(str(config_path)).get_rule("r")
        report = self.tmp / "unreadable.jsonl"
        writer = ReportWriter(
            str(report),
            "jsonl",
            Limits(),
            {"type": "meta", "rule": "r", "report_format": "jsonl"},
        )
        writer.open()
        context = RunContext()
        engine = ValidatorEngine(rule, writer, context)
        try:
            summary = engine.validate_file(str(self.tmp / "missing.csv"))
            self.assertEqual(summary.errors, 1)
            self.assertEqual(summary.status, "errors")
            writer.finish_run(0)
        finally:
            context.close()
        records = read_jsonl(report)
        err = find_issues(records, code="fileUnreadable")
        self.assertEqual(len(err), 1)
        self.assertEqual(err[0]["row"], 0)
        self.assertIsNone(err[0]["column"])
        self.assertEqual(err[0]["severity"], "error")


if __name__ == "__main__":
    unittest.main()
# END AI
