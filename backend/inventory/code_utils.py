import re
from io import BytesIO
from itertools import groupby
from urllib.parse import quote

from django.conf import settings
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, A5, LETTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .label_codes import format_label_code
from .labels import (
    FONT_PATH,
    QUIET_ZONE,
    normalized_name,
    qr_matrix,
    unprintable_characters,
)

# Characters a QR code stores in alphanumeric mode (5.5 bits each instead of 8). It has no lowercase.
UPPERCASE_IDENTIFIER = re.compile(r"[0-9A-Z]+")
UPPERCASE_ORIGIN = re.compile(r"HTTPS?://[0-9A-Z.:-]+")


# A URL path segment of "." or ".." is removed when the URL is resolved, so such an identifier can't be in a link.
DOT_SEGMENTS = (".", "..")


def scan_base_url() -> str:
    """The origin that scan URLs in QR codes point at: SCAN_BASE_URL if set, otherwise APP_URL."""
    return settings.SCAN_BASE_URL or settings.APP_URL


def scan_url(item) -> str:
    """The URL of an entry for a QR code: {base URL}/i/{inventory identifier}/{identifier}.

    All uppercase when the whole URL allows it, which makes the QR code smaller.
    """
    inventory_identifier = item.inventory.identifier
    identifier = item.identifier
    base_url = scan_base_url()
    origin = base_url.upper()
    if (
        UPPERCASE_IDENTIFIER.fullmatch(inventory_identifier)
        and UPPERCASE_IDENTIFIER.fullmatch(identifier)
        and UPPERCASE_ORIGIN.fullmatch(origin)
    ):
        return f"{origin}/I/{inventory_identifier}/{identifier}"
    return f"{base_url}/i/{quote(inventory_identifier, safe='')}/{quote(identifier, safe='')}"


def label_code_scan_url(code: str) -> str:
    """The URL of a label code for a QR code: {base URL}/i/{code}, all uppercase when the origin allows it."""
    base_url = scan_base_url()
    origin = base_url.upper()
    if UPPERCASE_ORIGIN.fullmatch(origin):
        return f"{origin}/I/{code}"
    return f"{base_url}/i/{code}"


# What a label's QR code and barcode contain: the entry's fixed label code (default) or its editable identifier.
CONTENT_LABEL_CODE = "label_code"
CONTENT_IDENTIFIER = "identifier"
CONTENTS = (CONTENT_LABEL_CODE, CONTENT_IDENTIFIER)


def qr_code_value(item, use_urls: bool, content: str = CONTENT_IDENTIFIER) -> str:
    """The scan URL, or the bare code if there is no base URL or the identifier can't be part of a URL.

    With content="label_code" the entry must have a label (label_codes.get_or_create_label).
    """
    if content == CONTENT_LABEL_CODE:
        code = item.label.code
        return label_code_scan_url(code) if use_urls and scan_base_url() else code
    linkable = item.identifier not in DOT_SEGMENTS and item.inventory.identifier not in DOT_SEGMENTS
    return scan_url(item) if use_urls and scan_base_url() and linkable else item.identifier


def barcode_value(item, content: str = CONTENT_IDENTIFIER) -> str:
    """What a 1D barcode holds: always the bare code, never a URL."""
    return item.label.code if content == CONTENT_LABEL_CODE else item.identifier


def printed_code(item, content: str = CONTENT_IDENTIFIER, grouping: str | None = None) -> str:
    """The code as printed for people to read.

    A label code is grouped as given for this print job, otherwise as the entry's inventory sets it by default.
    """
    if content == CONTENT_LABEL_CODE:
        return format_label_code(item.label.code, grouping or item.inventory.label_code_grouping)
    return item.identifier


def qr_code_svg(value: str, error_correction: str = "M") -> str:
    """The QR code as an SVG image of its own, with its quiet zone, for a screen: sharp at every size."""
    matrix = qr_matrix(value, error_correction)
    size = len(matrix) + 2 * QUIET_ZONE
    # One bar for each run of dark modules in a row.
    bars = []
    for y, row in enumerate(matrix, start=QUIET_ZONE):
        x = QUIET_ZONE
        for dark, run in groupby(row):
            length = len(list(run))
            if dark:
                bars.append(f"M{x} {y}h{length}v1h-{length}z")
            x += length
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
        f'<path fill="#fff" d="M0 0h{size}v{size}H0z"/><path d="{"".join(bars)}"/></svg>'
    )


