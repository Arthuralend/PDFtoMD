import sys
from typing import Any, BinaryIO

from .._base_converter import DocumentConverter, DocumentConverterResult
from .._exceptions import MISSING_DEPENDENCY_MESSAGE, MissingDependencyException
from .._stream_info import StreamInfo
from ._pdf_converter import accepts_pdf

_dependency_exc_info = None
try:
    import pdfminer.high_level
except ImportError:
    _dependency_exc_info = sys.exc_info()


class PlainPdfConverter(DocumentConverter):
    """Запасной конвертер: просто текст через pdfminer (как в markitdown).

    Используется, если основной ``PdfConverter`` не справился.
    """

    def accepts(self, file_stream: BinaryIO, stream_info: StreamInfo, **kwargs: Any) -> bool:
        return accepts_pdf(stream_info)

    def convert(
        self, file_stream: BinaryIO, stream_info: StreamInfo, **kwargs: Any
    ) -> DocumentConverterResult:
        if _dependency_exc_info is not None:
            raise MissingDependencyException(
                MISSING_DEPENDENCY_MESSAGE.format(
                    converter=type(self).__name__, extension=".pdf"
                )
            ) from _dependency_exc_info[1].with_traceback(_dependency_exc_info[2])
        text = pdfminer.high_level.extract_text(
            file_stream, password=kwargs.get("password") or ""
        )
        return DocumentConverterResult(markdown=text.replace("\x0c", "\n\n"))
