# START AI
"""A3. Допустимые границы: разделитель, decimal, auto-даты, explicit-формат, unique, пустая колонка, объём."""

from __future__ import annotations

import os
import tempfile
import time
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
    write_config,
    write_text,
)


class A3BoundariesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_trailing_delimiter_true_and_false(self) -> None:
        columns = [column("a"), column("b"), column("c")]
        data = write_text(self.tmp / "trail.csv", "a;b;c\nx;y;z;\np;q;r\n")
        for allow in (False, True):
            rule = base_rule(
                columns, header={"allowTrailingDelimiter": allow}
            )
            config = write_config(self.tmp, {"r": rule}, name=f"trail_{allow}.json")
            report = self.tmp / f"trail_{allow}.jsonl"
            proc = run_cli(*validate_args(config, "r", [data], report))
            records = read_jsonl(report)
            if allow:
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(issues(records), [])
            else:
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual(code_counts(records), Counter({"unexpectedTrailingDelimiter": 1}))
                err = issues(records)[0]
                self.assertEqual(err["row"], 1)
                self.assertEqual(err["column"], None)
                self.assertEqual(err["details"]["expected"], 3)
                self.assertEqual(err["details"]["actual"], 4)
            fs = summaries(records, "file")[0]
            self.assertEqual(fs["records_checked"], 2)

    def test_decimal_negative_comma_and_bounds(self) -> None:
        rule = base_rule(
            [
                column(
                    "amount",
                    required=True,
                    checks=[
                        {
                            "type": "decimal",
                            "decimalSeparator": ",",
                            "allowSign": True,
                            "min": -100,
                            "max": 100,
                        }
                    ],
                )
            ]
        )
        config = write_config(self.tmp, {"r": rule})
        data = write_text(
            self.tmp / "money.csv",
            "amount\n-12,5\n12,5\n0\nabc\n101,0\n-100,01\n",
        )
        report = self.tmp / "money.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(
            code_counts(records), Counter({"notNumeric": 1, "outOfRange": 2})
        )
        self.assertEqual(find_issues(records, code="notNumeric")[0]["value"], "abc")
        self.assertEqual(
            sorted(e["value"] for e in find_issues(records, code="outOfRange")),
            ["-100,01", "101,0"],
        )
        self.assertEqual(summaries(records, "file")[0]["records_checked"], 6)

    def test_decimal_sign_disallowed(self) -> None:
        rule = base_rule(
            [
                column(
                    "rate",
                    checks=[
                        {
                            "type": "decimal",
                            "decimalSeparator": ".",
                            "allowSign": False,
                            "min": 0,
                        }
                    ],
                )
            ]
        )
        config = write_config(self.tmp, {"r": rule})
        data = write_text(self.tmp / "rate.csv", "rate\n-1.5\n2.5\n")
        report = self.tmp / "rate.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(code_counts(records), Counter({"notNumeric": 1}))
        self.assertEqual(find_issues(records, code="notNumeric")[0]["row"], 1)

    def test_format_auto_date_time_datetime(self) -> None:
        rule = base_rule(
            [
                column(
                    "d",
                    checks=[
                        {
                            "type": "date",
                            "format": "auto",
                            "candidates": ["dd.mm.yyyy", "yyyy-mm-dd"],
                        }
                    ],
                ),
                column(
                    "t",
                    checks=[
                        {
                            "type": "time",
                            "format": "auto",
                            "candidates": ["HH:mm:ss", "HH:mm"],
                        }
                    ],
                ),
                column("dt", checks=[{"type": "datetime", "format": "auto"}]),
            ]
        )
        config = write_config(self.tmp, {"r": rule})
        data = write_text(
            self.tmp / "dates.csv",
            "d;t;dt\n"
            "31.02.2026;25:00:00;31.02.2026 10:00:00\n"
            "2026-02-03;12:30;2026-02-03 12:30:00\n"
            "03.02.2026;12:30:00;2026-02-03 12:30:00\n"
            "04.02.2026;not-time;bad-datetime\n"
            "2026-13-01;99:99;2026-13-01 10:00:00\n"
            "2026-02-03;12:30;2026-02-03T12:30:00\n",
        )
        report = self.tmp / "dates.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(
            code_counts(records),
            Counter(
                {
                    "invalidDate": 4,
                    "formatMismatch": 4,
                    "invalidTime": 2,
                    "unrecognizedDate": 1,
                    "unrecognizedTime": 1,
                }
            ),
        )
        # Первое невалидное значение не фиксирует эталон: эталон d установлен строкой 2.
        mism = find_issues(records, code="formatMismatch", column="d")
        self.assertEqual(len(mism), 2)
        self.assertEqual(mism[0]["expected"], "yyyy-mm-dd")
        self.assertEqual(mism[0]["details"]["format_source_row"], 2)
        self.assertEqual(mism[0]["details"]["format_source_value"], "2026-02-03")
        self.assertEqual(mism[0]["row"], 3)
        t_mism = find_issues(records, code="formatMismatch", column="t")[0]
        self.assertEqual(t_mism["expected"], "HH:mm")
        dt_mism = find_issues(records, code="formatMismatch", column="dt")[0]
        self.assertEqual(dt_mism["expected"], "yyyy-mm-dd HH:mm:ss")
        self.assertEqual(dt_mism["row"], 6)
        self.assertEqual(summaries(records, "file")[0]["records_checked"], 6)

    def test_explicit_date_format(self) -> None:
        rule = base_rule(
            [
                column(
                    "d",
                    checks=[{"type": "date", "format": "dd.MM.yyyy"}],
                )
            ]
        )
        config = write_config(self.tmp, {"r": rule})
        data = write_text(self.tmp / "explicit.csv", "d\n01.02.2026\n2026-02-03\n31.02.2026\n")
        report = self.tmp / "explicit.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(code_counts(records), Counter({"formatMismatch": 1, "invalidDate": 1}))
        fm = find_issues(records, code="formatMismatch")[0]
        self.assertEqual(fm["expected"], "dd.MM.yyyy")
        self.assertEqual(fm["row"], 2)

    def test_unique_sqlite_and_memory(self) -> None:
        data = write_text(
            self.tmp / "uniq.csv",
            "rrn\n111111111111\n222222222222\n111111111111\n111111111111\n",
        )
        for backend in ("sqlite", "memory"):
            rule = base_rule(
                [
                    column(
                        "rrn",
                        checks=[
                            {"type": "regex", "pattern": "^\\d{12}$"},
                            {"type": "unique", "scope": "file", "backend": backend},
                        ],
                    )
                ]
            )
            config = write_config(self.tmp, {"r": rule}, name=f"uniq_{backend}.json")
            report = self.tmp / f"uniq_{backend}.jsonl"
            proc = run_cli(*validate_args(config, "r", [data], report))
            self.assertEqual(proc.returncode, 1, proc.stderr)
            records = read_jsonl(report)
            dups = find_issues(records, code="duplicateValue")
            self.assertEqual(len(dups), 2, backend)
            self.assertEqual([d["row"] for d in dups], [3, 4])
            self.assertEqual(dups[0]["details"]["first_row"], 1)
            self.assertEqual(len(issues(records)), 2)

    def test_empty_auto_column_warning(self) -> None:
        rule = base_rule(
            [
                column(
                    "d",
                    checks=[{"type": "date", "format": "auto", "candidates": ["dd.mm.yyyy"]}],
                ),
                column("x"),
            ]
        )
        config = write_config(self.tmp, {"r": rule})
        data = write_text(self.tmp / "emptycol.csv", "d;x\n;a\n;b\n")
        report = self.tmp / "emptycol.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        records = read_jsonl(report)
        warning_records = issues(records)
        self.assertEqual(len(warning_records), 1)
        self.assertEqual(warning_records[0]["code"], "emptyColumn")
        self.assertEqual(warning_records[0]["severity"], "warning")
        self.assertEqual(warning_records[0]["column"], "d")
        self.assertEqual([e for e in warning_records if e["severity"] == "error"], [])
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["errors"], 0)
        self.assertEqual(fs["warnings"], 1)
        self.assertEqual(fs["status"], "warnings")
        self.assertEqual(fs["by_code"], {"emptyColumn": 1})
        self.assertEqual(fs["by_column"], {"d": 1})
        self.assertTrue(fs["skipped"] == [])

    def test_integer_and_number_bounds(self) -> None:
        rule = base_rule(
            [
                column("i", checks=[{"type": "integer", "min": 0, "max": 10}]),
                column("n", checks=[{"type": "number", "min": 0, "max": 10.5}]),
            ]
        )
        config = write_config(self.tmp, {"r": rule})
        data = write_text(
            self.tmp / "num.csv", "i;n\n5;5.5\n11;11\nabc;x\n-1;10.5\n"
        )
        report = self.tmp / "num.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(
            code_counts(records), Counter({"outOfRange": 3, "notNumeric": 2})
        )
        out_row2 = [e for e in find_issues(records, code="outOfRange") if e["row"] == 2]
        self.assertEqual({e["column"] for e in out_row2}, {"i", "n"})
        self.assertEqual(out_row2[0]["expected"], {"min": "0", "max": "10"})
        self.assertEqual(summaries(records, "file")[0]["records_checked"], 4)

    def test_allow_empty_false_emits_required_missing(self) -> None:
        rule = base_rule(
            [
                column("code", required=True, checks=[{"type": "regex", "pattern": "^\\d+$"}]),
                column("note", allow_empty=False, checks=[{"type": "string", "maxLength": 10}]),
            ]
        )
        config = write_config(self.tmp, {"r": rule})
        data = write_text(self.tmp / "allowempty.csv", "code;note\n1;ok\n2;\n")
        report = self.tmp / "allowempty.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(code_counts(records), Counter({"requiredMissing": 1}))
        err = issues(records)[0]
        self.assertEqual(err["column"], "note")
        self.assertEqual(err["check"], "allowEmpty")
        self.assertEqual(err["row"], 2)

    def test_report_value_truncated_and_escaped(self) -> None:
        rule = base_rule([column("text", checks=[{"type": "regex", "pattern": "^OK$"}])])
        config = write_config(self.tmp, {"r": rule})
        long_value = "A" * 300
        data = write_text(
            self.tmp / "escape.csv", 'text\n"line1\nline2"\n' + long_value + "\n"
        )
        report = self.tmp / "escape.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        errs = issues(records)
        self.assertEqual(len(errs), 2)
        self.assertEqual(errs[0]["value"], "line1\\nline2")
        self.assertEqual(len(errs[0]["value"]), len("line1\\nline2"))
        self.assertEqual(errs[1]["value"], "A" * 200)
        self.assertEqual(len(errs[1]["value"]), 200)
        self.assertEqual([(e["row"], e["line"]) for e in errs], [(1, 2), (2, 4)])

    def test_small_volume_smoke(self) -> None:
        rows = 5000
        rule = base_rule(
            [
                column(
                    "id",
                    required=True,
                    checks=[
                        {"type": "regex", "pattern": "^\\d+$"},
                        {"type": "unique", "scope": "file", "backend": "sqlite"},
                    ],
                ),
                column(
                    "d",
                    checks=[{"type": "date", "format": "auto", "candidates": ["dd.mm.yyyy"]}],
                ),
                column(
                    "amount",
                    checks=[{"type": "decimal", "decimalSeparator": ",", "min": -100000, "max": 100000}],
                ),
            ]
        )
        config = write_config(self.tmp, {"r": rule})
        path = self.tmp / "smoke.csv"
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("id;d;amount\n")
            for i in range(rows):
                fh.write(f"{i + 1};01.02.2026;{i % 1000},50\n")
        report = self.tmp / "smoke.jsonl"
        started = time.perf_counter()
        proc = run_cli(*validate_args(config, "r", [path], report), timeout=60)
        duration = time.perf_counter() - started
        self.assertEqual(proc.returncode, 0, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(issues(records), [])
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_total"], rows)
        self.assertEqual(fs["records_checked"], rows)
        self.assertLess(duration, 30.0)

    @unittest.skipUnless(
        os.environ.get("KVDO5_PERF") == "1",
        "объёмный сценарий ~100 МБ запускается вручную: KVDO5_PERF=1",
    )
    def test_large_file_100mb_performance_optional(self) -> None:
        target_bytes = 100 * 1024 * 1024
        rule = base_rule(
            [
                column(
                    "id",
                    required=True,
                    checks=[
                        {"type": "regex", "pattern": "^\\d+$"},
                        {"type": "unique", "scope": "file", "backend": "sqlite"},
                    ],
                ),
                column(
                    "d",
                    checks=[{"type": "date", "format": "auto", "candidates": ["dd.mm.yyyy"]}],
                ),
                column(
                    "amount",
                    checks=[{"type": "decimal", "decimalSeparator": ",", "min": -100000, "max": 100000}],
                ),
                column("text", checks=[{"type": "string", "maxLength": 80}]),
            ]
        )
        config = write_config(self.tmp, {"r": rule})
        path = self.tmp / "large.csv"
        filler = "X" * 60
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write("id;d;amount;text\n")
            size = 0
            i = 0
            while size < target_bytes:
                i += 1
                line = f"{i};01.02.2026;{i % 1000},50;{filler}\n"
                fh.write(line)
                size += len(line)
        report = self.tmp / "large.jsonl"
        started = time.perf_counter()
        proc = run_cli(*validate_args(config, "r", [path], report), timeout=300)
        duration = time.perf_counter() - started
        self.assertEqual(proc.returncode, 0, proc.stderr)
        records = read_jsonl(report)
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_total"], i)
        self.assertEqual(fs["records_checked"], i)
        self.assertEqual(fs["errors"], 0)
        self.assertLessEqual(duration, 60.0)
        if os.name != "nt":
            import resource

            max_rss_kb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
            self.assertLessEqual(max_rss_kb, 200 * 1024)


if __name__ == "__main__":
    unittest.main()
# END AI
