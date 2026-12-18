# START AI
"""A5. Высокий процент ошибок и лимиты деталей (maxErrorsDetail / maxWarningsDetail)."""

from __future__ import annotations

import tempfile
import unittest
from collections import Counter
from pathlib import Path

from tests.helpers import (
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


class A5HighErrorRateLimitsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self) -> None:
        self._td.cleanup()

    def _build(self, limits: dict[str, int] | None) -> tuple[Path, Path]:
        rule = base_rule(
            [
                column(
                    "code",
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$", "severity": "error"}],
                ),
                column(
                    "warn",
                    checks=[{"type": "enum", "values": ["OK"], "severity": "warning"}],
                ),
            ]
        )
        config = write_config(self.tmp, {"r": rule}, limits=limits, name="limits.json")
        path = self.tmp / "half.csv"
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("code;warn\n")
            for i in range(200):
                code = str(i) if i % 2 == 0 else f"X{i}"
                fh.write(f"{code};BAD\n")
        return config, path

    def test_limits_truncate_details_but_keep_full_counters(self) -> None:
        config, path = self._build({"maxErrorsDetail": 10, "maxWarningsDetail": 5})
        report = self.tmp / "limited.jsonl"
        proc = run_cli(*validate_args(config, "r", [path], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        errs = issues(records)
        error_details = [e for e in errs if e["severity"] == "error"]
        warning_details = [e for e in errs if e["severity"] == "warning"]
        self.assertEqual(len(error_details), 10)
        self.assertEqual(len(warning_details), 5)
        self.assertEqual(Counter(e["code"] for e in error_details), Counter({"patternMismatch": 10}))
        self.assertEqual(Counter(e["code"] for e in warning_details), Counter({"notInEnum": 5}))

        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_total"], 200)
        self.assertEqual(fs["records_checked"], 200)
        self.assertEqual(fs["errors"], 100)
        self.assertEqual(fs["warnings"], 200)
        self.assertTrue(fs["truncated"])
        self.assertEqual(fs["errors_omitted"], 90)
        self.assertEqual(fs["warnings_omitted"], 195)
        self.assertEqual(
            fs["by_code"], {"patternMismatch": 100, "notInEnum": 200}
        )
        self.assertEqual(fs["by_column"], {"code": 100, "warn": 200})
        self.assertEqual(fs["status"], "errors")

        rs = summaries(records, "run")[0]
        self.assertEqual(rs["errors"], 100)
        self.assertEqual(rs["warnings"], 200)
        self.assertEqual(rs["errors_omitted"], 90)
        self.assertEqual(rs["warnings_omitted"], 195)
        self.assertTrue(rs["truncated"])
        self.assertEqual(rs["by_code"], {"patternMismatch": 100, "notInEnum": 200})
        self.assertEqual(rs["by_column"], {"code": 100, "warn": 200})
        self.assertEqual(rs["by_column"], {"code": 100, "warn": 200})
        self.assertIn("ошибок_скрыто=90", proc.stdout)
        self.assertIn("предупреждений_скрыто=195", proc.stdout)

    def test_cli_override_zero_means_no_limit(self) -> None:
        config, path = self._build({"maxErrorsDetail": 10, "maxWarningsDetail": 5})
        report = self.tmp / "all.jsonl"
        proc = run_cli(
            *validate_args(
                config,
                "r",
                [path],
                report,
                "--max-errors-detail",
                "0",
                "--max-warnings-detail",
                "0",
            )
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        errs = issues(records)
        self.assertEqual(len([e for e in errs if e["severity"] == "error"]), 100)
        self.assertEqual(len([e for e in errs if e["severity"] == "warning"]), 200)
        fs = summaries(records, "file")[0]
        self.assertFalse(fs["truncated"])
        self.assertEqual(fs["errors_omitted"], 0)
        self.assertEqual(fs["warnings_omitted"], 0)
        self.assertEqual(fs["errors"], 100)
        self.assertEqual(fs["warnings"], 200)
        meta = records[0]
        self.assertEqual(meta["max_errors_detail"], 0)
        self.assertEqual(meta["max_warnings_detail"], 0)

    def test_config_limits_zero_means_no_limit(self) -> None:
        config, path = self._build({"maxErrorsDetail": 0, "maxWarningsDetail": 0})
        report = self.tmp / "allcfg.jsonl"
        proc = run_cli(*validate_args(config, "r", [path], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(len([e for e in issues(records) if e["severity"] == "error"]), 100)
        self.assertEqual(len([e for e in issues(records) if e["severity"] == "warning"]), 200)
        fs = summaries(records, "file")[0]
        self.assertFalse(fs["truncated"])
        self.assertEqual(fs["errors_omitted"], 0)

    def test_warnings_only_exit_zero(self) -> None:
        rule = base_rule(
            [column("warn", checks=[{"type": "enum", "values": ["OK"], "severity": "warning"}])]
        )
        config = write_config(self.tmp, {"r": rule}, name="warnonly.json")
        path = write_text(self.tmp / "warnonly.csv", "warn\nBAD\nBAD\nBAD\n")
        report = self.tmp / "warnonly.jsonl"
        proc = run_cli(*validate_args(config, "r", [path], report))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(len(issues(records)), 3)
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["status"], "warnings")
        self.assertEqual(fs["warnings"], 3)
        self.assertEqual(fs["errors"], 0)
        self.assertEqual(fs["by_code"], {"notInEnum": 3})
        rs = summaries(records, "run")[0]
        self.assertEqual(rs["status"], "warnings")


if __name__ == "__main__":
    unittest.main()
# END AI
