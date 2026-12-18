# Валидатор CSV-файлов данных (KVd05)

## Назначение

**Пользователь** — сотрудники, загружающие CSV-файлы в бизнес-системы и вынужденные вручную визуально проверять структуру и состав файлов и исправлять ошибки по одной по мере обнаружения при загрузке.

**Задача** — по выбранному пользователем правилу из настроечного файла проверить весь CSV-файл (или несколько файлов/каталог), найти все нарушения и записать подробный отчёт об ошибках в отдельный файл, не прерывая обработку на первой ошибке.

**Результат** — файл отчёта с записями `meta`/`error`/`summary` (JSONL по умолчанию, также JSON/CSV/TXT), краткая сводка и путь к отчёту в stdout, код возврата `0` (ошибок нет), `1` (есть ошибки) или `2` (ошибка конфигурации/запуска).

Возможности первой версии (`CODE/validator/`, только стандартная библиотека Python 3.11+):

- явный выбор правила `--rule <name>` из `--config` (по умолчанию `config/rules.json`); автоподбора правила нет (R1);
- диалект CSV: `delimiter`, `quoteChar`, `doubleQuote`, `encoding` (`utf-8-sig`, `cp1251`, `auto` — автоопределение UTF/cp1251, …), `hasHeader`, `maxFieldSize` (по умолчанию 10 МБ), `skipEmptyRows`, `stopAtMarker` (R2);
- сопоставление колонок по имени в любом порядке и опция `header.columnOrder: any|strict`; позиционные колонки `index` при `hasHeader: false` (R3);
- политики заголовка: `missingColumn`, `unknownColumns: error|warning|ignore`, `duplicateColumns`, `emptyColumnName`, `allowTrailingDelimiter` (R4);
- проверки колонок: `required`, `allowEmpty`, `string` (`minLength`/`maxLength`), `regex`, `enum`, `integer`, `number`, `decimal` (разделитель, знак, min/max), `unique` (SQLite на диске или memory), `severity: error|warning`, шаблон `message` (R5);
- даты/время: `format` явный или `auto`, `candidates` (полный список допустимых форматов), фиксированная ширина и календарная проверка, единый эталон на колонку (`inferScope: file|run`) (R6);
- построчные проверки: `rowWidth`, `compare`, `compareDates`, условная обязательность `requiredIf` (R7);
- нормализация заголовков (`trim`, `caseInsensitive`) и алиасы имён колонок (`header: [primary, alias…]`) (R8);
- полная обработка файла: восстановление после `csv.Error`, битых байтов (`encodingReplacement`), NUL-байтов (`nullByte`), ошибок заголовка; продолжение проверки остальных строк/колонок (R9);
- автоопределение кодировки `encoding: "auto"`: BOM UTF-32/UTF-16/UTF-8, иначе строгая проверка UTF-8, иначе `cp1251` (без cp866/koi8-r);
- пропуск служебных строк: `skipEmptyRows` (пустые строки и строки только из разделителей) и `stopAtMarker` (остановка на маркере, например «Итого к оплате»);
- Windows-обёртки `CODE/validate.cmd` и `CODE/validate2.cmd`: запуск по файлам с отдельным отчётом `<имя_файла>-report.<формат>` на каждый обработанный файл;
- потоковая запись деталей в отдельный файл отчёта, в stdout — только краткая сводка и путь (R10);
- лимиты деталей `maxErrorsDetail`/`maxWarningsDetail` (по умолчанию 1000, `0` — без лимита) при полных счётчиках `by_code`/`by_column` и полях `truncated`, `errors_omitted`, `warnings_omitted` (R11);
- атомарная запись отчёта (tmp в том же каталоге + `os.replace`, очистка tmp при сбое), экранирование и обрезка значения до 200 символов, вход не изменяется (R12);
- CLI: `validate`, `list-rules`, `check-config`; `--input` повторяемый (файлы и каталоги), `--recursive`, `--glob`, `--report`, `--report-format`, `--max-errors-detail`, `--max-warnings-detail`, `--quiet` (R13);
- безопасные данные: демонстрация на синтетическом `CODE/data/demo.csv`; рабочие данные не публикуются (R14).

