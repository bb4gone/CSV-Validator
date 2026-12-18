# START AI
"""Общие помощники для приёмочных unittest-сценариев A1–A10."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


CODE_DIR = Path(__file__).resolve().parents[1]
DEMO_CSV = CODE_DIR / "data" / "demo.csv"
RULES_JSON = CODE_DIR / "config" / "rules.json"
ROOT_DIR = CODE_DIR.parent

if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))


def run_cli(
    *args: Any, cwd: Path | str | None = None, timeout: int = 180
) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    cmd = [sys.executable, "-m", "validator", *[str(a) for a in args]]
    return subprocess.run(
        cmd,
        cwd=str(cwd or CODE_DIR),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def validate_args(
    config: Path | str,
    rule: str,
    inputs: Iterable[Path | str],
    report: Path | str,
    *extra: Any,
) -> list[str]:
    args: list[str] = ["validate", "--config", str(config), "--rule", rule]
    for item in inputs:
        args.extend(["--input", str(item)])
    args.extend(["--report", str(report)])
    args.extend(str(e) for e in extra)
    return args


def read_jsonl(path: Path | str) -> list[dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def issues(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in records if r.get("type") == "error"]


def error_codes(records: Iterable[dict[str, Any]]) -> list[str]:
    return [r["code"] for r in issues(records)]


def code_counts(records: Iterable[dict[str, Any]]) -> Counter[str]:
    return Counter(error_codes(records))


def summaries(
    records: Iterable[dict[str, Any]], scope: str | None = None
) -> list[dict[str, Any]]:
    result = [r for r in records if r.get("type") == "summary"]
    if scope is not None:
        result = [r for r in result if r.get("scope") == scope]
    return result


def find_issues(records: Iterable[dict[str, Any]], **filters: Any) -> list[dict[str, Any]]:
    result = []
    for rec in issues(records):
        if all(rec.get(key) == value for key, value in filters.items()):
            result.append(rec)
    return result


def write_text(path: Path | str, content: str, encoding: str = "utf-8") -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding=encoding, newline="")
    return p


def write_bytes(path: Path | str, data: bytes) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def write_config(
    tmp_dir: Path | str,
    rules: dict[str, Any],
    limits: dict[str, int] | None = None,
    name: str = "rules.json",
) -> Path:
    data: dict[str, Any] = {"version": 1, "rules": rules}
    if limits is not None:
        data["limits"] = limits
    path = Path(tmp_dir) / name
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2))
    return path


def base_rule(
    columns: list[dict[str, Any]],
    *,
    dialect: dict[str, Any] | None = None,
    header: dict[str, Any] | None = None,
    row_checks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    dialect_cfg: dict[str, Any] = {
        "delimiter": ";",
        "quoteChar": '"',
        "doubleQuote": True,
        "encoding": "utf-8",
        "hasHeader": True,
        "maxFieldSize": 10485760,
    }
    if dialect:
        dialect_cfg.update(dialect)
    header_cfg: dict[str, Any] = {
        "columnOrder": "any",
        "unknownColumns": "warning",
        "duplicateColumns": "error",
        "allowTrailingDelimiter": False,
        "trim": True,
        "caseInsensitive": False,
    }
    if header:
        header_cfg.update(header)
    return {
        "description": "тестовое правило",
        "dialect": dialect_cfg,
        "header": header_cfg,
        "columns": columns,
        "rowChecks": row_checks if row_checks is not None else [{"type": "rowWidth", "severity": "error"}],
    }


def column(
    name: str,
    *,
    header: list[str] | str | None = None,
    required: bool = False,
    allow_empty: bool = True,
    index: int | None = None,
    checks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    spec: dict[str, Any] = {"name": name}
    spec["header"] = header if header is not None else [name]
    if required:
        spec["required"] = True
    if not allow_empty:
        spec["allowEmpty"] = False
    if index is not None:
        spec["index"] = index
    if checks:
        spec["checks"] = checks
    return spec
# END AI
