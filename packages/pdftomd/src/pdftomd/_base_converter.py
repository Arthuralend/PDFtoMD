from typing import Any, BinaryIO, Dict, Optional

from ._stream_info import StreamInfo


class DocumentConverterResult:
    """Результат конвертации: Markdown плюс необязательные заголовок и метаданные."""

    def __init__(
        self,
        markdown: str,
        *,
        title: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        self.markdown = markdown
        self.title = title
        self.metadata = metadata or {}

    @property
    def text_content(self) -> str:
        """Синоним ``markdown`` (для совместимости с API markitdown)."""
        return self.markdown

    @text_content.setter
    def text_content(self, markdown: str) -> None:
        self.markdown = markdown

    def __str__(self) -> str:
        return self.markdown


class DocumentConverter:
    """Базовый класс конвертеров.

    Подкласс реализует два метода:

    * ``accepts`` — быстрая проверка (по расширению, MIME или первым байтам),
      может ли конвертер обработать поток. Позицию потока нужно вернуть на место.
    * ``convert`` — сама конвертация. Возвращает ``DocumentConverterResult``.
    """

    def accepts(
        self, file_stream: BinaryIO, stream_info: StreamInfo, **kwargs: Any
    ) -> bool:
        raise NotImplementedError(
            f"{type(self).__name__} должен реализовать метод accepts()."
        )

    def convert(
        self, file_stream: BinaryIO, stream_info: StreamInfo, **kwargs: Any
    ) -> DocumentConverterResult:
        raise NotImplementedError(f"{type(self).__name__} должен реализовать convert().")
