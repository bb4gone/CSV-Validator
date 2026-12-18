# START AI
"""Потоковое чтение CSV: диалект, кодировка, NUL-байты, восстановление после ошибок."""

from __future__ import annotations

import codecs
import csv
import sys
from dataclasses import dataclass, field
from typing import Any, Iterator, TextIO

from .models import DialectConfig


@dataclass
class ReaderSettings:
    delimiter: str = ","
    quotechar: str | None = '"'
    doublequote: bool = True
    encoding: str = "utf-8-sig"
    has_header: bool = True
    max_field_size: int = 10485760

    @classmethod
    def from_dialect(cls, dialect: DialectConfig) -> "ReaderSettings":
        return cls(
            delimiter=dialect.delimiter,
            quotechar=dialect.quotechar,
            doublequote=dialect.doublequote,
            encoding=dialect.encoding,
            has_header=dialect.has_header,
            max_field_size=dialect.max_field_size,
        )


@dataclass
class EncodingScan:
    replacements: int = 0
    first_line: int | None = None


@dataclass
class ReaderProblem:
    code: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class RawRecord:
    row: int
    line: int
    fields: list[str]
    null_bytes: int = 0
    problem: ReaderProblem | None = None


class EmptyFileError(Exception):
    """Файл не содержит ни одной строки (пустой файл)."""


class _LineStream:
    """Итератор по физическим строкам: удаляет NUL-байты и считает их по строкам."""

    def __init__(self, file_obj: TextIO) -> None:
        self._file = file_obj
        self._line_no = 0
        self._nulls: dict[int, int] = {}

    def __iter__(self) -> "_LineStream":
        return self

    def __next__(self) -> str:
        line = self._file.readline()
        if line == "":
            raise StopIteration
        self._line_no += 1
        if "\x00" in line:
            count = line.count("\x00")
            self._nulls[self._line_no] = count
            line = line.replace("\x00", "")
        return line

    def take_nulls(self, start_line: int, end_line: int) -> int:
        total = 0
        if not self._nulls:
            return 0
        for line_no in list(self._nulls.keys()):
            if start_line <= line_no <= end_line:
                total += self._nulls.pop(line_no)
        return total


def detect_encoding(path: str) -> str:
    """Определить кодировку файла: BOM UTF-32/UTF-16/UTF-8, иначе валидный UTF-8, иначе cp1251."""
    with open(path, "rb") as fh:
        head = fh.read(4)
    if head.startswith(codecs.BOM_UTF32_LE) or head.startswith(codecs.BOM_UTF32_BE):
        return "utf-32"
    if head.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if head.startswith(codecs.BOM_UTF16_LE) or head.startswith(codecs.BOM_UTF16_BE):
        return "utf-16"

    decoder = codecs.getincrementaldecoder("utf-8")()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            try:
                decoder.decode(chunk)
            except UnicodeDecodeError:
                return "cp1251"
    try:
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return "cp1251"
    return "utf-8-sig"


def scan_encoding(path: str, encoding: str) -> EncodingScan:
    """Предварительный проход по файлу: число замен U+FFFD и строка первой замены."""
    result = EncodingScan()
    decoder = codecs.getincrementaldecoder(encoding)(errors="replace")
    newlines = 0
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            text = decoder.decode(chunk)
            if "\ufffd" in text:
                count = text.count("\ufffd")
                if result.first_line is None:
                    idx = text.find("\ufffd")
                    result.first_line = newlines + text[:idx].count("\n") + 1
                result.replacements += count
            newlines += text.count("\n")
    tail = decoder.decode(b"", final=True)
    if "\ufffd" in tail:
        count = tail.count("\ufffd")
        if result.first_line is None:
            idx = tail.find("\ufffd")
            result.first_line = newlines + tail[:idx].count("\n") + 1
        result.replacements += count
    return result


