"""
pdf_export.py
-------------
Very small Markdown -> PDF renderer built on reportlab, just enough to
handle the headings / bullets / bold text our AI report generator
produces. No external binaries required (pure Python), so it runs
anywhere without extra system dependencies.
"""
import io
import re
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, ListFlowable, ListItem

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="H2Custom", fontSize=14, spaceBefore=14, spaceAfter=6, textColor=colors.HexColor("#1a1a2e"), fontName="Helvetica-Bold"))
styles.add(ParagraphStyle(name="BodyCustom", fontSize=10.5, leading=15))
styles.add(ParagraphStyle(name="TitleCustom", fontSize=20, spaceAfter=4, fontName="Helvetica-Bold"))
styles.add(ParagraphStyle(name="SubtitleCustom", fontSize=10, textColor=colors.grey, spaceAfter=16))


def _inline_md(text: str) -> str:
    text = re.escape(text) if False else text  # no-op guard, we do manual escaping below
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    return text


def markdown_to_pdf_bytes(title: str, subtitle: str, markdown_text: str) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER, topMargin=0.75 * inch, bottomMargin=0.75 * inch)
    story = [Paragraph(title, styles["TitleCustom"]), Paragraph(subtitle, styles["SubtitleCustom"])]

    bullet_buffer = []

    def flush_bullets():
        nonlocal bullet_buffer
        if bullet_buffer:
            story.append(
                ListFlowable(
                    [ListItem(Paragraph(_inline_md(b), styles["BodyCustom"])) for b in bullet_buffer],
                    bulletType="bullet",
                    leftIndent=18,
                )
            )
            bullet_buffer = []

    for raw_line in markdown_text.splitlines():
        line = raw_line.strip()
        if not line:
            flush_bullets()
            story.append(Spacer(1, 6))
            continue
        if line.startswith("## "):
            flush_bullets()
            story.append(Paragraph(_inline_md(line[3:]), styles["H2Custom"]))
        elif line.startswith("# "):
            flush_bullets()
            story.append(Paragraph(_inline_md(line[2:]), styles["TitleCustom"]))
        elif line.startswith("- ") or line.startswith("* "):
            bullet_buffer.append(line[2:])
        else:
            flush_bullets()
            story.append(Paragraph(_inline_md(line), styles["BodyCustom"]))

    flush_bullets()
    doc.build(story)
    return buf.getvalue()
