# START AI
"""Потоковая запись отчёта (jsonl/json/csv/txt), лимиты деталей, атомарная замена."""

from __future__ import annotations

import csv
import json
import os
from typing import Any, TextIO

from .models import Issue, Limits, Summary, ValidatorError, sanitize_text


REPORT_FORMATS = ("jsonl", "json", "csv", "txt")
CSV_COLUMNS = [
    "type",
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
]


class ReportWriteError(ValidatorError):
    def __init__(self, message: str) -> None:
        super().__init__("reportWriteError", message)


def _status(errors: int, warnings: int, skipped: list[dict[str, str]]) -> str:
    if errors > 0:
        return "errors"
    if warnings > 0:
        return "warnings"
    if skipped:
        return "skipped"
    return "ok"


class FileStats:
    """Счётчики и ограничитель деталей для одного файла."""

    def __init__(self, file_path: str, limits: Limits) -> None:
        self.file = file_path
        self.max_errors_detail = limits.max_errors_detail
        self.max_warnings_detail = limits.max_warnings_detail
        self.records_total = 0
        self.records_checked = 0
        self.errors = 0
        self.warnings = 0
        self.errors_omitted = 0
        self.warnings_omitted = 0
        self.detail_errors_written = 0
        self.detail_warnings_written = 0
        self.by_code: dict[str, int] = {}
        self.by_column: dict[str, int] = {}
        self.skipped: list[dict[str, str]] = []

    def add_record(self, checked: bool) -> None:
        self.records_total += 1
        if checked:
            self.records_checked += 1

    def add_skipped(self, entries: list[dict[str, str]]) -> None:
        self.skipped.extend(entries)

    def add_issue(self, issue: Issue) -> bool:
        """Учесть нарушение; вернуть True, если деталь нужно писать в отчёт."""
        severity = issue.severity if issue.severity in ("error", "warning") else "error"
        if severity == "error":
            self.errors += 1
        else:
            self.warnings += 1
        self.by_code[issue.code] = self.by_code.get(issue.code, 0) + 1
        col_key = issue.column if issue.column is not None else "(file)"
        self.by_column[col_key] = self.by_column.get(col_key, 0) + 1

        if severity == "error":
            if self.max_errors_detail == 0 or self.detail_errors_written < self.max_errors_detail:
                self.detail_errors_written += 1
                return True
            self.errors_omitted += 1
            return False
        if self.max_warnings_detail == 0 or self.detail_warnings_written < self.max_warnings_detail:
            self.detail_warnings_written += 1
            return True
        self.warnings_omitted += 1
        return False

    def to_summary(self, elapsed_ms: int) -> Summary:
        return Summary(
            scope="file",
            file=self.file,
            status=_status(self.errors, self.warnings, self.skipped),
            records_total=self.records_total,
            records_checked=self.records_checked,
            errors=self.errors,
            warnings=self.warnings,
            truncated=self.errors_omitted > 0 or self.warnings_omitted > 0,
            errors_omitted=self.errors_omitted,
            warnings_omitted=self.warnings_omitted,
            elapsed_ms=elapsed_ms,
            by_code=dict(self.by_code),
            by_column=dict(self.by_column),
            skipped=list(self.skipped),
        )


class _RunAggregate:
    def __init__(self) -> None:
        self.records_total = 0
        self.records_checked = 0
        self.errors = 0
        self.warnings = 0
        self.errors_omitted = 0
        self.warnings_omitted = 0
        self.by_code: dict[str, int] = {}
        self.by_column: dict[str, int] = {}
        self.skipped: list[dict[str, str]] = []

    def add(self, summary: Summary) -> None:
        self.records_total += summary.records_total
        self.records_checked += summary.records_checked
        self.errors += summary.errors
        self.warnings += summary.warnings
        self.errors_omitted += summary.errors_omitted
        self.warnings_omitted += summary.warnings_omitted
        for key, value in summary.by_code.items():
            self.by_code[key] = self.by_code.get(key, 0) + value
        for key, value in summary.by_column.items():
            self.by_column[key] = self.by_column.get(key, 0) + value
        self.skipped.extend(summary.skipped)

    def to_summary(self, elapsed_ms: int) -> Summary:
        return Summary(
            scope="run",
            file=None,
            status=_status(self.errors, self.warnings, self.skipped),
            records_total=self.records_total,
            records_checked=self.records_checked,
            errors=self.errors,
            warnings=self.warnings,
            truncated=self.errors_omitted > 0 or self.warnings_omitted > 0,
            errors_omitted=self.errors_omitted,
            warnings_omitted=self.warnings_omitted,
            elapsed_ms=elapsed_ms,
            by_code=dict(self.by_code),
            by_column=dict(self.by_column),
            skipped=list(self.skipped),
        )


