# Синтаксис правил `rules.json`

Конфигурация валидатора — JSON-файл в кодировке UTF-8 (допускается BOM). По умолчанию берётся `CODE/config/rules.json`, путь можно задать через `--config`.

Схема строгая: **неизвестные ключи на любом уровне считаются ошибкой конфигурации** (код возврата `2`, код `configInvalid`). Проверить файл без обработки данных: `python -m validator check-config`.

Рабочий пример из 21 колонки — `CODE/config/rules.json`, правило `bank_transactions`. Второй демонстрационный пример — `CODE/config/rules2.json`: то же правило без заголовка (`hasHeader: false`, позиционные `index`), `columnOrder: strict`, `loyaltyProgram` `severity: error` (в `rules.json` — `warning`; различие ожидаемое, закреплено тестом A10).

## 1. Структура верхнего уровня

```json
{
  "version": 1,
  "limits": {
    "maxErrorsDetail": 1000,
    "maxWarningsDetail": 1000
  },
  "rules": {
    "<имя правила>": { }
  }
}
```

| Ключ | Тип | Обязателен | Описание |
| --- | --- | --- | --- |
| `version` | целое | нет | Поддерживается только значение `1`. |
| `limits` | объект | нет | Лимиты детальных записей отчёта. |
| `limits.maxErrorsDetail` | целое ≥ 0 | нет | Лимит деталей ошибок на файл, по умолчанию `1000`; `0` — без лимита. |
| `limits.maxWarningsDetail` | целое ≥ 0 | нет | Лимит деталей предупреждений на файл, по умолчанию `1000`; `0` — без лимита. |
| `rules` | объект | да | Непустой объект: ключ — имя правила, значение — объект правила. |

Лимиты деталей не влияют на обнаружение и подсчёт нарушений: счётчики `by_code`/`by_column` всегда полные.

## 2. Объект правила `rules.<name>`

| Ключ | Тип | Обязателен | Описание |
| --- | --- | --- | --- |
| `description` | строка | нет | Описание правила (по умолчанию `""`). |
| `dialect` | объект | нет | Параметры CSV-диалекта. |
| `header` | объект | нет | Политики заголовка и сопоставления колонок. |
| `columns` | массив | да | Непустой список описаний колонок. |
| `rowChecks` | массив | нет | Построчные (межполевые) проверки. |

## 3. `dialect` — параметры CSV

| Ключ | Тип | По умолчанию | Ограничения и смысл |
| --- | --- | --- | --- |
| `delimiter` | строка | `","` | Ровно один печатный символ; не `\r`, `\n`, `\0`. |
| `quoteChar` | строка или `null` | `"` | Один символ, пустая строка `""` или `null` — чтение без кавычек. Не может совпадать с `delimiter`. |
| `doubleQuote` | bool | `true` | Удвоение кавычки внутри поля в кавычках. |
| `encoding` | строка | `"utf-8-sig"` | Любая текстовая кодировка Python (`utf-8-sig`, `cp1251`, …), проверяется через `codecs.lookup`, или `"auto"` — автоопределение UTF/cp1251. |
| `hasHeader` | bool | `true` | Есть ли строка заголовка. |
| `maxFieldSize` | целое ≥ 1 | `10485760` | Максимальный размер поля (10 МБ). Превышение даёт `parseError` с `details.reason = "fieldTooLong"`, обработка продолжается. |
| `skipEmptyRows` | bool | `false` | Пропускать строки, все поля которых пустые (включая строки только из разделителей). Такие строки не считаются ошибками и не входят в `records_total`. |
| `stopAtMarker` | строка или `null` | `null` | Если в строке есть поле, начинающееся с этой подстроки (после `trim`), чтение файла прекращается: эта и все последующие строки игнорируются. Пример: `"Итого к оплате"`. |

Ошибки декодирования не прерывают файл: применяется замена символов, фиксируется предупреждение `encodingReplacement`. NUL-байты удаляются, фиксируется предупреждение `nullByte`.

При `encoding: "auto"` кодировка определяется для каждого файла отдельно, потоково: BOM UTF-32/UTF-16/UTF-8 → соответствующая UTF-кодировка; иначе строгая проверка UTF-8 → `utf-8-sig`; иначе `cp1251`. Файлы только из ASCII определяются как UTF-8; битый UTF-8 трактуется как `cp1251`. `cp866`/`koi8-r` и UTF-16 без BOM не распознаются.

