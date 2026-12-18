# START AI
"""DSL дат/времени: шаблоны фиксированной ширины, календарная проверка, auto-эталон."""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from typing import Any


class FormatTemplateError(ValueError):
    """Некорректный шаблон формата даты/времени."""


# Токены отсортированы по убыванию длины, чтобы длинные распознавались первыми.
_TOKEN_TABLE: list[tuple[str, str, str]] = [
    ("yyyy", "year", r"\d{4}"),
    ("SSS", "millisecond", r"\d{3}"),
    ("dd", "day", r"\d{2}"),
    ("MM", "month", r"\d{2}"),
    ("yy", "year", r"\d{2}"),
    ("HH", "hour", r"\d{2}"),
    ("mm", "minute", r"\d{2}"),
    ("ss", "second", r"\d{2}"),
    ("d", "day", r"\d{1,2}"),
    ("M", "month", r"\d{1,2}"),
    ("H", "hour", r"\d{1,2}"),
    ("m", "minute", r"\d{1,2}"),
    ("s", "second", r"\d{1,2}"),
]

_KIND_ALLOWED_GROUPS: dict[str, set[str]] = {
    "date": {"year", "month", "day"},
    "time": {"hour", "minute", "second", "millisecond"},
    "datetime": {"year", "month", "day", "hour", "minute", "second", "millisecond"},
}

_KIND_REQUIRED_GROUPS: dict[str, set[str]] = {
    "date": {"year", "month", "day"},
    "time": {"hour", "minute"},
    "datetime": {"year", "month", "day", "hour", "minute"},
}


def default_candidates(kind: str) -> list[str]:
    if kind == "date":
        return ["dd.mm.yyyy", "yyyy-mm-dd", "dd.mm.yy", "dd/mm/yyyy"]
    if kind == "time":
        return ["HH:mm:ss", "HH:mm"]
    if kind == "datetime":
        return ["dd.mm.yyyy HH:mm:ss", "yyyy-mm-dd HH:mm:ss", "yyyy-mm-ddTHH:mm:ss"]
    raise FormatTemplateError(f"Неизвестный тип формата: {kind}")


def _tokenize(template: str) -> list[tuple[str | None, str | None]]:
    """Разобрать шаблон на токены и литералы: список (имя токена|None, фрагмент)."""
    if not isinstance(template, str) or not template:
        raise FormatTemplateError("Шаблон формата должен быть непустой строкой")
    result: list[tuple[str | None, str | None]] = []
    i = 0
    n = len(template)
    while i < n:
        matched = False
        for token, _group, pattern in _TOKEN_TABLE:
            if template.startswith(token, i):
                result.append((token, pattern))
                i += len(token)
                matched = True
                break
        if matched:
            continue
        ch = template[i]
        if ch == "T":
            result.append((None, re.escape(ch)))
            i += 1
            continue
        if ch.isalpha() and ord(ch) < 128:
            raise FormatTemplateError(
                f"Неизвестный токен формата в позиции {i}: «{ch}» (шаблон «{template}»)"
            )
        result.append((None, re.escape(ch)))
        i += 1
    return result


_TOKEN_GROUPS: dict[str, str] = {token: group for token, group, _ in _TOKEN_TABLE}


def _resolve_group(token: str, kind: str, prev_token: str | None, next_token: str | None) -> str:
    """Определить группу токена с учётом неоднозначности mm (месяц/минуты)."""
    if token == "MM":
        return "month"
    if token == "mm":
        if kind == "date":
            return "month"
        if kind == "time":
            return "minute"
        if prev_token in ("HH", "H") or next_token in ("ss", "s"):
            return "minute"
        return "month"
    return _TOKEN_GROUPS[token]


