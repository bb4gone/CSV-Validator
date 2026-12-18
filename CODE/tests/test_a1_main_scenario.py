# START AI
"""A1. Основной сценарий: полная обработка demo.csv, отчёт и краткая сводка в stdout."""

from __future__ import annotations

import csv
import json
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from tests.helpers import (
    CODE_DIR,
    DEMO_CSV,
    RULES_JSON,
    base_rule,
    column,
    error_codes,
    issues,
    read_jsonl,
    run_cli,
    summaries,
    validate_args,
    write_config,
    write_text,
)


EXPECTED_DEMO_CODES = Counter(
    {
        "invalidDate": 1,
        "formatMismatch": 1,
        "invalidTime": 1,
        "requiredMissing": 2,
        "patternMismatch": 2,
        "notInEnum": 1,
        "notNumeric": 1,
        "outOfRange": 1,
        "lengthOutOfRange": 1,
        "duplicateValue": 1,
        "rowWidth": 1,
        "compareFailed": 1,
        "unrecognizedDate": 1,
        "unrecognizedTime": 1,
        "unexpectedTrailingDelimiter": 1,
    }
)
EXPECTED_DEMO_SEVERITIES = Counter({"error": 16, "warning": 1})


class A1MainScenarioTest(unittest.TestCase):
    def test_a1_demo_jsonl_full_processing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "demo.jsonl"
            proc = run_cli(
                *validate_args(RULES_JSON, "bank_transactions", [DEMO_CSV], report)
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)
            self.assertTrue(report.exists())
            self.assertEqual(list(Path(td).iterdir()), [report])

            records = read_jsonl(report)
            self.assertEqual(records[0]["type"], "meta")
            meta = records[0]
            self.assertEqual(meta["rule"], "bank_transactions")
            self.assertEqual(meta["report_format"], "jsonl")
            self.assertEqual(meta["max_errors_detail"], 1000)
            self.assertEqual(meta["max_warnings_detail"], 1000)
            self.assertEqual(meta["tool_version"], "1.0.0")
            self.assertTrue(meta["run_id"])
            self.assertEqual(meta["inputs"], [os.path.normpath(str(DEMO_CSV))])

            errs = issues(records)
            self.assertEqual(len(errs), 17)
            self.assertEqual(Counter(error_codes(records)), EXPECTED_DEMO_CODES)
            self.assertEqual(Counter(e["severity"] for e in errs), EXPECTED_DEMO_SEVERITIES)
            self.assertEqual(
                [e["severity"] for e in errs if e["code"] == "notInEnum"],
                ["warning"],
            )
            required_fields = {
                "file",
                "row",
                "line",
                "column",
                "header",
                "column_index",
                "check",
                "code",
                "severity",
                "value",
                "expected",
                "message",
                "details",
            }
            for err in errs:
                self.assertTrue(required_fields.issubset(err.keys()))
                self.assertGreater(err["row"], 0)
                self.assertGreaterEqual(err["line"], 2)
                self.assertTrue(err["message"])

            file_summaries = summaries(records, "file")
            self.assertEqual(len(file_summaries), 1)
            fs = file_summaries[0]
            self.assertEqual(fs["file"], os.path.normpath(str(DEMO_CSV)))
            self.assertEqual(fs["status"], "errors")
            self.assertEqual(fs["records_total"], 21)
            self.assertEqual(fs["records_checked"], 21)
            self.assertEqual(fs["errors"], 16)
            self.assertEqual(fs["warnings"], 1)
            self.assertFalse(fs["truncated"])
            self.assertEqual(fs["errors_omitted"], 0)
            self.assertEqual(fs["by_code"], dict(EXPECTED_DEMO_CODES))
            self.assertGreater(fs["by_column"]["processingDate"], 0)
            self.assertIn("(file)", fs["by_column"])

            run_summaries = summaries(records, "run")
            self.assertEqual(len(run_summaries), 1)
            rs = run_summaries[0]
            self.assertEqual(rs["status"], "errors")
            self.assertEqual(rs["records_total"], 21)
            self.assertEqual(rs["errors"], 16)
            self.assertEqual(rs["warnings"], 1)
            self.assertEqual(records[-1], rs)

            self.assertIn("ошибок: 16", proc.stdout)
            self.assertIn("предупреждений: 1", proc.stdout)
            self.assertIn("Отчёт: " + str(report), proc.stdout)
            self.assertNotIn("patternMismatch", proc.stdout)
            self.assertNotIn("rowWidth", proc.stdout)

    def test_a1_report_formats_json_csv_txt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            json_report = tmp / "r.json"
            proc = run_cli(
                *validate_args(
                    RULES_JSON, "bank_transactions", [DEMO_CSV], json_report, "--report-format", "json"
                )
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)
            data = json.loads(json_report.read_text(encoding="utf-8"))
            self.assertEqual(set(data.keys()), {"meta", "errors", "summaries"})
            self.assertEqual(data["meta"]["report_format"], "json")
            self.assertEqual(len(data["errors"]), 17)
            self.assertEqual(
                Counter(e["severity"] for e in data["errors"]),
                EXPECTED_DEMO_SEVERITIES,
            )
            self.assertEqual(len(data["summaries"]), 2)
            self.assertEqual(data["summaries"][0]["scope"], "file")
            self.assertEqual(data["summaries"][0]["errors"], 16)
            self.assertEqual(data["summaries"][0]["warnings"], 1)
            self.assertEqual(data["summaries"][1]["scope"], "run")
            self.assertEqual(data["summaries"][1]["errors"], 16)
            self.assertEqual(data["summaries"][1]["warnings"], 1)

            csv_report = tmp / "r.csv"
            proc = run_cli(
                *validate_args(
                    RULES_JSON, "bank_transactions", [DEMO_CSV], csv_report, "--report-format", "csv"
                )
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)
            with open(csv_report, "r", encoding="utf-8", newline="") as fh:
                rows = list(csv.reader(fh))
            self.assertEqual(rows[0][0], "type")
            self.assertEqual(rows[0][-1], "details")
            type_counts = Counter(r[0] for r in rows[1:])
            self.assertEqual(type_counts["meta"], 1)
            self.assertEqual(type_counts["error"], 17)
            self.assertEqual(type_counts["summary"], 2)
            self.assertEqual(
                Counter(r[9] for r in rows[1:] if r[0] == "error"),
                EXPECTED_DEMO_SEVERITIES,
            )
            for row in rows[1:]:
                if row[0] == "error":
                    json.loads(row[-1])

            txt_report = tmp / "r.txt"
            proc = run_cli(
                *validate_args(
                    RULES_JSON, "bank_transactions", [DEMO_CSV], txt_report, "--report-format", "txt"
                )
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)
            text = txt_report.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("META "))
            self.assertEqual(text.count("[ERROR]"), 16)
            self.assertEqual(text.count("[WARNING]"), 1)
            self.assertIn("SUMMARY scope=file", text)
            self.assertIn("SUMMARY scope=run", text)

    def test_a1_clean_run_returns_zero_and_quiet(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            config = write_config(
                tmp,
                {
                    "simple": base_rule(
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
            data = write_text(tmp / "clean.csv", "code\n100\n200\n")
            report = tmp / "clean.jsonl"
            proc = run_cli(*validate_args(config, "simple", [data], report))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            records = read_jsonl(report)
            self.assertEqual(issues(records), [])
            fs = summaries(records, "file")[0]
            self.assertEqual(fs["status"], "ok")
            self.assertEqual(fs["records_checked"], 2)
            self.assertIn("ошибок: 0", proc.stdout)

            report2 = tmp / "quiet.jsonl"
            proc2 = run_cli(*validate_args(config, "simple", [data], report2, "--quiet"))
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertEqual(proc2.stdout.strip(), "Отчёт: " + str(report2))

    def test_a1_repo_demo_is_synthetic_structure(self) -> None:
        self.assertTrue(DEMO_CSV.exists())
        self.assertTrue(RULES_JSON.exists())
        with open(DEMO_CSV, "r", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh, delimiter=";"))
        self.assertEqual(len(rows[0]), 21)
        for row in rows[1:]:
            self.assertIn(len(row), (20, 21, 22))


if __name__ == "__main__":
    unittest.main()
# END AI