`skipEmptyRows` и `stopAtMarker` применяются до проверки ширины строки и остальных проверок, поэтому хвостовые пустые строки и итоговая строка отчёта не дают `rowWidth` и других ошибок.

## 4. `header` — заголовок и сопоставление колонок

| Ключ | Допустимые значения | По умолчанию | Смысл |
| --- | --- | --- | --- |
| `columnOrder` | `any`, `strict` | `any` | `any` — только по именам; `strict` — дополнительно проверяется объявленный порядок. |
| `unknownColumns` | `error`, `warning`, `ignore` | `warning` | Политика для колонок, не описанных в правиле. |
| `duplicateColumns` | `error`, `warning`, `ignore` | `error` | Политика для повторяющихся имён колонок. |
| `allowTrailingDelimiter` | bool | `false` | Разрешать ли лишний хвостовой разделитель (`...;`). |
| `trim` | bool | `true` | Удалять пробелы по краям имён заголовков. |
| `caseInsensitive` | bool | `false` | Сравнивать имена заголовков без учёта регистра. |

Правила применения:

- Нормализация заголовков: снятие BOM, `trim`, затем `lower` при `caseInsensitive`. Применяется к заголовкам файла и к объявленным `header`/алиасам. **Значения ячеек не обрезаются и не нормализуются.**
- `unknownColumn` и `duplicateColumn` получают severity из политики (`error`/`warning`); при `ignore` запись не создаётся.
- `emptyColumnName`, `columnOrderMismatch`, `ambiguousColumn`, `missingColumn`, `unexpectedTrailingDelimiter` всегда имеют severity `error`.
- При дубликате имени для проверок используется **первое** вхождение, остальные попадают в `summary.skipped`.
- Алиасы: поле ищется по основному имени и алиасам из `columns[].header`. Если подходят несколько физических колонок — фиксируется `ambiguousColumn`; выбирается колонка с основным именем, а при его отсутствии — самая левая. Остальные попадают в `skipped`.
- `missingColumn` создаётся только для колонки с `required: true`. Проверки отсутствующей колонки не выполняются и отражаются в `skipped`.
- `columnOrder: "strict"` сравнивает порядок фактически найденных колонок с порядком объявления в `columns` (отсутствующие опциональные колонки пропускаются). При расхождении — `columnOrderMismatch` с `expected`, `actual`, `first_diff_index`; строки при этом всё равно проверяются.
- При `hasHeader: false` политики заголовка не применяются: колонки задаются позиционно через `index`, `columnOrder`/алиасы/`unknownColumns` не работают, ширина строки по умолчанию равна `max(index) + 1`.

## 5. `columns[]` — описание колонок

| Ключ | Тип | Обязателен | По умолчанию | Описание |
| --- | --- | --- | --- | --- |
| `name` | строка | да | — | Непустое логическое имя поля; уникально среди колонок правила. Используется в `rowChecks` и отчёте (`column`). |
| `header` | строка или массив строк | нет | `[name]` | Имя колонки в файле и алиасы. Первый элемент — основное имя, остальные — алиасы. Непустой список непустых строк. |
| `index` | целое ≥ 0 | условно | — | Позиция колонки (0-based). Обязателен и уникален при `hasHeader: false`; запрещён при `hasHeader: true`. |
| `required` | bool | нет | `false` | Колонка обязательна: при отсутствии в заголовке — `missingColumn`; пустое значение — `requiredMissing`. |
| `allowEmpty` | bool | нет | `true` | При `false` пустое значение даёт `requiredMissing` (check `"allowEmpty"`). Не создаёт `missingColumn` при отсутствии колонки. |
| `checks` | массив | нет | `[]` | Проверки значений колонки (см. раздел 6). |
| `description` | любой | нет | — | Необязательный комментарий; на проверки не влияет. |

### Обработка пустого значения

Пустое значение — строка нулевой длины (`""`).

- Если у колонки `required: true` или `allowEmpty: false`, пустое значение сразу даёт `requiredMissing` с severity `error` (check `"required"` или `"allowEmpty"`), остальные проверки колонки для этой ячейки не выполняются.
- Если `required: false` и `allowEmpty: true`, пустое значение проверяется только явными проверками типов `required`/`allowEmpty` из `checks` (они дают `requiredMissing` со своей severity и сообщением). Остальные проверки на пустом значении пропускаются.
- На непустом значении проверки `required`/`allowEmpty` ничего не делают.
- Если колонка отсутствует в файле (`index` не найден), все её проверки пропускаются и попадают в `summary.skipped`.

