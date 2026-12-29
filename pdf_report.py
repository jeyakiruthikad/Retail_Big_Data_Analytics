"""Builds the consolidated PDF. Amounts use 'INR' because built-in PDF fonts lack the rupee sign."""
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table


def build_pdf(period, kpis, insights, sections):
    styles = getSampleStyleSheet()
    text = lambda s: escape(s.replace("₹", "INR "))
    story = [Paragraph("Retail Intelligence Report", styles["Title"]),
             Paragraph(text(f"Sales period: {period}"), styles["Normal"])]

    def table(title, rows):
        story.extend([Spacer(1, 12), Paragraph(title, styles["Heading2"])])
        story.append(Table([[text(str(c)) for c in r] for r in rows], repeatRows=1, hAlign="LEFT",
                           style=[("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCEAF0")),
                                  ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                                  ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#B8C9D1"))]))

    table("Key metrics", [["Metric", "Value"], *kpis])
    story.extend([Spacer(1, 12), Paragraph("Insights", styles["Heading2"])])
    story.extend(Paragraph(text(i), styles["Bullet"], bulletText="•") for i in insights)
    for title, rows in sections:
        table(title, rows)
    out = BytesIO()
    SimpleDocTemplate(out, title="Retail Intelligence Report").build(story)
    return out.getvalue()
