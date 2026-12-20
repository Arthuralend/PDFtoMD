import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from _make_pdf import make_image_pdf, make_sample_pdf, make_two_column_pdf  # noqa: E402


@pytest.fixture(scope="session")
def pdf_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("pdfs")


@pytest.fixture(scope="session")
def sample_pdf(pdf_dir):
    path = pdf_dir / "sample.pdf"
    has_cyrillic = make_sample_pdf(str(path))
    return path, has_cyrillic


@pytest.fixture(scope="session")
def two_column_pdf(pdf_dir):
    path = pdf_dir / "columns.pdf"
    make_two_column_pdf(str(path))
    return path


@pytest.fixture(scope="session")
def image_pdf(pdf_dir):
    path = pdf_dir / "image.pdf"
    make_image_pdf(str(path), str(pdf_dir / "red.png"))
    return path
