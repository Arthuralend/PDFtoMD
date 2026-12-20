"""Пример плагина pdftomd: добавляет YAML front matter с метаданными PDF.

Плагин — это модуль с двумя объектами:

* ``__plugin_interface_version__`` — версия интерфейса (сейчас 1);
* ``register_converters(pdftomd, **kwargs)`` — регистрирует конвертеры.

Модуль объявляется в pyproject.toml в группе entry points ``pdftomd.plugin``.
"""

import json
from typing import Any, BinaryIO

from pdftomd import DocumentConverter, DocumentConverterResult, PdfToMd, StreamInfo
from pdftomd.converters import PdfConverter

__plugin_interface_version__ = 1


def register_converters(pdftomd: PdfToMd, **kwargs: Any) -> None:
    # Отрицательный приоритет — срабатывает раньше встроенного PdfConverter (0.0).
    pdftomd.register_converter(FrontMatterPdfConverter(), priority=-1.0)


class FrontMatterPdfConverter(DocumentConverter):
    """Оборачивает встроенный PdfConverter и дописывает front matter."""

    def __init__(self) -> None:
        self._inner = PdfConverter()

    def accepts(self, file_stream: BinaryIO, stream_info: StreamInfo, **kwargs: Any) -> bool:
        return self._inner.accepts(file_stream, stream_info, **kwargs)

    def convert(
        self, file_stream: BinaryIO, stream_info: StreamInfo, **kwargs: Any
    ) -> DocumentConverterResult:
        result = self._inner.convert(file_stream, stream_info, **kwargs)
        fields = {
            "title": result.title,
            "author": result.metadata.get("author"),
            "source": stream_info.filename or stream_info.url,
            "pages": len(result.metadata.get("pages", [])),
        }
        # JSON-строки — корректные скаляры YAML, экранирование бесплатно.
        lines = [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fields.items() if v]
        result.markdown = "---\n" + "\n".join(lines) + "\n---\n\n" + result.markdown
        return result
