# Демонстрация работы проекта

Ниже — короткая текстовая запись основного сценария и пограничного случая (CLI). Скриншоты/видео не приложены; запись воспроизводится командами из блока «Действие».

## Входные данные

- Файл: `CODE/data/demo.csv` — **вымышленные** данные, 21 колонка, разделитель `;`, кавычки `"`, кодировка UTF-8, 21 строка данных (4 корректные и 17 с типовыми нарушениями: 16 ошибок и 1 предупреждение).
- Правило: `bank_transactions` из `CODE/config/rules.json` (21 логическая колонка, даты/время в `format: auto`, `decimal` с запятой, `unique` для RRN, `rowWidth`, `compareDates`, `requiredIf`).
- Реальные реквизиты и рабочие данные не используются.

## Действие

Из каталога `CODE`:

```powershell
python -m validator check-config
python -m validator list-rules
python -m validator validate --config config/rules.json --rule bank_transactions --input data/demo.csv --report reports/demo.jsonl
```

## Результат

Фактический вывод команд (код возврата `validate` — `1`, так как в демо намеренно есть ошибочные строки):

```
Конфигурация корректна: правил — 1
bank_transactions — Банковские транзакции: 21 колонка, разделитель «;», заголовок в первой строке
Файлов: 1; записей: 21 (проверено: 21); ошибок: 16; предупреждений: 1
Отчёт: C:\usr\ZC\KVd05\CODE\reports\demo.jsonl
```

В `reports/demo.jsonl` — 1 запись `meta`, 17 записей `error` (16 с `severity: error` и 1 с `severity: warning` — `notInEnum` у `loyaltyProgram`) и 2 записи `summary` (файла и запуска). Фрагмент отчёта:

```json
{"type":"meta","run_id":"f89b773f13258ddc","rule":"bank_transactions","rule_file":"config/rules.json","tool_version":"1.0.0","inputs":["data\\demo.csv"],"report_format":"jsonl","max_errors_detail":1000,"max_warnings_detail":1000}
{"type":"error","file":"data\\demo.csv","row":5,"line":6,"column":"processingDate","header":"Дата обработки транзакции Банком","column_index":0,"check":"date","code":"invalidDate","severity":"error","value":"31.02.2026","expected":"dd.mm.yyyy","message":"Несуществующая дата в поле «processingDate»","details":{"format":"dd.mm.yyyy"}}
{"type":"error","file":"data\\demo.csv","row":6,"line":7,"column":"transactionDate","header":"Дата совершения транзакции","column_index":1,"check":"date","code":"formatMismatch","severity":"error","value":"2026-11-06","expected":"dd.mm.yyyy","message":"Формат значения поля «transactionDate» не соответствует ожидаемому «dd.mm.yyyy»","details":{"format":"dd.mm.yyyy","candidate_matched":"yyyy-mm-dd","format_source_row":1,"format_source_value":"01.11.2026","format_source_file":"data\\demo.csv"}}
{"type":"error","file":"data\\demo.csv","row":10,"line":11,"column":"loyaltyProgram","header":"Код программы лояльности","column_index":19,"check":"enum","code":"notInEnum","severity":"warning","value":"НеизвестнаяПрограмма","expected":["ТестБонус","ОПМ-Бонус"],"message":"Значение поля «loyaltyProgram» отсутствует в списке допустимых значений","details":{}}
{"type":"summary","scope":"run","file":null,"status":"errors","records_total":21,"records_checked":21,"errors":16,"warnings":1,"truncated":false,"errors_omitted":0,"warnings_omitted":0,"elapsed_ms":5,"by_code":{"invalidDate":1,"formatMismatch":1,"invalidTime":1,"requiredMissing":2,"patternMismatch":2,"notInEnum":1,"notNumeric":1,"outOfRange":1,"lengthOutOfRange":1,"duplicateValue":1,"rowWidth":1,"compareFailed":1,"unrecognizedDate":1,"unrecognizedTime":1,"unexpectedTrailingDelimiter":1},"by_column":{"processingDate":3,"transactionDate":1,"transactionTime":2,"customerName":1,"customerInn":1,"loyaltyProgram":2,"amount":1,"feeRate":1,"city":1,"rrn":1,"(file)":2,"googleToken":1},"skipped":[]}
```

`elapsed_ms` в `summary` может отличаться при повторном запуске; остальные поля и набор ошибок детерминированы. При необходимости тот же отчёт можно получить в `json`, `csv` или `txt`: добавить `--report-format json|csv|txt` и указать `--report reports/demo.<ext>`.

## Пакетный запуск и второй пример

Windows-обёртки из каталога `CODE`:

```powershell
.\validate.cmd                    # все *.csv из CODE\data (правило config/rules.json, отчёт на каждый файл)
.\validate.cmd data\demo.csv      # только указанный файл -> reports\demo-report.txt
.\validate2.cmd                   # все *.csv из CODE\data2 (правило config/rules2.json, отчёт на каждый файл)
```

Параметры (`CSV_DIR`, `RULES_FILE`, `RULE_NAME`, `OUT_DIR`, `REPORT_SUFFIX`, `REPORT_FORMAT`, `RECURSIVE`) задаются в начале `.cmd`. Для каждого файла создаётся отчёт `<имя_файла>-report.<формат>`; формат передаётся в `--report-format`.

Второй комплект — `CODE/config/rules2.json`: правило `bank_transactions` без заголовка (`hasHeader: false`, позиционные колонки `index: 0…20`, `encoding: "auto"`, `columnOrder: strict`). Файлы в `CODE/data2/`: `demo20.csv` и `demo21.csv` (UTF-8) дают по 8 записей и 5 ошибок; `demo22.csv` (cp1251) автоматически определяется как `cp1251` и читается без `encodingReplacement`.

Ожидаемое отличие `rules2.json` от `rules.json`: у `loyaltyProgram` здесь `severity: error` (в `rules.json` — `warning`), нет `skipEmptyRows`/`stopAtMarker`, используются позиционные `index`. Это различие демонстрационных правил зафиксировано в тесте A10; поэтому `demo20.csv`/`demo21.csv` дают 5 ошибок и 0 предупреждений.

## Проверка пограничного случая

**`format: auto` и единый эталон формата.** В колонке `transactionDate` эталон `dd.mm.yyyy` установлен первым корректным значением (`01.11.2026`, строка 1). Строка 6 содержит `2026-11-06` — значение соответствует другому кандидату `yyyy-mm-dd`, поэтому фиксируется `formatMismatch` с `expected: "dd.mm.yyyy"`, а в `details` сохраняется источник эталона: `format_source_row: 1`, `format_source_value: "01.11.2026"`. При этом строка 5 (`31.02.2026`) даёт `invalidDate`: формат совпал, но даты не существует.

Автотест `tests/test_a3_boundaries.py::A3BoundariesTest::test_format_auto_date_time_datetime` дополнительно проверяет, что **первое невалидное** значение не фиксирует эталон: в строке 1 `31.02.2026` даёт `invalidDate`, эталон устанавливается только строкой 2 (`2026-02-03` → `yyyy-mm-dd`), а строка 3 с `03.02.2026` получает `formatMismatch` с `expected: "yyyy-mm-dd"`.

**Дубликат RRN.** Строка 14 содержит RRN `900000000001`, уже встречавшийся в строке 1: `duplicateValue` с `details.first_row: 1` (SQLite-хранилище `unique` во временном файле, удаляется после обработки).

Повторный запуск того же сценария даёт идентичный набор ошибок и не изменяет `data/demo.csv` (подробнее — `ACCEPTANCE.md`, сценарии A3, A4).
