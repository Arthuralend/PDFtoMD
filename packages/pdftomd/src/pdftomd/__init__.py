"""pdftomd — конвертер PDF в Markdown в стиле microsoft/markitdown."""

from .__about__ import __version__
from ._base_converter import DocumentConverter, DocumentConverterResult
from ._exceptions import (
    FailedConversionAttempt,
    FileConversionException,
    MissingDependencyException,
    PdfToMdException,
    UnsupportedFormatException,
)
from ._pdftomd import (
    PRIORITY_GENERIC_FILE_FORMAT,
    PRIORITY_SPECIFIC_FILE_FORMAT,
    PdfToMd,
)
from ._stream_info import StreamInfo

__all__ = [
    "__version__",
    "PdfToMd",
    "DocumentConverter",
    "DocumentConverterResult",
    "StreamInfo",
    "PdfToMdException",
    "MissingDependencyException",
    "FailedConversionAttempt",
    "FileConversionException",
    "UnsupportedFormatException",
    "PRIORITY_SPECIFIC_FILE_FORMAT",
    "PRIORITY_GENERIC_FILE_FORMAT",
]