## 6. Проверки колонок `columns[].checks[]`

Общие ключи всех проверок:

| Ключ | Тип | Обязателен | Описание |
| --- | --- | --- | --- |
| `type` | строка | да | Тип проверки (см. таблицу ниже). |
| `severity` | `error` или `warning` | нет | По умолчанию `error`. |
| `message` | непустая строка | нет | Шаблон сообщения. По умолчанию используется встроенное сообщение для кода ошибки. |

Набор допустимых ключей для каждого `type` строгий: лишние ключи — ошибка конфигурации.

### Сводная таблица типов

| `type` | Параметры (кроме общих) | Код при нарушении |
| --- | --- | --- |
| `required`, `allowEmpty` | нет | `requiredMissing` |
| `string` | `minLength`, `maxLength` | `lengthOutOfRange` |
| `regex` | `pattern`, `flags` | `patternMismatch` |
| `enum` | `values`, `caseInsensitive` | `notInEnum` |
| `integer` | `min`, `max` | `notNumeric`, `outOfRange` |
| `number` | `min`, `max` | `notNumeric`, `outOfRange` |
| `decimal` | `decimalSeparator`, `allowSign`, `min`, `max` | `notNumeric`, `outOfRange` |
| `unique` | `scope`, `backend` | `duplicateValue` |
| `date`, `time`, `datetime` | `format`, `candidates`, `inferScope`, `emptyColumn` | `formatMismatch`, `invalidDate`, `invalidTime`, `unrecognizedDate`, `unrecognizedTime`, `emptyColumn` |

### 6.1 `required` и `allowEmpty`

Без дополнительных параметров. Срабатывают только на пустом значении: создают `requiredMissing`. Удобны, чтобы задать пустое значение как `warning` или с собственным сообщением, не включая `required`/`allowEmpty: false` на уровне колонки.

### 6.2 `string`

| Параметр | Тип | Описание |
| --- | --- | --- |
| `minLength` | целое ≥ 0 | Минимальная длина (в символах Python). |
| `maxLength` | целое ≥ 0 | Максимальная длина. |

Нужен хотя бы один из параметров; `minLength ≤ maxLength`. Нарушение — `lengthOutOfRange`.

### 6.3 `regex`

| Параметр | Тип | Описание |
| --- | --- | --- |
| `pattern` | непустая строка | Регулярное выражение Python; компилируется при загрузке конфига. |
| `flags` | строка | Подмножество символов `i`, `m`, `s` (`IGNORECASE`, `MULTILINE`, `DOTALL`). По умолчанию пусто. |

Проверка выполняется через полное совпадение (`fullmatch`). Нарушение — `patternMismatch`, `expected` = `pattern`.

### 6.4 `enum`

| Параметр | Тип | Описание |
| --- | --- | --- |
| `values` | непустой массив строк | Допустимые значения. |
| `caseInsensitive` | bool | Сравнение без учёта регистра; по умолчанию `false`. |

Нарушение — `notInEnum`, `expected` = список `values`.

### 6.5 `integer`

| Параметр | Тип | Описание |
| --- | --- | --- |
| `min` | целое | Нижняя граница включительно. |
| `max` | целое | Верхняя граница включительно. |

Формат значения: `^[+-]?\d+$`. Несоответствие формату — `notNumeric`; выход за границы — `outOfRange`. `min ≤ max`.

### 6.6 `number`

| Параметр | Тип | Описание |
| --- | --- | --- |
| `min` | число или строка с числом | Нижняя граница включительно (конечное десятичное). |
| `max` | число или строка с числом | Верхняя граница включительно. |

Формат значения: `^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$` (разделитель — точка). Несоответствие — `notNumeric`; выход за границы — `outOfRange`. Сравнение через `Decimal`.

### 6.7 `decimal`

| Параметр | Тип | По умолчанию | Описание |
| --- | --- | --- | --- |
| `decimalSeparator` | один символ | `","` | Разделитель дробной части; не цифра, не `+`, `-`, пробел, табуляция, переводы строк. |
| `allowSign` | bool | `true` | Разрешать ли ведущий `+`/`-`. |
| `min` | число или строка | — | Нижняя граница включительно. |
| `max` | число или строка | — | Верхняя граница включительно. |

