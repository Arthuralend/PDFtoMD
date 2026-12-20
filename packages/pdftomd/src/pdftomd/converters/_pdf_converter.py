import os
import sys
from typing import Any, BinaryIO, Iterable, List, Optional, Set, Union

from .._base_converter import DocumentConverter, DocumentConverterResult
from .._exceptions import MISSING_DEPENDENCY_MESSAGE, MissingDependencyException
from .._stream_info import StreamInfo
from ._layout import (
    Image,
    LayoutAnalyzer,
    LayoutOptions,
    Line,
    Table,
    Word,
    detect_gutter,
    find_margin_lines,
    group_lines,
    reading_order,
    split_columns,
    merge_cross_page_paragraphs,
    render_blocks,
)

# Как в markitdown: ошибку импорта запоминаем и сообщаем только при конвертации.
_dependency_exc_info = None
try:
    import pdfplumber
except ImportError:
    _dependency_exc_info = sys.exc_info()

ACCEPTED_MIME_TYPE_PREFIXES = ["application/pdf", "application/x-pdf"]
ACCEPTED_FILE_EXTENSIONS = [".pdf"]

PagesArg = Union[None, str, int, Iterable[int]]


def accepts_pdf(stream_info: StreamInfo) -> bool:
    mimetype = (stream_info.mimetype or "").lower()
    extension = (stream_info.extension or "").lower()
    if extension in ACCEPTED_FILE_EXTENSIONS:
        return True
    return any(mimetype.startswith(p) for p in ACCEPTED_MIME_TYPE_PREFIXES)


def parse_pages(pages: PagesArg, total: int) -> List[int]:
    """Номера страниц (с 1) → индексы (с 0). Поддерживает "1-3,5", "4-", 7, [1, 2]."""
    if pages is None or pages == "":
        return list(range(total))
    if isinstance(pages, int):
        numbers = [pages]
    elif isinstance(pages, str):
        numbers = []
        for part in pages.replace(" ", "").split(","):
            if not part:
                continue
            if "-" in part:
                start_s, end_s = part.split("-", 1)
                start = int(start_s) if start_s else 1
                end = int(end_s) if end_s else total
                numbers.extend(range(start, end + 1))
            else:
                numbers.append(int(part))
    else:
        numbers = [int(p) for p in pages]
    result: List[int] = []
    for n in numbers:
        if n < 1:
            raise ValueError(f"Номера страниц начинаются с 1, получено {n}")
        if n <= total and (n - 1) not in result:
            result.append(n - 1)
    return sorted(result)