Структура проекта:

```
KVd05/
├─ CODE/
│  ├─ validator/         # __main__, config, reader, header, checks, formats, report, models
│  ├─ config/rules.json  # правило bank_transactions (21 колонка, заголовок, encoding auto)
│  ├─ config/rules2.json # правило без заголовка (hasHeader false, index, columnOrder strict; loyaltyProgram: error — ожидаемо)
│  ├─ data/demo.csv      # синтетические демо-данные (публикуются)
│  ├─ data2/             # тестовые примеры для rules2 (UTF-8 и cp1251)
│  ├─ validate.cmd       # пакетный запуск по data/ + rules.json, отчёт на каждый файл
│  ├─ validate2.cmd      # пакетный запуск по data2/ + rules2.json, отчёт на каждый файл
│  ├─ tests/             # приёмочные unittest-сценарии A1–A10
│  └─ .gitignore         # исключает рабочие данные, reports/, *.tmp, __pycache__/
├─ data/                 # локальные рабочие данные (не публикуются, в .gitignore)
├─ RULES.md              # описание синтаксиса rules.json
├─ git-init.cmd          # вспомогательная инициализация локального Git-репозитория
└─ README.md, ACCEPTANCE.md, DEMO.md, DESIGN.md, DESIGN_REVIEW.md, PROJECT_BRIEF.md, AGENTS.md
```

Синтаксис правил `config/rules.json` и `config/rules2.json` описан в [`RULES.md`](RULES.md).

## Запуск

Требования к окружению: **Python 3.11+**, сторонние пакеты не нужны (только стандартная библиотека); Windows PowerShell 7, Linux/macOS. Настройка API, ключей и переменных `.env` не требуется.

Все команды выполняются из каталога `CODE`:

```powershell
cd CODE
python -m validator check-config
python -m validator list-rules
python -m validator validate --config config/rules.json --rule bank_transactions --input data/demo.csv --report reports/demo.jsonl
python -m unittest discover -s tests -t .
```

Признак успешного запуска `validate` — отчёт создан (каталог `reports/` создаётся автоматически), в stdout выведены строка сводки и строка `Отчёт: <путь>`. Коды возврата: `0` — ошибок нет, `1` — есть ошибки валидации, `2` — ошибка конфигурации/запуска/записи отчёта.

Пакетный запуск через `.cmd` (Windows, из каталога `CODE`):

```powershell
.\validate.cmd                 # все *.csv из CODE\data, правило config/rules.json, отчёты reports\<имя>-report.txt
.\validate.cmd data\demo.csv   # только указанный файл -> reports\demo-report.txt
.\validate2.cmd                # все *.csv из CODE\data2, правило config/rules2.json, отчёты reports\<имя>-report.txt
.\validate2.cmd data2\demo20.csv
```

Все параметры (`CSV_DIR`, `RULES_FILE`, `RULE_NAME`, `OUT_DIR`, `REPORT_SUFFIX`, `REPORT_FORMAT`, `RECURSIVE`, `PYTHON_CMD`) задаются в начале соответствующего `.cmd`. Для каждого обработанного файла создаётся один отчёт `<имя_файла>-report.<формат>` (например, `demo-report.txt`); формат задаётся переменной `REPORT_FORMAT` и передаётся в `--report-format`. Код возврата скрипта: `0` — ошибок нет, `1` — есть ошибки хотя бы в одном файле, `2` — ошибка запуска/конфигурации.

Полезные параметры `validate`:

