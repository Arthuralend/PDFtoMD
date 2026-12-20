"""Юнит-тесты эвристик разметки на синтетических данных (без PDF)."""

import pytest

from pdftomd.converters._layout import (
    LayoutAnalyzer,
    Table,
    Word,
    detect_gutter,
    find_margin_lines,
    font_flags,
    group_lines,
    render_blocks,
    render_table,
)
from pdftomd.converters._pdf_converter import parse_pages


def words_line(text, top, x0=72.0, size=11.0, bold=False, italic=False, page=1):
    """Строка из слов с равными пробелами."""
    words, x = [], x0
    for token in text.split(" "):
        width = len(token) * size * 0.5
        words.append(
            Word(token, x, x + width, top, top + size, size, bold=bold, italic=italic)
        )
        x += width + size * 0.3
    return words


def lines_of(*specs):
    words = []
    for spec in specs:
        words.extend(words_line(**spec))
    return group_lines(words, page=1)


def render(lines, **kw):
    analyzer = LayoutAnalyzer(lines)
    return render_blocks(analyzer.page_blocks(lines, **kw))


@pytest.mark.parametrize(
    "name, expected",
    [
        ("ABCDEF+Arial-BoldItalicMT", (True, True)),
        ("Helvetica-Bold", (True, False)),
        ("Times-Italic", (False, True)),
        ("NimbusRomNo9L-Medi", (True, False)),
        ("Helvetica", (False, False)),
    ],
)
def test_font_flags(name, expected):
    assert font_flags(name) == expected


def test_paragraph_lines_are_joined_and_hyphenation_removed():
    lines = lines_of(
        dict(text="Это длинный абзац, в котором слово пере-", top=100),
        dict(text="носится на следующую строку.", top=114),
    )
    assert render(lines) == "Это длинный абзац, в котором слово переносится на следующую строку.\n"


def test_hyphen_kept_before_capital_letter():
    lines = lines_of(
        dict(text="We met in Saint-", top=100), dict(text="Petersburg yesterday.", top=114)
    )
    assert "Saint- Petersburg" in render(lines)


def test_paragraph_break_on_vertical_gap():
    lines = lines_of(
        dict(text="First paragraph line one", top=100),
        dict(text="first paragraph line two.", top=114),
        dict(text="Second paragraph.", top=140),
    )
    assert render(lines) == (
        "First paragraph line one first paragraph line two.\n\nSecond paragraph.\n"
    )


def test_heading_levels_by_font_size():
    lines = lines_of(
        dict(text="Big Title", top=50, size=24),
        dict(text="Body text paragraph here.", top=90),
        dict(text="Section", top=120, size=16),
        dict(text="More body text.", top=150),
        dict(text="Sub", top=180, size=13),
        dict(text="Even more text body.", top=200),
    )
    md = render(lines)
    assert "# Big Title\n" in md
    assert "\n## Section\n" in md
    assert "\n### Sub\n" in md


def test_bold_short_line_becomes_heading():
    lines = lines_of(
        dict(text="Body text paragraph.", top=50),
        dict(text="Important Section", top=80, bold=True),
        dict(text="Body text after it.", top=95),
    )
    md = render(lines)
    assert "# Important Section" in md


def test_inline_bold_and_italic():
    words = words_line("plain", 100) + words_line("strong", 100, x0=110, bold=True)
    words += words_line("slanted", 100, x0=160, italic=True)
    md = render(group_lines(words, page=1))
    assert md == "plain **strong** *slanted*\n"


def test_bullet_and_numbered_lists_with_nesting():
    lines = lines_of(
        dict(text="• Fruits", top=100),
        dict(text="◦ Apple", top=116, x0=90),
        dict(text="◦ Pear", top=132, x0=90),
        dict(text="• Vegetables", top=148),
        dict(text="1. First", top=180),
        dict(text="2. Second", top=196),
    )
    md = render(lines)
    assert "- Fruits\n    - Apple\n    - Pear\n- Vegetables" in md
    assert "1. First\n2. Second" in md


def test_list_item_continuation_line():
    lines = lines_of(
        dict(text="• A long item that", top=100),
        dict(text="continues here", top=114, x0=72 + 11 * 0.5 + 3.3),
        dict(text="• Next", top=130),
    )
    assert render(lines) == "- A long item that continues here\n- Next\n"


def test_paragraph_starting_with_hash_is_escaped():
    lines = lines_of(dict(text="# not a heading", top=100))
    assert render(lines) == "\\# not a heading\n"


def test_table_render_escapes_and_drops_empty_columns():
    md = render_table([["A", None, "B|C"], ["1", "", "x\ny"], [None, None, None]])
    assert md == "| A | B\\|C |\n|---|---|\n| 1 | x y |"


def test_table_inserted_between_text_by_position():
    lines = lines_of(dict(text="Before.", top=100), dict(text="After.", top=300))
    table = Table(rows=[["h1", "h2"], ["a", "b"]], top=150, bottom=250, page=1, x0=72, x1=300)
    md = render(lines, tables=[table])
    assert md == "Before.\n\n| h1 | h2 |\n|---|---|\n| a | b |\n\nAfter.\n"


def test_find_margin_lines_removes_repeated_headers_and_page_numbers():
    pages = []
    for n in range(1, 4):
        pages.append(
            group_lines(
                words_line("Company Confidential", 20, page=n)
                + words_line(f"Unique body text {n}", 400, page=n)
                + words_line(f"Page {n} of 3", 820, page=n),
                page=n,
            )
        )
    drop = find_margin_lines(pages, [842.0] * 3)
    kept = [l.text for lines in pages for l in lines if id(l) not in drop]
    assert kept == ["Unique body text 1", "Unique body text 2", "Unique body text 3"]


def test_detect_gutter():
    words = []
    for i in range(20):
        words += words_line("left column words here", 100 + i * 14, x0=60)
        words += words_line("right column words", 100 + i * 14, x0=320)
    gutter = detect_gutter(words, 595.0)
    assert gutter is not None and 200 < gutter < 320
    single = []
    for i in range(20):
        single += words_line("one wide column with many words in a row ok", 100 + i * 14)
    assert detect_gutter(single, 595.0) is None


@pytest.mark.parametrize(
    "spec, expected",
    [
        (None, [0, 1, 2, 3, 4]),
        ("1-2,5", [0, 1, 4]),
        ("4-", [3, 4]),
        (3, [2]),
        ([5, 1, 1, 99], [0, 4]),
    ],
)
def test_parse_pages(spec, expected):
    assert parse_pages(spec, 5) == expected


def test_parse_pages_rejects_zero():
    with pytest.raises(ValueError):
        parse_pages("0-2", 5)
