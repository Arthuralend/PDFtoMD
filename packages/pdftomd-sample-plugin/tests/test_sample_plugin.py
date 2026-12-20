import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "pdftomd", "tests"))

from _make_pdf import make_sample_pdf  # noqa: E402
from pdftomd import PdfToMd  # noqa: E402

import pdftomd_sample_plugin  # noqa: E402


def test_front_matter(tmp_path):
    path = tmp_path / "report.pdf"
    make_sample_pdf(str(path))
    md = PdfToMd(enable_builtins=True)
    pdftomd_sample_plugin.register_converters(md)
    out = md.convert(path).markdown
    assert out.startswith(
        '---\ntitle: "Sample Report"\nauthor: "Tester"\nsource: "report.pdf"\npages: 2\n---\n\n'
        "# Annual Report 2026"
    )


def test_entry_point_loading(tmp_path):
    path = tmp_path / "report.pdf"
    make_sample_pdf(str(path))
    out = PdfToMd(enable_plugins=True).convert(path).markdown
    assert out.startswith("---\ntitle:")
