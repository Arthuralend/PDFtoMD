import io
import mimetypes
import os
import shutil
import sys
import traceback
import urllib.parse
import urllib.request
from dataclasses import dataclass
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, BinaryIO, List, Optional, Union
from warnings import warn

from ._base_converter import DocumentConverter, DocumentConverterResult
from ._exceptions import (
    FailedConversionAttempt,
    FileConversionException,
    UnsupportedFormatException,
)
from ._stream_info import StreamInfo
from .converters import PdfConverter, PlainPdfConverter

# Меньшее значение = более высокий приоритет (как в markitdown).
PRIORITY_SPECIFIC_FILE_FORMAT = 0.0
PRIORITY_GENERIC_FILE_FORMAT = 10.0

PLUGIN_ENTRY_POINT_GROUP = "pdftomd.plugin"

_plugins: Optional[List[Any]] = None


def _load_plugins() -> List[Any]:
    """Загружает плагины из entry points группы ``pdftomd.plugin`` (один раз)."""
    global _plugins
    if _plugins is not None:
        return _plugins
    _plugins = []
    for ep in entry_points(group=PLUGIN_ENTRY_POINT_GROUP):
        try:
            _plugins.append(ep.load())
        except Exception:
            tb = traceback.format_exc()
            warn(f"Не удалось загрузить плагин '{ep.name}':\n{tb}")
    return _plugins


@dataclass(kw_only=True, frozen=True)
class ConverterRegistration:
    converter: DocumentConverter
    priority: float