class CsvReader:
    """Потоковый CSV-ридер с восстановлением и счётчиками строк."""

    def __init__(self, path: str, settings: ReaderSettings) -> None:
        self.path = path
        self.settings = settings
        self.encoding: str = settings.encoding
        self.encoding_scan: EncodingScan | None = None
        self.header_fields: list[str] | None = None
        self.header_line: int = 0
        self.header_nulls: int = 0
        self.header_problem: ReaderProblem | None = None
        self._file: TextIO | None = None
        self._stream: _LineStream | None = None
        self._reader: Any = None
        self._row_num = 0

    def open(self) -> "CsvReader":
        encoding = self.settings.encoding
        if encoding == "auto":
            encoding = detect_encoding(self.path)
        self.encoding = encoding
        self.encoding_scan = scan_encoding(self.path, encoding)
        self._file = open(
            self.path, "r", encoding=encoding, errors="replace", newline=""
        )
        self._stream = _LineStream(self._file)
        kwargs: dict[str, Any] = {"delimiter": self.settings.delimiter, "strict": False}
        if self.settings.quotechar:
            kwargs["quotechar"] = self.settings.quotechar
            kwargs["doublequote"] = self.settings.doublequote
        else:
            kwargs["quoting"] = csv.QUOTE_NONE
        limit = self.settings.max_field_size
        try:
            csv.field_size_limit(limit)
        except OverflowError:  # pragma: no cover - только для гигантских значений
            csv.field_size_limit(sys.maxsize)
        self._reader = csv.reader(self._stream, **kwargs)
        return self

    def close(self) -> None:
        if self._file is not None:
            try:
                self._file.close()
            finally:
                self._file = None
                self._reader = None
                self._stream = None

    def __enter__(self) -> "CsvReader":
        return self.open()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def read_header(self) -> list[str] | None:
        """Прочитать заголовок (если hasHeader) и вернуть его поля."""
        if not self.settings.has_header:
            self.header_fields = None
            self.header_line = 0
            return None
        start = self._reader.line_num
        try:
            fields = next(self._reader)
        except StopIteration as exc:
            raise EmptyFileError() from exc
        except csv.Error as exc:
            end = max(self._reader.line_num, start + 1)
            self.header_fields = []
            self.header_line = start + 1
            self.header_nulls = self._stream.take_nulls(start + 1, end)
            self.header_problem = self._make_problem(str(exc))
            return []
        self.header_fields = list(fields)
        self.header_line = start + 1
        self.header_nulls = self._stream.take_nulls(self.header_line, max(self._reader.line_num, self.header_line))
        return list(fields)

    @staticmethod
    def _make_problem(message: str) -> ReaderProblem:
        details: dict[str, Any] = {"error": message}
        if "field larger than field limit" in message:
            details["reason"] = "fieldTooLong"
        return ReaderProblem(code="parseError", message=message, details=details)

    def records(self) -> Iterator[RawRecord]:
        """Итератор записей данных (RawRecord), включая записи с ошибками разбора."""
        while True:
            start = self._reader.line_num
            try:
                fields = next(self._reader)
            except StopIteration:
                break
            except csv.Error as exc:
                end = max(self._reader.line_num, start + 1)
                nulls = self._stream.take_nulls(start + 1, end)
                self._row_num += 1
                problem = self._make_problem(str(exc))
                yield RawRecord(
                    row=self._row_num,
                    line=start + 1,
                    fields=[],
                    null_bytes=nulls,
                    problem=problem,
                )
                if end == start + 1 and self._reader.line_num == start:
                    # Парсер не продвинулся — прекращаем, чтобы избежать зацикливания.
                    break
                continue
            end = max(self._reader.line_num, start + 1)
            nulls = self._stream.take_nulls(start + 1, end)
            self._row_num += 1
            yield RawRecord(
                row=self._row_num,
                line=start + 1,
                fields=list(fields),
                null_bytes=nulls,
            )

    def __iter__(self) -> Iterator[RawRecord]:
        return self.records()
# END AI
