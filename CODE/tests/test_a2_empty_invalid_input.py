# START AI
"""A2. Пустой и некорректный ввод: emptyFile, отсутствие заголовка, неверный разделитель, ошибки CLI/конфига."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import (
    base_rule,
    code_counts,
    column,
    error_codes,
    find_issues,
    issues,
    read_jsonl,
    run_cli,
    summaries,
    validate_args,
    write_config,
    write_text,
)


class A2EmptyInvalidInputTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.rule = base_rule(
            [
                column(
                    "code",
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$"}],
                )
            ]
        )

    def tearDown(self) -> None:
        self._td.cleanup()

    def _config(self) -> Path:
        return write_config(self.tmp, {"r": self.rule})

    def test_empty_file_produces_emptyFile(self) -> None:
        config = self._config()
        empty = write_text(self.tmp / "empty.csv", "")
        report = self.tmp / "empty.jsonl"
        proc = run_cli(*validate_args(config, "r", [empty], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        errs = issues(records)
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["code"], "emptyFile")
        self.assertEqual(errs[0]["row"], 0)
        self.assertIsNone(errs[0]["column"])
        self.assertEqual(errs[0]["severity"], "error")
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_total"], 0)
        self.assertEqual(fs["errors"], 1)

    def test_file_without_header_at_has_header_true(self) -> None:
        config = self._config()
        data = write_text(self.tmp / "noheader.csv", "100;x\n200;y\n")
        report = self.tmp / "noheader.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(len(find_issues(records, code="missingColumn")), 1)
        self.assertGreaterEqual(len(find_issues(records, code="unknownColumn")), 2)
        fs = summaries(records, "file")[0]
        # Первая строка данных принята за заголовок, оставшиеся строки проверены.
        self.assertEqual(fs["records_total"], 1)
        self.assertEqual(fs["records_checked"], 1)
        skipped = fs["skipped"]
        self.assertTrue(
            any(
                s["column"] == "code" and s["reason"] == "missingColumn"
                for s in skipped
            )
        )

    def test_wrong_delimiter_reports_header_and_continues(self) -> None:
        config = self._config()
        data = write_text(self.tmp / "wrong.csv", "code,other\n1,2\n3,4\n")
        report = self.tmp / "wrong.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(len(find_issues(records, code="missingColumn")), 1)
        self.assertEqual(len(find_issues(records, code="unknownColumn")), 1)
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_checked"], 2)

    def test_unknown_rule_exit_2_and_no_report(self) -> None:
        config = self._config()
        data = write_text(self.tmp / "a.csv", "code\n1\n")
        report = self.tmp / "nope.jsonl"
        proc = run_cli(*validate_args(config, "does_not_exist", [data], report))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("does_not_exist", proc.stderr)
        self.assertFalse(report.exists())
        self.assertEqual(proc.stdout, "")

    def test_missing_input_path_exit_2(self) -> None:
        config = self._config()
        report = self.tmp / "miss.jsonl"
        proc = run_cli(
            *validate_args(config, "r", [self.tmp / "no_such_file.csv"], report)
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("noInput", proc.stderr)
        self.assertFalse(report.exists())

    def test_empty_directory_exit_2(self) -> None:
        config = self._config()
        empty_dir = self.tmp / "empty_dir"
        empty_dir.mkdir()
        report = self.tmp / "dir.jsonl"
        proc = run_cli(*validate_args(config, "r", [empty_dir], report))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("noInput", proc.stderr)
        self.assertFalse(report.exists())

    def test_invalid_json_config_exit_2(self) -> None:
        bad = write_text(self.tmp / "broken.json", "{not a json")
        data = write_text(self.tmp / "a.csv", "code\n1\n")
        report = self.tmp / "broken.jsonl"
        proc = run_cli(*validate_args(bad, "r", [data], report))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("configInvalid", proc.stderr)
        self.assertFalse(report.exists())

    def test_uncompilable_regex_detected_on_check_config_and_validate(self) -> None:
        bad_rule = base_rule(
            [
                column(
                    "code",
                    checks=[{"type": "regex", "pattern": "("}],
                )
            ]
        )
        config = write_config(self.tmp, {"r": bad_rule}, name="badregex.json")
        data = write_text(self.tmp / "a.csv", "code\n1\n")
        report = self.tmp / "badregex.jsonl"
        proc_check = run_cli("check-config", "--config", config)
        self.assertEqual(proc_check.returncode, 2)
        self.assertIn("configInvalid", proc_check.stderr)
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("configInvalid", proc.stderr)
        self.assertFalse(report.exists())

    def test_check_config_and_list_rules_ok(self) -> None:
        config = self._config()
        proc_check = run_cli("check-config", "--config", config)
        self.assertEqual(proc_check.returncode, 0, proc_check.stderr)
        self.assertIn("корректна", proc_check.stdout)
        proc_list = run_cli("list-rules", "--config", config)
        self.assertEqual(proc_list.returncode, 0, proc_list.stderr)
        self.assertIn("r", proc_list.stdout)

    def test_missing_config_file_exit_2(self) -> None:
        data = write_text(self.tmp / "a.csv", "code\n1\n")
        report = self.tmp / "x.jsonl"
        proc = run_cli(
            *validate_args(self.tmp / "no_config.json", "r", [data], report)
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("configInvalid", proc.stderr)
        self.assertFalse(report.exists())

    def test_empty_file_without_header_mode(self) -> None:
        rule = base_rule(
            [column("code", index=0, required=True, checks=[{"type": "regex", "pattern": "^\\d+$"}])],
            dialect={"hasHeader": False},
        )
        config = write_config(self.tmp, {"r": rule}, name="nohead.json")
        empty = write_text(self.tmp / "empty2.csv", "")
        report = self.tmp / "empty2.jsonl"
        proc = run_cli(*validate_args(config, "r", [empty], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(code_counts(records)["emptyFile"], 1)


if __name__ == "__main__":
    unittest.main()
# END AI
