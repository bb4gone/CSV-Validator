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
- Конфигурация: `CODE/config/rules.json` (правило `bank_transactions`)
- Демо-данные: `CODE/data/demo.csv` (синтетика, публикуется)
- Рабочие данные: `data/test.csv` (локально, не публикуются; в `CODE/.gitignore`)
- Тесты: `CODE/tests/` (`test_a1_main_scenario.py` … `test_a10_security_data.py`, `helpers.py`)
- Документы: `README.md`, `ACCEPTANCE.md`, `DEMO.md`, `DESIGN.md`, `DESIGN_REVIEW.md`, `PROJECT_BRIEF.md`

## Команды запуска и проверки (из каталога `CODE`)

- Проверка конфигурации: `python -m validator check-config`
- Список правил: `python -m validator list-rules`
- Основной сценарий: `python -m validator validate --config config/rules.json --rule bank_transactions --input data/demo.csv --report reports/demo.jsonl`
- Автотесты приёмки: `python -m unittest discover -s tests -t .`
- Объёмный сценарий ~100 МБ (вручную): `$env:KVDO5_PERF="1"; python -m unittest tests.test_a3_boundaries.A3BoundariesTest.test_large_file_100mb_performance_optional -v`
- Ожидаемые коды возврата `validate`: `0` — ошибок нет, `1` — есть ошибки, `2` — ошибка конфигурации/запуска/записи отчёта.
