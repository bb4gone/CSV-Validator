# START AI
"""A7. Заголовок, алиасы, порядок колонок, дубликаты, requiredIf / compare / compareDates / rowWidth."""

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
    write_config,
    write_text,
)


class A7HeaderAliasesRowChecksTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self) -> None:
        self._td.cleanup()

    def _run(self, rule: dict, content: str, name: str):
        config = write_config(self.tmp, {"r": rule}, name=f"{name}.json")
        data = write_text(self.tmp / f"{name}.csv", content)
        report = self.tmp / f"{name}.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        return proc, read_jsonl(report)

    def test_column_order_any_and_strict(self) -> None:
        columns = [
            column("a", header=["A"], checks=[{"type": "regex", "pattern": "^\\d+$"}]),
            column("b", header=["B"], checks=[{"type": "regex", "pattern": "^\\d+$"}]),
            column("c", header=["C"], checks=[{"type": "regex", "pattern": "^\\d+$"}]),
        ]
        rule_any = base_rule(columns, header={"columnOrder": "any"})
        proc, records = self._run(rule_any, "B;A\n2;1\n", "any")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(issues(records), [])

        rule_strict = base_rule(columns, header={"columnOrder": "strict"})
        proc, records = self._run(rule_strict, "B;A\n2;1\n", "strict_bad")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        mism = find_issues(records, code="columnOrderMismatch")
        self.assertEqual(len(mism), 1)
        self.assertEqual(mism[0]["expected"], ["A", "B"])
        self.assertEqual(mism[0]["details"]["expected"], ["A", "B"])
        self.assertEqual(mism[0]["details"]["actual"], ["B", "A"])
        self.assertEqual(mism[0]["details"]["first_diff_index"], 0)
        self.assertEqual(mism[0]["row"], 0)
        self.assertIsNone(mism[0]["column"])
        self.assertIn("Порядок колонок", mism[0]["message"])
        # Строки всё равно проверены.
        self.assertEqual(summaries(records, "file")[0]["records_checked"], 1)

        proc, records = self._run(rule_strict, "A;B\n1;2\n", "strict_ok")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(issues(records), [])
        self.assertEqual(summaries(records, "file")[0]["records_checked"], 1)

        proc, records = self._run(rule_strict, "A;C;B\n1;3;2\n", "strict_opt")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        mism = find_issues(records, code="columnOrderMismatch")[0]
        self.assertEqual(mism["details"]["expected"], ["A", "B", "C"])
        self.assertEqual(mism["details"]["actual"], ["A", "C", "B"])
        self.assertEqual(mism["details"]["first_diff_index"], 1)

    def test_unknown_column_policies(self) -> None:
        base_cols = [
            column("code", required=True, checks=[{"type": "regex", "pattern": "^\\d+$"}]),
            column("name", checks=[{"type": "string", "maxLength": 10}]),
        ]
        content = "code;name;extra\n123;Bob;x\n"
        for policy, expected_severity, expected_rc in (
            ("error", "error", 1),
            ("warning", "warning", 0),
            ("ignore", None, 0),
        ):
            rule = base_rule(base_cols, header={"unknownColumns": policy})
            proc, records = self._run(rule, content, f"unknown_{policy}")
            self.assertEqual(proc.returncode, expected_rc, proc.stderr)
            unknown = find_issues(records, code="unknownColumn")
            if expected_severity is None:
                self.assertEqual(unknown, [])
            else:
                self.assertEqual(len(unknown), 1)
                self.assertEqual(unknown[0]["severity"], expected_severity)
                self.assertEqual(unknown[0]["header"], "extra")
                self.assertEqual(unknown[0]["column_index"], 2)
                self.assertIsNone(unknown[0]["column"])
                self.assertEqual(unknown[0]["row"], 0)
            self.assertEqual(summaries(records, "file")[0]["records_checked"], 1)

    def test_duplicate_and_empty_header_columns(self) -> None:
        base_cols = [
            column("code", required=True, checks=[{"type": "regex", "pattern": "^\\d+$"}]),
            column("name", checks=[{"type": "string", "maxLength": 10}]),
        ]
        rule = base_rule(base_cols)
        proc, records = self._run(rule, "code;name;code\n123;Bob;BAD\n", "dup")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(code_counts(records), Counter({"duplicateColumn": 1}))
        dup = find_issues(records, code="duplicateColumn")[0]
        self.assertEqual(dup["row"], 0)
        self.assertEqual(dup["column_index"], 2)
        self.assertEqual(dup["header"], "code")
        self.assertEqual(dup["details"]["first_index"], 0)
        self.assertIsNone(dup["column"])
        fs = summaries(records, "file")[0]
        self.assertTrue(
            any(s["reason"] == "duplicateColumn" for s in fs["skipped"])
        )
        # Используется первое вхождение code=123, значение BAD из дубликата не проверяется.
        self.assertEqual(find_issues(records, code="patternMismatch"), [])

        rule_warn = base_rule(base_cols, header={"duplicateColumns": "warning"})
        proc, records = self._run(rule_warn, "code;name;code\n123;Bob;123\n", "dup_warn")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(find_issues(records, code="duplicateColumn")[0]["severity"], "warning")
        self.assertEqual(summaries(records, "file")[0]["status"], "warnings")

        rule_ignore = base_rule(base_cols, header={"duplicateColumns": "ignore"})
        proc, records = self._run(rule_ignore, "code;name;code\n123;Bob;123\n", "dup_ignore")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(find_issues(records, code="duplicateColumn"), [])

        proc, records = self._run(rule, "code;;name\n123;;Bob\n", "empty_name")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(code_counts(records), Counter({"emptyColumnName": 1}))
        empty = find_issues(records, code="emptyColumnName")[0]
        self.assertEqual(empty["row"], 0)
        self.assertEqual(empty["column_index"], 1)
        self.assertIsNone(empty["column"])

    def test_aliases_and_ambiguous_columns(self) -> None:
        rule = base_rule(
            [
                column(
                    "acct",
                    header=["Счёт", "account", "лицевой_счёт"],
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$"}],
                ),
                column("person", header=["Имя"], checks=[{"type": "string", "maxLength": 20}]),
            ]
        )
        proc, records = self._run(rule, "account;Имя\n123;Bob\n", "alias_ok")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(issues(records), [])

        proc, records = self._run(rule, " account ;Имя\n123;Bob\n", "alias_trim")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(issues(records), [])

        proc, records = self._run(rule, "account;Счёт;Имя\n123;BAD;Bob\n", "alias_conflict")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        amb = find_issues(records, code="ambiguousColumn")
        self.assertEqual(len(amb), 1)
        self.assertEqual(amb[0]["details"]["chosen_index"], 1)
        self.assertEqual(amb[0]["details"]["chosen_header"], "Счёт")
        self.assertEqual(len(amb[0]["details"]["matches"]), 2)
        self.assertIsNone(amb[0]["column"])
        pm = find_issues(records, code="patternMismatch")
        self.assertEqual(len(pm), 1)
        self.assertEqual(pm[0]["value"], "BAD")
        self.assertEqual(pm[0]["row"], 1)
        fs = summaries(records, "file")[0]
        self.assertTrue(
            any(
                s["column"] == "acct" and s["reason"] == "ambiguousColumn"
                for s in fs["skipped"]
            )
        )

        proc, records = self._run(
            rule, "account;лицевой_счёт;Имя\n123;BAD;Bob\n", "alias_two_aliases"
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        amb = find_issues(records, code="ambiguousColumn")
        self.assertEqual(len(amb), 1)
        self.assertEqual(amb[0]["details"]["chosen_index"], 0)
        self.assertEqual(find_issues(records, code="patternMismatch"), [])

    def test_required_if_compare_compare_dates_row_width(self) -> None:
        rule = base_rule(
            [
                column(
                    "startDate",
                    checks=[{"type": "date", "format": "auto", "candidates": ["dd.mm.yyyy"]}],
                ),
                column(
                    "endDate",
                    checks=[{"type": "date", "format": "auto", "candidates": ["dd.mm.yyyy"]}],
                ),
                column("minVal", checks=[{"type": "number"}]),
                column("maxVal", checks=[{"type": "number"}]),
                column("flag", checks=[{"type": "enum", "values": ["Y", "N"]}]),
                column("reason", checks=[{"type": "string", "maxLength": 20}]),
            ],
            row_checks=[
                {"type": "rowWidth", "severity": "error"},
                {
                    "type": "compareDates",
                    "left": "startDate",
                    "operator": "le",
                    "right": "endDate",
                    "severity": "error",
                    "message": "Дата начала позже даты окончания",
                },
                {
                    "type": "compare",
                    "left": "minVal",
                    "operator": "le",
                    "right": "maxVal",
                    "as": "number",
                    "severity": "error",
                    "message": "minVal больше maxVal",
                },
                {
                    "type": "requiredIf",
                    "field": "reason",
                    "when": {"field": "flag", "operator": "eq", "value": "N"},
                    "severity": "error",
                    "message": "Причина обязательна при flag=N",
                },
            ],
        )
        content = (
            "startDate;endDate;minVal;maxVal;flag;reason\n"
            "01.02.2026;02.02.2026;1;2;Y;\n"
            "05.02.2026;01.02.2026;5;2;N;\n"
            "01.02.2026;02.02.2026;1;2;N;ok\n"
            "01.02.2026;02.02.2026;1;2;Y\n"
        )
        proc, records = self._run(rule, content, "rowchecks")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(
            code_counts(records),
            Counter({"compareFailed": 2, "requiredMissing": 1, "rowWidth": 1}),
        )
        row2 = [e for e in issues(records) if e["row"] == 2]
        self.assertEqual(len(row2), 3)
        checks2 = {e["check"] for e in row2}
        self.assertEqual(checks2, {"compareDates", "compare", "requiredIf"})
        req = find_issues(records, code="requiredMissing")[0]
        self.assertEqual(req["column"], "reason")
        self.assertEqual(req["check"], "requiredIf")
        self.assertEqual(req["severity"], "error")
        self.assertIn("Причина обязательна", req["message"])
        rw = find_issues(records, code="rowWidth")[0]
        self.assertEqual(rw["row"], 4)
        self.assertEqual(rw["details"], {"expected": 6, "actual": 5})
        self.assertEqual(find_issues(records, code="compareFailed")[0]["details"]["operator"], "le")

    def test_missing_column_does_not_stop_row_checks_and_lists_skipped(self) -> None:
        rule = base_rule(
            [
                column(
                    "miss",
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$"}],
                ),
                column(
                    "code",
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$"}],
                ),
            ]
        )
        proc, records = self._run(rule, "code\nbad\n123\n", "missing_still_checked")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(code_counts(records), Counter({"missingColumn": 1, "patternMismatch": 1}))
        missing = find_issues(records, code="missingColumn")[0]
        self.assertEqual(missing["row"], 0)
        self.assertEqual(missing["header"], "miss")
        self.assertIsNone(missing["column"])
        self.assertEqual(find_issues(records, code="patternMismatch")[0]["value"], "bad")
        fs = summaries(records, "file")[0]
        self.assertEqual(fs["records_checked"], 2)
        skipped = {(s["column"], s["check"], s["reason"]) for s in fs["skipped"]}
        self.assertIn(("miss", "required", "missingColumn"), skipped)
        self.assertIn(("miss", "regex", "missingColumn"), skipped)


if __name__ == "__main__":
    unittest.main()
# END AI