Формат: `^[+-]?\d+(?:<sep>\d+)?$` (знак только при `allowSign: true`). Обязательна цифра до разделителя; пробелы, тысячи, экспонента и разделитель без дробной части не допускаются. Несоответствие — `notNumeric`; выход за границы — `outOfRange`.

### 6.8 `unique`

| Параметр | Тип | По умолчанию | Описание |
| --- | --- | --- | --- |
| `scope` | `file`, `run` | `file` | `file` — уникальность в пределах файла; `run` — в пределах всего запуска (нескольких файлов). |
| `backend` | `sqlite`, `memory` | `sqlite` | `sqlite` — временная БД на диске (экономно по памяти); `memory` — словарь в памяти. |

Повтор значения даёт `duplicateValue` с `details.first_row` — номер первой записи с этим значением. Учёт ведётся отдельно для каждой колонки и каждой проверки `unique` (ключ `поле#номер_проверки`).

### 6.9 `date`, `time`, `datetime`

| Параметр | Тип | По умолчанию | Описание |
| --- | --- | --- | --- |
| `format` | `"auto"` или шаблон | `"auto"` | Явный шаблон или автоопределение эталона. |
| `candidates` | непустой массив шаблонов | встроенный набор | Только при `format: "auto"`. Полный список допустимых форматов в порядке приоритета; `auto` внутри запрещён, повторы запрещены. |
| `inferScope` | `file`, `run` | `file` | Только при `format: "auto"`. Область действия эталона: файл или весь запуск. |
| `emptyColumn` | bool | `true` | Только при `format: "auto"`. Предупреждение `emptyColumn`, если в файле нет непустых значений и эталон не установлен. Severity всегда `warning`. |

При явном `format` ключи `candidates` и `inferScope` запрещены.

Встроенные `candidates`:

- `date`: `["dd.mm.yyyy", "yyyy-mm-dd", "dd.mm.yy", "dd/mm/yyyy"]`;
- `time`: `["HH:mm:ss", "HH:mm"]`;
- `datetime`: `["dd.mm.yyyy HH:mm:ss", "yyyy-mm-dd HH:mm:ss", "yyyy-mm-ddTHH:mm:ss"]`.

#### Логика `format: "auto"`

1. Эталон — первое **валидное** непустое значение, подошедшее под один из `candidates` (при нескольких подходящих берётся первый по порядку `candidates`).
2. Если первое непустое значение не подошло ни под один кандидат — `unrecognizedDate`/`unrecognizedTime`, эталон не фиксируется, поиск продолжается на следующих значениях. Если значение совпало по шаблону, но календарно/по времени некорректно — `invalidDate`/`invalidTime`, эталон также не фиксируется.
3. При установленном эталоне:
   - совпало с эталоном и календарно корректно — ошибки нет;
   - совпало с эталоном, но дата/время не существует — `invalidDate` / `invalidTime`;
   - не совпало с эталоном, но подошло под другой кандидат — `formatMismatch` (`expected` = эталон, в `details` — `format_source_row`, `format_source_value`, `format_source_file`, `candidate_matched`);
   - не подошло ни под один кандидат — `unrecognizedDate` / `unrecognizedTime`.
4. Пустые значения эталон не задают; при `allowEmpty: true` они пропускаются.
5. Для `time` нераспознаваемое значение даёт `unrecognizedTime`, для `date` и `datetime` — `unrecognizedDate`.

При явном `format`: значение обязано полностью совпасть с шаблоном фиксированной ширины (иначе `formatMismatch`), затем проверяется календарная/временная корректность (`invalidDate`/`invalidTime`).

#### Синтаксис шаблона формата

Токены (регистрозависимы):

| Токен | Компонент | Ширина |
| --- | --- | --- |
| `yyyy` | год | 4 цифры |
| `yy` | год | 2 цифры (`00`–`68` → 2000–2068, `69`–`99` → 1969–1999) |
| `MM` | месяц | 2 цифры |
| `M` | месяц | 1–2 цифры |
| `dd` | день | 2 цифры |
| `d` | день | 1–2 цифры |
| `HH` | часы | 2 цифры |
| `H` | часы | 1–2 цифры |
| `mm` | минуты или месяц | 2 цифры |
| `m` | минуты или месяц | 1–2 цифры |
| `ss` | секунды | 2 цифры |
| `s` | секунды | 1–2 цифры |
| `SSS` | миллисекунды | 3 цифры |

