# START AI
"""Загрузка и строгая валидация JSON-конфигурации правил, выбор правила."""

from __future__ import annotations

import codecs
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from . import formats
from .formats import FormatTemplateError
from .models import (
    ColumnSpec,
    ConfigError,
    DialectConfig,
    HeaderConfig,
    Limits,
    Rule,
)


DEFAULT_RULE_FILE = "config/rules.json"
DEFAULT_MAX_FIELD_SIZE = 10485760
SEVERITIES = ("error", "warning")
POLICIES = ("error", "warning", "ignore")
COMPARE_OPERATORS = {"eq", "ne", "lt", "le", "gt", "ge"}
_SYMBOL_OPERATORS = {
    "==": "eq",
    "=": "eq",
    "!=": "ne",
    "<>": "ne",
    "<": "lt",
    "<=": "le",
    ">": "gt",
    ">=": "ge",
}
REQUIRED_IF_OPERATORS = {"eq", "ne", "in", "notIn", "notEmpty", "empty"}

_CHECK_ALLOWED_KEYS: dict[str, set[str]] = {
    "string": {"minLength", "maxLength"},
    "regex": {"pattern", "flags"},
    "enum": {"values", "caseInsensitive"},
    "integer": {"min", "max"},
    "number": {"min", "max"},
    "decimal": {"decimalSeparator", "allowSign", "min", "max"},
    "unique": {"scope", "backend"},
    "date": {"format", "candidates", "inferScope", "emptyColumn"},
    "time": {"format", "candidates", "inferScope", "emptyColumn"},
    "datetime": {"format", "candidates", "inferScope", "emptyColumn"},
    "required": set(),
    "allowEmpty": set(),
}


@dataclass
class Config:
    path: str
    raw_text: str
    limits: Limits
    rules: dict[str, Rule]

    def get_rule(self, name: str) -> Rule:
        if name not in self.rules:
            raise ConfigError(
                f"Правило «{name}» не найдено в конфигурации «{self.path}»",
                code="unknownRule",
            )
        return self.rules[name]


def _fail(where: str, message: str) -> None:
    raise ConfigError(f"{where}: {message}")


