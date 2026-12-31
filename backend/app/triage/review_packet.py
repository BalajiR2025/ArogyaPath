"""Generate printable clinician sign-off packets (PDF) per complaint area."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
import yaml


def build_rule_review_packet_pdf(
    rules: list[Any],
    *,
    category_filter: str | None = None,
) -> bytes:
    """Render a printable PDF sign-off packet listing rules, plain EN/TA reasons, triggers, and sign-off boxes."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    story: list[Any] = []

    heading = (
        f"ArogyaPath Clinician Rule Review Packet — {category_filter.upper()}"
        if category_filter and category_filter.lower() != "all"
        else "ArogyaPath Clinician Rule Review Packet — All Complaint Areas"
    )
    story.append(Paragraph(heading, styles["Title"]))
    story.append(
        Paragraph(
            "Decision-support prototype review sheet. Tick Approve, Change, or Reject and record comments + registration number.",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 12))

    table_data: list[list[Any]] = [
        [
            Paragraph("<b>Rule ID / Area</b>", styles["Normal"]),
            Paragraph("<b>Level & Plain English / Tamil</b>", styles["Normal"]),
            Paragraph("<b>Example Triggers & Source</b>", styles["Normal"]),
            Paragraph("<b>Sign-off (Approve / Change / Reject) & Comment</b>", styles["Normal"]),
        ]
    ]

    for row in rules:
        parsed = yaml.safe_load(row.yaml_body) or {}
        cat = str(parsed.get("category") or "general")
        if category_filter and category_filter.lower() != "all" and cat.lower() != category_filter.lower():
            continue
        reason_en = str(parsed.get("reason_en") or row.title or "")
        reason_ta_obj = parsed.get("reason_ta")
        reason_ta = (
            str(reason_ta_obj.get("text", ""))
            if isinstance(reason_ta_obj, dict)
            else str(reason_ta_obj or "")
        )
        source = str(parsed.get("source") or "TO VERIFY")
        conds = parsed.get("conditions") or {}
        triggers = str(conds)[:180]
        examples = parsed.get("examples") or []
        if examples:
            triggers = "; ".join(str(e) for e in examples[:2])[:180]

        col1 = Paragraph(f"<b>{row.rule_code}</b> v{row.version}<br/>{cat}<br/>[{row.status}]", styles["Normal"])
        col2 = Paragraph(f"<b>{row.severity}</b><br/>EN: {reason_en}<br/>TA: {reason_ta}", styles["Normal"])
        col3 = Paragraph(f"Triggers: {triggers}<br/>Source: <i>{source}</i>", styles["Normal"])
        col4 = Paragraph("[ ] Approve  [ ] Change  [ ] Reject<br/><br/>Comment: ____________<br/>Reg No.: ____________", styles["Normal"])
        table_data.append([col1, col2, col3, col4])

    if len(table_data) == 1:
        story.append(Paragraph("No rules matched this complaint area.", styles["Normal"]))
    else:
        tbl = Table(table_data, colWidths=[85, 175, 130, 135], repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B5D6B")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(tbl)

    doc.build(story)
    return buf.getvalue()