PDF_NAME_MARGIN = 6
# The name is drawn in the font of the tape labels. The registry is process-wide, and registering a name again replaces it.
PDF_NAME_FONT_NAME = "OpenInventoNameFont"
pdfmetrics.registerFont(TTFont(PDF_NAME_FONT_NAME, str(FONT_PATH)))
PDF_NAME_FONT = (PDF_NAME_FONT_NAME, 10)
# Layout of a label cell: the name's distance from the top, the QR code's side and the barcode's position and height.
PDF_NAME_TOP_OFFSET = 20
PDF_CODE_SCALE = 0.62
PDF_BARCODE_BOTTOM = 0.25
PDF_BARCODE_HEIGHT = 0.38
ELLIPSIS = "…"
def fit_name(text: str, font_name: str, font_size: float, max_width: float) -> str:
    """The name that fits max_width: normalized as on labels, shortened with an ellipsis."""
    text = normalized_name(text)
    if stringWidth(text, font_name, font_size) <= max_width:
        return text
    # The width of text[:n] + ellipsis never shrinks as n grows, so the longest prefix that fits can be bisected.
    low, high = 0, len(text)
    best = None
    while low <= high:
        middle = (low + high) // 2
        candidate = text[:middle].rstrip() + ELLIPSIS
        if stringWidth(candidate, font_name, font_size) <= max_width:
            best, low = candidate, middle + 1
        else:
            high = middle - 1
    return best or ""


def qr_drawing(value: str, size: float, error_correction: str = "M") -> Drawing:
    """A QR code scaled to a square with sides of the given size in points."""
    code = QrCodeWidget(value, barLevel=error_correction)
    left, bottom, right, top = code.getBounds()
    drawing = Drawing(size, size, transform=[size / (right - left), 0, 0, size / (top - bottom), 0, 0])
    drawing.add(code)
    return drawing


def generate_codes_pdf(
    selected_items,
    code_type: str,
    size: str,
    layout: str,
    error_correction: str = "M",
    use_urls: bool = False,
    content: str = CONTENT_IDENTIFIER,
    grouping: str | None = None,
    name: bool = True,
) -> BytesIO:
    # name: print the name shortened to the cell. A name the font can't draw is left out.
    page_sizes = {"a4": A4, "a5": A5, "letter": LETTER}
    page_width, page_height = page_sizes[size]
    columns, rows = (2, 4) if layout == "horizontal" else (4, 2)
    cell_width = page_width / columns
    cell_height = page_height / rows
    pdf_buffer = BytesIO()
    pdf = canvas.Canvas(pdf_buffer, pagesize=(page_width, page_height))

    for item_number, (item, object_type) in enumerate(selected_items):
        page_index = item_number % (columns * rows)
        if page_index == 0 and item_number:
            pdf.showPage()
        column = page_index % columns
        row = rows - 1 - page_index // columns
        origin_x = column * cell_width
        origin_y = row * cell_height
        label = getattr(item, "name", getattr(item, "label", str(item)))

        pdf.setStrokeColor(colors.lightgrey)
        pdf.rect(origin_x, origin_y, cell_width, cell_height)
        pdf.setFillColor(colors.black)
        shown = ""
        if name and not unprintable_characters(normalized_name(str(label))):
            shown = fit_name(str(label), *PDF_NAME_FONT, cell_width - 2 * PDF_NAME_MARGIN)
        if shown:
            pdf.setFont(*PDF_NAME_FONT)
            pdf.drawCentredString(origin_x + cell_width / 2, origin_y + cell_height - PDF_NAME_TOP_OFFSET, shown)
        pdf.setFont("Helvetica", 7)
        pdf.drawCentredString(origin_x + cell_width / 2, origin_y + 10, f"{object_type}: {printed_code(item, content, grouping)}")

        if code_type == "qr":
            drawing_size = min(cell_width, cell_height) * PDF_CODE_SCALE
            drawing = qr_drawing(qr_code_value(item, use_urls, content), drawing_size, error_correction)
            renderPDF.draw(
                drawing,
                pdf,
                origin_x + (cell_width - drawing_size) / 2,
                origin_y + (cell_height - drawing_size) / 2,
            )
        else:
            code = createBarcodeDrawing(
                "Code128",
                value=barcode_value(item, content),
                barHeight=cell_height * PDF_BARCODE_HEIGHT,
                barWidth=1.0,
            )
            renderPDF.draw(code, pdf, origin_x + (cell_width - code.width) / 2, origin_y + cell_height * PDF_BARCODE_BOTTOM)

    pdf.save()
    pdf_buffer.seek(0)
    return pdf_buffer