- `--input <path> [<path> …]` — файлы и/или каталоги, флаг можно повторять; каталог по умолчанию берёт только верхний уровень `*.csv` (регистронезависимо), `--recursive` добавляет подкаталоги, `--glob` меняет маску;
- `--report-format jsonl|json|csv|txt` (по умолчанию `jsonl`; `--report` по умолчанию `validator-report.jsonl`);
- `--max-errors-detail N`, `--max-warnings-detail N` — лимиты деталей на файл (`0` — без лимита; переопределяют `limits` конфига);
- `--quiet` — только путь к отчёту в stdout.

## Пример использования

Безопасный вход — синтетический `CODE/data/demo.csv` (21 колонка, 21 строка: 4 корректные и 17 с типовыми нарушениями — 16 ошибок и 1 предупреждение) и правило `bank_transactions` из `CODE/config/rules.json`.

```powershell
cd CODE
python -m validator validate --config config/rules.json --rule bank_transactions --input data/demo.csv --report reports/demo.jsonl
```

Фактический вывод (код возврата 1, так как в демо есть типовые нарушения — 16 ошибок и 1 предупреждение):

```
Файлов: 1; записей: 21 (проверено: 21); ошибок: 16; предупреждений: 1
Отчёт: C:\usr\ZC\KVd05\CODE\reports\demo.jsonl
```

В `reports/demo.jsonl` записаны `meta`, 17 записей `error` (16 с `severity: error` и 1 с `severity: warning` — `notInEnum` у `loyaltyProgram`) и две `summary` (файла и запуска). Найденные коды: `invalidDate`, `formatMismatch`, `invalidTime`, `requiredMissing` (2), `patternMismatch` (2), `notInEnum`, `notNumeric`, `outOfRange`, `lengthOutOfRange`, `duplicateValue`, `rowWidth`, `compareFailed`, `unrecognizedDate`, `unrecognizedTime`, `unexpectedTrailingDelimiter`. Пример записи:

```json
{"type":"error","file":"data\\demo.csv","row":6,"line":7,"column":"transactionDate","header":"Дата совершения транзакции","column_index":1,"check":"date","code":"formatMismatch","severity":"error","value":"2026-11-06","expected":"dd.mm.yyyy","message":"Формат значения поля «transactionDate» не соответствует ожидаемому «dd.mm.yyyy»","details":{"format":"dd.mm.yyyy","candidate_matched":"yyyy-mm-dd","format_source_row":1,"format_source_value":"01.11.2026","format_source_file":"data\\demo.csv"}}
```

Для файла без ошибок тот же валидатор возвращает `0` (`ошибок: 0`), отчёт содержит только `meta` и `summary` (`status: "ok"`). Форматы отчёта переключаются `--report-format json|csv|txt`. Рабочие данные `data/test.csv` локальные и в репозиторий не входят; демонстрация и приёмка выполняются на синтетических `CODE/data/demo.csv` и `CODE/data/demo1.csv`. Синтетический тестовый файл `CODE/data/demo1.csv` (cp1251, 100 строк: заголовок, 96 записей по 21 колонке и 3 служебные хвостовые строки; по `rules.json` — 96 записей, 0 ошибок) входит в репозиторий; тест A10 разрешает в `CODE/data` оба файла (`demo.csv`, `demo1.csv`) и проверяет содержимое `demo1.csv`: структуру, синтетические маркеры, отсутствие значений рабочих колонок, секретов и символа `@`.

Второй демонстрационный комплект: `CODE/config/rules2.json` — правило `bank_transactions` без заголовка (`hasHeader: false`, позиционные колонки `index: 0…20`, `columnOrder: strict`); файлы в `CODE/data2/` (`demo20.csv`, `demo21.csv` — UTF-8, `demo22.csv` — cp1251). При `encoding: "auto"` UTF-8 и cp1251 определяются автоматически; `demo20.csv`/`demo21.csv` дают 8 записей и 5 ошибок, `demo22.csv` читается как cp1251 без `encodingReplacement` (его структура отличается от правила, поэтому ошибки данных не являются эталоном).

