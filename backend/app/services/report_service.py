"""
Behavioural reports: a PDF an officer can file, forward or take to a meeting.

The dashboard answers "what is happening now". A report answers "what has
been happening here, and what did the system conclude" -- the artefact a
regulator or a plant manager actually needs on paper, with the evidence
chain attached so the conclusion can be challenged.
"""

import io
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

TEAL = (0.055, 0.278, 0.286)
GOLD = (0.722, 0.573, 0.227)
CHARCOAL = (0.165, 0.153, 0.141)
MUTED = (0.45, 0.45, 0.45)

CLASS_COLORS = {
    "Industrial": (0.059, 0.420, 0.431),
    "Natural Fire": (0.839, 0.271, 0.271),
    "Uncertain": (0.851, 0.631, 0.129),
}
BEHAVIOR_COLORS = {
    "Normal": (0.204, 0.827, 0.600),
    "Elevated": (0.851, 0.631, 0.129),
    "Abnormal": (0.702, 0.071, 0.090),
}


class ReportUnavailable(RuntimeError):
    """Raised when reportlab is not installed."""


def _require_reportlab():
    try:
        import reportlab  # noqa: F401
    except ImportError as exc:
        raise ReportUnavailable(
            "PDF reports require reportlab: pip install reportlab"
        ) from exc


