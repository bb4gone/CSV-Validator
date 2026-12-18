# START AI
"""Модели данных валидатора: ошибки, сводки, правило, конфигурация."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


MAX_VALUE_LEN = 200


class ValidatorError(Exception):
    """Базовая ошибка запуска/конфигурации (приводит к коду возврата 2)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ConfigError(ValidatorError):
    def __init__(self, message: str, code: str = "configInvalid") -> None:
        super().__init__(code, message)


class NoInputError(ValidatorError):
    def __init__(self, message: str) -> None:
        super().__init__("noInput", message)


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:  # noqa: D105
        return "{" + key + "}"


def format_template(template: str, context: dict[str, Any]) -> str:
    """Подставить значения в шаблон message, не падая на отсутствующих ключах."""
    try:
        return str(template).format_map(_SafeDict(context))
    except Exception:
        return str(template)


def sanitize_text(value: Any, max_len: int = MAX_VALUE_LEN) -> str:
    """Экранировать переносы строк и обрезать значение для отчёта."""
    if value is None:
        return ""
    text = str(value)
    text = text.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")
    if max_len and len(text) > max_len:
        text = text[:max_len]
    return text


DEFAULT_MESSAGES: dict[str, str] = {
    "missingColumn": "Отсутствует обязательная колонка «{header}»",
    "unknownColumn": "Неизвестная колонка «{header}»",
    "duplicateColumn": "Дублирующаяся колонка «{header}»",
    "emptyColumnName": "Пустое имя колонки (индекс {column_index})",
    "columnOrderMismatch": (
        "Порядок колонок не соответствует объявленному: ожидается {expected}, получено {actual}"
    ),
    "ambiguousColumn": (
        "Неоднозначная колонка для поля «{column}»: подходят несколько колонок"
    ),
    "unexpectedTrailingDelimiter": "Лишний хвостовой разделитель в строке",
    "rowWidth": "Неверное число колонок в строке: ожидается {expected}, получено {actual}",
    "requiredMissing": "Обязательное поле «{column}» не заполнено",
    "compareFailed": "Нарушено условие сравнения для поля «{column}»",
    "patternMismatch": "Значение поля «{column}» не соответствует шаблону {expected}",
    "notInEnum": "Значение поля «{column}» отсутствует в списке допустимых значений",
    "notNumeric": "Значение поля «{column}» не является числом",
    "outOfRange": "Значение поля «{column}» вне допустимого диапазона",
    "lengthOutOfRange": "Длина значения поля «{column}» вне допустимого диапазона",
    "duplicateValue": "Повторяющееся значение поля «{column}»",
    "formatMismatch": "Формат значения поля «{column}» не соответствует ожидаемому «{expected}»",
    "invalidDate": "Несуществующая дата в поле «{column}»",
    "invalidTime": "Несуществующее время в поле «{column}»",
    "unrecognizedDate": "Нераспознаваемая дата в поле «{column}»",
    "unrecognizedTime": "Нераспознаваемое время в поле «{column}»",
    "emptyColumn": "Колонка «{column}» не содержит непустых значений",
    "parseError": "Ошибка разбора записи CSV: {error}",
    "nullByte": "Обнаружены и удалены NUL-байты (количество: {count})",
    "encodingReplacement": "При декодировании файла обнаружены замены (количество: {count})",
    "fileUnreadable": "Файл невозможно прочитать: {error}",
    "emptyFile": "Файл пуст",
}


def default_message(code: str, context: dict[str, Any]) -> str:
    template = DEFAULT_MESSAGES.get(code, code)
    return format_template(template, context)


@dataclass
class Issue:
    """Одно найденное нарушение (запись error отчёта)."""

    file: str
    row: int
    line: int
    column: str | None
    header: str | None
    column_index: int | None
    check: str
    code: str
    severity: str
    value: str = ""
    expected: Any = None
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "error",
            "file": self.file,
            "row": self.row,
            "line": self.line,
            "column": self.column,
            "header": self.header,
            "column_index": self.column_index,
            "check": self.check,
            "code": self.code,
            "severity": self.severity,
            "value": self.value,
            "expected": self.expected,
            "message": self.message,
            "details": self.details,
        }


def make_issue(
    file: str,
    row: int = 0,
    line: int = 0,
    *,
    column: str | None = None,
    header: str | None = None,
    column_index: int | None = None,
    check: str = "",
    code: str = "",
    severity: str = "error",
    value: Any = "",
    expected: Any = None,
    message: str | None = None,
    details: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> Issue:
    """Фабрика Issue с русским сообщением по умолчанию или шаблоном."""
    ctx: dict[str, Any] = {
        "file": file,
        "row": row,
        "line": line,
        "column": column,
        "header": header,
        "column_index": column_index,
        "check": check,
        "code": code,
        "value": value,
        "expected": expected,
    }
    if context:
        ctx.update(context)
    if message:
        text = format_template(message, ctx)
    else:
        text = default_message(code, ctx)
    return Issue(
        file=file,
        row=row,
        line=line,
        column=column,
        header=header,
        column_index=column_index,
        check=check,
        code=code,
        severity=severity,
        value=str(value) if value is not None else "",
        expected=expected,
        message=text,
        details=dict(details) if details else {},
    )


@dataclass
class Summary:
    """Сводка по файлу или по запуску (запись summary отчёта)."""

    scope: str
    file: str | None = None
    status: str = "ok"
    records_total: int = 0
    records_checked: int = 0
    errors: int = 0
    warnings: int = 0
    truncated: bool = False
    errors_omitted: int = 0
    warnings_omitted: int = 0
    elapsed_ms: int = 0
    by_code: dict[str, int] = field(default_factory=dict)
    by_column: dict[str, int] = field(default_factory=dict)
    skipped: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "summary",
            "scope": self.scope,
            "file": self.file,
            "status": self.status,
            "records_total": self.records_total,
            "records_checked": self.records_checked,
            "errors": self.errors,
            "warnings": self.warnings,
            "truncated": self.truncated,
            "errors_omitted": self.errors_omitted,
            "warnings_omitted": self.warnings_omitted,
            "elapsed_ms": self.elapsed_ms,
            "by_code": dict(self.by_code),
            "by_column": dict(self.by_column),
            "skipped": list(self.skipped),
        }


@dataclass
class DialectConfig:
    delimiter: str = ","
    quotechar: str | None = '"'
    doublequote: bool = True
    encoding: str = "utf-8-sig"
    has_header: bool = True
    max_field_size: int = 10485760
    skip_empty_rows: bool = False
    stop_at_marker: str | None = None


@dataclass
class HeaderConfig:
    column_order: str = "any"
    unknown_columns: str = "warning"
    duplicate_columns: str = "error"
    allow_trailing_delimiter: bool = False
    trim: bool = True
    case_insensitive: bool = False


@dataclass
class ColumnSpec:
    name: str
    headers: list[str]
    index: int | None = None
    required: bool = False
    allow_empty: bool = True
    checks: list[dict[str, Any]] = field(default_factory=list)

    @property
    def primary_header(self) -> str:
        return self.headers[0] if self.headers else self.name


@dataclass
class Rule:
    name: str
    description: str
    dialect: DialectConfig
    header: HeaderConfig
    columns: list[ColumnSpec]
    row_checks: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Limits:
    max_errors_detail: int = 1000
    max_warnings_detail: int = 1000
# END AI
