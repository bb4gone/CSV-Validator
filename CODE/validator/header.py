# START AI
"""Сопоставление колонок заголовка: нормализация, алиасы, дубликаты, порядок."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import ColumnSpec, Issue, Rule, make_issue


def normalize_header(name: str, trim: bool, case_insensitive: bool) -> str:
    if not name:
        return ""
    text = name
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    if trim:
        text = text.strip()
    if case_insensitive:
        text = text.lower()
    return text


@dataclass
class ResolvedColumn:
    spec: ColumnSpec
    index: int | None
    header: str | None
    reason: str | None = None


@dataclass
class HeaderMap:
    columns: list[ResolvedColumn]
    width: int
    header_fields: list[str]
    normalized_headers: list[str]
    issues: list[Issue] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    has_header: bool = True
    duplicate_indices: set[int] = field(default_factory=set)

    def resolved_by_name(self) -> dict[str, ResolvedColumn]:
        return {rc.spec.name: rc for rc in self.columns}


def _check_labels(spec: ColumnSpec) -> list[str]:
    labels: list[str] = []
    if spec.required:
        labels.append("required")
    if spec.allow_empty is False and "allowEmpty" not in labels:
        labels.append("allowEmpty")
    for chk in spec.checks:
        label = chk["type"]
        if label not in labels:
            labels.append(label)
    return labels


def build_header_map(
    rule: Rule,
    header_fields: list[str] | None,
    file_path: str,
    header_line: int = 1,
) -> HeaderMap:
    """Построить карту колонок и зафиксировать ошибки заголовка (file-level)."""
    hcfg = rule.header
    issues: list[Issue] = []
    skipped: list[dict[str, str]] = []

    if not rule.dialect.has_header:
        resolved: list[ResolvedColumn] = []
        width = 0
        for spec in rule.columns:
            idx = spec.index
            resolved.append(ResolvedColumn(spec=spec, index=idx, header=spec.primary_header))
            if idx is not None and idx + 1 > width:
                width = idx + 1
        return HeaderMap(
            columns=resolved,
            width=width,
            header_fields=[],
            normalized_headers=[],
            issues=[],
            skipped=[],
            has_header=False,
        )

    raw_fields = list(header_fields or [])
    norm_fields = [
        normalize_header(name, hcfg.trim, hcfg.case_insensitive) for name in raw_fields
    ]

    first_by_norm: dict[str, int] = {}
    duplicate_indices: set[int] = set()
    declared_norms: set[str] = set()
    for spec in rule.columns:
        for hname in spec.headers:
            norm = normalize_header(hname, hcfg.trim, hcfg.case_insensitive)
            if norm:
                declared_norms.add(norm)

    # Проход по физическим колонкам: пустые имена, дубликаты, неизвестные колонки.
    for idx, norm in enumerate(norm_fields):
        raw = raw_fields[idx] if idx < len(raw_fields) else ""
        if norm == "":
            issues.append(
                make_issue(
                    file_path,
                    row=0,
                    line=header_line,
                    column=None,
                    header=raw,
                    column_index=idx,
                    check="header",
                    code="emptyColumnName",
                    severity="error",
                    value=raw,
                    details={"index": idx},
                )
            )
            continue
        if norm in first_by_norm:
            duplicate_indices.add(idx)
            first_idx = first_by_norm[norm]
            if hcfg.duplicate_columns != "ignore":
                issues.append(
                    make_issue(
                        file_path,
                        row=0,
                        line=header_line,
                        column=None,
                        header=raw,
                        column_index=idx,
                        check="header",
                        code="duplicateColumn",
                        severity=hcfg.duplicate_columns,
                        value=raw,
                        expected=first_idx,
                        details={"first_index": first_idx, "normalized": norm},
                    )
                )
            skipped.append(
                {"column": norm, "check": "header", "reason": "duplicateColumn"}
            )
            continue
        first_by_norm[norm] = idx
        if norm not in declared_norms:
            if hcfg.unknown_columns != "ignore":
                issues.append(
                    make_issue(
                        file_path,
                        row=0,
                        line=header_line,
                        column=None,
                        header=raw,
                        column_index=idx,
                        check="header",
                        code="unknownColumn",
                        severity=hcfg.unknown_columns,
                        value=raw,
                        details={"normalized": norm},
                    )
                )

    # Сопоставление логических полей с физическими колонками.
    resolved = []
    for spec in rule.columns:
        candidate_norms = [
            normalize_header(hname, hcfg.trim, hcfg.case_insensitive)
            for hname in spec.headers
        ]
        candidate_set = {n for n in candidate_norms if n}
        primary_norm = candidate_norms[0] if candidate_norms else ""
        matches = [
            i
            for i, norm in enumerate(norm_fields)
            if norm and i not in duplicate_indices and norm in candidate_set
        ]
        if matches:
            if len(matches) > 1:
                primary_matches = [i for i in matches if norm_fields[i] == primary_norm]
                chosen = primary_matches[0] if primary_matches else matches[0]
                issues.append(
                    make_issue(
                        file_path,
                        row=0,
                        line=header_line,
                        column=None,
                        header=raw_fields[chosen],
                        column_index=chosen,
                        check="header",
                        code="ambiguousColumn",
                        severity="error",
                        value=raw_fields[chosen],
                        details={
                            "logical_column": spec.name,
                            "matches": [
                                {"index": i, "header": raw_fields[i]} for i in matches
                            ],
                            "chosen_index": chosen,
                            "chosen_header": raw_fields[chosen],
                        },
                        context={"column": spec.name},
                    )
                )
                for other in matches:
                    if other != chosen:
                        skipped.append(
                            {
                                "column": spec.name,
                                "check": "header",
                                "reason": "ambiguousColumn",
                            }
                        )
            else:
                chosen = matches[0]
            resolved.append(
                ResolvedColumn(spec=spec, index=chosen, header=raw_fields[chosen])
            )
        else:
            if spec.required:
                issues.append(
                    make_issue(
                        file_path,
                        row=0,
                        line=header_line,
                        column=None,
                        header=spec.primary_header,
                        column_index=None,
                        check="header",
                        code="missingColumn",
                        severity="error",
                        value="",
                        expected=spec.primary_header,
                        details={
                            "logical_column": spec.name,
                            "headers": list(spec.headers),
                        },
                    )
                )
            for label in _check_labels(spec):
                skipped.append(
                    {"column": spec.name, "check": label, "reason": "missingColumn"}
                )
            resolved.append(
                ResolvedColumn(
                    spec=spec,
                    index=None,
                    header=spec.primary_header,
                    reason="missingColumn",
                )
            )

    # Проверка объявленного порядка для columnOrder=strict.
    if hcfg.column_order == "strict":
        present = [rc for rc in resolved if rc.index is not None]
        if len(present) > 1:

            def _norm_actual(rc: ResolvedColumn) -> str:
                name = rc.header if rc.header is not None else rc.spec.primary_header
                return normalize_header(name, hcfg.trim, hcfg.case_insensitive)

            declared_order = [_norm_actual(rc) for rc in present]
            by_index = sorted(present, key=lambda rc: rc.index if rc.index is not None else 0)
            actual_order = [_norm_actual(rc) for rc in by_index]
            if declared_order != actual_order:
                first_diff = next(
                    i
                    for i, (exp, act) in enumerate(zip(declared_order, actual_order))
                    if exp != act
                )
                issues.append(
                    make_issue(
                        file_path,
                        row=0,
                        line=header_line,
                        column=None,
                        header=None,
                        column_index=None,
                        check="header",
                        code="columnOrderMismatch",
                        severity="error",
                        value="",
                        expected=declared_order,
                        details={
                            "expected": declared_order,
                            "actual": actual_order,
                            "first_diff_index": first_diff,
                            "actual_headers": [rc.header for rc in by_index],
                        },
                        context={"expected": declared_order, "actual": actual_order},
                    )
                )

    return HeaderMap(
        columns=resolved,
        width=len(raw_fields),
        header_fields=raw_fields,
        normalized_headers=norm_fields,
        issues=issues,
        skipped=skipped,
        has_header=True,
        duplicate_indices=duplicate_indices,
    )
# END AI
