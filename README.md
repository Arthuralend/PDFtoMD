# PDFtoMD

Конвертер PDF в Markdown, устроенный по образцу
[microsoft/markitdown](https://github.com/microsoft/markitdown/tree/main/packages):
монорепозиторий с пакетами в `packages/`.

| Пакет | Описание |
|---|---|
| [`pdftomd`](packages/pdftomd) | основная библиотека и CLI `pdftomd` |
| [`pdftomd-sample-plugin`](packages/pdftomd-sample-plugin) | пример плагина (YAML front matter с метаданными) |

## Быстрый старт

```bash
pip install -e packages/pdftomd
```

```bash
pdftomd document.pdf -o document.md
```

```python
from pdftomd import PdfToMd

print(PdfToMd().convert("document.pdf").markdown)
```

Подробности — в [README пакета](packages/pdftomd/README.md).