class PdfToMd:
    """Конвертер PDF → Markdown с расширяемым набором конвертеров.

    Пример::

        from pdftomd import PdfToMd
        result = PdfToMd().convert("document.pdf")
        print(result.markdown)
    """

    def __init__(
        self,
        *,
        enable_builtins: Optional[bool] = None,
        enable_plugins: Optional[bool] = None,
        **kwargs: Any,
    ):
        self._converters: List[ConverterRegistration] = []
        self._builtins_enabled = False
        self._plugins_enabled = False
        # Опции по умолчанию, передаются каждому конвертеру
        self._default_options = dict(kwargs)

        if enable_builtins is None or enable_builtins:
            self.enable_builtins()
        if enable_plugins:
            self.enable_plugins()

    # ------------------------------------------------------------------ setup

    def enable_builtins(self, **kwargs: Any) -> None:
        if self._builtins_enabled:
            warn("Встроенные конвертеры уже включены.", RuntimeWarning)
            return
        # Сначала регистрируется общий (fallback), затем специфичный.
        self.register_converter(PlainPdfConverter(), priority=PRIORITY_GENERIC_FILE_FORMAT)
        self.register_converter(PdfConverter(), priority=PRIORITY_SPECIFIC_FILE_FORMAT)
        self._builtins_enabled = True

    def enable_plugins(self, **kwargs: Any) -> None:
        if self._plugins_enabled:
            warn("Плагины уже включены.", RuntimeWarning)
            return
        for plugin in _load_plugins():
            try:
                plugin.register_converters(self, **kwargs)
            except Exception:
                tb = traceback.format_exc()
                warn(f"Ошибка при регистрации конвертеров плагина {plugin}:\n{tb}")
        self._plugins_enabled = True

    def register_converter(
        self,
        converter: DocumentConverter,
        *,
        priority: float = PRIORITY_SPECIFIC_FILE_FORMAT,
    ) -> None:
        """Регистрирует конвертер. Конвертеры с меньшим priority пробуются раньше;
        при равном приоритете — зарегистрированный позже."""
        self._converters.insert(
            0, ConverterRegistration(converter=converter, priority=priority)
        )

    # ---------------------------------------------------------------- convert

    def convert(
        self,
        source: Union[str, Path, BinaryIO, bytes],
        *,
        stream_info: Optional[StreamInfo] = None,
        **kwargs: Any,
    ) -> DocumentConverterResult:
        """Конвертирует путь, URI (file:, data:, http(s):), bytes или бинарный поток."""
        if isinstance(source, (bytes, bytearray)):
            return self.convert_stream(io.BytesIO(source), stream_info=stream_info, **kwargs)
        if isinstance(source, str):
            if source.startswith(("http:", "https:", "file:", "data:")):
                return self.convert_uri(source, stream_info=stream_info, **kwargs)
            return self.convert_local(source, stream_info=stream_info, **kwargs)
        if isinstance(source, Path):
            return self.convert_local(source, stream_info=stream_info, **kwargs)
        if hasattr(source, "read"):
            return self.convert_stream(source, stream_info=stream_info, **kwargs)
        raise TypeError(
            f"Неподдерживаемый тип источника: {type(source).__name__}. "
            "Ожидается путь, URI, bytes или бинарный поток."
        )

    def convert_local(
        self,
        path: Union[str, Path],
        *,
        stream_info: Optional[StreamInfo] = None,
        **kwargs: Any,
    ) -> DocumentConverterResult:
        path = str(path)
        base = StreamInfo(
            local_path=path,
            filename=os.path.basename(path),
            extension=os.path.splitext(path)[1].lower() or None,
        )
        if stream_info is not None:
            base = base.copy_and_update(stream_info)
        with open(path, "rb") as fh:
            return self._convert(fh, self._guess_stream_info(fh, base), **kwargs)

    def convert_stream(
        self,
        stream: BinaryIO,
        *,
        stream_info: Optional[StreamInfo] = None,
        **kwargs: Any,
    ) -> DocumentConverterResult:
        # Конвертерам нужен seek(), поэтому несикаемые потоки буферизуем.
        if not stream.seekable():
            buffer = io.BytesIO()
            shutil.copyfileobj(stream, buffer)
            buffer.seek(0)
            stream = buffer
        base = stream_info or StreamInfo()
        return self._convert(stream, self._guess_stream_info(stream, base), **kwargs)

    def convert_uri(
        self,
        uri: str,
        *,
        stream_info: Optional[StreamInfo] = None,
        **kwargs: Any,
    ) -> DocumentConverterResult:
        uri = uri.strip()
        parsed = urllib.parse.urlparse(uri)
        if parsed.scheme == "file":
            path = urllib.request.url2pathname(parsed.path)
            return self.convert_local(path, stream_info=stream_info, **kwargs)

        if parsed.scheme == "data":
            with urllib.request.urlopen(uri) as resp:
                data = resp.read()
                mimetype = resp.headers.get_content_type()
            base = StreamInfo(mimetype=mimetype)
            if stream_info is not None:
                base = base.copy_and_update(stream_info)
            return self.convert_stream(io.BytesIO(data), stream_info=base, **kwargs)

        if parsed.scheme in ("http", "https"):
            req = urllib.request.Request(uri, headers={"User-Agent": "pdftomd"})
            with urllib.request.urlopen(req) as resp:
                data = resp.read()
                mimetype = resp.headers.get_content_type()
            filename = os.path.basename(urllib.parse.unquote(parsed.path)) or None
            base = StreamInfo(
                url=uri,
                mimetype=mimetype,
                filename=filename,
                extension=os.path.splitext(filename)[1].lower() if filename else None,
            )
            if stream_info is not None:
                base = base.copy_and_update(stream_info)
            return self.convert_stream(io.BytesIO(data), stream_info=base, **kwargs)

        raise ValueError(f"Неподдерживаемая схема URI: {parsed.scheme!r}")

    # --------------------------------------------------------------- internal

    def _guess_stream_info(self, stream: BinaryIO, base: StreamInfo) -> List[StreamInfo]:
        """Дополняет подсказки по расширению/MIME и сигнатуре файла."""
        guesses: List[StreamInfo] = []
        mimetype, extension = base.mimetype, base.extension
        if extension and not extension.startswith("."):
            extension = "." + extension
        if mimetype is None and extension:
            mimetype = mimetypes.types_map.get(extension.lower())
        if extension is None and mimetype:
            extension = mimetypes.guess_extension(mimetype)
        guesses.append(base.copy_and_update(mimetype=mimetype, extension=extension))

        # Проверяем сигнатуру PDF ("%PDF-" в первых 1024 байтах).
        pos = stream.tell()
        try:
            head = stream.read(1024)
        finally:
            stream.seek(pos)
        if b"%PDF-" in head and (extension or "").lower() != ".pdf":
            guesses.append(
                base.copy_and_update(mimetype="application/pdf", extension=".pdf")
            )
        return guesses

    def _convert(
        self, file_stream: BinaryIO, stream_info_guesses: List[StreamInfo], **kwargs: Any
    ) -> DocumentConverterResult:
        options = {**self._default_options, **kwargs}
        failed_attempts: List[FailedConversionAttempt] = []
        # sorted() стабилен: при равном приоритете сохраняется порядок регистрации.
        registrations = sorted(self._converters, key=lambda r: r.priority)
        start = file_stream.tell()

        for stream_info in stream_info_guesses:
            for reg in registrations:
                converter = reg.converter
                file_stream.seek(start)
                try:
                    accepted = converter.accepts(file_stream, stream_info, **options)
                finally:
                    file_stream.seek(start)
                if not accepted:
                    continue
                try:
                    result = converter.convert(file_stream, stream_info, **options)
                except Exception:
                    failed_attempts.append(
                        FailedConversionAttempt(converter=converter, exc_info=sys.exc_info())
                    )
                    continue
                finally:
                    file_stream.seek(start)
                if result is not None:
                    result.markdown = _normalize_markdown(result.markdown)
                    return result

        if failed_attempts:
            raise FileConversionException(attempts=failed_attempts)
        raise UnsupportedFormatException(
            "Не найден конвертер для этого файла (ожидается PDF)."
        )


def _normalize_markdown(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    out: List[str] = []
    for line in lines:
        if line == "" and out and out[-1] == "":
            continue
        out.append(line)
    return "\n".join(out).strip() + "\n" if any(out) else ""
