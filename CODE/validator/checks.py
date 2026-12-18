# START AI
"""Движок проверок: план проверок колонок/строк, потоковая валидация файла."""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from . import formats
from .formats import CompiledTemplate, DateCheckRuntime, FormatProblem
from .header import HeaderMap, ResolvedColumn, build_header_map
from .models import ColumnSpec, Issue, Rule, Summary, make_issue
from .reader import CsvReader, EmptyFileError, RawRecord, ReaderSettings
from .report import ReportWriter


INT_RE = re.compile(r"^[+-]?\d+$")
NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$")


class UniqueStore:
    """Хранилище значений для проверки unique: SQLite на диске или память."""

    def __init__(self, backend: str) -> None:
        self.backend = backend
        self._conn: sqlite3.Connection | None = None
        self._cur: sqlite3.Cursor | None = None
        self._path: str | None = None
        self._dict: dict[tuple[str, str], int] = {}
        if backend == "sqlite":
            fd, path = tempfile.mkstemp(prefix="validator-unique-", suffix=".sqlite")
            os.close(fd)
            self._path = path
            try:
                self._conn = sqlite3.connect(path, isolation_level=None)
                self._conn.execute("PRAGMA journal_mode=OFF")
                self._conn.execute("PRAGMA synchronous=OFF")
                self._conn.execute(
                    "CREATE TABLE IF NOT EXISTS seen ("
                    "field TEXT NOT NULL, value TEXT NOT NULL, first_row INTEGER NOT NULL, "
                    "PRIMARY KEY (field, value))"
                )
                self._conn.execute("BEGIN")
                self._cur = self._conn.cursor()
            except sqlite3.Error:
                self.close()
                raise

    def add(self, key: str, value: str, row: int) -> int | None:
        """Вернуть first_row, если значение уже встречалось, иначе None."""
        if self.backend == "memory":
            pair = (key, value)
            first = self._dict.get(pair)
            if first is None:
                self._dict[pair] = row
                return None
            return first
        assert self._cur is not None
        cur = self._cur
        cur.execute(
            "INSERT OR IGNORE INTO seen(field, value, first_row) VALUES (?, ?, ?)",
            (key, value, row),
        )
        if cur.rowcount == 0:
            cur.execute(
                "SELECT first_row FROM seen WHERE field = ? AND value = ?", (key, value)
            )
            found = cur.fetchone()
            return int(found[0]) if found else row
        return None

    def close(self) -> None:
        cur = self._cur
        self._cur = None
        if cur is not None:
            try:
                cur.close()
            except sqlite3.Error:
                pass
        conn = self._conn
        self._conn = None
        if conn is not None:
            try:
                conn.commit()
            except sqlite3.Error:
                pass
            try:
                conn.close()
            except sqlite3.Error:
                pass
        if self._path:
            path = self._path
            self._path = None
            try:
                os.unlink(path)
            except OSError:
                pass

    def __del__(self) -> None:  # pragma: no cover - страховка
        try:
            self.close()
        except Exception:
            pass


class RunContext:
    """Общие ресурсы запуска: состояния unique/auto для scope=run."""

    def __init__(self) -> None:
        self._unique_stores: dict[str, UniqueStore] = {}
        self._date_states: dict[tuple[str, int], DateCheckRuntime] = {}

    def get_unique_store(self, backend: str) -> UniqueStore:
        store = self._unique_stores.get(backend)
        if store is None:
            store = UniqueStore(backend)
            self._unique_stores[backend] = store
        return store

    def get_run_date_state(
        self, key: tuple[str, int], check: dict[str, Any]
    ) -> DateCheckRuntime:
        state = self._date_states.get(key)
        if state is None:
            state = DateCheckRuntime.from_check(check)
            self._date_states[key] = state
        return state

    def close(self) -> None:
        for store in self._unique_stores.values():
            store.close()
        self._unique_stores.clear()
        self._date_states.clear()


@dataclass
class CompiledCheck:
    kind: str
    cfg: dict[str, Any]
    severity: str = "error"
    message: str | None = None
    date_runtime: DateCheckRuntime | None = None
    unique_store: UniqueStore | None = None
    unique_key: str = ""


