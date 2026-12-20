import argparse
import codecs
import sys
from importlib.metadata import entry_points
from textwrap import dedent

from .__about__ import __version__
from ._pdftomd import PLUGIN_ENTRY_POINT_GROUP, PdfToMd
from ._stream_info import StreamInfo


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="pdftomd",
        description="Конвертирует PDF в Markdown.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=dedent(
            """\
            Примеры:

                pdftomd example.pdf
                pdftomd example.pdf -o example.md
                cat example.pdf | pdftomd > example.md
                pdftomd report.pdf --pages 1-3,7 --images report_images
            """
        ),
    )
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("filename", nargs="?", help="PDF-файл или URL (без аргумента — stdin)")
    parser.add_argument("-o", "--output", help="файл для результата (по умолчанию — stdout)")
    parser.add_argument("-x", "--extension", help="подсказка о расширении входа (для stdin)")
    parser.add_argument("-m", "--mime-type", help="подсказка о MIME-типе входа")
    parser.add_argument("--pages", help='страницы для конвертации, например "1-3,5" или "4-"')
    parser.add_argument("--images", metavar="DIR", help="сохранять изображения в папку DIR")
    parser.add_argument(
        "--image-link-prefix", metavar="PREFIX", help="префикс ссылок на изображения в Markdown"
    )
    parser.add_argument("--password", help="пароль для зашифрованного PDF")
    parser.add_argument("--page-markers", action="store_true", help="вставлять <!-- page: N -->")
    parser.add_argument("--no-tables", action="store_true", help="не распознавать таблицы")
    parser.add_argument("--no-columns", action="store_true", help="не распознавать колонки")
    parser.add_argument(
        "--keep-headers-footers", action="store_true", help="не удалять колонтитулы и номера страниц"
    )
    parser.add_argument(
        "--no-bold-headings",
        action="store_true",
        help="не считать короткие жирные строки подзаголовками",
    )
    parser.add_argument("-p", "--use-plugins", action="store_true", help="включить плагины")
    parser.add_argument("--list-plugins", action="store_true", help="показать установленные плагины")
    args = parser.parse_args(argv)

    if args.list_plugins:
        eps = list(entry_points(group=PLUGIN_ENTRY_POINT_GROUP))
        print("Установленные плагины pdftomd:\n")
        if not eps:
            print("  * плагины не найдены")
        for ep in eps:
            print(f"  * {ep.name:<20}\t(пакет: {ep.value})")
        print("\nВключаются флагом -p / --use-plugins.")
        return 0

    extension = args.extension
    if extension and not extension.startswith("."):
        extension = "." + extension
    stream_info = None
    if extension or args.mime_type:
        stream_info = StreamInfo(extension=extension, mimetype=args.mime_type)

    options = dict(
        pages=args.pages,
        image_dir=args.images,
        image_link_prefix=args.image_link_prefix,
        password=args.password,
        page_markers=args.page_markers,
        extract_tables=not args.no_tables,
        strip_headers_footers=not args.keep_headers_footers,
        bold_headings=not args.no_bold_headings,
        detect_columns=not args.no_columns,
    )

    converter = PdfToMd(enable_plugins=args.use_plugins)
    if args.filename is None:
        result = converter.convert_stream(sys.stdin.buffer, stream_info=stream_info, **options)
    else:
        result = converter.convert(args.filename, stream_info=stream_info, **options)

    if not result.markdown.strip():
        print(
            "Предупреждение: текст не найден. Вероятно, это скан без текстового слоя — "
            "нужно OCR (можно подключить плагином).",
            file=sys.stderr,
        )

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(result.markdown)
    else:
        out = result.markdown
        encoding = sys.stdout.encoding or "utf-8"
        try:
            codecs.lookup(encoding)
        except LookupError:
            encoding = "utf-8"
        sys.stdout.buffer.write(out.encode(encoding, errors="replace"))
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
