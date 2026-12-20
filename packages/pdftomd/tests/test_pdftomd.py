"""Интеграционные тесты: настоящие PDF, API и CLI."""

import io

import pytest

from pdftomd import (
    DocumentConverter,
    DocumentConverterResult,
    FileConversionException,
    PdfToMd,
    StreamInfo,
    UnsupportedFormatException,
)
from pdftomd.__main__ import main


@pytest.fixture(scope="module")
def sample_md(sample_pdf):
    path, _ = sample_pdf
    return PdfToMd().convert(path).markdown


def test_headings(sample_md):
    assert sample_md.startswith("# Annual Report 2026\n")
    assert "\n## Key Results\n" in sample_md
    assert "\n## Second Chapter\n" in sample_md


def test_paragraph_joined_with_inline_styles(sample_md):
    assert (
        "This paragraph is long enough to wrap over several lines in the PDF. "
        "The converter must glue these lines back together into a single paragraph "
        "and keep **bold words** and *italic words* intact."
    ) in sample_md


def test_lists(sample_md):
    assert "- Revenue grew by 20 percent\n- Costs were reduced\n- Two new offices opened" in sample_md
    assert "1. Collect the data\n2. Analyse the data\n" in sample_md


def test_table(sample_md):
    assert (
        "| Quarter | Revenue | Profit |\n|---|---|---|\n| Q1 | 100 | 10 |\n| Q2 | 120 | 15 |"
    ) in sample_md
    assert sample_md.index("Summary table") < sample_md.index("| Quarter")
    assert sample_md.index("| Q2 |") < sample_md.index("Text after the table.")


def test_headers_footers_removed(sample_md):
    assert "ACME Corp" not in sample_md
    assert "Page 1" not in sample_md


def test_cyrillic(sample_pdf, sample_md):
    _, has_cyrillic = sample_pdf
    if not has_cyrillic:
        pytest.skip("нет шрифта DejaVu для кириллицы")
    assert (
        "Это русский текст для проверки кириллицы. Он тоже должен корректно "
        "попадать в Markdown без потери символов.\n\nFinal paragraph"
    ) in sample_md


def test_title_and_metadata(sample_pdf):
    result = PdfToMd().convert(sample_pdf[0])
    assert result.title == "Sample Report"
    assert result.metadata["author"] == "Tester"
    assert result.metadata["pages"] == [1, 2]
    assert result.text_content == result.markdown == str(result)


def test_keep_headers_footers_and_page_markers(sample_pdf):
    md = PdfToMd().convert(
        sample_pdf[0], strip_headers_footers=False, page_markers=True
    ).markdown
    assert "ACME Corp - Annual Report" in md
    assert "<!-- page: 1 -->" in md and "<!-- page: 2 -->" in md


def test_pages_option(sample_pdf):
    md = PdfToMd().convert(sample_pdf[0], pages="2").markdown
    assert "Second Chapter" in md
    assert "Annual Report" not in md


def test_no_tables_option(sample_pdf):
    md = PdfToMd().convert(sample_pdf[0], extract_tables=False).markdown
    assert "| Quarter" not in md
    assert "Quarter Revenue Profit" in md


def test_stream_bytes_and_magic_detection(sample_pdf, sample_md):
    data = sample_pdf[0].read_bytes()
    assert PdfToMd().convert(data).markdown == sample_md
    assert PdfToMd().convert(io.BytesIO(data)).markdown == sample_md
    # Неверная подсказка о типе — PDF всё равно распознаётся по сигнатуре %PDF-.
    md = PdfToMd().convert_stream(io.BytesIO(data), stream_info=StreamInfo(extension=".bin"))
    assert md.markdown == sample_md


def test_file_uri(sample_pdf, sample_md):
    assert PdfToMd().convert(sample_pdf[0].as_uri()).markdown == sample_md


def test_unsupported_format():
    with pytest.raises(UnsupportedFormatException):
        PdfToMd().convert(io.BytesIO(b"just some text"))


def test_two_columns_reading_order(two_column_pdf):
    md = PdfToMd().convert(two_column_pdf).markdown
    assert md.startswith("# Two Column Article\n")
    assert "Left column sentence number 1 goes here. Left column sentence number 2" in md
    assert md.index("Left column sentence number 24") < md.index("Right column sentence number 1 ")


def test_images(image_pdf, tmp_path):
    out = tmp_path / "imgs"
    md = PdfToMd().convert(image_pdf, image_dir=str(out), image_link_prefix="imgs").markdown
    assert md == (
        "Text above the picture.\n\n![](imgs/image_p1_img1.png)\n\nText below the picture.\n"
    )
    assert (out / "image_p1_img1.png").stat().st_size > 0


# ----------------------------------------------------------- extensibility


class UpperConverter(DocumentConverter):
    def accepts(self, file_stream, stream_info, **kwargs):
        return stream_info.extension == ".pdf"

    def convert(self, file_stream, stream_info, **kwargs):
        return DocumentConverterResult(markdown="CUSTOM")


class FailingConverter(UpperConverter):
    def convert(self, file_stream, stream_info, **kwargs):
        raise RuntimeError("boom")


def test_custom_converter_priority(sample_pdf):
    md = PdfToMd()
    md.register_converter(UpperConverter(), priority=-1.0)
    assert md.convert(sample_pdf[0]).markdown == "CUSTOM\n"


def test_fallback_to_next_converter_on_error(sample_pdf):
    md = PdfToMd(enable_builtins=False)
    md.register_converter(UpperConverter(), priority=5.0)
    md.register_converter(FailingConverter(), priority=0.0)
    assert md.convert(sample_pdf[0]).markdown == "CUSTOM\n"


def test_all_converters_failed(sample_pdf):
    md = PdfToMd(enable_builtins=False)
    md.register_converter(FailingConverter())
    with pytest.raises(FileConversionException, match="boom"):
        md.convert(sample_pdf[0])


def test_plain_fallback_converter(sample_pdf):
    from pdftomd.converters import PlainPdfConverter

    md = PdfToMd(enable_builtins=False)
    md.register_converter(PlainPdfConverter())
    assert "Annual Report 2026" in md.convert(sample_pdf[0]).markdown


def test_default_options_in_constructor(sample_pdf):
    md = PdfToMd(pages="2").convert(sample_pdf[0]).markdown
    assert "Annual Report" not in md


# ---------------------------------------------------------------------- CLI


def test_cli_output_file(sample_pdf, sample_md, tmp_path):
    out = tmp_path / "out.md"
    assert main([str(sample_pdf[0]), "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == sample_md


def test_cli_stdout(sample_pdf, sample_md, capsysbinary):
    assert main([str(sample_pdf[0]), "--pages", "1"]) == 0
    out = capsysbinary.readouterr().out.decode("utf-8")
    assert out.startswith("# Annual Report 2026")
    assert "Second Chapter" not in out


def test_cli_list_plugins(capsys):
    assert main(["--list-plugins"]) == 0
    assert "плагины" in capsys.readouterr().out