def _require_dict(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(where, "ожидается объект JSON")
    return value


def _check_allowed_keys(obj: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(obj.keys()) - allowed)
    if unknown:
        _fail(where, f"неизвестные ключи: {', '.join(unknown)}")


def _require_bool(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        _fail(where, "ожидается true/false")
    return value


def _require_int(value: Any, where: str, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(where, "ожидается целое число")
    if minimum is not None and value < minimum:
        _fail(where, f"значение должно быть >= {minimum}")
    return value


def _optional_bool(obj: dict[str, Any], key: str, default: bool, where: str) -> bool:
    if key not in obj:
        return default
    return _require_bool(obj[key], f"{where}.{key}")


def _parse_constrained_policy(value: Any, default: str, where: str) -> str:
    if value is None:
        return default
    if not isinstance(value, str) or value not in POLICIES:
        _fail(where, f"ожидается одно из значений: {', '.join(POLICIES)}")
    return value


def _parse_severity(value: Any, where: str) -> str:
    if value is None:
        return "error"
    if not isinstance(value, str) or value not in SEVERITIES:
        _fail(where, "severity должен быть error или warning")
    return value


def _parse_decimal_param(value: Any, where: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        _fail(where, "ожидается число")
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError):
        _fail(where, "ожидается число")
    if not dec.is_finite():
        _fail(where, "число должно быть конечным")
    return dec


def _parse_limits(data: Any) -> Limits:
    if data is None:
        return Limits()
    obj = _require_dict(data, "limits")
    _check_allowed_keys(obj, {"maxErrorsDetail", "maxWarningsDetail"}, "limits")
    max_errors = Limits().max_errors_detail
    max_warnings = Limits().max_warnings_detail
    if "maxErrorsDetail" in obj:
        max_errors = _require_int(obj["maxErrorsDetail"], "limits.maxErrorsDetail", 0)
    if "maxWarningsDetail" in obj:
        max_warnings = _require_int(obj["maxWarningsDetail"], "limits.maxWarningsDetail", 0)
    return Limits(max_errors_detail=max_errors, max_warnings_detail=max_warnings)


def _parse_dialect(data: Any, where: str) -> DialectConfig:
    defaults = DialectConfig()
    if data is None:
        return defaults
    obj = _require_dict(data, where)
    _check_allowed_keys(
        obj,
        {
            "delimiter",
            "quoteChar",
            "doubleQuote",
            "encoding",
            "hasHeader",
            "maxFieldSize",
            "skipEmptyRows",
            "stopAtMarker",
        },
        where,
    )
    delimiter = obj.get("delimiter", defaults.delimiter)
    if not isinstance(delimiter, str) or len(delimiter) != 1 or delimiter in "\r\n\x00":
        _fail(f"{where}.delimiter", "ожидается один печатный символ")

    quote_raw = obj.get("quoteChar", defaults.quotechar)
    quotechar: str | None
    if quote_raw is None or quote_raw == "":
        quotechar = None
    elif isinstance(quote_raw, str) and len(quote_raw) == 1 and quote_raw not in "\r\n\x00":
        quotechar = quote_raw
    else:
        _fail(f"{where}.quoteChar", "ожидается один символ, пустая строка или null")

    if quotechar is not None and quotechar == delimiter:
        _fail(f"{where}.quoteChar", "символ кавычек не может совпадать с разделителем")

    doublequote = _optional_bool(obj, "doubleQuote", defaults.doublequote, where)

    encoding = obj.get("encoding", defaults.encoding)
    if not isinstance(encoding, str) or not encoding:
        _fail(f"{where}.encoding", "ожидается непустая строка кодировки")
    if encoding != "auto":
        try:
            info = codecs.lookup(encoding)
        except LookupError:
            _fail(f"{where}.encoding", f"неизвестная кодировка «{encoding}»")
        if not getattr(info, "_is_text_encoding", True):
            _fail(f"{where}.encoding", f"кодировка «{encoding}» не является текстовой")

    has_header = _optional_bool(obj, "hasHeader", defaults.has_header, where)
    max_field = obj.get("maxFieldSize", defaults.max_field_size)
    max_field = _require_int(max_field, f"{where}.maxFieldSize", 1)
    skip_empty_rows = _optional_bool(
        obj, "skipEmptyRows", defaults.skip_empty_rows, where
    )
    stop_marker = obj.get("stopAtMarker", defaults.stop_at_marker)
    if stop_marker is not None:
        if not isinstance(stop_marker, str) or not stop_marker.strip():
            _fail(f"{where}.stopAtMarker", "ожидается непустая строка или null")
        stop_marker = stop_marker.strip()
    return DialectConfig(
        delimiter=delimiter,
        quotechar=quotechar,
        doublequote=doublequote,
        encoding=encoding,
        has_header=has_header,
        max_field_size=max_field,
        skip_empty_rows=skip_empty_rows,
        stop_at_marker=stop_marker,
    )


def _parse_header(data: Any, where: str) -> HeaderConfig:
    defaults = HeaderConfig()
    if data is None:
        return defaults
    obj = _require_dict(data, where)
    _check_allowed_keys(
        obj,
        {
            "columnOrder",
            "unknownColumns",
            "duplicateColumns",
            "allowTrailingDelimiter",
            "trim",
            "caseInsensitive",
        },
        where,
    )
    column_order = obj.get("columnOrder", defaults.column_order)
    if not isinstance(column_order, str) or column_order not in ("any", "strict"):
        _fail(f"{where}.columnOrder", "ожидается any или strict")
    unknown = _parse_constrained_policy(
        obj.get("unknownColumns"), defaults.unknown_columns, f"{where}.unknownColumns"
    )
    duplicate = _parse_constrained_policy(
        obj.get("duplicateColumns"), defaults.duplicate_columns, f"{where}.duplicateColumns"
    )
    return HeaderConfig(
        column_order=column_order,
        unknown_columns=unknown,
        duplicate_columns=duplicate,
        allow_trailing_delimiter=_optional_bool(
            obj, "allowTrailingDelimiter", defaults.allow_trailing_delimiter, where
        ),
        trim=_optional_bool(obj, "trim", defaults.trim, where),
        case_insensitive=_optional_bool(obj, "caseInsensitive", defaults.case_insensitive, where),
    )


def _parse_regex_check(chk: dict[str, Any], where: str, result: dict[str, Any]) -> None:
    pattern = chk.get("pattern")
    if not isinstance(pattern, str) or pattern == "":
        _fail(f"{where}.pattern", "ожидается непустая строка регулярного выражения")
    flags_raw = chk.get("flags", "")
    if not isinstance(flags_raw, str) or any(c not in "ims" for c in flags_raw):
        _fail(f"{where}.flags", "допустимы только символы i, m, s")
    flags = 0
    if "i" in flags_raw:
        flags |= re.IGNORECASE
    if "m" in flags_raw:
        flags |= re.MULTILINE
    if "s" in flags_raw:
        flags |= re.DOTALL
    try:
        compiled = re.compile(pattern, flags)
    except re.error as exc:
        _fail(f"{where}.pattern", f"некомпилируемое регулярное выражение: {exc}")
    result["pattern"] = pattern
    result["_regex"] = compiled


def _parse_enum_check(chk: dict[str, Any], where: str, result: dict[str, Any]) -> None:
    values = chk.get("values")
    if not isinstance(values, list) or not values:
        _fail(f"{where}.values", "ожидается непустой список строк")
    for idx, val in enumerate(values):
        if not isinstance(val, str):
            _fail(f"{where}.values[{idx}]", "ожидается строка")
    case_insensitive = _optional_bool(chk, "caseInsensitive", False, where)
    normalized = [v.lower() for v in values] if case_insensitive else list(values)
    result["values"] = list(values)
    result["caseInsensitive"] = case_insensitive
    result["_values_set"] = set(normalized)


def _parse_string_check(chk: dict[str, Any], where: str, result: dict[str, Any]) -> None:
    min_len: int | None = None
    max_len: int | None = None
    if "minLength" in chk:
        min_len = _require_int(chk["minLength"], f"{where}.minLength", 0)
        result["minLength"] = min_len
    if "maxLength" in chk:
        max_len = _require_int(chk["maxLength"], f"{where}.maxLength", 0)
        result["maxLength"] = max_len
    if min_len is None and max_len is None:
        _fail(where, "нужен хотя бы один из параметров minLength/maxLength")
    if min_len is not None and max_len is not None and min_len > max_len:
        _fail(where, "minLength не может быть больше maxLength")
    result["_min_len"] = min_len
    result["_max_len"] = max_len


def _parse_numeric_check(chk: dict[str, Any], where: str, result: dict[str, Any]) -> None:
    min_dec: Decimal | None = None
    max_dec: Decimal | None = None
    if "min" in chk:
        min_dec = _parse_decimal_param(chk["min"], f"{where}.min")
        result["min"] = str(chk["min"])
    if "max" in chk:
        max_dec = _parse_decimal_param(chk["max"], f"{where}.max")
        result["max"] = str(chk["max"])
    if min_dec is not None and max_dec is not None and min_dec > max_dec:
        _fail(where, "min не может быть больше max")
    result["_min_dec"] = min_dec
    result["_max_dec"] = max_dec


def _parse_integer_check(chk: dict[str, Any], where: str, result: dict[str, Any]) -> None:
    min_val: int | None = None
    max_val: int | None = None
    if "min" in chk:
        min_val = _require_int(chk["min"], f"{where}.min")
        result["min"] = min_val
    if "max" in chk:
        max_val = _require_int(chk["max"], f"{where}.max")
        result["max"] = max_val
    if min_val is not None and max_val is not None and min_val > max_val:
        _fail(where, "min не может быть больше max")
    result["_min_int"] = min_val
    result["_max_int"] = max_val


def _parse_decimal_check(chk: dict[str, Any], where: str, result: dict[str, Any]) -> None:
    separator = chk.get("decimalSeparator", ",")
    if (
        not isinstance(separator, str)
        or len(separator) != 1
        or separator.isdigit()
        or separator in "+- \t\r\n"
    ):
        _fail(f"{where}.decimalSeparator", "ожидается один символ-разделитель (не цифра и не знак)")
    allow_sign = _optional_bool(chk, "allowSign", True, where)
    min_dec: Decimal | None = None
    max_dec: Decimal | None = None
    if "min" in chk:
        min_dec = _parse_decimal_param(chk["min"], f"{where}.min")
        result["min"] = str(chk["min"])
    if "max" in chk:
        max_dec = _parse_decimal_param(chk["max"], f"{where}.max")
        result["max"] = str(chk["max"])
    if min_dec is not None and max_dec is not None and min_dec > max_dec:
        _fail(where, "min не может быть больше max")
    sign_part = r"[+-]?" if allow_sign else ""
    pattern = re.compile(rf"^{sign_part}\d+(?:{re.escape(separator)}\d+)?$")
    result["decimalSeparator"] = separator
    result["allowSign"] = allow_sign
    result["_decimal_regex"] = pattern
    result["_decimal_separator"] = separator
    result["_min_dec"] = min_dec
    result["_max_dec"] = max_dec


def _parse_unique_check(chk: dict[str, Any], where: str, result: dict[str, Any]) -> None:
    scope = chk.get("scope", "file")
    if not isinstance(scope, str) or scope not in ("file", "run"):
        _fail(f"{where}.scope", "ожидается file или run")
    backend = chk.get("backend", "sqlite")
    if not isinstance(backend, str) or backend not in ("sqlite", "memory"):
        _fail(f"{where}.backend", "ожидается sqlite или memory")
    result["scope"] = scope
    result["backend"] = backend


def _parse_date_check(
    chk: dict[str, Any], where: str, kind: str, result: dict[str, Any]
) -> None:
    fmt = chk.get("format", "auto")
    if not isinstance(fmt, str) or not fmt:
        _fail(f"{where}.format", "ожидается непустая строка или auto")
    empty_column = _optional_bool(chk, "emptyColumn", True, where)
    result["emptyColumn"] = empty_column
    if fmt != "auto":
        if "candidates" in chk:
            _fail(where, "candidates допустим только при format=auto")
        if "inferScope" in chk:
            _fail(where, "inferScope допустим только при format=auto")
        try:
            compiled = formats.compile_template(fmt, kind)
        except FormatTemplateError as exc:
            _fail(f"{where}.format", str(exc))
        result["format"] = fmt
        result["_template_compiled"] = compiled
        return

    infer_scope = chk.get("inferScope", "file")
    if not isinstance(infer_scope, str) or infer_scope not in ("file", "run"):
        _fail(f"{where}.inferScope", "ожидается file или run")
    candidates_raw = chk.get("candidates")
    if candidates_raw is None:
        candidates = formats.default_candidates(kind)
    else:
        if not isinstance(candidates_raw, list) or not candidates_raw:
            _fail(f"{where}.candidates", "ожидается непустой список форматов")
        candidates = []
        for idx, item in enumerate(candidates_raw):
            if not isinstance(item, str) or not item:
                _fail(f"{where}.candidates[{idx}]", "ожидается непустая строка формата")
            if item == "auto":
                _fail(f"{where}.candidates[{idx}]", "auto недопустим внутри candidates")
            if item in candidates:
                _fail(f"{where}.candidates[{idx}]", f"формат «{item}» указан повторно")
            candidates.append(item)
    compiled_list: list[formats.CompiledTemplate] = []
    for idx, item in enumerate(candidates):
        try:
            compiled_list.append(formats.compile_template(item, kind))
        except FormatTemplateError as exc:
            _fail(f"{where}.candidates[{idx}]", str(exc))
    result["format"] = "auto"
    result["candidates"] = candidates
    result["inferScope"] = infer_scope
    result["_candidates_compiled"] = compiled_list


def _parse_check(chk: Any, where: str) -> dict[str, Any]:
    obj = _require_dict(chk, where)
    type_raw = obj.get("type")
    if not isinstance(type_raw, str) or type_raw not in _CHECK_ALLOWED_KEYS:
        _fail(f"{where}.type", f"неизвестный тип проверки: {type_raw!r}")
    kind = type_raw
    allowed = {"type", "severity", "message"} | _CHECK_ALLOWED_KEYS[kind]
    _check_allowed_keys(obj, allowed, where)
    severity = _parse_severity(obj.get("severity"), f"{where}.severity")
    result: dict[str, Any] = {"type": kind, "severity": severity}
    if "message" in obj:
        message = obj["message"]
        if not isinstance(message, str) or not message:
            _fail(f"{where}.message", "ожидается непустая строка шаблона")
        result["message"] = message
    if kind == "string":
        _parse_string_check(obj, where, result)
    elif kind == "regex":
        _parse_regex_check(obj, where, result)
    elif kind == "enum":
        _parse_enum_check(obj, where, result)
    elif kind == "integer":
        _parse_integer_check(obj, where, result)
    elif kind == "number":
        _parse_numeric_check(obj, where, result)
    elif kind == "decimal":
        _parse_decimal_check(obj, where, result)
    elif kind == "unique":
        _parse_unique_check(obj, where, result)
    elif kind in ("date", "time", "datetime"):
        _parse_date_check(obj, where, kind, result)
    elif kind in ("required", "allowEmpty"):
        pass
    return result


def _parse_columns(
    columns_raw: Any, has_header: bool, where: str
) -> list[ColumnSpec]:
    if not isinstance(columns_raw, list) or not columns_raw:
        _fail(f"{where}.columns", "ожидается непустой список колонок")
    columns: list[ColumnSpec] = []
    names: set[str] = set()
    used_indexes: set[int] = set()
    for idx, item in enumerate(columns_raw):
        cwhere = f"{where}.columns[{idx}]"
        obj = _require_dict(item, cwhere)
        _check_allowed_keys(
            obj, {"name", "header", "index", "required", "allowEmpty", "checks", "description"}, cwhere
        )
        name = obj.get("name")
        if not isinstance(name, str) or not name.strip():
            _fail(f"{cwhere}.name", "ожидается непустое имя поля")
        if name in names:
            _fail(f"{cwhere}.name", f"поле «{name}» объявлено повторно")
        names.add(name)

        headers_raw = obj.get("header", name)
        if isinstance(headers_raw, str):
            headers = [headers_raw]
        elif isinstance(headers_raw, list) and headers_raw:
            headers = headers_raw
        else:
            _fail(f"{cwhere}.header", "ожидается строка или непустой список строк")
        for h_idx, hname in enumerate(headers):
            if not isinstance(hname, str) or not hname.strip():
                _fail(f"{cwhere}.header[{h_idx}]", "ожидается непустое имя заголовка")

        index: int | None = None
        if "index" in obj:
            index = _require_int(obj["index"], f"{cwhere}.index", 0)
            if index in used_indexes:
                _fail(f"{cwhere}.index", f"индекс {index} уже занят другой колонкой")
            used_indexes.add(index)
        if has_header:
            if index is not None:
                _fail(f"{cwhere}.index", "index допустим только при hasHeader=false")
        else:
            if index is None:
                _fail(f"{cwhere}.index", "index обязателен при hasHeader=false")

        required = _optional_bool(obj, "required", False, cwhere)
        allow_empty = _optional_bool(obj, "allowEmpty", True, cwhere)
        checks_raw = obj.get("checks", [])
        if not isinstance(checks_raw, list):
            _fail(f"{cwhere}.checks", "ожидается список проверок")
        checks: list[dict[str, Any]] = []
        for chk_idx, chk in enumerate(checks_raw):
            checks.append(_parse_check(chk, f"{cwhere}.checks[{chk_idx}]"))
        columns.append(
            ColumnSpec(
                name=name,
                headers=list(headers),
                index=index,
                required=required,
                allow_empty=allow_empty,
                checks=checks,
            )
        )
    return columns


def _normalize_operator(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value:
        _fail(where, "ожидается оператор сравнения")
    op = _SYMBOL_OPERATORS.get(value, value)
    if op not in COMPARE_OPERATORS:
        _fail(where, f"неизвестный оператор сравнения: {value!r}")
    return op


def _parse_row_check(
    item: Any, where: str, column_names: set[str]
) -> dict[str, Any]:
    obj = _require_dict(item, where)
    type_raw = obj.get("type")
    if not isinstance(type_raw, str) or type_raw not in (
        "rowWidth",
        "compare",
        "compareDates",
        "requiredIf",
    ):
        _fail(f"{where}.type", f"неизвестный тип построчной проверки: {type_raw!r}")
    allowed_map: dict[str, set[str]] = {
        "rowWidth": {"type", "severity", "message", "expected"},
        "compare": {
            "type",
            "severity",
            "message",
            "left",
            "right",
            "operator",
            "as",
            "decimalSeparator",
            "skipIfEmpty",
        },
        "compareDates": {
            "type",
            "severity",
            "message",
            "left",
            "right",
            "operator",
            "format",
            "skipIfEmpty",
        },
        "requiredIf": {"type", "severity", "message", "field", "when"},
    }
    _check_allowed_keys(obj, allowed_map[type_raw], where)
    result: dict[str, Any] = {
        "type": type_raw,
        "severity": _parse_severity(obj.get("severity"), f"{where}.severity"),
    }
    if "message" in obj:
        message = obj["message"]
        if not isinstance(message, str) or not message:
            _fail(f"{where}.message", "ожидается непустая строка шаблона")
        result["message"] = message

    if type_raw == "rowWidth":
        if "expected" in obj:
            result["_expected"] = _require_int(obj["expected"], f"{where}.expected", 0)
        return result

    if type_raw == "compare":
        for key in ("left", "right"):
            value = obj.get(key)
            if not isinstance(value, str) or value not in column_names:
                _fail(f"{where}.{key}", f"неизвестное логическое поле: {value!r}")
            result[key] = value
        result["operator"] = _normalize_operator(obj.get("operator"), f"{where}.operator")
        as_mode = obj.get("as", "string")
        if not isinstance(as_mode, str) or as_mode not in ("string", "number", "decimal"):
            _fail(f"{where}.as", "ожидается string, number или decimal")
        result["as"] = as_mode
        sep = obj.get("decimalSeparator", ",")
        if not isinstance(sep, str) or len(sep) != 1:
            _fail(f"{where}.decimalSeparator", "ожидается один символ")
        result["decimalSeparator"] = sep
        result["skipIfEmpty"] = _optional_bool(obj, "skipIfEmpty", True, where)
        return result

    if type_raw == "compareDates":
        for key in ("left", "right"):
            value = obj.get(key)
            if not isinstance(value, str) or value not in column_names:
                _fail(f"{where}.{key}", f"неизвестное логическое поле: {value!r}")
            result[key] = value
        result["operator"] = _normalize_operator(obj.get("operator"), f"{where}.operator")
        fmt = obj.get("format")
        if fmt is not None:
            if not isinstance(fmt, str) or not fmt:
                _fail(f"{where}.format", "ожидается непустая строка формата")
            if fmt != "auto":
                try:
                    result["_template_compiled"] = formats.compile_template(fmt, "date")
                except FormatTemplateError as exc:
                    _fail(f"{where}.format", str(exc))
            result["format"] = fmt
        result["skipIfEmpty"] = _optional_bool(obj, "skipIfEmpty", True, where)
        return result

    if type_raw == "requiredIf":
        field = obj.get("field")
        if not isinstance(field, str) or field not in column_names:
            _fail(f"{where}.field", f"неизвестное логическое поле: {field!r}")
        result["field"] = field
        when = _require_dict(obj.get("when"), f"{where}.when")
        _check_allowed_keys(when, {"field", "operator", "value"}, f"{where}.when")
        when_field = when.get("field")
        if not isinstance(when_field, str) or when_field not in column_names:
            _fail(f"{where}.when.field", f"неизвестное логическое поле: {when_field!r}")
        op = when.get("operator")
        if not isinstance(op, str) or op not in REQUIRED_IF_OPERATORS:
            _fail(
                f"{where}.when.operator",
                f"ожидается одно из значений: {', '.join(sorted(REQUIRED_IF_OPERATORS))}",
            )
        when_norm: dict[str, Any] = {"field": when_field, "operator": op}
        if op in ("in", "notIn"):
            vals = when.get("value")
            if not isinstance(vals, list) or not vals:
                _fail(f"{where}.when.value", "ожидается непустой список значений")
            when_norm["value"] = [str(v) for v in vals]
        elif op in ("eq", "ne"):
            if "value" not in when:
                _fail(f"{where}.when.value", "ожидается значение для сравнения")
            when_norm["value"] = str(when["value"])
        else:
            if "value" in when:
                _fail(f"{where}.when.value", "значение не используется для этого оператора")
        result["when"] = when_norm
        return result

    return result  # pragma: no cover


def _parse_row_checks(
    row_checks_raw: Any, column_names: set[str], where: str
) -> list[dict[str, Any]]:
    if row_checks_raw is None:
        return []
    if not isinstance(row_checks_raw, list):
        _fail(f"{where}.rowChecks", "ожидается список проверок")
    result: list[dict[str, Any]] = []
    for idx, item in enumerate(row_checks_raw):
        result.append(_parse_row_check(item, f"{where}.rowChecks[{idx}]", column_names))
    return result


def _parse_rule(name: str, data: Any, config_path: str) -> Rule:
    where = f"{config_path}: rules.{name}"
    obj = _require_dict(data, where)
    _check_allowed_keys(obj, {"description", "dialect", "header", "columns", "rowChecks"}, where)
    description = obj.get("description", "")
    if not isinstance(description, str):
        _fail(f"{where}.description", "ожидается строка")
    dialect = _parse_dialect(obj.get("dialect"), f"{where}.dialect")
    header = _parse_header(obj.get("header"), f"{where}.header")
    columns = _parse_columns(obj.get("columns"), dialect.has_header, where)
    column_names = {c.name for c in columns}
    row_checks = _parse_row_checks(obj.get("rowChecks"), column_names, where)
    return Rule(
        name=name,
        description=description,
        dialect=dialect,
        header=header,
        columns=columns,
        row_checks=row_checks,
    )


def load_config(path: str) -> Config:
    """Загрузить и провалидировать JSON-конфигурацию (включая regex и шаблоны дат)."""
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            raw = fh.read()
    except OSError as exc:
        raise ConfigError(f"Не удалось прочитать конфигурацию «{path}»: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Некорректный JSON в конфигурации «{path}»: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: ожидается объект JSON верхнего уровня")
    _check_allowed_keys(data, {"version", "limits", "rules"}, path)
    if "version" in data and data["version"] != 1:
        _fail(f"{path}.version", "поддерживается только версия 1")
    limits = _parse_limits(data.get("limits"))
    rules_raw = data.get("rules")
    if not isinstance(rules_raw, dict) or not rules_raw:
        _fail(f"{path}.rules", "ожидается непустой объект правил")
    rules: dict[str, Rule] = {}
    for rule_name, rule_data in rules_raw.items():
        if not isinstance(rule_name, str) or not rule_name.strip():
            _fail(f"{path}.rules", "имя правила должно быть непустой строкой")
        rules[rule_name] = _parse_rule(rule_name, rule_data, path)
    return Config(path=path, raw_text=raw, limits=limits, rules=rules)
# END AI