class PdfConverter(DocumentConverter):
    """PDF → Markdown с восстановлением структуры.

    Распознаёт заголовки (по размеру шрифта и жирным коротким строкам), абзацы,
    маркированные и нумерованные списки, таблицы, жирный/курсив, убирает
    колонтитулы, номера страниц и переносы слов.

    Опции (передаются как ``PdfToMd().convert(path, **options)``):

    * ``pages`` — страницы: ``"1-3,5"``, ``7``, ``[1, 2]``;
    * ``extract_tables`` (True) — распознавать таблицы;
    * ``strip_headers_footers`` (True) — удалять колонтитулы;
    * ``detect_columns`` (True) — распознавать многоколоночную вёрстку;
    * ``bold_headings`` (True) — жирные короткие строки считать подзаголовками;
    * ``page_markers`` (False) — вставлять ``<!-- page: N -->``;
    * ``image_dir`` (None) — папка для сохранения изображений; если задана,
      картинки вставляются как ``![](путь)``;
    * ``image_link_prefix`` (None) — префикс ссылок на картинки в Markdown
      (по умолчанию — путь ``image_dir``);
    * ``password`` — пароль для зашифрованных PDF.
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

        extract_tables = kwargs.get("extract_tables", True)
        strip_hf = kwargs.get("strip_headers_footers", True)
        page_markers = kwargs.get("page_markers", False)
        image_dir: Optional[str] = kwargs.get("image_dir")
        link_prefix: Optional[str] = kwargs.get("image_link_prefix")
        detect_columns = kwargs.get("detect_columns", True)
        options = LayoutOptions(bold_headings=kwargs.get("bold_headings", True))

        pages_lines: List[List[Line]] = []
        pages_tables: List[List[Table]] = []
        pages_images: List[List[Image]] = []
        pages_gutters: List[Optional[float]] = []
        page_heights: List[float] = []
        page_numbers: List[int] = []

        open_kwargs = {}
        if kwargs.get("password") is not None:
            open_kwargs["password"] = kwargs["password"]

        with pdfplumber.open(file_stream, **open_kwargs) as pdf:
            metadata = dict(pdf.metadata or {})
            indexes = parse_pages(kwargs.get("pages"), len(pdf.pages))
            for idx in indexes:
                page = pdf.pages[idx]
                page_no = idx + 1
                tables = self._extract_tables(page, page_no) if extract_tables else []
                words = self._extract_words(page, tables)
                gutter = detect_gutter(words, float(page.width)) if detect_columns else None
                lines = split_columns(group_lines(words, page=page_no), gutter)
                images = (
                    self._extract_images(page, page_no, image_dir, link_prefix, stream_info)
                    if image_dir
                    else []
                )
                pages_lines.append(lines)
                pages_tables.append(tables)
                pages_images.append(images)
                pages_gutters.append(gutter)
                page_heights.append(float(page.height))
                page_numbers.append(page_no)
                page.flush_cache()  # экономим память на больших документах

            # Колонтитулы ищутся по повторам; если выбрано мало страниц,
            # добавляем для сравнения несколько соседних страниц документа.
            ref_lines: List[List[Line]] = []
            ref_heights: List[float] = []
            if strip_hf and len(indexes) < min(4, len(pdf.pages)):
                for idx in _neighbour_pages(indexes, len(pdf.pages), 4 - len(indexes)):
                    page = pdf.pages[idx]
                    ref_lines.append(group_lines(self._extract_words(page, []), page=idx + 1))
                    ref_heights.append(float(page.height))
                    page.flush_cache()

        drop: Set[int] = (
            find_margin_lines(pages_lines + ref_lines, page_heights + ref_heights)
            if strip_hf
            else set()
        )
        pages_lines = [[l for l in lines if id(l) not in drop] for lines in pages_lines]

        ordered = [
            [el for el in reading_order(lines, gutter)]
            for lines, gutter in zip(pages_lines, pages_gutters)
        ]
        analyzer = LayoutAnalyzer([l for lines in ordered for l in lines], options)
        blocks = []
        for lines, tables, images, gutter in zip(
            pages_lines, pages_tables, pages_images, pages_gutters
        ):
            blocks.extend(analyzer.page_blocks(lines, tables, images, gutter))
        if not page_markers:
            blocks = merge_cross_page_paragraphs(blocks)

        markdown = render_blocks(blocks, page_markers=page_markers)

        title = _clean_meta(metadata.get("Title"))
        if not title:
            for b in blocks:
                if b.kind == "heading" and b.level == 1:
                    title = " ".join(l.text.strip() for l in b.lines)
                    break

        return DocumentConverterResult(
            markdown=markdown,
            title=title or None,
            metadata={
                "pages": page_numbers,
                "author": _clean_meta(metadata.get("Author")),
                "has_text": any(pages_lines),
                "pdf_metadata": {k: _clean_meta(v) for k, v in metadata.items()},
            },
        )

    # ---------------------------------------------------------------- helpers

    @staticmethod
    def _extract_tables(page: Any, page_no: int) -> List[Table]:
        tables: List[Table] = []
        try:
            found = page.find_tables()
        except Exception:
            return tables
        for t in found:
            rows = t.extract()
            n_cols = max((len(r) for r in rows), default=0)
            n_filled = sum(1 for r in rows for c in r if c and str(c).strip())
            # Рамка вокруг текста — не таблица.
            if len(rows) < 2 or n_cols < 2 or n_filled < 2:
                continue
            x0, top, x1, bottom = t.bbox
            tables.append(
                Table(rows=rows, top=top, bottom=bottom, page=page_no, x0=x0, x1=x1)
            )
        return tables

    @staticmethod
    def _extract_words(page: Any, tables: List[Table]) -> List[Word]:
        try:
            source = page.dedupe_chars()
        except Exception:
            source = page
        raw_words = source.extract_words(
            extra_attrs=["fontname", "size"],
            # Допуск относительно размера шрифта: при плотной выключке
            # межсловный пробел бывает уже фиксированных 3 pt.
            x_tolerance_ratio=0.15,
            keep_blank_chars=False,
            use_text_flow=False,
        )
        bboxes = [(t.x0, t.top, t.x1, t.bottom) for t in tables]
        words = []
        for w in raw_words:
            cx = (w["x0"] + w["x1"]) / 2
            cy = (w["top"] + w["bottom"]) / 2
            if any(x0 <= cx <= x1 and t <= cy <= b for x0, t, x1, b in bboxes):
                continue  # текст ячеек уже попал в таблицу
            words.append(Word.from_pdfplumber(w))
        return words

    @staticmethod
    def _extract_images(
        page: Any,
        page_no: int,
        image_dir: str,
        link_prefix: Optional[str],
        stream_info: StreamInfo,
    ) -> List[Image]:
        os.makedirs(image_dir, exist_ok=True)
        stem = os.path.splitext(stream_info.filename or "document")[0]
        result: List[Image] = []
        for n, img in enumerate(page.images, start=1):
            x0 = max(float(img["x0"]), 0.0)
            top = max(float(img["top"]), 0.0)
            x1 = min(float(img["x1"]), float(page.width))
            bottom = min(float(img["bottom"]), float(page.height))
            if x1 - x0 < 16 or bottom - top < 16:
                continue  # пропускаем иконки и мусор
            name = f"{stem}_p{page_no}_img{n}.png"
            path = os.path.join(image_dir, name)
            try:
                page.crop((x0, top, x1, bottom)).to_image(resolution=150).save(path)
            except Exception:
                continue
            prefix = image_dir if link_prefix is None else link_prefix
            link = f"{prefix.rstrip('/')}/{name}" if prefix else name
            result.append(
                Image(
                    path=link.replace(os.sep, "/"),
                    top=top,
                    bottom=bottom,
                    page=page_no,
                    x0=x0,
                    x1=x1,
                )
            )
        return result


def _neighbour_pages(selected: List[int], total: int, count: int) -> List[int]:
    """До ``count`` невыбранных страниц, ближайших к выбранным."""
    chosen = set(selected)
    candidates = sorted(
        (i for i in range(total) if i not in chosen),
        key=lambda i: min(abs(i - s) for s in selected) if selected else i,
    )
    return candidates[:count]


def _clean_meta(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, bytes):
        for enc in ("utf-8", "utf-16", "latin-1"):
            try:
                value = value.decode(enc)
                break
            except UnicodeDecodeError:
                continue
    text = str(value).strip().strip("\x00")
    return text or None
