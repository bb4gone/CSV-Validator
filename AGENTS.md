# Инструкции для агента

- Цель и границы первой версии бери из PROJECT_BRIEF.md.
- Перед изменениями изучи файлы и README.md. Покажи план и способ проверки.
- Заполни здесь основные пути, реальные команды запуска и проверки.
- Сохраняй работающие функции. Вноси небольшие правки и повторяй затронутый сценарий.
- Записывай фактические результаты проверки в ACCEPTANCE.md. Указывай проверки, которые требуют ручного запуска.
- Используй демонстрационные данные. Пароли, ключи и значения .env не выводи и не включай в сдаваемые файлы.
- Публикуй проект и меняй доступы только по отдельной команде пользователя.

## Основные пути

- Код: `CODE/validator/` (`__main__.py`, `config.py`, `reader.py`, `header.py`, `checks.py`, `formats.py`, `report.py`, `models.py`)
- Конфигурация: `CODE/config/rules.json` (правило `bank_transactions`: заголовок, `encoding: auto`, `skipEmptyRows`, `stopAtMarker`, `loyaltyProgram` severity `warning`), `CODE/config/rules2.json` (то же правило без заголовка: `hasHeader: false`, позиционные `index`, `loyaltyProgram` severity `error` — ожидаемое отличие, закреплённое тестом A10)
- Демо-данные: `CODE/data/demo.csv` и `CODE/data/demo1.csv` (синтетика, публикуются); `CODE/data2/` — примеры для `rules2` (`demo20.csv`, `demo21.csv`, `demo22.csv`)
- Рабочие данные: `data/test.csv` (локально, не публикуются); тестовый файл `CODE/data/demo1.csv` — 100 строк синтетики после обезличивания (cp1251; заголовок + 96 записей по 21 колонке + 3 служебные строки; входит в репозиторий; A10 проверяет структуру, синтетические маркеры, отсутствие рабочих значений и секретов, а также разрешает оба файла в `CODE/data`)
- Скрипты запуска: `CODE/validate.cmd`, `CODE/validate2.cmd`; `git-init.cmd` — инициализация локального Git
- Тесты: `CODE/tests/` (`test_a1_main_scenario.py` … `test_a10_security_data.py`, `helpers.py`)
- Документы: `README.md`, `RULES.md`, `ACCEPTANCE.md`, `DEMO.md`, `DESIGN.md`, `DESIGN_REVIEW.md`, `PROJECT_BRIEF.md`

## Команды запуска и проверки (из каталога `CODE`)

- Проверка конфигурации: `python -m validator check-config` (для `rules2.json` — `--config config/rules2.json`)
- Список правил: `python -m validator list-rules`
- Основной сценарий: `python -m validator validate --config config/rules.json --rule bank_transactions --input data/demo.csv --report reports/demo.jsonl`
- Второй сценарий (без заголовка): `python -m validator validate --config config/rules2.json --rule bank_transactions --input data2/demo20.csv --report reports/demo20-report.txt --report-format txt`
- Пакетный запуск с отчётом на каждый файл: `.\validate.cmd` (все `*.csv` из `CODE\data`), `.\validate.cmd data\demo.csv` (только файл), `.\validate2.cmd` (все `*.csv` из `CODE\data2`); отчёты — `CODE\reports\<имя>-report.<формат>`, параметры задаются в начале `.cmd`.
- Автотесты приёмки: `python -m unittest discover -s tests -t .`
- Объёмный сценарий ~100 МБ (вручную): `$env:KVDO5_PERF="1"; python -m unittest tests.test_a3_boundaries.A3BoundariesTest.test_large_file_100mb_performance_optional -v`
- Ожидаемые коды возврата `validate`: `0` — ошибок нет, `1` — есть ошибки, `2` — ошибка конфигурации/запуска/записи отчёта.
- Git: репозиторий в `C:\usr\ZC\KVd05` (первый коммит `6c8ba9e`, текущий HEAD `b73c550`); актуализация документации и тестов A1/A10 после `b73c550` не закоммичена; коммит/публикация — только по отдельной команде пользователя.
