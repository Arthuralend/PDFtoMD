# pdftomd

Конвертер **PDF → Markdown** на Python. Архитектура повторяет
[microsoft/markitdown](https://github.com/microsoft/markitdown): класс-фасад,
конвертеры с приоритетами, `StreamInfo`, плагины через entry points и CLI.

markitdown превращает PDF почти в голый текст (через pdfminer). pdftomd
восстанавливает структуру документа:

| Что | Как |
|---|---|
| Заголовки `#`…`######` | по размеру шрифта относительно основного текста; короткие жирные строки становятся подзаголовками |
| Абзацы | строки склеиваются в абзацы, переносы слов убираются (`пере-`/`нос` → `перенос`), абзацы на стыке страниц и колонок объединяются |
| Списки | `•`, `-`, `1.`, `2)` и маркеры отдельным глифом (`(cid:127)`, «1» с отступом); вложенность по отступу |
| Таблицы | через pdfplumber, в виде Markdown-таблиц |
| **Жирный** / *курсив* | по имени шрифта |
| Колонтитулы | повторяющиеся верхние/нижние строки и номера страниц удаляются |
| Колонки | двухколоночная вёрстка читается по колонкам, а не построчно поперёк страницы |
| Изображения | по желанию сохраняются в PNG и вставляются как `![](...)` |

## Установка

```bash
pip install -e packages/pdftomd
```

## Командная строка

```bash
pdftomd document.pdf -o document.md
```

```bash
cat document.pdf | pdftomd > document.md
```

```bash
pdftomd report.pdf --pages 1-3,7 --images report_images --page-markers
```

Все параметры:

| Флаг | Назначение |
|---|---|
| `-o, --output FILE` | записать в файл (по умолчанию stdout) |
| `--pages "1-3,5"` | только эти страницы (`4-` — с 4-й до конца) |
| `--images DIR` | сохранять картинки в `DIR` и вставлять ссылки |
| `--image-link-prefix P` | префикс ссылок на картинки в Markdown |
| `--page-markers` | вставлять `<!-- page: N -->` перед каждой страницей |
| `--password PWD` | пароль зашифрованного PDF |
| `--no-tables` | не распознавать таблицы |
| `--no-columns` | не распознавать колонки |
| `--keep-headers-footers` | не удалять колонтитулы |
| `--no-bold-headings` | не делать жирные строки подзаголовками |
| `-x, --extension`, `-m, --mime-type` | подсказки о типе входа (для stdin) |
| `-p, --use-plugins`, `--list-plugins` | плагины |

## Python API

```python
from pdftomd import PdfToMd

md = PdfToMd()
result = md.convert("document.pdf")          # путь, Path, URL, file:/data: URI, bytes или поток
print(result.markdown)
print(result.title, result.metadata["pages"])

# Опции передаются в convert() или один раз в конструктор
result = md.convert("document.pdf", pages="2-4", image_dir="img", page_markers=True)
```

## Архитектура (как в markitdown)

```
PdfToMd.convert(source)
  ├─ convert_local / convert_stream / convert_uri     → бинарный поток
  ├─ _guess_stream_info()   расширение, MIME, сигнатура %PDF-
  └─ _convert()             перебор конвертеров по приоритету:
        accepts() → convert() → DocumentConverterResult
        исключение → пробуется следующий конвертер
```

| Модуль | Назначение |
|---|---|
| `_pdftomd.py` | `PdfToMd`: регистрация конвертеров, плагины, перебор |
| `_base_converter.py` | `DocumentConverter`, `DocumentConverterResult` |
| `_stream_info.py` | `StreamInfo` — подсказки о типе потока |
| `_exceptions.py` | `UnsupportedFormatException`, `FileConversionException`, … |
| `converters/_pdf_converter.py` | `PdfConverter` (приоритет 0.0): извлечение слов, таблиц, картинок через pdfplumber |
| `converters/_layout.py` | эвристики разметки: строки → блоки → Markdown (без зависимостей, легко тестировать) |
| `converters/_plain_pdf_converter.py` | `PlainPdfConverter` (приоритет 10.0): запасной вариант, просто текст через pdfminer |

Свой конвертер:

```python
from pdftomd import DocumentConverter, DocumentConverterResult, PdfToMd

class MyConverter(DocumentConverter):
    def accepts(self, file_stream, stream_info, **kwargs):
        return stream_info.extension == ".pdf"

    def convert(self, file_stream, stream_info, **kwargs):
        return DocumentConverterResult(markdown="...")

md = PdfToMd()
md.register_converter(MyConverter(), priority=-1.0)  # раньше встроенного
```

Плагины — см. [`pdftomd-sample-plugin`](../pdftomd-sample-plugin).

## Ограничения

- **Сканы без текстового слоя** не распознаются: нужен OCR. CLI выдаёт
  предупреждение. OCR можно добавить плагином.
- Структура восстанавливается эвристиками. На сложной вёрстке (три и более
  колонок, текст вокруг врезок, таблицы без линий) возможны ошибки.
- Таблицы без линий сетки pdfplumber обычно не находит. Их текст попадает
  в обычные абзацы.
- Перенос в составных словах с дефисом на конце строки (`chat-`/`optimized`)
  удаляется так же, как обычный перенос слова.

## Тесты

```bash
pip install -e "packages/pdftomd[test]"
```

```bash
python -m pytest packages/pdftomd/tests
```

Тестовые PDF генерируются на лету через reportlab.