def _validate_parts(kind: str, groups: dict[str, str]) -> str | None:
    """Проверить календарную/временную корректность разобранных частей."""
    if kind in ("date", "datetime"):
        year_raw = groups.get("year")
        month_raw = groups.get("month")
        day_raw = groups.get("day")
        if year_raw is None or month_raw is None or day_raw is None:
            return "invalidDate"
        year_val = int(year_raw)
        if len(year_raw) == 2:
            year_val = 2000 + year_val if year_val <= 68 else 1900 + year_val
        try:
            _dt.date(year_val, int(month_raw), int(day_raw))
        except ValueError:
            return "invalidDate"
    if kind in ("time", "datetime"):
        hour = int(groups.get("hour", "0"))
        minute = int(groups.get("minute", "0"))
        second = int(groups.get("second", "0"))
        if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
            return "invalidTime"
    return None


@dataclass
class CompiledTemplate:
    """Скомпилированный шаблон формата: regex фиксированной ширины + валидация."""

    template: str
    kind: str
    regex: re.Pattern[str]
    groups: tuple[str, ...]

    def match(self, value: str) -> tuple[bool, str | None]:
        """(совпал ли regex, код ошибки календаря или None)."""
        m = self.regex.fullmatch(value)
        if not m:
            return (False, None)
        error = _validate_parts(self.kind, m.groupdict())
        return (True, error)

    def parse_date(self, value: str) -> _dt.date | None:
        """Разобрать значение в date (для compareDates); None при несоответствии."""
        if self.kind not in ("date", "datetime"):
            return None
        m = self.regex.fullmatch(value)
        if not m:
            return None
        groups = m.groupdict()
        year_raw = groups.get("year")
        month_raw = groups.get("month")
        day_raw = groups.get("day")
        if year_raw is None or month_raw is None or day_raw is None:
            return None
        year_val = int(year_raw)
        if len(year_raw) == 2:
            year_val = 2000 + year_val if year_val <= 68 else 1900 + year_val
        try:
            return _dt.date(year_val, int(month_raw), int(day_raw))
        except ValueError:
            return None


def compile_template(template: str, kind: str) -> CompiledTemplate:
    """Скомпилировать DSL-шаблон для kind ∈ {date, time, datetime}."""
    if kind not in _KIND_ALLOWED_GROUPS:
        raise FormatTemplateError(f"Неизвестный тип проверки даты/времени: {kind}")
    tokens = _tokenize(template)
    allowed = _KIND_ALLOWED_GROUPS[kind]
    required = _KIND_REQUIRED_GROUPS[kind]
    seen_groups: set[str] = set()
    parts: list[str] = []
    groups_order: list[str] = []
    for index, (token, fragment) in enumerate(tokens):
        if token is None:
            parts.append(fragment or "")
            continue
        prev_token = next(
            (t for t, _ in reversed(tokens[:index]) if t is not None), None
        )
        next_token = next((t for t, _ in tokens[index + 1 :] if t is not None), None)
        group = _resolve_group(token, kind, prev_token, next_token)
        if group not in allowed:
            raise FormatTemplateError(
                f"Токен «{group}» недопустим для формата типа {kind} (шаблон «{template}»)"
            )
        if group in seen_groups:
            raise FormatTemplateError(
                f"Группа «{group}» повторяется в шаблоне «{template}»"
            )
        seen_groups.add(group)
        groups_order.append(group)
        parts.append(f"(?P<{group}>{fragment})")
    missing = required - seen_groups
    if missing:
        raise FormatTemplateError(
            f"В шаблоне «{template}» для типа {kind} не хватает компонентов: {sorted(missing)}"
        )
    try:
        regex = re.compile("".join(parts))
    except re.error as exc:  # pragma: no cover - защита от неожиданных ошибок
        raise FormatTemplateError(f"Не удалось скомпилировать шаблон «{template}»: {exc}") from exc
    return CompiledTemplate(template=template, kind=kind, regex=regex, groups=tuple(groups_order))


@dataclass
class FormatProblem:
    code: str
    expected: Any = None
    details: dict[str, Any] = field(default_factory=dict)