def _json_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)


def _stringify_expected(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return sanitize_text(value, 0)
    return json.dumps(value, ensure_ascii=False, default=str)


class ReportWriter:
    """Писатель отчёта: tmp-файл в каталоге цели, лимиты, атомарный os.replace."""

    def __init__(
        self,
        report_path: str,
        report_format: str,
        limits: Limits,
        meta: dict[str, Any],
    ) -> None:
        if report_format not in REPORT_FORMATS:
            raise ValueError(f"Неизвестный формат отчёта: {report_format}")
        self.report_path = report_path
        self.report_format = report_format
        self.limits = limits
        self.meta = meta
        self._tmp_path: str | None = None
        self._fh: TextIO | None = None
        self._csv_writer: Any = None
        self._stats: FileStats | None = None
        self._aggregate = _RunAggregate()
        self._json_errors_written = 0
        self._json_summaries_written = 0
        self._json_deferred_summaries: list[dict[str, Any]] = []
        self._finished = False

    # --- служебные методы -------------------------------------------------
    def _write_error(self, exc: OSError) -> ReportWriteError:
        self.abort()
        return ReportWriteError(f"Ошибка записи отчёта «{self.report_path}»: {exc}")

    def _write(self, text: str) -> None:
        assert self._fh is not None
        self._fh.write(text)

    def _write_json_line(self, obj: dict[str, Any]) -> None:
        self._write(_json_dumps(obj) + "\n")

    def _prepare_error_dict(self, issue: Issue) -> dict[str, Any]:
        data = issue.to_dict()
        data["value"] = sanitize_text(issue.value)
        data["message"] = sanitize_text(issue.message, 0)
        if isinstance(data.get("expected"), str):
            data["expected"] = sanitize_text(data["expected"], 0)
        if isinstance(data.get("header"), str):
            data["header"] = sanitize_text(data["header"], 0)
        return data

    # --- открытие/закрытие ------------------------------------------------
    def open(self) -> "ReportWriter":
        abs_path = os.path.abspath(self.report_path)
        parent = os.path.dirname(abs_path) or "."
        try:
            os.makedirs(parent, exist_ok=True)
        except OSError as exc:
            raise ReportWriteError(
                f"Не удалось создать каталог отчёта «{parent}»: {exc}"
            ) from exc
        base = os.path.basename(abs_path)
        self._tmp_path = os.path.join(parent, f".{base}.{os.getpid()}.tmp")
        tmp_path = self._tmp_path
        try:
            self._fh = open(tmp_path, "w", encoding="utf-8", newline="")
        except OSError as exc:
            self._tmp_path = None
            raise ReportWriteError(
                f"Не удалось открыть временный файл отчёта «{tmp_path}»: {exc}"
            ) from exc
        try:
            if self.report_format == "jsonl":
                self._write_json_line(self.meta)
            elif self.report_format == "json":
                self._write('{"meta":' + _json_dumps(self.meta) + ',"errors":[')
            elif self.report_format == "csv":
                self._csv_writer = csv.writer(self._fh)
                self._csv_writer.writerow(CSV_COLUMNS)
                meta_row = ["meta", "", "", "", "", "", "", "", "", "", "", "", "", _json_dumps(self.meta)]
                self._csv_writer.writerow(meta_row)
            elif self.report_format == "txt":
                self._write(
                    "META run_id={run_id} rule={rule} rule_file={rule_file} format={fmt}\n".format(
                        run_id=self.meta.get("run_id", ""),
                        rule=self.meta.get("rule", ""),
                        rule_file=self.meta.get("rule_file", ""),
                        fmt=self.meta.get("report_format", ""),
                    )
                )
        except OSError as exc:
            raise self._write_error(exc) from exc
        return self

    def abort(self) -> None:
        fh = self._fh
        self._fh = None
        self._csv_writer = None
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass
        if self._tmp_path:
            try:
                os.unlink(self._tmp_path)
            except OSError:
                pass
            self._tmp_path = None

    def _close_tmp(self) -> None:
        if self._fh is not None:
            self._fh.flush()
            self._fh.close()
            self._fh = None
            self._csv_writer = None

    # --- обработка файлов --------------------------------------------------
    def start_file(self, file_path: str) -> None:
        self._stats = FileStats(file_path, self.limits)

    def add_record(self, checked: bool) -> None:
        if self._stats is not None:
            self._stats.add_record(checked)

    def add_skipped(self, entries: list[dict[str, str]]) -> None:
        if self._stats is not None:
            self._stats.add_skipped(entries)

    def add_issue(self, issue: Issue) -> None:
        assert self._stats is not None, "start_file() не вызван"
        include_detail = self._stats.add_issue(issue)
        if not include_detail:
            return
        data = self._prepare_error_dict(issue)
        try:
            if self.report_format == "jsonl":
                self._write_json_line(data)
            elif self.report_format == "json":
                if self._json_errors_written > 0:
                    self._write(",")
                self._write(_json_dumps(data))
                self._json_errors_written += 1
            elif self.report_format == "csv":
                assert self._csv_writer is not None
                self._csv_writer.writerow(
                    [
                        "error",
                        data["file"],
                        data["row"],
                        data["line"],
                        "" if data["column"] is None else data["column"],
                        "" if data["header"] is None else data["header"],
                        "" if data["column_index"] is None else data["column_index"],
                        data["check"],
                        data["code"],
                        data["severity"],
                        data["value"],
                        _stringify_expected(data["expected"]),
                        data["message"],
                        _json_dumps(data["details"]),
                    ]
                )
            elif self.report_format == "txt":
                line = (
                    "[{sev}] file={file} row={row} line={line} column={col} "
                    "code={code} check={check}: {msg}; value={val}"
                ).format(
                    sev=str(data["severity"]).upper(),
                    file=data["file"],
                    row=data["row"],
                    line=data["line"],
                    col=data["column"] if data["column"] is not None else "-",
                    code=data["code"],
                    check=data["check"],
                    msg=data["message"],
                    val=data["value"],
                )
                if data["expected"] not in (None, ""):
                    line += f"; expected={_stringify_expected(data['expected'])}"
                self._write(line + "\n")
        except OSError as exc:
            raise self._write_error(exc) from exc

    def _write_summary_record(self, summary: Summary) -> None:
        data = summary.to_dict()
        if self.report_format == "jsonl":
            self._write_json_line(data)
        elif self.report_format == "json":
            self._json_deferred_summaries.append(data)
        elif self.report_format == "csv":
            assert self._csv_writer is not None
            self._csv_writer.writerow(
                [
                    "summary",
                    summary.file or "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    _json_dumps(data),
                ]
            )
        elif self.report_format == "txt":
            self._write(
                "SUMMARY scope={scope} file={file} status={status} records_total={rt} "
                "records_checked={rc} errors={errors} warnings={warnings} truncated={trunc} "
                "errors_omitted={eo} warnings_omitted={wo}\n".format(
                    scope=summary.scope,
                    file=summary.file or "-",
                    status=summary.status,
                    rt=summary.records_total,
                    rc=summary.records_checked,
                    errors=summary.errors,
                    warnings=summary.warnings,
                    trunc=str(summary.truncated).lower(),
                    eo=summary.errors_omitted,
                    wo=summary.warnings_omitted,
                )
            )

    def end_file(self, elapsed_ms: int) -> Summary:
        assert self._stats is not None, "start_file() не вызван"
        summary = self._stats.to_summary(elapsed_ms)
        try:
            self._write_summary_record(summary)
        except OSError as exc:
            raise self._write_error(exc) from exc
        self._aggregate.add(summary)
        self._stats = None
        return summary

    def finish_run(self, elapsed_ms: int) -> Summary:
        summary = self._aggregate.to_summary(elapsed_ms)
        try:
            if self.report_format == "json":
                self._write('],"summaries":[')
                for item in self._json_deferred_summaries:
                    if self._json_summaries_written > 0:
                        self._write(",")
                    self._write(_json_dumps(item))
                    self._json_summaries_written += 1
                if self._json_summaries_written > 0:
                    self._write(",")
                self._write(_json_dumps(summary.to_dict()))
                self._json_summaries_written += 1
                self._write("]}")
            else:
                self._write_summary_record(summary)
            self._close_tmp()
        except OSError as exc:
            raise self._write_error(exc) from exc
        assert self._tmp_path is not None
        try:
            os.replace(self._tmp_path, self.report_path)
        except OSError as exc:
            self.abort()
            raise ReportWriteError(
                f"Не удалось заменить файл отчёта «{self.report_path}»: {exc}"
            ) from exc
        self._tmp_path = None
        self._finished = True
        return summary
# END AI