def build_behavioural_report(
    events: List[Dict[str, Any]],
    summary: Optional[Dict[str, Any]] = None,
    title: str = "Industrial Thermal Behaviour Report",
    region: str = "India",
    run_id: Optional[str] = None,
) -> bytes:
    """
    Render a behavioural report as PDF bytes.

    Structure: cover and scope, population-weighted priority ranking,
    then one detail block per high-priority event carrying its full
    evidence chain.
    """
    _require_reportlab()
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
    )

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title=title, author="GeoSentinel",
    )

    base = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle("t", parent=base["Title"], fontName="Helvetica-Bold",
                                fontSize=22, textColor=colors.Color(*TEAL),
                                spaceAfter=4, alignment=TA_LEFT),
        "subtitle": ParagraphStyle("st", parent=base["Normal"], fontSize=10,
                                   textColor=colors.Color(*MUTED), spaceAfter=14),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold",
                             fontSize=13, textColor=colors.Color(*TEAL),
                             spaceBefore=14, spaceAfter=6),
        "h3": ParagraphStyle("h3", parent=base["Heading3"], fontName="Helvetica-Bold",
                             fontSize=11, textColor=colors.Color(*CHARCOAL),
                             spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("b", parent=base["Normal"], fontSize=9.5, leading=14),
        "evidence": ParagraphStyle("e", parent=base["Normal"], fontSize=9,
                                   leading=13, leftIndent=10,
                                   textColor=colors.Color(*CHARCOAL)),
        "note": ParagraphStyle("n", parent=base["Normal"], fontSize=8,
                               textColor=colors.Color(*MUTED), spaceBefore=4),
    }

    story = []
    generated = datetime.now(timezone.utc).strftime("%d %B %Y, %H:%M UTC")

    story.append(Paragraph(title, styles["title"]))
    story.append(Paragraph(
        f"Region: {region} &nbsp;&nbsp;|&nbsp;&nbsp; Generated {generated}"
        + (f" &nbsp;&nbsp;|&nbsp;&nbsp; Run {run_id}" if run_id else ""),
        styles["subtitle"],
    ))

    # --- scope -------------------------------------------------
    if summary:
        story.append(Paragraph("Scope of this report", styles["h2"]))
        scope = [
            ["Thermal events analysed", f"{summary.get('total_events', 0):,}"],
            ["Raw satellite detections", f"{summary.get('total_detections', 0):,}"],
            ["Industrial sources", f"{summary.get('industrial_events', 0):,}"],
            ["Natural fires", f"{summary.get('natural_fire_events', 0):,}"],
            ["Unclassified", f"{summary.get('uncertain_events', 0):,}"],
            ["Flagged abnormal behaviour", f"{summary.get('abnormal_behavior_events', 0):,}"],
            ["High risk", f"{summary.get('high_risk_events', 0):,}"],
        ]
        table = Table(scope, colWidths=[75 * mm, 35 * mm])
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 9.5),
            ("TEXTCOLOR", (0, 0), (0, -1), colors.Color(*MUTED)),
            ("FONTNAME", (1, 0), (1, -1), "Helvetica-Bold"),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.Color(0.9, 0.9, 0.9)),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(table)

    # --- ranking -----------------------------------------------
    ranked = sorted(events, key=lambda e: e.get("priority_score") or 0, reverse=True)
    story.append(Paragraph("Priority ranking", styles["h2"]))
    story.append(Paragraph(
        "Ranked by a weighted composite of classification, persistence, thermal "
        "intensity, behavioural deviation, infrastructure proximity and "
        "population exposure. Component breakdowns appear with each event.",
        styles["body"],
    ))
    story.append(Spacer(1, 6))

    header = ["#", "Location", "Type", "Behaviour", "Priority", "Population"]
    rows = [header]
    for index, event in enumerate(ranked[:25], start=1):
        population = event.get("population_nearby")
        rows.append([
            str(index),
            (event.get("name") or event.get("event_id", ""))[:38],
            (event.get("subtype") or event.get("classification") or "")[:20],
            event.get("behavior_status", ""),
            f"{event.get('priority_score') or 0:.1f}",
            f"{population:,}" if population is not None else "n/a",
        ])

    table = Table(rows, colWidths=[8 * mm, 62 * mm, 32 * mm, 22 * mm, 18 * mm, 24 * mm],
                  repeatRows=1)
    style = [
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 0), (-1, 0), colors.Color(*TEAL)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.Color(0.97, 0.96, 0.94)]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.Color(0.88, 0.88, 0.88)),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for index, event in enumerate(ranked[:25], start=1):
        color = BEHAVIOR_COLORS.get(event.get("behavior_status"))
        if color:
            style.append(("TEXTCOLOR", (3, index), (3, index), colors.Color(*color)))
    table.setStyle(TableStyle(style))
    story.append(table)

    # --- per-event detail ---------------------------------------
    notable = [
        e for e in ranked
        if e.get("behavior_status") in ("Abnormal", "Elevated")
        or e.get("is_industrial_incident")
    ][:10]

    if notable:
        story.append(PageBreak())
        story.append(Paragraph("Events requiring attention", styles["h2"]))
        story.append(Paragraph(
            "Each conclusion below is accompanied by the evidence that produced "
            "it. No classification, deviation score or priority in this report "
            "is asserted without a stated reason.",
            styles["body"],
        ))

        for event in notable:
            story.append(Paragraph(
                event.get("name") or event.get("event_id", ""), styles["h3"],
            ))
            facts = (
                f"<b>{event.get('classification', '')}</b>"
                + (f" &middot; {event['subtype']}" if event.get("subtype")
                   and event["subtype"] != "Unclassified" else "")
                + f" &middot; behaviour <b>{event.get('behavior_status', '')}</b>"
                + f" &middot; priority <b>{event.get('priority_score') or 0:.1f}</b>"
                f" ({event.get('risk_level', '')})"
            )
            story.append(Paragraph(facts, styles["body"]))

            detail = (
                f"Location {event.get('latitude', 0):.4f}, {event.get('longitude', 0):.4f}"
                f" &middot; detected on {event.get('active_days', 0)} of "
                f"{event.get('duration_days', 0)} nights"
                f" &middot; peak {event.get('max_frp') or 0:.1f} MW"
            )
            if event.get("population_nearby") is not None:
                detail += (f" &middot; {event['population_nearby']:,} people within "
                           f"{event.get('exposure_radius_km', 5):.0f} km")
            if event.get("growth_trend") in ("rising", "declining"):
                detail += f" &middot; trend {event['growth_trend']}"
            story.append(Paragraph(detail, styles["note"]))

            for label, key in (("Classification", "classification_evidence"),
                               ("Behaviour", "anomaly_evidence"),
                               ("Subtype", "subtype_evidence")):
                lines = event.get(key) or []
                if not lines:
                    continue
                story.append(Paragraph(f"<b>{label}</b>", styles["note"]))
                for line in lines[:4]:
                    story.append(Paragraph(f"&bull; {line}", styles["evidence"]))
            story.append(Spacer(1, 6))

    story.append(Spacer(1, 12))
    story.append(Paragraph(
        "Generated by GeoSentinel. Thermal detections: NASA FIRMS (VIIRS). "
        "Infrastructure context: OpenStreetMap contributors (ODbL). "
        "Population: WorldPop (CC BY 4.0). "
        "Classification thresholds are calibrated against the FIRMS type "
        "reference; see the validation report for measured accuracy and "
        "known limitations.",
        styles["note"],
    ))

    document.build(story)
    return buffer.getvalue()
