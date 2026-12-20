"""Генерация тестовых PDF через reportlab."""

import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

DEJAVU_DIR = "/usr/share/fonts/truetype/dejavu"


def _cyrillic_font():
    """Регистрирует DejaVu Sans для кириллицы; None, если шрифта нет."""
    try:
        pdfmetrics.registerFont(TTFont("DejaVu", os.path.join(DEJAVU_DIR, "DejaVuSans.ttf")))
        return "DejaVu"
    except Exception:
        return None


def _header_footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.drawString(20 * mm, A4[1] - 12 * mm, "ACME Corp - Annual Report")
    canvas.drawCentredString(A4[0] / 2, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def make_sample_pdf(path: str) -> bool:
    regular, bold = "Helvetica", "Helvetica-Bold"
    cyrillic = _cyrillic_font()
    h1 = ParagraphStyle("h1", fontName=bold, fontSize=22, leading=26, spaceAfter=10)
    h2 = ParagraphStyle("h2", fontName=bold, fontSize=16, leading=20, spaceBefore=8, spaceAfter=6)
    body = ParagraphStyle("body", fontName=regular, fontSize=11, leading=14, spaceAfter=8)
    sub = ParagraphStyle("sub", fontName=bold, fontSize=11, leading=14, spaceAfter=4)

    long_text = (
        "This paragraph is long enough to wrap over several lines in the PDF. "
        "The converter must glue these lines back together into a single "
        "paragraph and keep <b>bold words</b> and <i>italic words</i> intact. "
        "It also contains an extraordinarily long hyphen-"
        "ated compound that should stay hyphenated."
    )
    story = [
        Paragraph("Annual Report 2026", h1),
        Paragraph(long_text, body),
        Paragraph("Key Results", h2),
        ListFlowable(
            [
                ListItem(Paragraph("Revenue grew by 20 percent", body)),
                ListItem(Paragraph("Costs were reduced", body)),
                ListItem(Paragraph("Two new offices opened", body)),
            ],
            bulletType="bullet",
            start="•",
        ),
        Paragraph("Steps", h2),
        ListFlowable(
            [
                ListItem(Paragraph("Collect the data", body)),
                ListItem(Paragraph("Analyse the data", body)),
            ],
            bulletType="1",
        ),
        Paragraph("Summary table", sub),
        Table(
            [["Quarter", "Revenue", "Profit"], ["Q1", "100", "10"], ["Q2", "120", "15"]],
            style=TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]),
        ),
        Spacer(1, 12),
        Paragraph("Text after the table.", body),
        PageBreak(),
        Paragraph("Second Chapter", h2),
    ]
    if cyrillic:
        story.append(
            Paragraph(
                "Это русский текст для проверки кириллицы. Он тоже должен "
                "корректно попадать в Markdown без потери символов.",
                ParagraphStyle("ru", parent=body, fontName=cyrillic),
            )
        )
    story.append(Paragraph("Final paragraph of the document.", body))
    doc = SimpleDocTemplate(
        path, pagesize=A4, title="Sample Report", author="Tester",
        topMargin=25 * mm, bottomMargin=25 * mm,
    )
    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    return cyrillic is not None


def make_two_column_pdf(path: str) -> None:
    from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate

    title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=20, leading=24)
    body = ParagraphStyle("b", fontName="Helvetica", fontSize=10, leading=12, spaceAfter=6)
    w, h = A4
    margin, gap = 20 * mm, 10 * mm
    col_w = (w - 2 * margin - gap) / 2
    top_h = 30 * mm
    frames = [
        Frame(margin, h - margin - top_h, w - 2 * margin, top_h, id="title"),
        Frame(margin, margin, col_w, h - 2 * margin - top_h, id="left"),
        Frame(margin + col_w + gap, margin, col_w, h - 2 * margin - top_h, id="right"),
    ]
    doc = BaseDocTemplate(path, pagesize=A4)
    doc.addPageTemplates([PageTemplate(id="two", frames=frames)])
    from reportlab.platypus import FrameBreak

    left = " ".join(f"Left column sentence number {i} goes here." for i in range(1, 25))
    right = " ".join(f"Right column sentence number {i} goes here." for i in range(1, 25))
    story = [
        Paragraph("Two Column Article", title),
        FrameBreak(),
        Paragraph(left, body),
        FrameBreak(),
        Paragraph(right, body),
    ]
    doc.build(story)


def make_image_pdf(path: str, png_path: str) -> None:
    from PIL import Image as PILImage
    from reportlab.pdfgen import canvas

    PILImage.new("RGB", (200, 100), (200, 30, 30)).save(png_path)
    c = canvas.Canvas(path, pagesize=A4)
    c.setFont("Helvetica", 11)
    c.drawString(72, 780, "Text above the picture.")
    c.drawImage(png_path, 72, 600, width=200, height=100)
    c.drawString(72, 560, "Text below the picture.")
    c.save()