@dataclass
class ColumnRuntime:
    spec: ColumnSpec
    index: int
    header: str
    implicit_required: bool
    implicit_check: str
    checks: list[CompiledCheck] = field(default_factory=list)


@dataclass
class RowCheckPlan:
    cfg: dict[str, Any]
    left: ResolvedColumn | None = None
    right: ResolvedColumn | None = None
    target: ResolvedColumn | None = None
    when_col: ResolvedColumn | None = None
    date_templates: list[CompiledTemplate] = field(default_factory=list)


def _bounds_expected(cfg: dict[str, Any], min_key: str, max_key: str) -> dict[str, str]:
    expected: dict[str, str] = {}
    if cfg.get(min_key) is not None:
        expected["min"] = str(cfg[min_key])
    if cfg.get(max_key) is not None:
        expected["max"] = str(cfg[max_key])
    return expected


def _parse_decimal_compare(value: str, separator: str) -> Decimal | None:
    if separator == "":
        return None
    pattern = re.compile(rf"^[+-]?\d+(?:{re.escape(separator)}\d+)?$")
    if not pattern.fullmatch(value):
        return None
    try:
        return Decimal(value.replace(separator, "."))
    except InvalidOperation:
        return None


def _compare_values(left: Any, right: Any, operator: str) -> bool:
    if operator == "eq":
        return left == right
    if operator == "ne":
        return left != right
    if operator == "lt":
        return left < right
    if operator == "le":
        return left <= right
    if operator == "gt":
        return left > right
    if operator == "ge":
        return left >= right
    return True