Правила:

- `mm`/`m` для `date` трактуются как месяц; для `time` — как минуты. Для `datetime`: минуты, если перед токеном стоит `HH`/`H` или после него стоит `ss`/`s`, иначе месяц.
- Обязательные компоненты: `date` — год, месяц, день; `time` — часы, минуты; `datetime` — год, месяц, день, часы, минуты. Секунды и миллисекунды необязательны.
- Повтор компонента в шаблоне запрещён. Для `date` недопустимы токены времени, для `time` — токены даты.
- Литералы: любые символы, кроме латинских букв; символ `T` разрешён как литерал. Латинская буква, не входящая в токены (и не `T`), — ошибка шаблона.
- Проверка фиксированной ширины: `dd`, `MM`, `HH`, `mm`, `ss`, `yyyy`, `yy`, `SSS` требуют ровно указанное число цифр.

## 7. Построчные проверки `rowChecks[]`

Общие ключи: `type` (обязателен), `severity` (`error`/`warning`, по умолчанию `error`), `message` (шаблон). Ссылки `left`/`right`/`field`/`when.field` должны указывать на логические `columns[].name`; иначе ошибка конфигурации. Если колонка отсутствует в файле или неоднозначна, построчная проверка пропускается и попадает в `summary.skipped`.

### 7.1 `rowWidth`

| Ключ | Тип | Описание |
| --- | --- | --- |
| `expected` | целое ≥ 0 | Ожидаемое число полей. По умолчанию — ширина заголовка (или `max(index) + 1` при `hasHeader: false`). |

Если число полей в записи не равно ожидаемому — `rowWidth` с `expected`/`actual`. Если объявлено несколько `rowWidth`, применяется первый.

Хвостовой разделитель обрабатывается до `rowWidth`: если полей на одно больше и последнее пустое, то при `allowTrailingDelimiter: true` оно отбрасывается без ошибки, при `false` создаётся `unexpectedTrailingDelimiter` (severity `error`) и лишнее поле отбрасывается.

### 7.2 `compare`

| Ключ | Тип | По умолчанию | Описание |
| --- | --- | --- | --- |
| `left`, `right` | строка | — | Логические имена сравниваемых полей. |
| `operator` | строка | — | `eq`, `ne`, `lt`, `le`, `gt`, `ge` или символы `==`, `=`, `!=`, `<>`, `<`, `<=`, `>`, `>=`. |
| `as` | `string`, `number`, `decimal` | `string` | Способ сравнения. |
| `decimalSeparator` | один символ | `","` | Разделитель для `as: "decimal"`. |
| `skipIfEmpty` | bool | `true` | Не проверять строку, если `left` или `right` пусто. |

Сравнение: `string` — лексикографически; `number` — как десятичные числа с точкой (`^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$`); `decimal` — с указанным разделителем (`^[+-]?\d+(?:<sep>\d+)?$`). Если при `number`/`decimal` значение не разбирается как число, проверка для строки пропускается (отдельной ошибки нет). Нарушение — `compareFailed`, `details`: `left`, `right`, `operator`, `left_value`, `right_value`.

### 7.3 `compareDates`

| Ключ | Тип | По умолчанию | Описание |
| --- | --- | --- | --- |
| `left`, `right` | строка | — | Логические имена полей. |
| `operator` | строка | — | Те же операторы, что у `compare`. |
| `format` | шаблон даты или `"auto"` | не задан | Формат разбора дат. Если не задан или `"auto"` — перебираются встроенные `date`-кандидаты (`dd.mm.yyyy`, `yyyy-mm-dd`, `dd.mm.yy`, `dd/mm/yyyy`); эталон между строками не фиксируется. |
| `skipIfEmpty` | bool | `true` | Пропускать строку, если одно из значений пустое. |

Оба значения разбираются в дату; если хотя бы одно не разобралось — проверка строки пропускается. Нарушение — `compareFailed` с деталями аналогично `compare`.

### 7.4 `requiredIf`

| Ключ | Тип | Описание |
| --- | --- | --- |
| `field` | строка | Логическое имя целевого поля, которое становится обязательным. |
| `when` | объект | Условие: `field`, `operator`, `value`. |

Операторы условия `when.operator`:

| Оператор | `when.value` | Условие истинно, когда |
| --- | --- | --- |
| `eq` | обязательно | значение поля равно `str(value)` |
| `ne` | обязательно | значение поля не равно `str(value)` |
| `in` | непустой массив | значение входит в список (элементы приводятся к строке) |
| `notIn` | непустой массив | значение не входит в список |
| `notEmpty` | запрещено | значение непустое |
| `empty` | запрещено | значение пустое |

Если условие истинно, а целевое поле пустое — `requiredMissing` с severity и сообщением проверки. Значения сравниваются без trim, как строки.

## 8. Шаблоны сообщений `message`

`message` — строка в синтаксисе `str.format` Python. Доступные подстановки:

- общие: `{file}`, `{row}`, `{line}`, `{column}`, `{header}`, `{column_index}`, `{check}`, `{code}`, `{value}`, `{expected}`;
- дополнительные: `{first_row}` для `unique`, `{actual}` для `rowWidth`, `{error}` для файловых ошибок чтения, `{count}` для `nullByte`/`encodingReplacement`.

Неизвестный плейсхолдер остаётся в тексте как есть (`{name}`); при ошибке форматирования сообщение используется без изменений. Значение `value` в отчёте экранируется (переносы строк/табуляция) и обрезается до 200 символов.

## 9. Коды ошибок конфигурации и результата

- Ошибка синтаксиса/схемы JSON, неизвестный ключ, неверный тип, некомпилируемый `regex` или шаблон даты, неизвестное правило — код возврата `2`, код `configInvalid` (или `unknownRule`), отчёт не создаётся.
- Нарушения данных — код возврата `1` (если есть хотя бы одна `error`), `0` — если ошибок нет (предупреждения допустимы).
- Файловые коды, не зависящие от правила: `emptyFile`, `parseError`, `nullByte`, `encodingReplacement`, `fileUnreadable`.

## 10. Пример правила для rules.json

Ниже — фактическое содержимое «CODE/config/rules.json» (правило «bank_transactions»):

