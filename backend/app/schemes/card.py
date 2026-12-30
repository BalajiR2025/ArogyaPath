"""One-page printable Tamil/English scheme readiness card PDF with Noto Sans Tamil & QR."""

from io import BytesIO
from pathlib import Path
import re
from typing import Literal

import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from app.schemes.eligibility import SchemeRuleSpec

FONT_PATH = Path(__file__).resolve().parent / "fonts" / "NotoSansTamil-Regular.ttf"
TAMIL_FONT_NAME = "NotoSansTamil"
LATIN_FONT_NAME = "Helvetica"
TAMIL_RUN_RE = re.compile(r"([\u0B80-\u0BFF]+)")


def _ensure_tamil_font_registered() -> str:
    """Register Noto Sans Tamil TTF with ReportLab if available."""
    if TAMIL_FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return TAMIL_FONT_NAME
    if not FONT_PATH.exists():
        raise FileNotFoundError(f"Noto Sans Tamil font not found at {FONT_PATH}")
    pdfmetrics.registerFont(TTFont(TAMIL_FONT_NAME, str(FONT_PATH)))
    return TAMIL_FONT_NAME


def _draw_mixed_string(
    pdf: canvas.Canvas,
    x: float,
    y: float,
    text: str,
    *,
    tamil_font: str,
    latin_font: str = LATIN_FONT_NAME,
    size: float = 10.5,
) -> None:
    """Draw mixed Tamil and Latin text using NotoSansTamil for Tamil runs and Helvetica for Latin."""
    cursor_x = x
    for segment in TAMIL_RUN_RE.split(text):
        if not segment:
            continue
        font = tamil_font if TAMIL_RUN_RE.fullmatch(segment) else latin_font
        pdf.setFont(font, size)
        pdf.drawString(cursor_x, y, segment)
        cursor_x += pdfmetrics.stringWidth(segment, font, size)


def _wrap_mixed_lines(
    text: str,
    *,
    tamil_font: str,
    size: float,
    max_width: float,
) -> list[str]:
    """Wrap text conservatively across Tamil and Latin runs."""
    # Use the wider font estimate so neither script overflows the column.
    probe_font = tamil_font if TAMIL_RUN_RE.search(text) else LATIN_FONT_NAME
    return simpleSplit(text, probe_font, size, max_width)


def _build_qr_image(target_url: str) -> ImageReader:
    """Render a QR code PNG in memory pointing to source_url."""
    qr = qrcode.QRCode(version=None, box_size=6, border=2)
    qr.add_data(target_url or "TO VERIFY")
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def draw_pdf_brand_mark(pdf: canvas.Canvas, x: float, y: float, size: float = 34.0) -> None:
    """Draw the reversed Pulse Path ArogyaPath brand mark in ReportLab vector graphics."""
    s = size / 64.0
    pdf.saveState()
    pdf.setStrokeColor(colors.white)
    pdf.setLineWidth(4.5 * s)
    pdf.setLineCap(1)
    pdf.setLineJoin(1)
    pdf.roundRect(x + 6 * s, y + 6 * s, 52 * s, 52 * s, 14 * s, stroke=1, fill=0)
    # Pulse path in PDF bottom-left coordinate space (flip y = 64 - svg_y)
    pts = [
        (12, 22),
        (20, 27),
        (24, 30),
        (28, 44),
        (34, 19),
        (39, 37),
        (43, 30),
        (52, 40),
    ]
    p = pdf.beginPath()
    p.moveTo(x + pts[0][0] * s, y + pts[0][1] * s)
    for px, py in pts[1:]:
        p.lineTo(x + px * s, y + py * s)
    pdf.drawPath(p, stroke=1, fill=0)
    pdf.setFillColor(colors.HexColor("#34D399"))
    pdf.circle(x + 52 * s, y + 40 * s, 4 * s, stroke=0, fill=1)
    pdf.restoreState()


