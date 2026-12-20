from typing import Any, List, Optional

MISSING_DEPENDENCY_MESSAGE = """{converter} распознал файл как {extension}, \
но нужные зависимости не установлены. Установите их, например:

* pip install pdftomd

"""


class PdfToMdException(Exception):
    """Базовое исключение пакета pdftomd."""


class MissingDependencyException(PdfToMdException):
    """Конвертер подходит для файла, но его зависимости не установлены."""


class UnsupportedFormatException(PdfToMdException):
    """Ни один конвертер не принял этот файл."""


class FailedConversionAttempt:
    """Одна неудачная попытка конвертации (конвертер + перехваченное исключение)."""

    def __init__(self, converter: Any, exc_info: Optional[tuple] = None):
        self.converter = converter
        self.exc_info = exc_info


class FileConversionException(PdfToMdException):
    """Все подходящие конвертеры завершились ошибкой."""

    def __init__(
        self,
        message: Optional[str] = None,
        attempts: Optional[List[FailedConversionAttempt]] = None,
    ):
        self.attempts = attempts
        if message is None:
            if not attempts:
                message = "Не удалось сконвертировать файл."
            else:
                parts = [f"Не удалось сконвертировать файл ({len(attempts)} попыток):"]
                for attempt in attempts:
                    name = type(attempt.converter).__name__
                    if attempt.exc_info is None:
                        parts.append(f" - {name}: ошибка без подробностей.")
                    else:
                        exc = attempt.exc_info[1]
                        parts.append(f" - {name}: {type(exc).__name__}: {exc}")
                message = "\n".join(parts)
        super().__init__(message)
