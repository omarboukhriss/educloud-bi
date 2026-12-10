"""PDF documents (report cards, invoices, BI report) built with ReportLab."""
import io
from xml.sax.saxutils import escape

from flask import Response
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def pdf_response(filename, title, blocks):
    """blocks: list of ('h', text) | ('p', text) | ('table', [header, *rows])."""
    styles = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=title, leftMargin=16 * mm, rightMargin=16 * mm)
    story = [Paragraph(escape(title), styles["Title"])]
    for kind, value in blocks:
        if kind == "table":
            data = [[Paragraph(escape("-" if c is None else str(c)), styles["BodyText"]) for c in row] for row in value]
            table = Table(data, repeatRows=1, colWidths=[doc.width / len(value[0])] * len(value[0]))
            table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                                       ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eefc")),
                                       ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story += [table, Spacer(1, 8)]
        else:
            story.append(Paragraph(escape(str(value)), styles["Heading3" if kind == "h" else "BodyText"]))
    doc.build(story)
    return Response(buf.getvalue(), mimetype="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