class DateCheckRuntime:
    """Состояние проверки даты/времени одной колонки (включая auto-эталон)."""

    def __init__(
        self,
        kind: str,
        explicit_template: CompiledTemplate | None,
        candidates: list[CompiledTemplate],
        emit_empty_column: bool = True,
    ) -> None:
        self.kind = kind
        self.explicit_template = explicit_template
        self.candidates = candidates
        self.emit_empty_column = emit_empty_column
        self.baseline: CompiledTemplate | None = None
        self.baseline_row: int | None = None
        self.baseline_value: str | None = None
        self.baseline_file: str | None = None
        self.current_file: str = ""
        self.seen_non_empty: bool = False

    @classmethod
    def from_check(cls, check: dict[str, Any]) -> "DateCheckRuntime":
        kind = check["type"]
        explicit = check.get("_template_compiled")
        candidates = check.get("_candidates_compiled") or []
        emit = bool(check.get("emptyColumn", True))
        return cls(kind=kind, explicit_template=explicit, candidates=list(candidates), emit_empty_column=emit)

    def begin_file(self, file_path: str) -> None:
        self.current_file = file_path
        self.seen_non_empty = False

    def _unrecognized_code(self) -> str:
        return "unrecognizedTime" if self.kind == "time" else "unrecognizedDate"

    def check(self, value: str, row: int) -> FormatProblem | None:
        self.seen_non_empty = True
        if self.explicit_template is not None:
            matched, error = self.explicit_template.match(value)
            if not matched:
                return FormatProblem(
                    "formatMismatch",
                    expected=self.explicit_template.template,
                    details={"format": self.explicit_template.template},
                )
            if error:
                return FormatProblem(
                    error,
                    expected=self.explicit_template.template,
                    details={"format": self.explicit_template.template},
                )
            return None
        return self._check_auto(value, row)

    def _check_auto(self, value: str, row: int) -> FormatProblem | None:
        candidate_names = [c.template for c in self.candidates]
        if self.baseline is None:
            invalid_error: FormatProblem | None = None
            for cand in self.candidates:
                matched, error = cand.match(value)
                if not matched:
                    continue
                if error is None:
                    self.baseline = cand
                    self.baseline_row = row
                    self.baseline_value = value
                    self.baseline_file = self.current_file
                    return None
                if invalid_error is None:
                    invalid_error = FormatProblem(
                        error,
                        expected=candidate_names,
                        details={"candidates": candidate_names},
                    )
            if invalid_error is not None:
                return invalid_error
            return FormatProblem(
                self._unrecognized_code(),
                expected=candidate_names,
                details={"candidates": candidate_names},
            )

        matched, error = self.baseline.match(value)
        if matched:
            if error is None:
                return None
            return FormatProblem(
                error,
                expected=self.baseline.template,
                details={"format": self.baseline.template},
            )

        source = {
            "format_source_row": self.baseline_row,
            "format_source_value": self.baseline_value,
            "format_source_file": self.baseline_file,
        }
        for cand in self.candidates:
            matched_other, _ = cand.match(value)
            if matched_other:
                details = {"format": self.baseline.template, "candidate_matched": cand.template}
                details.update(source)
                return FormatProblem("formatMismatch", expected=self.baseline.template, details=details)
        details = {"format": self.baseline.template}
        details.update(source)
        details["candidates"] = candidate_names
        return FormatProblem(self._unrecognized_code(), expected=self.baseline.template, details=details)

    def finish_file(self) -> FormatProblem | None:
        if (
            self.explicit_template is None
            and self.baseline is None
            and not self.seen_non_empty
            and self.emit_empty_column
        ):
            candidate_names = [c.template for c in self.candidates]
            return FormatProblem(
                "emptyColumn",
                expected=candidate_names,
                details={"candidates": candidate_names},
            )
        return None
# END AI