def generate_scheme_card_pdf(
    scheme: SchemeRuleSpec,
    *,
    language: Literal["en", "ta"] = "en",
) -> bytes:
    """Render a one-page A4 printable scheme readiness card PDF with QR code."""
    tamil_font = _ensure_tamil_font_registered()
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    margin_x = 42.0
    content_width = width - 2 * margin_x

    # Header banner
    pdf.setFillColor(colors.HexColor("#0B5D6B"))
    pdf.rect(0, height - 92, width, 92, stroke=0, fill=1)
    draw_pdf_brand_mark(pdf, margin_x, height - 63, size=34.0)

    text_x = margin_x + 44.0
    pdf.setFillColor(colors.white)
    title = scheme.name_ta if (language == "ta" and scheme.name_ta) else scheme.name
    _draw_mixed_string(
        pdf,
        text_x,
        height - 42,
        f"ArogyaPath - {title}"[:68],
        tamil_font=tamil_font,
        size=15,
    )

    subtitle = (
        f"திட்ட வகை: {scheme.level.upper()} | நிலை: {scheme.status} | சரிபார்க்கப்பட்டது: {scheme.last_verified}"
        if language == "ta"
        else f"Level: {scheme.level.upper()} | Status: {scheme.status} | Last verified: {scheme.last_verified}"
    )
    _draw_mixed_string(pdf, text_x, height - 68, subtitle, tamil_font=tamil_font, size=10)

    y = height - 125.0
    pdf.setFillColor(colors.black)

    # Documents checklist section
    docs_heading = (
        "தேவையான ஆவணங்கள் (Documents Checklist)" if language == "ta" else "Documents to Carry"
    )
    _draw_mixed_string(pdf, margin_x, y, docs_heading, tamil_font=tamil_font, size=13)
    y -= 20.0

    docs = scheme.documents_required or ["TO VERIFY"]
    for doc in docs:
        for line in _wrap_mixed_lines(
            f"[ ] {doc}", tamil_font=tamil_font, size=10.5, max_width=content_width - 140
        ):
            _draw_mixed_string(pdf, margin_x + 8, y, line, tamil_font=tamil_font, size=10.5)
            y -= 16.0

    y -= 12.0
    apply_heading = "விண்ணப்பிக்கும் முறை (How to Apply)" if language == "ta" else "How to Apply"
    _draw_mixed_string(pdf, margin_x, y, apply_heading, tamil_font=tamil_font, size=13)
    y -= 18.0

    for line in _wrap_mixed_lines(
        scheme.how_to_apply, tamil_font=tamil_font, size=10.5, max_width=content_width - 140
    ):
        _draw_mixed_string(pdf, margin_x + 8, y, line, tamil_font=tamil_font, size=10.5)
        y -= 16.0

    # QR code pointing to official source_url on the right
    qr_reader = _build_qr_image(scheme.source_url)
    qr_size = 110.0
    pdf.drawImage(qr_reader, width - margin_x - qr_size, height - 245, width=qr_size, height=qr_size)
    pdf.setFont(LATIN_FONT_NAME, 8)
    pdf.drawCentredString(width - margin_x - qr_size / 2, height - 258, "Official Source QR")

    # Source & verification footer
    pdf.setStrokeColor(colors.HexColor("#CBD5E1"))
    pdf.line(margin_x, 95, width - margin_x, 95)

    _draw_mixed_string(
        pdf, margin_x, 76, f"Source URL: {scheme.source_url}", tamil_font=tamil_font, size=9
    )
    _draw_mixed_string(
        pdf, margin_x, 60, f"Last Verified: {scheme.last_verified}", tamil_font=tamil_font, size=9
    )

    disclaimer = (
        "ஆராய்ச்சி மற்றும் வழிகாட்டுதல் உதவி மட்டுமே - மருத்துவ சாதனம் அல்ல."
        if language == "ta"
        else "Decision-support research prototype only - verify eligibility with official scheme desk."
    )
    pdf.setFillColor(colors.HexColor("#475569"))
    _draw_mixed_string(pdf, margin_x, 40, disclaimer, tamil_font=tamil_font, size=9)

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
