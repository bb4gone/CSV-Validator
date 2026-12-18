# START AI
"""CLI валидатора: validate / list-rules / check-config."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import os
import sys
import time
from typing import Any, Sequence

from . import TOOL_VERSION
from .checks import RunContext, ValidatorEngine
from .config import DEFAULT_RULE_FILE, Config, load_config
from .models import Limits, NoInputError, ValidatorError
from .report import REPORT_FORMATS, ReportWriter


def _non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("ожидается целое число >= 0") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("ожидается целое число >= 0")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="validator",
        description="Валидатор CSV-файлов по декларативным правилам из JSON-конфигурации",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Проверить файлы и/или каталоги выбранным правилом")
    p_val.add_argument("--config", default=DEFAULT_RULE_FILE, help="путь к JSON-конфигурации правил")
    p_val.add_argument("--rule", required=True, help="имя правила из конфигурации")
    p_val.add_argument(
        "--input",
        dest="inputs",
        action="extend",
        nargs="+",
        required=True,
        metavar="PATH",
        help="входной файл или каталог (можно повторять)",
    )
    p_val.add_argument("--recursive", action="store_true", help="обход подкаталогов")
    p_val.add_argument(
        "--glob",
        dest="glob_pattern",
        default="*.csv",
        help="маска файлов для каталогов (по умолчанию *.csv, регистронезависимо)",
    )
    p_val.add_argument("--report", default="validator-report.jsonl", help="путь к файлу отчёта")
    p_val.add_argument(
        "--report-format",
        choices=REPORT_FORMATS,
        default=None,
        help="формат отчёта (по умолчанию jsonl)",
    )
    p_val.add_argument(
        "--max-errors-detail",
        type=_non_negative_int,
        default=None,
        help="лимит деталей ошибок на файл (0 — без лимита)",
    )
    p_val.add_argument(
        "--max-warnings-detail",
        type=_non_negative_int,
        default=None,
        help="лимит деталей предупреждений на файл (0 — без лимита)",
    )
    p_val.add_argument("--quiet", action="store_true", help="не печатать сводку, только путь к отчёту")

    p_list = sub.add_parser("list-rules", help="Показать доступные правила")
    p_list.add_argument("--config", default=DEFAULT_RULE_FILE)

    p_check = sub.add_parser("check-config", help="Проверить конфигурацию без обработки данных")
    p_check.add_argument("--config", default=DEFAULT_RULE_FILE)
    return parser


def _excluded_from_inputs(
    abs_path: str, report_abs: str, report_dir_abs: str, report_base: str
) -> bool:
    if os.path.normcase(abs_path) == os.path.normcase(report_abs):
        return True
    parent = os.path.dirname(abs_path)
    base = os.path.basename(abs_path)
    if os.path.normcase(parent) == os.path.normcase(report_dir_abs):
        if base.startswith("." + report_base + ".") and base.endswith(".tmp"):
            return True
    return False


def resolve_inputs(
    raw_inputs: Sequence[str],
    recursive: bool,
    glob_pattern: str,
    report_path: str,
) -> list[str]:
    """Развернуть каталоги, отфильтровать/исключить отчёт, дедуплицировать и отсортировать."""
    report_abs = os.path.abspath(report_path)
    report_dir_abs = os.path.dirname(report_abs)
    report_base = os.path.basename(report_abs)
    glob_lower = glob_pattern.lower()

    found: dict[str, str] = {}

    def add_file(display_path: str) -> None:
        abs_path = os.path.abspath(display_path)
        if _excluded_from_inputs(abs_path, report_abs, report_dir_abs, report_base):
            return
        key = os.path.normcase(abs_path)
        if key in found:
            return
        found[key] = os.path.normpath(display_path)

    for raw in raw_inputs:
        if not os.path.exists(raw):
            raise NoInputError(f"Входной путь не найден: {raw}")
        if os.path.isdir(raw):
            if recursive:
                for dirpath, dirnames, filenames in os.walk(raw):
                    dirnames.sort(key=lambda s: s.lower())
                    for name in sorted(filenames, key=lambda s: s.lower()):
                        if fnmatch.fnmatch(name.lower(), glob_lower):
                            add_file(os.path.join(dirpath, name))
            else:
                try:
                    entries = sorted(os.listdir(raw), key=lambda s: s.lower())
                except OSError as exc:
                    raise NoInputError(f"Не удалось прочитать каталог «{raw}»: {exc}") from exc
                for name in entries:
                    full = os.path.join(raw, name)
                    if os.path.isfile(full) and fnmatch.fnmatch(name.lower(), glob_lower):
                        add_file(full)
        elif os.path.isfile(raw):
            add_file(raw)
        else:
            raise NoInputError(f"Входной путь не является файлом или каталогом: {raw}")

    if not found:
        raise NoInputError("Не найдено входных файлов для проверки")
    files = list(found.values())
    files.sort(key=lambda p: os.path.normcase(os.path.abspath(p)))
    return files


def _make_run_id(
    rule_name: str,
    config: Config,
    inputs: Sequence[str],
    report_format: str,
    limits: Limits,
) -> str:
    digest = hashlib.sha256()
    digest.update(rule_name.encode("utf-8"))
    digest.update(b"\0")
    digest.update(config.raw_text.encode("utf-8"))
    digest.update(b"\0")
    digest.update(report_format.encode("utf-8"))
    digest.update(b"\0")
    digest.update(f"{limits.max_errors_detail}:{limits.max_warnings_detail}".encode("utf-8"))
    digest.update(b"\0")
    for path in inputs:
        digest.update(os.path.normcase(os.path.abspath(path)).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def cmd_validate(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    rule = config.get_rule(args.rule)
    max_errors = (
        args.max_errors_detail
        if args.max_errors_detail is not None
        else config.limits.max_errors_detail
    )
    max_warnings = (
        args.max_warnings_detail
        if args.max_warnings_detail is not None
        else config.limits.max_warnings_detail
    )
    limits = Limits(max_errors_detail=max_errors, max_warnings_detail=max_warnings)
    report_format = args.report_format or "jsonl"
    inputs = resolve_inputs(args.inputs, args.recursive, args.glob_pattern, args.report)

    meta: dict[str, Any] = {
        "type": "meta",
        "run_id": _make_run_id(args.rule, config, inputs, report_format, limits),
        "rule": rule.name,
        "rule_file": args.config,
        "tool_version": TOOL_VERSION,
        "inputs": list(inputs),
        "report_format": report_format,
        "max_errors_detail": limits.max_errors_detail,
        "max_warnings_detail": limits.max_warnings_detail,
    }
    writer = ReportWriter(args.report, report_format, limits, meta)
    run_context = RunContext()
    engine = ValidatorEngine(rule, writer, run_context)
    try:
        writer.open()
        started = time.perf_counter()
        for display_path in inputs:
            engine.validate_file(display_path)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        summary = writer.finish_run(elapsed_ms)
    except Exception:
        writer.abort()
        raise
    finally:
        run_context.close()

    if not args.quiet:
        print(
            "Файлов: {files}; записей: {total} (проверено: {checked}); "
            "ошибок: {errors}; предупреждений: {warnings}".format(
                files=len(inputs),
                total=summary.records_total,
                checked=summary.records_checked,
                errors=summary.errors,
                warnings=summary.warnings,
            )
        )
        if summary.truncated:
            print(
                "Детали ограничены: ошибок_скрыто={eo}, предупреждений_скрыто={wo}".format(
                    eo=summary.errors_omitted, wo=summary.warnings_omitted
                )
            )
    print(f"Отчёт: {os.path.abspath(args.report)}")
    return 1 if summary.errors > 0 else 0


def cmd_list_rules(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    for name, rule in config.rules.items():
        if rule.description:
            print(f"{name} — {rule.description}")
        else:
            print(name)
    return 0


def cmd_check_config(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    print(f"Конфигурация корректна: правил — {len(config.rules)}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            return cmd_validate(args)
        if args.command == "list-rules":
            return cmd_list_rules(args)
        if args.command == "check-config":
            return cmd_check_config(args)
        parser.error(f"Неизвестная команда: {args.command}")
    except ValidatorError as exc:
        print(f"Ошибка ({exc.code}): {exc.message}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
# END AI