class ValidatorEngine:
    """Движок валидации: потоково проверяет файлы выбранным правилом."""

    def __init__(
        self,
        rule: Rule,
        writer: ReportWriter,
        run_context: RunContext | None = None,
    ) -> None:
        self.rule = rule
        self.writer = writer
        self._owns_context = run_context is None
        self.run_context = run_context if run_context is not None else RunContext()

    def close(self) -> None:
        if self._owns_context:
            self.run_context.close()

    # --- планирование -----------------------------------------------------
    @staticmethod
    def _get_file_store(stores: dict[str, UniqueStore], backend: str) -> UniqueStore:
        store = stores.get(backend)
        if store is None:
            store = UniqueStore(backend)
            stores[backend] = store
        return store

    def _build_column_plan(
        self, header_map: HeaderMap, file_stores: dict[str, UniqueStore]
    ) -> list[ColumnRuntime]:
        plan: list[ColumnRuntime] = []
        for rc in header_map.columns:
            if rc.index is None:
                continue
            spec = rc.spec
            compiled: list[CompiledCheck] = []
            for chk_idx, cfg in enumerate(spec.checks):
                kind = cfg["type"]
                ck = CompiledCheck(
                    kind=kind,
                    cfg=cfg,
                    severity=cfg.get("severity", "error"),
                    message=cfg.get("message"),
                )
                if kind in ("date", "time", "datetime"):
                    if cfg.get("format") == "auto" and cfg.get("inferScope") == "run":
                        ck.date_runtime = self.run_context.get_run_date_state(
                            (spec.name, chk_idx), cfg
                        )
                    else:
                        ck.date_runtime = DateCheckRuntime.from_check(cfg)
                elif kind == "unique":
                    scope = cfg.get("scope", "file")
                    backend = cfg.get("backend", "sqlite")
                    if scope == "run":
                        ck.unique_store = self.run_context.get_unique_store(backend)
                    else:
                        ck.unique_store = self._get_file_store(file_stores, backend)
                    ck.unique_key = f"{spec.name}#{chk_idx}"
                compiled.append(ck)
            implicit_required = bool(spec.required or spec.allow_empty is False)
            implicit_check = "required" if spec.required else "allowEmpty"
            plan.append(
                ColumnRuntime(
                    spec=spec,
                    index=rc.index,
                    header=rc.header if rc.header is not None else spec.primary_header,
                    implicit_required=implicit_required,
                    implicit_check=implicit_check,
                    checks=compiled,
                )
            )
        return plan

    def _build_row_plan(
        self, header_map: HeaderMap
    ) -> tuple[dict[str, Any] | None, list[RowCheckPlan], list[dict[str, str]]]:
        resolved = header_map.resolved_by_name()
        width_cfg: dict[str, Any] | None = None
        plans: list[RowCheckPlan] = []
        extra_skipped: list[dict[str, str]] = []
        for cfg in self.rule.row_checks:
            kind = cfg["type"]
            if kind == "rowWidth":
                if width_cfg is None:
                    width_cfg = cfg
                continue
            if kind in ("compare", "compareDates"):
                refs = [cfg["left"], cfg["right"]]
            else:
                refs = [cfg["field"], cfg["when"]["field"]]
            missing = [name for name in refs if resolved[name].index is None]
            if missing:
                for name in missing:
                    rc = resolved[name]
                    extra_skipped.append(
                        {"column": name, "check": kind, "reason": rc.reason or "missingColumn"}
                    )
                continue
            if kind == "compare":
                plans.append(
                    RowCheckPlan(
                        cfg=cfg,
                        left=resolved[cfg["left"]],
                        right=resolved[cfg["right"]],
                    )
                )
            elif kind == "compareDates":
                plan = RowCheckPlan(
                    cfg=cfg,
                    left=resolved[cfg["left"]],
                    right=resolved[cfg["right"]],
                )
                if cfg.get("_template_compiled") is not None:
                    plan.date_templates = [cfg["_template_compiled"]]
                else:
                    fmt = cfg.get("format")
                    if fmt and fmt != "auto":
                        plan.date_templates = [formats.compile_template(fmt, "date")]
                    else:
                        plan.date_templates = [
                            formats.compile_template(c, "date")
                            for c in formats.default_candidates("date")
                        ]
                plans.append(plan)
            else:  # requiredIf
                plans.append(
                    RowCheckPlan(
                        cfg=cfg,
                        target=resolved[cfg["field"]],
                        when_col=resolved[cfg["when"]["field"]],
                    )
                )
        return width_cfg, plans, extra_skipped

    # --- проверка одного файла --------------------------------------------
    def validate_file(self, display_path: str) -> Summary:
        started = time.perf_counter()
        self.writer.start_file(display_path)
        file_stores: dict[str, UniqueStore] = {}
        try:
            self._process_file(display_path, file_stores)
        finally:
            for store in file_stores.values():
                store.close()
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return self.writer.end_file(elapsed_ms)

    def _file_issue(
        self,
        display_path: str,
        *,
        row: int = 0,
        line: int = 0,
        header: str | None = None,
        column_index: int | None = None,
        check: str = "reader",
        code: str = "",
        severity: str = "error",
        value: Any = "",
        expected: Any = None,
        message: str | None = None,
        details: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        self.writer.add_issue(
            make_issue(
                display_path,
                row=row,
                line=line,
                column=None,
                header=header,
                column_index=column_index,
                check=check,
                code=code,
                severity=severity,
                value=value,
                expected=expected,
                message=message,
                details=details,
                context=context,
            )
        )

    def _process_file(self, display_path: str, file_stores: dict[str, UniqueStore]) -> None:
        settings = ReaderSettings.from_dialect(self.rule.dialect)
        reader = CsvReader(display_path, settings)
        try:
            reader.open()
        except OSError as exc:
            self._file_issue(
                display_path,
                code="fileUnreadable",
                details={"error": str(exc)},
                context={"error": str(exc)},
            )
            return
        try:
            self._process_open_reader(display_path, reader, file_stores)
        finally:
            reader.close()

    def _process_open_reader(
        self,
        display_path: str,
        reader: CsvReader,
        file_stores: dict[str, UniqueStore],
    ) -> None:
        scan = reader.encoding_scan
        if scan is not None and scan.replacements > 0:
            self._file_issue(
                display_path,
                row=0,
                line=scan.first_line or 0,
                code="encodingReplacement",
                severity="warning",
                details={"replacements": scan.replacements, "first_line": scan.first_line},
                context={"count": scan.replacements},
            )
        try:
            header_fields = reader.read_header()
        except EmptyFileError:
            self._file_issue(display_path, code="emptyFile", row=0, line=0)
            return
        if reader.header_problem is not None:
            problem = reader.header_problem
            self._file_issue(
                display_path,
                row=0,
                line=reader.header_line,
                code=problem.code,
                details=problem.details,
                context={"error": problem.message},
            )
        if reader.header_nulls > 0:
            self._file_issue(
                display_path,
                row=0,
                line=reader.header_line,
                code="nullByte",
                severity="warning",
                details={"count": reader.header_nulls, "segment": "header"},
                context={"count": reader.header_nulls},
            )

        header_map = build_header_map(
            self.rule,
            header_fields,
            display_path,
            header_line=reader.header_line,
        )
        for issue in header_map.issues:
            self.writer.add_issue(issue)
        self.writer.add_skipped(header_map.skipped)

        column_plan = self._build_column_plan(header_map, file_stores)
        width_cfg, row_plan, row_skipped = self._build_row_plan(header_map)
        if row_skipped:
            self.writer.add_skipped(row_skipped)

        date_runtimes: list[tuple[ColumnRuntime, CompiledCheck]] = []
        for col_rt in column_plan:
            for ck in col_rt.checks:
                if ck.date_runtime is not None:
                    ck.date_runtime.begin_file(display_path)
                    date_runtimes.append((col_rt, ck))

        if width_cfg is not None and width_cfg.get("_expected") is not None:
            expected_width = int(width_cfg["_expected"])
        else:
            expected_width = header_map.width
        allow_trailing = self.rule.header.allow_trailing_delimiter
        width_severity = width_cfg.get("severity", "error") if width_cfg else "error"
        width_message = width_cfg.get("message") if width_cfg else None

        records_seen = 0
        stop_marker = self.rule.dialect.stop_at_marker
        skip_empty_rows = self.rule.dialect.skip_empty_rows
        for record in reader.records():
            if record.problem is None:
                if stop_marker is not None and any(
                    field.strip().startswith(stop_marker) for field in record.fields
                ):
                    break
                if skip_empty_rows and not any(field.strip() for field in record.fields):
                    continue
            records_seen += 1
            if record.problem is not None:
                self.writer.add_record(False)
                problem = record.problem
                self._file_issue(
                    display_path,
                    row=record.row,
                    line=record.line,
                    code=problem.code,
                    severity="error",
                    details=problem.details,
                    context={"error": problem.message},
                )
                continue
            self.writer.add_record(True)
            if record.null_bytes > 0:
                self._file_issue(
                    display_path,
                    row=record.row,
                    line=record.line,
                    code="nullByte",
                    severity="warning",
                    details={"count": record.null_bytes},
                    context={"count": record.null_bytes},
                )

            fields = list(record.fields)
            if len(fields) == expected_width + 1 and fields[-1] == "":
                if allow_trailing:
                    fields = fields[:expected_width]
                else:
                    self._file_issue(
                        display_path,
                        row=record.row,
                        line=record.line,
                        check="trailingDelimiter",
                        code="unexpectedTrailingDelimiter",
                        severity="error",
                        expected=expected_width,
                        details={"expected": expected_width, "actual": len(fields)},
                    )
                    fields = fields[:expected_width]

            if len(fields) != expected_width:
                self._file_issue(
                    display_path,
                    row=record.row,
                    line=record.line,
                    check="rowWidth",
                    code="rowWidth",
                    severity=width_severity,
                    message=width_message,
                    expected=expected_width,
                    details={"expected": expected_width, "actual": len(fields)},
                    context={"expected": expected_width, "actual": len(fields)},
                )

            for col_rt in column_plan:
                value = fields[col_rt.index] if col_rt.index < len(fields) else ""
                self._check_cell(display_path, record, col_rt, value)

            for plan in row_plan:
                self._check_row_rule(display_path, record, fields, plan)

        if not self.rule.dialect.has_header and records_seen == 0:
            self._file_issue(display_path, code="emptyFile", row=0, line=0)

        for col_rt, ck in date_runtimes:
            assert ck.date_runtime is not None
            problem = ck.date_runtime.finish_file()
            if problem is not None:
                self.writer.add_issue(
                    make_issue(
                        display_path,
                        row=0,
                        line=0,
                        column=col_rt.spec.name,
                        header=col_rt.header,
                        column_index=col_rt.index,
                        check=ck.kind,
                        code="emptyColumn",
                        severity="warning",
                        value="",
                        expected=problem.expected,
                        details=problem.details,
                    )
                )

    # --- проверки значения колонки ----------------------------------------
    def _value_issue(
        self,
        display_path: str,
        record: RawRecord,
        col_rt: ColumnRuntime,
        *,
        check: str,
        code: str,
        severity: str,
        value: str,
        expected: Any = None,
        message: str | None = None,
        details: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> Issue:
        return make_issue(
            display_path,
            row=record.row,
            line=record.line,
            column=col_rt.spec.name,
            header=col_rt.header,
            column_index=col_rt.index,
            check=check,
            code=code,
            severity=severity,
            value=value,
            expected=expected,
            message=message,
            details=details,
            context=context,
        )

    def _check_cell(
        self,
        display_path: str,
        record: RawRecord,
        col_rt: ColumnRuntime,
        value: str,
    ) -> None:
        if value == "":
            if col_rt.implicit_required:
                self.writer.add_issue(
                    self._value_issue(
                        display_path,
                        record,
                        col_rt,
                        check=col_rt.implicit_check,
                        code="requiredMissing",
                        severity="error",
                        value=value,
                    )
                )
                return
            for ck in col_rt.checks:
                if ck.kind in ("required", "allowEmpty"):
                    self.writer.add_issue(
                        self._value_issue(
                            display_path,
                            record,
                            col_rt,
                            check=ck.kind,
                            code="requiredMissing",
                            severity=ck.severity,
                            value=value,
                            message=ck.message,
                        )
                    )
            return

        for ck in col_rt.checks:
            kind = ck.kind
            if kind in ("required", "allowEmpty"):
                continue
            cfg = ck.cfg
            if kind == "string":
                length = len(value)
                min_len = cfg.get("_min_len")
                max_len = cfg.get("_max_len")
                failed = (min_len is not None and length < min_len) or (
                    max_len is not None and length > max_len
                )
                if failed:
                    expected: dict[str, Any] = {}
                    if min_len is not None:
                        expected["minLength"] = min_len
                    if max_len is not None:
                        expected["maxLength"] = max_len
                    self.writer.add_issue(
                        self._value_issue(
                            display_path,
                            record,
                            col_rt,
                            check=kind,
                            code="lengthOutOfRange",
                            severity=ck.severity,
                            value=value,
                            expected=expected,
                            message=ck.message,
                            details={"length": length, **expected},
                        )
                    )
            elif kind == "regex":
                if not cfg["_regex"].fullmatch(value):
                    self.writer.add_issue(
                        self._value_issue(
                            display_path,
                            record,
                            col_rt,
                            check=kind,
                            code="patternMismatch",
                            severity=ck.severity,
                            value=value,
                            expected=cfg["pattern"],
                            message=ck.message,
                            details={"pattern": cfg["pattern"]},
                        )
                    )
            elif kind == "enum":
                compare_value = value.lower() if cfg.get("caseInsensitive") else value
                if compare_value not in cfg["_values_set"]:
                    self.writer.add_issue(
                        self._value_issue(
                            display_path,
                            record,
                            col_rt,
                            check=kind,
                            code="notInEnum",
                            severity=ck.severity,
                            value=value,
                            expected=list(cfg["values"]),
                            message=ck.message,
                        )
                    )
            elif kind == "integer":
                if not INT_RE.fullmatch(value):
                    self.writer.add_issue(
                        self._value_issue(
                            display_path,
                            record,
                            col_rt,
                            check=kind,
                            code="notNumeric",
                            severity=ck.severity,
                            value=value,
                            message=ck.message,
                        )
                    )
                else:
                    number = int(value)
                    min_int = cfg.get("_min_int")
                    max_int = cfg.get("_max_int")
                    if (min_int is not None and number < min_int) or (
                        max_int is not None and number > max_int
                    ):
                        expected = _bounds_expected(cfg, "_min_int", "_max_int")
                        self.writer.add_issue(
                            self._value_issue(
                                display_path,
                                record,
                                col_rt,
                                check=kind,
                                code="outOfRange",
                                severity=ck.severity,
                                value=value,
                                expected=expected,
                                message=ck.message,
                                details=expected,
                            )
                        )
            elif kind == "number":
                if not NUMBER_RE.fullmatch(value):
                    self.writer.add_issue(
                        self._value_issue(
                            display_path,
                            record,
                            col_rt,
                            check=kind,
                            code="notNumeric",
                            severity=ck.severity,
                            value=value,
                            message=ck.message,
                        )
                    )
                else:
                    try:
                        number_dec = Decimal(value)
                    except InvalidOperation:
                        number_dec = None
                    if number_dec is None:
                        self.writer.add_issue(
                            self._value_issue(
                                display_path,
                                record,
                                col_rt,
                                check=kind,
                                code="notNumeric",
                                severity=ck.severity,
                                value=value,
                                message=ck.message,
                            )
                        )
                    else:
                        min_dec = cfg.get("_min_dec")
                        max_dec = cfg.get("_max_dec")
                        if (min_dec is not None and number_dec < min_dec) or (
                            max_dec is not None and number_dec > max_dec
                        ):
                            expected = _bounds_expected(cfg, "_min_dec", "_max_dec")
                            self.writer.add_issue(
                                self._value_issue(
                                    display_path,
                                    record,
                                    col_rt,
                                    check=kind,
                                    code="outOfRange",
                                    severity=ck.severity,
                                    value=value,
                                    expected=expected,
                                    message=ck.message,
                                    details=expected,
                                )
                            )
            elif kind == "decimal":
                if not cfg["_decimal_regex"].fullmatch(value):
                    self.writer.add_issue(
                        self._value_issue(
                            display_path,
                            record,
                            col_rt,
                            check=kind,
                            code="notNumeric",
                            severity=ck.severity,
                            value=value,
                            message=ck.message,
                        )
                    )
                else:
                    number_dec = _parse_decimal_compare(value, cfg["_decimal_separator"])
                    if number_dec is None:
                        self.writer.add_issue(
                            self._value_issue(
                                display_path,
                                record,
                                col_rt,
                                check=kind,
                                code="notNumeric",
                                severity=ck.severity,
                                value=value,
                                message=ck.message,
                            )
                        )
                    else:
                        min_dec = cfg.get("_min_dec")
                        max_dec = cfg.get("_max_dec")
                        if (min_dec is not None and number_dec < min_dec) or (
                            max_dec is not None and number_dec > max_dec
                        ):
                            expected = _bounds_expected(cfg, "_min_dec", "_max_dec")
                            self.writer.add_issue(
                                self._value_issue(
                                    display_path,
                                    record,
                                    col_rt,
                                    check=kind,
                                    code="outOfRange",
                                    severity=ck.severity,
                                    value=value,
                                    expected=expected,
                                    message=ck.message,
                                    details=expected,
                                )
                            )
            elif kind == "unique":
                assert ck.unique_store is not None
                first_row = ck.unique_store.add(ck.unique_key, value, record.row)
                if first_row is not None:
                    self.writer.add_issue(
                        self._value_issue(
                            display_path,
                            record,
                            col_rt,
                            check=kind,
                            code="duplicateValue",
                            severity=ck.severity,
                            value=value,
                            message=ck.message,
                            details={"first_row": first_row},
                            context={"first_row": first_row},
                        )
                    )
            elif kind in ("date", "time", "datetime"):
                assert ck.date_runtime is not None
                problem: FormatProblem | None = ck.date_runtime.check(value, record.row)
                if problem is not None:
                    self.writer.add_issue(
                        self._value_issue(
                            display_path,
                            record,
                            col_rt,
                            check=kind,
                            code=problem.code,
                            severity=ck.severity,
                            value=value,
                            expected=problem.expected,
                            message=ck.message,
                            details=problem.details,
                        )
                    )

    # --- построчные проверки ----------------------------------------------
    @staticmethod
    def _field_value(fields: list[str], rc: ResolvedColumn | None) -> str:
        if rc is None or rc.index is None:
            return ""
        if rc.index < len(fields):
            return fields[rc.index]
        return ""

    def _check_row_rule(
        self,
        display_path: str,
        record: RawRecord,
        fields: list[str],
        plan: RowCheckPlan,
    ) -> None:
        cfg = plan.cfg
        kind = cfg["type"]
        if kind == "requiredIf":
            assert plan.target is not None and plan.when_col is not None
            when = cfg["when"]
            when_value = self._field_value(fields, plan.when_col)
            condition = self._eval_condition(when, when_value)
            if condition:
                target_value = self._field_value(fields, plan.target)
                if target_value == "":
                    self.writer.add_issue(
                        make_issue(
                            display_path,
                            row=record.row,
                            line=record.line,
                            column=plan.target.spec.name,
                            header=plan.target.header,
                            column_index=plan.target.index,
                            check=kind,
                            code="requiredMissing",
                            severity=cfg.get("severity", "error"),
                            value=target_value,
                            message=cfg.get("message"),
                            details={
                                "field": plan.target.spec.name,
                                "when": {
                                    "field": when["field"],
                                    "operator": when["operator"],
                                    "value": when.get("value"),
                                },
                            },
                        )
                    )
            return
        assert plan.left is not None and plan.right is not None
        left_value = self._field_value(fields, plan.left)
        right_value = self._field_value(fields, plan.right)
        if cfg.get("skipIfEmpty", True) and (left_value == "" or right_value == ""):
            return
        operator = cfg["operator"]
        if kind == "compare":
            mode = cfg.get("as", "string")
            left_obj: Any
            right_obj: Any
            if mode == "string":
                left_obj, right_obj = left_value, right_value
            elif mode == "number":
                if not NUMBER_RE.fullmatch(left_value) or not NUMBER_RE.fullmatch(right_value):
                    return
                try:
                    left_obj, right_obj = Decimal(left_value), Decimal(right_value)
                except InvalidOperation:
                    return
            else:
                sep = cfg.get("decimalSeparator", ",")
                left_obj = _parse_decimal_compare(left_value, sep)
                right_obj = _parse_decimal_compare(right_value, sep)
                if left_obj is None or right_obj is None:
                    return
        else:  # compareDates
            left_obj = self._parse_compare_date(left_value, plan.date_templates)
            right_obj = self._parse_compare_date(right_value, plan.date_templates)
            if left_obj is None or right_obj is None:
                return
        if not _compare_values(left_obj, right_obj, operator):
            self.writer.add_issue(
                make_issue(
                    display_path,
                    row=record.row,
                    line=record.line,
                    column=plan.left.spec.name,
                    header=plan.left.header,
                    column_index=plan.left.index,
                    check=kind,
                    code="compareFailed",
                    severity=cfg.get("severity", "error"),
                    value=left_value,
                    expected=right_value,
                    message=cfg.get("message"),
                    details={
                        "left": plan.left.spec.name,
                        "right": plan.right.spec.name,
                        "operator": operator,
                        "left_value": left_value,
                        "right_value": right_value,
                    },
                )
            )

    @staticmethod
    def _eval_condition(when: dict[str, Any], value: str) -> bool:
        operator = when["operator"]
        expected = when.get("value")
        if operator == "eq":
            return value == expected
        if operator == "ne":
            return value != expected
        if operator == "in":
            return value in (expected or [])
        if operator == "notIn":
            return value not in (expected or [])
        if operator == "notEmpty":
            return value != ""
        if operator == "empty":
            return value == ""
        return False

    @staticmethod
    def _parse_compare_date(value: str, templates: list[CompiledTemplate]) -> Any:
        for tpl in templates:
            matched, error = tpl.match(value)
            if matched and error is None:
                parsed = tpl.parse_date(value)
                if parsed is not None:
                    return parsed
        return None
# END AI