```json
{
  "version": 1,
  "limits": {
    "maxErrorsDetail": 1000,
    "maxWarningsDetail": 1000
  },
  "rules": {
    "bank_transactions": {
      "description": "Банковские транзакции: 21 колонка, разделитель «;», заголовок в первой строке",
      "dialect": {
        "delimiter": ";",
        "quoteChar": "\"",
        "doubleQuote": true,
        "encoding": "auto",
        "hasHeader": true,
        "maxFieldSize": 10485760,
        "skipEmptyRows": true,
        "stopAtMarker": "Итого к оплате"
      },
      "header": {
        "columnOrder": "any",
        "unknownColumns": "warning",
        "duplicateColumns": "error",
        "allowTrailingDelimiter": false,
        "trim": true,
        "caseInsensitive": false
      },
      "columns": [
        {
          "name": "processingDate",
          "header": ["Дата обработки транзакции Банком"],
          "required": true,
          "checks": [
            {
              "type": "date",
              "format": "auto",
              "candidates": ["dd.mm.yyyy"],
              "inferScope": "file",
              "emptyColumn": true,
              "severity": "error"
            }
          ]
        },
        {
          "name": "transactionDate",
          "header": ["Дата совершения транзакции"],
          "required": true,
          "checks": [
            {
              "type": "date",
              "format": "auto",
              "candidates": ["dd.mm.yyyy", "yyyy-mm-dd"],
              "inferScope": "file",
              "emptyColumn": true,
              "severity": "error"
            }
          ]
        },
        {
          "name": "transactionTime",
          "header": ["Время совершения транзакции"],
          "required": true,
          "checks": [
            {
              "type": "time",
              "format": "auto",
              "candidates": ["HH:mm:ss"],
              "inferScope": "file",
              "emptyColumn": true,
              "severity": "error"
            }
          ]
        },
        {
          "name": "customerName",
          "header": ["Наименование Заказчика (юр.лица)"],
          "required": true,
          "checks": [
            {"type": "string", "maxLength": 200, "severity": "error"}
          ]
        },
        {
          "name": "customerInn",
          "header": ["ИНН Заказчика"],
          "required": true,
          "checks": [
            {
              "type": "regex",
              "pattern": "^\\d{10}$",
              "severity": "error",
              "message": "ИНН заказчика должен состоять из 10 цифр: получено «{value}»"
            }
          ]
        },
        {
          "name": "outletName",
          "header": ["Название Торговой точки/розничной сети Заказчика"],
          "required": true,
          "checks": [
            {"type": "string", "maxLength": 200, "severity": "error"}
          ]
        },
        {
          "name": "outletAddress",
          "header": ["Адрес Торговой точки"],
          "required": true,
          "checks": [
            {"type": "string", "maxLength": 300, "severity": "error"}
          ]
        },
        {
          "name": "terminalId",
          "header": ["Идентификатор платежного терминала"],
          "required": true,
          "checks": [
            {"type": "regex", "pattern": "^\\d{1,20}$", "severity": "error"}
          ]
        },
        {
          "name": "cardNumber",
          "header": ["Номер банковской карты"],
          "required": true,
          "checks": [
            {"type": "regex", "pattern": "^\\d{6}\\*{6}\\d{4}$", "severity": "error"}
          ]
        },
        {
          "name": "amount",
          "header": ["Сумма операции, руб."],
          "required": true,
          "checks": [
            {
              "type": "decimal",
              "decimalSeparator": ",",
              "allowSign": true,
              "min": -100000000,
              "max": 100000000,
              "severity": "error"
            }
          ]
        },
        {
          "name": "feeRate",
          "header": ["Общий размер вознаграждения, %"],
          "required": true,
          "checks": [
            {
              "type": "decimal",
              "decimalSeparator": ",",
              "allowSign": false,
              "min": 0,
              "max": 100,
              "severity": "error"
            }
          ]
        },
        {
          "name": "feeAmount",
          "header": ["Вознаграждение в адрес Компании, руб."],
          "required": true,
          "checks": [
            {
              "type": "decimal",
              "decimalSeparator": ",",
              "allowSign": true,
              "min": -100000000,
              "max": 100000000,
              "severity": "error"
            }
          ]
        },
        {
          "name": "city",
          "header": ["Город"],
          "required": true,
          "checks": [
            {"type": "string", "minLength": 2, "maxLength": 100, "severity": "error"}
          ]
        },
        {
          "name": "authCode",
          "header": ["Код авторизации"],
          "required": true,
          "checks": [
            {"type": "regex", "pattern": "^\\d{6}$", "severity": "error"}
          ]
        },
        {
          "name": "rrn",
          "header": ["Уникальный номер операции (RRN)"],
          "required": true,
          "checks": [
            {"type": "regex", "pattern": "^\\d{12}$", "severity": "error"},
            {"type": "unique", "scope": "file", "backend": "sqlite", "severity": "error"}
          ]
        },
        {
          "name": "googleToken",
          "header": ["google_токен"],
          "checks": [
            {"type": "regex", "pattern": "^\\d{6}\\*{6}\\d{4}$", "severity": "error"}
          ]
        },
        {
          "name": "samsungToken",
          "header": ["samsung_токен"],
          "checks": [
            {"type": "regex", "pattern": "^\\d{6}\\*{6}\\d{4}$", "severity": "error"}
          ]
        },
        {
          "name": "appleToken",
          "header": ["apple_токен"],
          "checks": [
            {"type": "regex", "pattern": "^\\d{6}\\*{6}\\d{4}$", "severity": "error"}
          ]
        },
        {
          "name": "mirToken",
          "header": ["Мир_токен", "mir_токен"],
          "checks": [
            {"type": "regex", "pattern": "^\\d{6}\\*{6}\\d{4}$", "severity": "error"}
          ]
        },
        {
          "name": "loyaltyProgram",
          "header": ["Код программы лояльности"],
          "checks": [
            {
              "type": "enum",
              "values": ["ТестБонус", "ОПМ-Бонус"],
              "severity": "warning"
            }
          ]
        },
        {
          "name": "promo",
          "header": ["Акция в ОМП"],
          "checks": [
            {"type": "string", "maxLength": 100, "severity": "error"}
          ]
        }
      ],
      "rowChecks": [
        {"type": "rowWidth", "severity": "error"},
        {
          "type": "compareDates",
          "left": "processingDate",
          "operator": "ge",
          "right": "transactionDate",
          "severity": "error",
          "message": "Дата обработки не может быть раньше даты совершения транзакции"
        },
        {
          "type": "requiredIf",
          "field": "loyaltyProgram",
          "when": {"field": "mirToken", "operator": "notEmpty"},
          "severity": "error",
          "message": "Код программы лояльности обязателен при заполненном Мир_токен"
        }
      ]
    }
  }
}
```
