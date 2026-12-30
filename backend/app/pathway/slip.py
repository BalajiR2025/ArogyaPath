"""One-page Tamil/English referral slip PDF with timeline QR code."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from io import BytesIO
import json
from typing import Literal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.core.security import _b64url_decode, _b64url_encode
from app.schemes.card import (
    LATIN_FONT_NAME,
    _build_qr_image,
    _draw_mixed_string,
    _ensure_tamil_font_registered,
    _wrap_mixed_lines,
    draw_pdf_brand_mark,
)


def create_timeline_share_token(
    *,
    case_id: str,
    secret: str,
    expires_hours: int = 72,
) -> str:
    """Create a read-only HMAC-signed token for QR code case timeline access."""
    if not secret:
        return ""
    exp = int((datetime.now(timezone.utc) + timedelta(hours=expires_hours)).timestamp())
    payload = _b64url_encode(
        json.dumps({"case_id": case_id, "scope": "timeline_ro", "exp": exp}, separators=(",", ":")).encode("utf-8")
    )
    sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).digest()
    )
    return f"{payload}.{sig}"


def verify_timeline_share_token(token: str, *, case_id: str, secret: str) -> bool:
    """Verify a read-only timeline share token."""
    if not token or not secret or "." not in token:
        return False
    payload_b64, sig_b64 = token.split(".", 1)
    expected_sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_b64.encode("utf-8"), expected_sig.encode("utf-8")):
        return False
    try:
        data = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return False
    if data.get("case_id") != case_id or data.get("scope") != "timeline_ro":
        return False
    exp = data.get("exp")
    return isinstance(exp, int) and datetime.now(timezone.utc).timestamp() < exp


def generate_referral_slip_pdf(
    *,
    case_id: str,
    triage_level: str,
    case_state: str,
    reasons: list[str],
    facility_name: str,
    facility_phone: str | None,
    facility_district: str | None,
    schemes_to_mention: list[str],
    documents_checklist: list[str],
    timeline_qr_url: str,
    language: Literal["en", "ta"] = "en",
) -> bytes:
    """Render a one-page printable Tamil/English referral slip PDF with QR code."""
    tamil_font = _ensure_tamil_font_registered()
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    margin_x = 42.0
    content_width = width - 2 * margin_x

    banner_hex = (
        "#991B1B" if triage_level == "RED" else "#B45309" if triage_level == "AMBER" else "#0B5D6B"
    )
    pdf.setFillColor(colors.HexColor(banner_hex))
    pdf.rect(0, height - 88, width, 88, stroke=0, fill=1)
    draw_pdf_brand_mark(pdf, margin_x, height - 60, size=34.0)

    text_x = margin_x + 44.0
    pdf.setFillColor(colors.white)
    heading = (
        f"ஆரோக்கியப்பாதை பரிந்துரை சீட்டு — நிலை: {triage_level}"
        if language == "ta"
        else f"ArogyaPath Referral Slip - Level: {triage_level}"
    )
    _draw_mixed_string(pdf, text_x, height - 38, heading, tamil_font=tamil_font, size=15)

    sub = (
        f"வழக்கு எண்: {case_id[:12]} | நிலை: {case_state}"
        if language == "ta"
        else f"Case ID: {case_id[:12]} | State: {case_state}"
    )
    _draw_mixed_string(pdf, text_x, height - 64, sub, tamil_font=tamil_font, size=10)

    y = height - 118.0
    pdf.setFillColor(colors.black)

    # Reasons
    reasons_title = "காரணங்கள் (Triage Reasons)" if language == "ta" else "Triage Reasons"
    _draw_mixed_string(pdf, margin_x, y, reasons_title, tamil_font=tamil_font, size=12.5)
    y -= 18.0
    for reason in (reasons or ["See clinical desk"])[:4]:
        for line in _wrap_mixed_lines(
            f"- {reason}", tamil_font=tamil_font, size=10, max_width=content_width - 135
        ):
            _draw_mixed_string(pdf, margin_x + 6, y, line, tamil_font=tamil_font, size=10)
            y -= 15.0

    # Recommended Facility
    y -= 10.0
    fac_title = (
        "பரிந்துரைக்கப்படும் மருத்துவமனை (Facility)" if language == "ta" else "Advised Facility"
    )
    _draw_mixed_string(pdf, margin_x, y, fac_title, tamil_font=tamil_font, size=12.5)
    y -= 18.0
    fac_line = f"{facility_name}"
    if facility_district:
        fac_line += f" ({facility_district})"
    if facility_phone:
        fac_line += f" | Tel: {facility_phone}"
    for line in _wrap_mixed_lines(
        fac_line, tamil_font=tamil_font, size=10.5, max_width=content_width - 135
    ):
        _draw_mixed_string(pdf, margin_x + 6, y, line, tamil_font=tamil_font, size=10.5)
        y -= 15.0

    # Schemes to mention at admission
    y -= 10.0
    sch_title = (
        "சேர்க்கையின்போது குறிப்பிட வேண்டிய திட்டங்கள் (Schemes)"
        if language == "ta"
        else "Schemes to Mention at Admission"
    )
    _draw_mixed_string(pdf, margin_x, y, sch_title, tamil_font=tamil_font, size=12.5)
    y -= 18.0
    for s in schemes_to_mention or ["CMCHIS / AB-PMJAY (verify at helpdesk)"]:
        _draw_mixed_string(pdf, margin_x + 6, y, f"- {s}", tamil_font=tamil_font, size=10)
        y -= 15.0

    # Document Checklist
    y -= 10.0
    doc_title = (
        "எடுத்துச் செல்ல வேண்டிய ஆவணங்கள் (Documents)"
        if language == "ta"
        else "Document Checklist"
    )
    _draw_mixed_string(pdf, margin_x, y, doc_title, tamil_font=tamil_font, size=12.5)
    y -= 18.0
    for d in documents_checklist or ["Ration Card / Family Card", "Government Photo ID"]:
        _draw_mixed_string(pdf, margin_x + 6, y, f"[ ] {d}", tamil_font=tamil_font, size=10)
        y -= 15.0

    # QR code for read-only timeline
    qr_reader = _build_qr_image(timeline_qr_url)
    qr_size = 112.0
    pdf.drawImage(qr_reader, width - margin_x - qr_size, height - 240, width=qr_size, height=qr_size)
    pdf.setFont(LATIN_FONT_NAME, 8)
    pdf.drawCentredString(width - margin_x - qr_size / 2, height - 253, "Read-Only Timeline QR")

    pdf.setStrokeColor(colors.HexColor("#CBD5E1"))
    pdf.line(margin_x, 96, width - margin_x, 96)
    url_y = 82.0
    for url_line in _wrap_mixed_lines(
        f"Timeline URL: {timeline_qr_url}",
        tamil_font=tamil_font,
        size=8.0,
        max_width=content_width,
    ):
        _draw_mixed_string(pdf, margin_x, url_y, url_line, tamil_font=tamil_font, size=8.0)
        url_y -= 11.0
    disclaimer = (
        "வழிகாட்டுதல் உதவி மட்டுமே - அவசர நிலையில் உடனே 108 அழைக்கவும்."
        if language == "ta"
        else "Decision-support prototype referral slip - call 108 in emergencies."
    )
    pdf.setFillColor(colors.HexColor("#475569"))
    _draw_mixed_string(pdf, margin_x, 40, disclaimer, tamil_font=tamil_font, size=9)

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
