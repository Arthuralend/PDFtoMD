# pdftomd-sample-plugin

Пример плагина для [pdftomd](../pdftomd) — аналог `markitdown-sample-plugin`.
Добавляет в начало результата YAML front matter с метаданными PDF:

```markdown
---
title: "Sample Report"
author: "Tester"
source: "report.pdf"
pages: 2
---

# Annual Report 2026
...
```

## Установка и запуск

```bash
pip install -e packages/pdftomd-sample-plugin
```

```bash
pdftomd --list-plugins
```

```bash
pdftomd --use-plugins report.pdf
```

Из Python:

```python
from pdftomd import PdfToMd

md = PdfToMd(enable_plugins=True)
print(md.convert("report.pdf").markdown)
```

## Как написать свой плагин

1. Создайте модуль с `__plugin_interface_version__ = 1` и функцией
   `register_converters(pdftomd, **kwargs)`, в которой вызывается
   `pdftomd.register_converter(MyConverter(), priority=...)`.
2. Конвертер наследуется от `pdftomd.DocumentConverter` и реализует
   `accepts()` и `convert()`.
3. Объявите entry point в `pyproject.toml`:

   ```toml
   [project.entry-points."pdftomd.plugin"]
   my_plugin = "my_package"
   ```

Чем меньше `priority`, тем раньше конвертер пробуется: встроенный
`PdfConverter` имеет приоритет `0.0`, запасной `PlainPdfConverter` — `10.0`.
Если конвертер выбросит исключение, pdftomd перейдёт к следующему.