Ожидаемые различия `rules.json` и `rules2.json` зафиксированы в тесте A10: в `rules.json` у `loyaltyProgram` `severity: warning`, есть `skipEmptyRows: true` и `stopAtMarker: "Итого к оплате"`; в `rules2.json` у `loyaltyProgram` `severity: error`, заданы позиционные `index`, а `skipEmptyRows`/`stopAtMarker` не заданы. Это различие демонстрационных правил ожидаемо; при изменении одного из них нужно синхронизировать второе и документацию осознанно.

## Проверки

Фактические результаты, среда, ручные проверки и открытые замечания — в [`ACCEPTANCE.md`](ACCEPTANCE.md). Кратко:

- `cd CODE; python -m unittest discover -s tests -t .` — **57 тестов: 56 OK, 1 skipped**; пропущен объёмный сценарий (~100 МБ, запускается `KVDO5_PERF=1` — проходит за 14.3 с); A1 ожидает и получает 16 ошибок и 1 предупреждение (`loyaltyProgram`/`notInEnum`, `severity: warning` в `rules.json`); A10 проверяет содержимое `demo.csv`/`demo1.csv` и закрепляет ожидаемое различие `severity` `loyaltyProgram` (`warning` в `rules.json`, `error` в `rules2.json`);
- автоопределение кодировки (`encoding: "auto"`): `demo20.csv`/`demo21.csv` → `utf-8-sig` (8 записей, 5 ошибок), `demo22.csv` → `cp1251` (8 записей, 0 предупреждений, без `encodingReplacement`);
- пропуск служебных хвостовых строк (`skipEmptyRows`/`stopAtMarker`) на `demo1.csv`: 96 записей, 0 ошибок, 0 предупреждений; 3 хвостовые строки (`;;;;…`, `;;;;…`, `Итого к оплате`) не дают `rowWidth`;
- ручной замер ~100 МБ: файл 104 857 636 байт / 1 219 574 строки — 13.5 с, пиковый WorkingSet ~25.8 МБ, 0 ошибок, код 0 (пороги ≤60 с / ≤200 МБ выполнены);
- основной сценарий на `demo.csv`: 21 запись, 16 ошибок и 1 предупреждение, код 1; повторный запуск даёт идентичный отчёт (кроме `elapsed_ms`), входной файл не изменяется;
- сценарии A1–A10 покрывают форматы отчётов, пустой/некорректный ввод (коды 2), границы форматов и лимиты, каталоги/несколько файлов/`hasHeader: false`, алиасы и `columnOrder`, `requiredIf`/`compare`/`compareDates`, кодировки `cp1251`/битые байты/NUL/многострочные поля, ошибки записи отчёта и синтетичность данных.

Требуют ручного выполнения: запуск на чистом окружении с Python 3.11+ (в текущей среде Python 3.15.2), просмотр отчётов JSON/CSV/TXT в Excel/редакторе, при необходимости — скриншоты/запись. Git-репозиторий инициализирован в `C:\usr\ZC\KVd05`, первый коммит `6c8ba9e`, текущий HEAD `b73c550`; актуализация документации и тестов A1/A10 после него не закоммичена.

## Демонстрация и ограничения

Короткая запись основного сценария и пограничного случая — в [`DEMO.md`](DEMO.md) (текстовая запись сеанса CLI; скриншоты не приложены).

Ограничения v1 (по `DESIGN.md`): только CLI, без пользовательского интерфейса; нет автоподбора правила по файлу; нет бизнес-выражений, плагинов и интеграций; проверяются формальные правила из JSON-конфига; `maxErrorsDetail`/`maxWarningsDetail` ограничивают детали на файл, при этом все нарушения обнаруживаются и подсчитываются; превышение `maxFieldSize` фиксируется кодом `parseError` с `details.reason="fieldTooLong"`.

Следующий шаг — закоммитить актуализированные документацию и тесты A1/A10 после `b73c550`, проверить индекс и историю на отсутствие рабочих данных/секретов/ПДн и публикация (только по отдельной команде пользователя).
