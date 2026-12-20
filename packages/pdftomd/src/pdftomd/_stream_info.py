from dataclasses import asdict, dataclass
from typing import Optional


@dataclass(kw_only=True, frozen=True)
class StreamInfo:
    """Сведения о потоке, который нужно конвертировать.

    Все поля необязательны: они лишь подсказывают конвертерам, что за данные
    в потоке. Аналог ``markitdown.StreamInfo``.
    """

    mimetype: Optional[str] = None
    extension: Optional[str] = None
    charset: Optional[str] = None
    filename: Optional[str] = None
    local_path: Optional[str] = None
    url: Optional[str] = None

    def copy_and_update(self, *args, **kwargs) -> "StreamInfo":
        """Копия с обновлёнными полями (None-значения не перезаписывают)."""
        new_info = asdict(self)
        for si in args:
            assert isinstance(si, StreamInfo)
            new_info.update({k: v for k, v in asdict(si).items() if v is not None})
        if kwargs:
            new_info.update(kwargs)
        return StreamInfo(**new_info)
