"""Эвристический анализ разметки PDF-страниц.

Работает с «словами» (текст + координаты + шрифт), которые выдаёт pdfplumber,
и восстанавливает структуру документа: строки → блоки → заголовки, абзацы,
списки. Таблицы и изображения приходят готовыми и встраиваются по координатам.

Модуль не зависит от pdfplumber, поэтому его легко тестировать отдельно.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

# --------------------------------------------------------------------- regexes

_BULLET_CHARS = "•◦▪▫●○■□‣⁃∙·\u2013\u2014*\uf0b7\uf0a7\uf076\uf0d8\uf0fc-"
BULLET_RE = re.compile(r"^[" + re.escape(_BULLET_CHARS) + r"]\s+(?P<text>\S.*)$")
NUMBERED_RE = re.compile(r"^(?P<num>\d{1,3})[.)]\s+(?P<text>\S.*)$")
PAGE_NUMBER_RE = re.compile(
    r"^(?:(?:page|стр\.?|страница|с\.)\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?"
    r"(?:\s*(?:of|из|/)\s*\d{1,4})?$",
    re.IGNORECASE,
)
_SENTENCE_END = tuple(".!?:;…")


# ------------------------------------------------------------------ primitives


@dataclass
class Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    bold: bool = False
    italic: bool = False

    @classmethod
    def from_pdfplumber(cls, w: dict) -> "Word":
        bold, italic = font_flags(w.get("fontname", ""))
        return cls(
            text=w["text"],
            x0=float(w["x0"]),
            x1=float(w["x1"]),
            top=float(w["top"]),
            bottom=float(w["bottom"]),
            size=float(w.get("size") or (w["bottom"] - w["top"])),
            bold=bold,
            italic=italic,
        )


@dataclass
class Line:
    words: List[Word]
    page: int = 0
    column: int = 0  # 0 — левая (или единственная) колонка, 1 — правая

    @property
    def x0(self) -> float:
        return min(w.x0 for w in self.words)

    @property
    def x1(self) -> float:
        return max(w.x1 for w in self.words)

    @property
    def top(self) -> float:
        return min(w.top for w in self.words)

    @property
    def bottom(self) -> float:
        return max(w.bottom for w in self.words)

    @property
    def size(self) -> float:
        """Доминирующий размер шрифта (взвешенный по числу символов)."""
        weights: Counter = Counter()
        for w in self.words:
            weights[round(w.size * 2) / 2] += len(w.text)
        return weights.most_common(1)[0][0]

    @property
    def bold(self) -> bool:
        total = sum(len(w.text) for w in self.words)
        return total > 0 and sum(len(w.text) for w in self.words if w.bold) / total >= 0.8

    @property
    def italic(self) -> bool:
        total = sum(len(w.text) for w in self.words)
        return total > 0 and sum(len(w.text) for w in self.words if w.italic) / total >= 0.8

    @property
    def text(self) -> str:
        return "".join(text for text, _, _ in self.spans())

    def spans(self) -> List[Tuple[str, bool, bool]]:
        """Фрагменты строки с одинаковым начертанием: (текст, bold, italic)."""
        spans: List[Tuple[str, bool, bool]] = []
        prev: Optional[Word] = None
        for w in self.words:
            sep = ""
            if prev is not None and w.x0 - prev.x1 > 0.1 * max(w.size, 1.0):
                sep = " "
            if spans and spans[-1][1] == w.bold and spans[-1][2] == w.italic:
                t, b, i = spans[-1]
                spans[-1] = (t + sep + w.text, b, i)
            else:
                if sep and spans:
                    t, b, i = spans[-1]
                    spans[-1] = (t + sep, b, i)
                spans.append((w.text, w.bold, w.italic))
            prev = w
        return spans


@dataclass
class Table:
    rows: List[List[Optional[str]]]
    top: float
    bottom: float
    page: int = 0
    x0: float = 0.0
    x1: float = 0.0


@dataclass
class Image:
    path: str
    top: float
    bottom: float
    page: int = 0
    x0: float = 0.0
    x1: float = 0.0
    alt: str = ""


@dataclass
class Block:
    """Логический блок документа после анализа."""

    kind: str  # "heading" | "paragraph" | "list_item" | "table" | "image"
    page: int
    lines: List[Line] = field(default_factory=list)
    level: int = 0  # уровень заголовка (1..6) или вложенности списка (0..)
    marker: str = ""  # "-" или "3." для элементов списка
    table: Optional[Table] = None
    image: Optional[Image] = None
    first_text_override: Optional[str] = None  # текст первой строки без маркера
    text_x0: float = 0.0  # где начинается текст пункта списка (после маркера)

    @property
    def size(self) -> float:
        return self.lines[0].size if self.lines else 0.0

    @property
    def top(self) -> float:
        if self.lines:
            return self.lines[0].top
        if self.table:
            return self.table.top
        if self.image:
            return self.image.top
        return 0.0


# -------------------------------------------------------------------- helpers


def font_flags(fontname: str) -> Tuple[bool, bool]:
    """Определяет жирность и курсив по имени шрифта ("ABCDEF+Arial-BoldItalic")."""
    name = fontname.split("+", 1)[-1].lower()
    bold = any(k in name for k in ("bold", "black", "heavy", "semibold", "demi", "medi")) or (
        name.endswith(("-bd", ",bd", "-b"))
    )
    italic = any(k in name for k in ("italic", "oblique")) or name.endswith(
        ("-it", ",it", "-i")
    )
    return bold, italic


def group_lines(words: Iterable[Word], page: int = 0) -> List[Line]:
    """Собирает слова в строки по вертикальному перекрытию."""
    lines: List[Line] = []
    for w in sorted(words, key=lambda w: (round(w.top, 1), w.x0)):
        if not w.text.strip():
            continue
        target = None
        # Проверяем только несколько последних строк — они ближе всего по вертикали.
        for line in reversed(lines[-4:]):
            overlap = min(line.bottom, w.bottom) - max(line.top, w.top)
            height = min(line.bottom - line.top, w.bottom - w.top) or 1.0
            if overlap >= 0.5 * height:
                target = line
                break
        if target is None:
            lines.append(Line(words=[w], page=page))
        else:
            target.words.append(w)
    for line in lines:
        line.words.sort(key=lambda w: w.x0)
    lines.sort(key=lambda l: (round(l.top, 1), l.x0))
    return lines


def detect_gutter(words: Sequence[Word], page_width: float) -> Optional[float]:
    """Ищет вертикальный межколоночный промежуток в средней части страницы.

    Возвращает x-координату середины промежутка или None для одной колонки.
    """
    words = [w for w in words if w.text.strip()]
    if len(words) < 40 or page_width <= 0:
        return None
    lines = group_lines(words)
    if len(lines) < 10:
        return None
    lo, hi = int(page_width * 0.3), int(page_width * 0.7)
    allowed = max(1, int(len(lines) * 0.05))  # строки на всю ширину (заголовки)
    covered = []
    for x in range(lo, hi + 1):
        covered.append(sum(1 for w in words if w.x0 - 1 < x < w.x1 + 1) <= allowed)
    # Самый широкий непрерывный «пустой» отрезок.
    best_start, best_len, start = None, 0, None
    for i, empty in enumerate(covered + [False]):
        if empty and start is None:
            start = i
        elif not empty and start is not None:
            if i - start > best_len:
                best_start, best_len = start, i - start
            start = None
    if best_start is None or best_len < 6:
        return None
    gutter = lo + best_start + best_len / 2
    left = sum(1 for w in words if w.x1 <= gutter)
    right = sum(1 for w in words if w.x0 >= gutter)
    if left < len(words) * 0.2 or right < len(words) * 0.2:
        return None
    both = 0
    for line in lines:
        if any(w.x1 <= gutter for w in line.words) and any(
            w.x0 >= gutter for w in line.words
        ):
            both += 1
    return gutter if both >= 5 else None


def split_columns(lines: Sequence[Line], gutter: Optional[float]) -> List[Line]:
    """Разрезает строки, попавшие сразу в обе колонки, по промежутку."""
    if gutter is None:
        return list(lines)
    result: List[Line] = []
    for line in lines:
        if any(w.x0 < gutter < w.x1 for w in line.words):
            result.append(line)  # строка на всю ширину (заголовок и т.п.)
            line.column = -1
            continue
        left = [w for w in line.words if w.x1 <= gutter]
        right = [w for w in line.words if w.x0 >= gutter]
        if left:
            result.append(Line(words=left, page=line.page, column=0))
        if right:
            result.append(Line(words=right, page=line.page, column=1))
    return result


def reading_order(elements: Sequence[object], gutter: Optional[float]) -> List[object]:
    """Сортирует строки/таблицы/картинки в порядке чтения.

    Без колонок — сверху вниз. С колонками страница делится на секции
    элементами во всю ширину; внутри секции — сначала левая колонка, затем правая.
    """
    def top(el):
        return el.top

    by_top = sorted(elements, key=lambda e: (round(top(e), 1), 0 if not isinstance(e, Line) else 1))
    if gutter is None:
        return by_top
    keyed = []
    section, last_spanning = 0, None
    for el in by_top:
        if isinstance(el, Line):
            column = el.column
        else:
            x0, x1 = getattr(el, "x0", 0.0), getattr(el, "x1", 0.0)
            column = -1 if (x0 < gutter < x1 or x1 <= x0) else (0 if x1 <= gutter else 1)
        spanning = column == -1
        if last_spanning is not None and spanning != last_spanning:
            section += 1
        last_spanning = spanning
        keyed.append(((section, max(column, 0), round(top(el), 1)), el))
    keyed.sort(key=lambda kv: kv[0])
    return [el for _, el in keyed]


def body_font_size(lines: Iterable[Line]) -> float:
    counts: Counter = Counter()
    for line in lines:
        for w in line.words:
            counts[round(w.size * 2) / 2] += len(w.text)
    return counts.most_common(1)[0][0] if counts else 10.0


def heading_size_levels(lines: Iterable[Line], body_size: float) -> Dict[float, int]:
    """Сопоставляет крупным размерам шрифта уровни заголовков 1..6."""
    sizes: Set[float] = set()
    for line in lines:
        text = line.text.strip()
        if line.size >= body_size * 1.15 and 0 < len(text) <= 200 and _has_letters(text):
            sizes.add(line.size)
    # Близкие размеры (разница < 0.75 pt) считаем одним уровнем.
    clusters: List[List[float]] = []
    for size in sorted(sizes, reverse=True):
        if clusters and clusters[-1][-1] - size < 0.75:
            clusters[-1].append(size)
        else:
            clusters.append([size])
    levels: Dict[float, int] = {}
    for idx, cluster in enumerate(clusters):
        for size in cluster:
            levels[size] = min(idx + 1, 6)
    return levels


def typical_line_gap(lines: Sequence[Line], body_size: float) -> float:
    """Типичный межстрочный зазор внутри абзаца основного текста.

    Берём нижний квартиль, а не медиану: зазоры между пунктами списков и
    абзацами больше межстрочных и не должны сдвигать оценку."""
    gaps = []
    for prev, cur in zip(lines, lines[1:]):
        if prev.page != cur.page:
            continue
        if abs(prev.size - body_size) > 0.5 or abs(cur.size - body_size) > 0.5:
            continue
        gap = cur.top - prev.bottom
        if -1 <= gap <= body_size * 1.5:
            gaps.append(max(gap, 0.0))
    if not gaps:
        return body_size * 0.3
    gaps.sort()
    return gaps[(len(gaps) - 1) // 4]


def find_margin_lines(
    pages_lines: Sequence[Sequence[Line]],
    page_heights: Sequence[float],
    margin_ratio: float = 0.1,
) -> Set[int]:
    """Находит колонтитулы и номера страниц. Возвращает id() строк для удаления.

    Строка считается колонтитулом, если находится в верхних/нижних 10 % страницы
    и повторяется (с точностью до цифр) минимум на половине страниц, либо
    является одиночным номером страницы.
    """
    n_pages = len(pages_lines)
    candidates: List[Tuple[Line, str]] = []
    occurrences: Counter = Counter()
    for lines, height in zip(pages_lines, page_heights):
        seen = set()
        for line in lines:
            in_margin = line.bottom <= height * margin_ratio or line.top >= height * (
                1 - margin_ratio
            )
            if not in_margin:
                continue
            key = re.sub(r"\d+", "#", line.text.strip().lower())
            candidates.append((line, key))
            if key not in seen:
                occurrences[key] += 1
                seen.add(key)

    threshold = max(2, (n_pages + 1) // 2)
    drop: Set[int] = set()
    for line, key in candidates:
        text = line.text.strip()
        if PAGE_NUMBER_RE.match(text) or (n_pages >= 2 and occurrences[key] >= threshold):
            drop.add(id(line))
    return drop


def _has_letters(text: str) -> bool:
    return any(ch.isalpha() for ch in text)


_LONE_MARKER_RE = re.compile(r"^(?:\(cid:\d+\)|[^\w\s]|\d{1,3}[.)]?)$")


def _line_list_match(line: Line) -> Optional[Tuple[str, str]]:
    """Пункт списка: по тексту ("• текст", "2. текст") или по геометрии —
    отдельный маркер ("•", "(cid:127)", "3") с большим отступом до текста."""
    text = line.text.strip()
    match = _list_match(text)
    if match:
        return match
    words = line.words
    if len(words) >= 2 and _LONE_MARKER_RE.match(words[0].text):
        gap = words[1].x0 - words[0].x1
        if gap >= 0.45 * max(words[0].size, 1.0):
            first = words[0].text.rstrip(".)")
            marker = f"{first}." if first.isdigit() else "-"
            rest = text[len(words[0].text) :].lstrip()
            if rest and not rest[0].isdigit():
                return marker, rest
    return None


def _list_match(text: str) -> Optional[Tuple[str, str]]:
    m = BULLET_RE.match(text)
    if m:
        return "-", m.group("text")
    m = NUMBERED_RE.match(text)
    if m:
        return f"{m.group('num')}.", m.group("text")
    return None


# ------------------------------------------------------------- block building


@dataclass
class LayoutOptions:
    bold_headings: bool = True


class LayoutAnalyzer:
    """Превращает строки/таблицы/изображения всего документа в список блоков."""

    def __init__(self, all_lines: Sequence[Line], options: Optional[LayoutOptions] = None):
        self.options = options or LayoutOptions()
        self.body_size = body_font_size(all_lines)
        self.heading_levels = heading_size_levels(all_lines, self.body_size)
        self.line_gap = typical_line_gap(all_lines, self.body_size)
        max_level = max(self.heading_levels.values(), default=0)
        self.bold_heading_level = min(max_level + 1, 6)

    def is_heading_size(self, size: float) -> bool:
        return size in self.heading_levels

    # -------------------------------------------------------------- per page

    def page_blocks(
        self,
        lines: Sequence[Line],
        tables: Sequence[Table] = (),
        images: Sequence[Image] = (),
        gutter: Optional[float] = None,
    ) -> List[Block]:
        elements = reading_order([*lines, *tables, *images], gutter)

        blocks: List[Block] = []
        run: List[Line] = []
        for el in elements:
            if isinstance(el, Line):
                run.append(el)
                continue
            blocks.extend(self._blocks_from_lines(run))
            run = []
            if isinstance(el, Table):
                blocks.append(Block(kind="table", page=el.page, table=el))
            elif isinstance(el, Image):
                blocks.append(Block(kind="image", page=el.page, image=el))
        blocks.extend(self._blocks_from_lines(run))
        self._assign_list_levels(blocks)
        return blocks

    def _blocks_from_lines(self, lines: Sequence[Line]) -> List[Block]:
        blocks: List[Block] = []
        current: Optional[Block] = None
        for line in lines:
            if current is None or self._starts_new_block(current, line):
                current = self._new_block(line)
                blocks.append(current)
            else:
                current.lines.append(line)
        return [self._finalize(b) for b in blocks]

    def _new_block(self, line: Line) -> Block:
        match = _line_list_match(line)
        if match and not self.is_heading_size(line.size):
            marker, text = match
            return Block(
                kind="list_item",
                page=line.page,
                lines=[line],
                marker=marker,
                first_text_override=text,
                text_x0=line.words[1].x0 if len(line.words) > 1 else line.x0,
            )
        return Block(kind="paragraph", page=line.page, lines=[line])

    def _starts_new_block(self, block: Block, line: Line) -> bool:
        prev = block.lines[-1]
        size = max(prev.size, line.size)
        gap = line.top - prev.bottom

        if prev.column != line.column:
            # Переход в другую колонку: продолжаем только оборванный абзац.
            return not (
                block.kind == "paragraph"
                and abs(prev.size - line.size) <= 0.75
                and not prev.text.rstrip().endswith(_SENTENCE_END)
                and line.text.strip()[:1].islower()
            )

        if gap > self.line_gap * 1.5 + 0.15 * size + 1.0:
            return True
        if abs(prev.size - line.size) > 0.75:
            return True
        if self.is_heading_size(prev.size) != self.is_heading_size(line.size):
            return True
        if _line_list_match(line) and not self.is_heading_size(line.size):
            return True
        if block.kind == "list_item":
            # Продолжение пункта выровнено по его тексту, а не по маркеру.
            return line.x0 < block.text_x0 - 2
        # Короткая жирная строка над обычным текстом — подзаголовок.
        if prev.bold and not line.bold and len(block.lines) == 1:
            return True
        # Красная строка после короткой строки, закончившейся точкой.
        left = min(l.x0 for l in block.lines)
        right = max(l.x1 for l in block.lines)
        if (
            prev.text.rstrip().endswith(_SENTENCE_END)
            and right - prev.x1 > 4 * size
            and line.x0 > left + 0.8 * size
        ):
            return True
        return False

    def _finalize(self, block: Block) -> Block:
        if block.kind != "paragraph":
            return block
        text = " ".join(l.text.strip() for l in block.lines)
        if self.is_heading_size(block.size) and len(text) <= 200 and len(block.lines) <= 3:
            block.kind = "heading"
            block.level = self.heading_levels[block.size]
        elif (
            self.options.bold_headings
            and len(block.lines) == 1
            and block.lines[0].bold
            and 2 <= len(text) <= 80
            and _has_letters(text)
            and not text.endswith((".", ",", ";"))
            and abs(block.size - self.body_size) <= 1.0
        ):
            block.kind = "heading"
            block.level = self.bold_heading_level
        return block

    @staticmethod
    def _assign_list_levels(blocks: List[Block]) -> None:
        """Уровень вложенности списка — по кластерам левого отступа маркеров."""
        i = 0
        while i < len(blocks):
            if blocks[i].kind != "list_item":
                i += 1
                continue
            j = i
            while j < len(blocks) and blocks[j].kind == "list_item":
                j += 1
            indents: List[float] = []
            for b in blocks[i:j]:
                x = b.lines[0].x0
                if not any(abs(x - v) < 4 for v in indents):
                    indents.append(x)
            indents.sort()
            for b in blocks[i:j]:
                x = b.lines[0].x0
                b.level = min(
                    min(range(len(indents)), key=lambda k: abs(indents[k] - x)), 5
                )
            i = j


# -------------------------------------------------------------------- render


def _join_spans(lines: Sequence[Line], first_text: Optional[str]) -> List[List]:
    """Склеивает строки блока в список фрагментов, убирая переносы по слогам."""
    spans: List[List] = []
    for idx, line in enumerate(lines):
        line_spans = [list(s) for s in line.spans()]
        if idx == 0 and first_text is not None:
            # Убираем маркер списка из начала первой строки.
            full = "".join(s[0] for s in line_spans)
            cut = len(full) - len(first_text)
            while cut > 0 and line_spans:
                if len(line_spans[0][0]) <= cut:
                    cut -= len(line_spans[0][0])
                    line_spans.pop(0)
                else:
                    line_spans[0][0] = line_spans[0][0][cut:]
                    cut = 0
            if line_spans:
                line_spans[0][0] = line_spans[0][0].lstrip()
        if not line_spans:
            continue
        line_spans[-1][0] = line_spans[-1][0].rstrip()
        if spans:
            prev_text = spans[-1][0]
            next_text = line_spans[0][0]
            if (
                len(prev_text) >= 2
                and prev_text.endswith("-")
                and prev_text[-2].isalpha()
                and next_text[:1].isalpha()
                and next_text[:1].islower()
            ):
                spans[-1][0] = prev_text[:-1]  # перенос слова: "приме-" + "р"
            else:
                spans[-1][0] = prev_text + " "
        for span in line_spans:
            if spans and spans[-1][1] == span[1] and spans[-1][2] == span[2]:
                spans[-1][0] += span[0]
            else:
                spans.append(span)
    return spans


def _escape(text: str) -> str:
    return text.replace("*", "\\*")


def render_inline(
    lines: Sequence[Line], first_text: Optional[str] = None, styled: bool = True
) -> str:
    out = []
    for text, bold, italic in _join_spans(lines, first_text):
        if not styled or not text.strip() or not (bold or italic):
            out.append(_escape(text) if styled else text)
            continue
        lead = text[: len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()) :]
        core = _escape(text.strip())
        mark = "***" if bold and italic else "**" if bold else "*"
        out.append(f"{lead}{mark}{core}{mark}{trail}")
    return re.sub(r"[ \t]+", " ", "".join(out)).strip()


def _cell(value: Optional[str]) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip().replace("|", "\\|")


def render_table(rows: Sequence[Sequence[Optional[str]]]) -> str:
    cleaned = [[_cell(c) for c in row] for row in rows]
    cleaned = [r for r in cleaned if any(r)]
    if not cleaned:
        return ""
    width = max(len(r) for r in cleaned)
    cleaned = [r + [""] * (width - len(r)) for r in cleaned]
    keep = [c for c in range(width) if any(r[c] for r in cleaned)]
    cleaned = [[r[c] for c in keep] for r in cleaned]
    if not keep:
        return ""
    header, body = cleaned[0], cleaned[1:]
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(keep)) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in body]
    return "\n".join(out)


def _ends_sentence(block: Block) -> bool:
    text = block.lines[-1].text.rstrip() if block.lines else ""
    return text.endswith(_SENTENCE_END) or not text


def merge_cross_page_paragraphs(blocks: List[Block]) -> List[Block]:
    """Склеивает абзац, разорванный границей страницы."""
    out: List[Block] = []
    for block in blocks:
        if (
            out
            and block.kind == "paragraph"
            and out[-1].kind == "paragraph"
            and block.page == out[-1].page + 1
            and not _ends_sentence(out[-1])
            and block.lines[0].text.strip()[:1].islower()
        ):
            out[-1].lines.extend(block.lines)
            continue
        out.append(block)
    return out


def render_blocks(blocks: Sequence[Block], page_markers: bool = False) -> str:
    parts: List[str] = []
    prev: Optional[Block] = None
    current_page = None
    for block in blocks:
        if page_markers and block.page != current_page:
            current_page = block.page
            parts.append(("\n\n" if parts else "") + f"<!-- page: {block.page} -->")
            prev = None

        if block.kind == "heading":
            text = render_inline(block.lines, styled=False)
            text = re.sub(r"\s+", " ", text)
            piece = f"{'#' * block.level} {text}"
        elif block.kind == "list_item":
            text = render_inline(block.lines, block.first_text_override)
            piece = f"{'    ' * block.level}{block.marker} {text}"
        elif block.kind == "table":
            piece = render_table(block.table.rows)
        elif block.kind == "image":
            piece = f"![{block.image.alt}]({block.image.path})"
        else:
            piece = render_inline(block.lines)
            # Не даём абзацу случайно стать заголовком/цитатой/списком.
            piece = re.sub(r"^([#>+-])(?=\s|$|#)", r"\\\1", piece)
            piece = re.sub(r"^(\d+)([.)])(?=\s)", r"\1\\\2", piece)

        if not piece.strip():
            continue
        if parts:
            tight = (
                prev is not None and prev.kind == "list_item" and block.kind == "list_item"
            )
            parts.append("\n" if tight else "\n\n")
        parts.append(piece)
        prev = block
    return "".join(parts).strip() + "\n" if parts else ""
