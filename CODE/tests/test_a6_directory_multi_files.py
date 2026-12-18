# START AI
"""A6. Каталог и несколько файлов: сортировка, рекурсия, glob, hasHeader=false, сброс состояний."""

from __future__ import annotations

import os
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


class A6DirectoryMultiFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self) -> None:
        self._td.cleanup()

    def _basic_rule(self, *, unique_scope: str = "file", infer_scope: str = "file") -> dict:
        return base_rule(
            [
                column(
                    "id",
                    required=True,
                    checks=[
                        {"type": "regex", "pattern": "^\\d+$"},
                        {"type": "unique", "scope": unique_scope, "backend": "sqlite"},
                    ],
                ),
                column(
                    "d",
                    checks=[
                        {
                            "type": "date",
                            "format": "auto",
                            "candidates": ["dd.mm.yyyy", "yyyy-mm-dd"],
                            "inferScope": infer_scope,
                        }
                    ],
                ),
            ]
        )

    def _make_tree(self) -> tuple[Path, Path, Path, Path, Path]:
        root = self.tmp / "root"
        a = write_text(root / "a.csv", "id;d\n1;01.02.2026\n2;02.02.2026\n")
        b = write_text(root / "b.csv", "id;d\n3;03.02.2026\n4;bad\n")
        c = write_text(root / "sub" / "c.csv", "id;d\n5;05.02.2026\n")
        ignore_txt = write_text(root / "ignore.txt", "id;d\n9;09.02.2026\n")
        write_text(root / "extra.dat", "id;d\n8;08.02.2026\n")
        return root, a, b, c, ignore_txt

    def test_directory_default_sorted_and_recursive_glob(self) -> None:
        config = write_config(self.tmp, {"r": self._basic_rule()})
        root, a, b, c, ignore_txt = self._make_tree()

        report = self.tmp / "dir.jsonl"
        proc = run_cli(*validate_args(config, "r", [root], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        meta = records[0]
        expected = sorted(
            [os.path.normpath(str(a)), os.path.normpath(str(b))],
            key=lambda p: os.path.normcase(os.path.abspath(p)),
        )
        self.assertEqual(meta["inputs"], expected)
        self.assertEqual(code_counts(records), Counter({"unrecognizedDate": 1}))
        file_sums = summaries(records, "file")
        self.assertEqual(len(file_sums), 2)
        self.assertEqual([s["file"] for s in file_sums], expected)
        self.assertEqual([s["records_total"] for s in file_sums], [2, 2])
        self.assertEqual([s["errors"] for s in file_sums], [0, 1])
        rs = summaries(records, "run")[0]
        self.assertEqual(rs["records_total"], 4)
        self.assertEqual(rs["errors"], 1)
        self.assertEqual(rs["status"], "errors")

        report_rec = self.tmp / "rec.jsonl"
        proc = run_cli(*validate_args(config, "r", [root], report_rec, "--recursive"))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        rec_records = read_jsonl(report_rec)
        expected_rec = sorted(
            [os.path.normpath(str(a)), os.path.normpath(str(b)), os.path.normpath(str(c))],
            key=lambda p: os.path.normcase(os.path.abspath(p)),
        )
        self.assertEqual(rec_records[0]["inputs"], expected_rec)
        self.assertEqual(len(summaries(rec_records, "file")), 3)
        self.assertEqual(summaries(rec_records, "run")[0]["records_total"], 5)

        report_txt = self.tmp / "txt.jsonl"
        proc = run_cli(
            *validate_args(config, "r", [root], report_txt, "--glob", "*.TXT")
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        txt_records = read_jsonl(report_txt)
        self.assertEqual(txt_records[0]["inputs"], [os.path.normpath(str(ignore_txt))])
        self.assertEqual(len(summaries(txt_records, "file")), 1)

    def test_multiple_inputs_two_forms(self) -> None:
        config = write_config(self.tmp, {"r": self._basic_rule()})
        dir1 = self.tmp / "dir1"
        a = write_text(dir1 / "a.csv", "id;d\n1;01.02.2026\n")
        f2 = write_text(self.tmp / "file2.csv", "id;d\n2;02.02.2026\n")
        expected = sorted(
            [os.path.normpath(str(a)), os.path.normpath(str(f2))],
            key=lambda p: os.path.normcase(os.path.abspath(p)),
        )
        for idx, extra_form in enumerate(("repeat", "nargs")):
            report = self.tmp / f"multi_{idx}.jsonl"
            if extra_form == "repeat":
                args = [
                    "validate",
                    "--config",
                    str(config),
                    "--rule",
                    "r",
                    "--input",
                    str(dir1),
                    "--input",
                    str(f2),
                    "--report",
                    str(report),
                ]
            else:
                args = [
                    "validate",
                    "--config",
                    str(config),
                    "--rule",
                    "r",
                    "--input",
                    str(dir1),
                    str(f2),
                    "--report",
                    str(report),
                ]
            proc = run_cli(*args)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            records = read_jsonl(report)
            self.assertEqual(records[0]["inputs"], expected)
            self.assertEqual(len(summaries(records, "file")), 2)
            self.assertEqual(summaries(records, "run")[0]["records_total"], 2)

    def test_has_header_false_positional(self) -> None:
        rule = base_rule(
            [
                column(
                    "code",
                    index=0,
                    required=True,
                    checks=[{"type": "regex", "pattern": "^\\d+$"}],
                ),
                column(
                    "amount",
                    index=1,
                    checks=[
                        {"type": "decimal", "decimalSeparator": ",", "min": 0}
                    ],
                ),
            ],
            dialect={"hasHeader": False},
        )
        config = write_config(self.tmp, {"r": rule}, name="nohead.json")
        data = write_text(self.tmp / "nohead.csv", "123;10,5\nbad;xx\n123\n")
        report = self.tmp / "nohead.jsonl"
        proc = run_cli(*validate_args(config, "r", [data], report))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report)
        self.assertEqual(
            code_counts(records),
            Counter({"patternMismatch": 1, "notNumeric": 1, "rowWidth": 1}),
        )
        self.assertEqual(find_issues(records, code="rowWidth")[0]["row"], 3)
        self.assertEqual(summaries(records, "file")[0]["records_checked"], 3)
        for bad_code in ("missingColumn", "unknownColumn", "emptyColumnName", "columnOrderMismatch"):
            self.assertEqual(find_issues(records, code=bad_code), [])

    def test_unique_scope_file_vs_run(self) -> None:
        data_dir = self.tmp / "uniq"
        a = write_text(data_dir / "a.csv", "id;d\n111;01.02.2026\n222;01.02.2026\n")
        b = write_text(data_dir / "b.csv", "id;d\n111;01.02.2026\n333;01.02.2026\n")
        report = self.tmp / "uniq_file.jsonl"
        cfg_file = write_config(self.tmp, {"r": self._basic_rule(unique_scope="file")}, name="uf.json")
        proc = run_cli(*validate_args(cfg_file, "r", [data_dir], report))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(issues(read_jsonl(report)), [])

        report_run = self.tmp / "uniq_run.jsonl"
        cfg_run = write_config(self.tmp, {"r": self._basic_rule(unique_scope="run")}, name="ur.json")
        proc = run_cli(*validate_args(cfg_run, "r", [data_dir], report_run))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report_run)
        dups = find_issues(records, code="duplicateValue")
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["file"], os.path.normpath(str(b)))
        self.assertEqual(dups[0]["row"], 1)
        self.assertEqual(dups[0]["details"]["first_row"], 1)

    def test_auto_baseline_scope_file_vs_run(self) -> None:
        data_dir = self.tmp / "dates"
        a = write_text(data_dir / "a.csv", "id;d\n1;01.02.2026\n")
        b = write_text(data_dir / "b.csv", "id;d\n2;2026-02-03\n")
        report_file = self.tmp / "df.jsonl"
        cfg_file = write_config(self.tmp, {"r": self._basic_rule(infer_scope="file")}, name="df.json")
        proc = run_cli(*validate_args(cfg_file, "r", [data_dir], report_file))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(issues(read_jsonl(report_file)), [])

        report_run = self.tmp / "dr.jsonl"
        cfg_run = write_config(self.tmp, {"r": self._basic_rule(infer_scope="run")}, name="dr.json")
        proc = run_cli(*validate_args(cfg_run, "r", [data_dir], report_run))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        records = read_jsonl(report_run)
        mism = find_issues(records, code="formatMismatch")
        self.assertEqual(len(mism), 1)
        self.assertEqual(mism[0]["file"], os.path.normpath(str(b)))
        self.assertEqual(mism[0]["expected"], "dd.mm.yyyy")
        self.assertEqual(mism[0]["details"]["format_source_row"], 1)
        self.assertEqual(
            mism[0]["details"]["format_source_file"], os.path.normpath(str(a))
        )


if __name__ == "__main__":
    unittest.main()
# END AI
