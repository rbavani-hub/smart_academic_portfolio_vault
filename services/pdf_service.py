"""Portfolio PDF generation (ReportLab - pure Python, no system libraries needed).

build_portfolio_pdf() turns the public portfolio data into a styled, multi-page PDF.
Certificates are listed WITHOUT any Verified / Pending status (by design).
"""
import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer,
                                Table, TableStyle, KeepTogether, Image, HRFlowable)

SECTIONS = ["about", "skills", "projects", "certificates", "achievements", "publications"]

TEMPLATES = {
    "classic": {"label": "Classic", "font": "Times-Roman", "bold": "Times-Bold", "header": "band"},
    "modern": {"label": "Modern", "font": "Helvetica", "bold": "Helvetica-Bold", "header": "band"},
    "minimal": {"label": "Minimal", "font": "Helvetica", "bold": "Helvetica-Bold", "header": "plain"},
}

ACCENTS = {
    "teal": "#0e7c7b", "navy": "#16243d", "brass": "#c8912f",
    "crimson": "#a4243b", "violet": "#5b3fa0", "forest": "#2e6b3a",
}

DEFAULT_OPTIONS = {
    "template": "modern", "accent": "teal",
    "sections": list(SECTIONS),
    "show_qr": True, "show_contact": True, "show_credential_ids": True,
    "show_links": True,
}


def normalise_options(raw):
    """Clamp stored/submitted options to known-good values."""
    raw = raw or {}
    opts = dict(DEFAULT_OPTIONS)
    if raw.get("template") in TEMPLATES:
        opts["template"] = raw["template"]
    if raw.get("accent") in ACCENTS:
        opts["accent"] = raw["accent"]
    if isinstance(raw.get("sections"), (list, tuple)):
        opts["sections"] = [s for s in SECTIONS if s in raw["sections"]]
    for key in ("show_qr", "show_contact", "show_credential_ids", "show_links"):
        if key in raw:
            opts[key] = bool(raw[key])
    return opts


def _t(text):
    return escape(str(text or ""))


def _fmt_date(value):
    """'2025-03-14' -> 'Mar 2025' (falls back to the raw text)."""
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime("%b %Y")
    except ValueError:
        return str(value or "")


def _link(url, label=None, color="#1a56db"):
    return f'<link href="{escape(url, {chr(34): "&quot;"})}" color="{color}">{_t(label or url)}</link>'


def _styles(font, bold, accent):
    base = dict(fontName=font, textColor=colors.HexColor("#1c2430"), alignment=TA_LEFT)
    return {
        "name": ParagraphStyle("name", fontName=bold, fontSize=24, leading=28, textColor=colors.white),
        "name_plain": ParagraphStyle("name_plain", fontName=bold, fontSize=24, leading=28, textColor=accent),
        "sub": ParagraphStyle("sub", fontName=font, fontSize=10.5, leading=14, textColor=colors.HexColor("#dfe8f5")),
        "sub_plain": ParagraphStyle("sub_plain", fontName=font, fontSize=10.5, leading=14, textColor=colors.HexColor("#4a5568")),
        "h": ParagraphStyle("h", fontName=bold, fontSize=13, leading=16, textColor=accent, spaceBefore=12, spaceAfter=2),
        "item": ParagraphStyle("item", fontSize=10.5, leading=13.5, **base),
        "title": ParagraphStyle("title", fontName=bold, fontSize=10.5, leading=13.5, textColor=colors.HexColor("#111827")),
        "meta": ParagraphStyle("meta", fontName=font, fontSize=8.8, leading=11.5, textColor=colors.HexColor("#5b6678")),
        "body": ParagraphStyle("body", fontSize=10, leading=13.5, **base),
        "chip": ParagraphStyle("chip", fontName=font, fontSize=9, leading=12, textColor=colors.HexColor("#1c2430")),
        "date": ParagraphStyle("date", fontName=font, fontSize=8.8, leading=12, textColor=colors.HexColor("#5b6678"), alignment=2),
    }


def _qr_image(url, size=22 * mm):
    import qrcode
    buf = io.BytesIO()
    qrcode.make(url).save(buf, format="PNG")
    buf.seek(0)
    return Image(buf, width=size, height=size)


def _avatar(url_or_path):
    """Profile images are remote URLs or local files; only embed local files (no network in PDF build)."""
    try:
        if url_or_path and url_or_path.startswith("/static/"):
            import os
            from flask import current_app
            path = os.path.join(current_app.root_path, url_or_path.lstrip("/"))
            if os.path.isfile(path):
                reader = ImageReader(path)
                return Image(path, width=24 * mm, height=24 * mm)
    except Exception:
        pass
    return None


def _section(title, flowables, st):
    head = [Paragraph(_t(title).upper(), st["h"]),
            HRFlowable(width="100%", thickness=0.8, color=st["_accent"], spaceAfter=5)]
    # keep the heading with the first entry so it never sits alone at a page bottom
    if flowables:
        return [KeepTogether(head + [flowables[0]])] + flowables[1:]
    return head


def _entry(left_flow, date_text, st, width):
    row = Table([[left_flow, Paragraph(_t(date_text), st["date"])]],
                colWidths=[width - 32 * mm, 32 * mm])
    row.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                             ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return row


def build_portfolio_pdf(user, data, options, base_url):
    """Return PDF bytes. `data` is the dict from public_portfolio_data()."""
    opts = normalise_options(options)
    tpl = TEMPLATES[opts["template"]]
    accent = colors.HexColor(ACCENTS[opts["accent"]])
    st = _styles(tpl["font"], tpl["bold"], accent)
    st["_accent"] = accent

    page_w, page_h = A4
    margin = 16 * mm
    width = page_w - 2 * margin
    portfolio_url = f"{base_url}/portfolio/{user['username']}"
    buf = io.BytesIO()

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont(tpl["font"], 8)
        canvas.setFillColor(colors.HexColor("#7a8699"))
        canvas.drawString(margin, 9 * mm, f"{user['name']}  |  Academic Portfolio  |  {portfolio_url}")
        canvas.drawRightString(page_w - margin, 9 * mm, f"Page {doc.page}")
        canvas.setStrokeColor(colors.HexColor("#d7dde7"))
        canvas.line(margin, 13 * mm, page_w - margin, 13 * mm)
        canvas.restoreState()

    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin,
                          topMargin=margin, bottomMargin=18 * mm,
                          title=f"{user['name']} - Academic Portfolio", author=user["name"],
                          subject="Academic Portfolio", creator="Smart Academic Portfolio Vault")
    frame = Frame(margin, 18 * mm, width, page_h - margin - 18 * mm, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=on_page)])

    story = []

    # ---------------------------------------------------------------- header
    subtitle = " | ".join(x for x in (
        user.get("department"), user.get("college"),
        f"Class of {user['graduation_year']}" if user.get("graduation_year") else "") if x)
    contact = []
    lc = "#1a56db" if tpl["header"] == "plain" else "#ffffff"  # readable on the coloured band
    if opts["show_contact"]:
        if user.get("email"):
            contact.append(_link("mailto:" + user["email"], user["email"], lc))
        if user.get("phone"):
            contact.append(_t(user["phone"]))
    if opts["show_links"]:
        if user.get("github"):
            contact.append(_link(user["github"], "GitHub", lc))
        if user.get("linkedin"):
            contact.append(_link(user["linkedin"], "LinkedIn", lc))
    plain = tpl["header"] == "plain"
    left = [Paragraph(_t(user["name"]), st["name_plain" if plain else "name"])]
    if subtitle:
        left.append(Paragraph(_t(subtitle), st["sub_plain" if plain else "sub"]))
    if contact:
        sub_style = st["sub_plain" if plain else "sub"]
        left.append(Paragraph("  &nbsp;|&nbsp;  ".join(contact), sub_style))
    cells = [[left]]
    col_widths = [width]
    right_items = []
    if opts["show_qr"]:
        right_items.append(_qr_image(portfolio_url))
    if right_items:
        cells = [[left, right_items[0]]]
        col_widths = [width - 30 * mm, 30 * mm]
    head = Table(cells, colWidths=col_widths)
    style = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]
    if plain:
        style += [("LINEBELOW", (0, 0), (-1, 0), 1.5, accent),
                  ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]
    else:
        style += [("BACKGROUND", (0, 0), (-1, -1), accent),
                  ("LEFTPADDING", (0, 0), (0, -1), 10), ("RIGHTPADDING", (-1, 0), (-1, -1), 8),
                  ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]
    head.setStyle(TableStyle(style))
    story += [head, Spacer(1, 4)]

    sections = opts["sections"]

    # ---------------------------------------------------------------- about
    if "about" in sections and user.get("bio"):
        story += _section("About", [Paragraph(_t(user["bio"]), st["body"])], st)

    # ---------------------------------------------------------------- skills
    skills = data.get("skills") or []
    if "skills" in sections and skills:
        rows = []
        for level in ("Advanced", "Intermediate", "Beginner"):
            names = [s["name"] for s in skills if s.get("level") == level]
            if names:
                rows.append([Paragraph(f"<b>{level}</b>", st["chip"]),
                             Paragraph(", ".join(_t(n) for n in names), st["chip"])])
        other = [s["name"] for s in skills if s.get("level") not in ("Advanced", "Intermediate", "Beginner")]
        if other:
            rows.append([Paragraph("<b>Other</b>", st["chip"]), Paragraph(", ".join(_t(n) for n in other), st["chip"])])
        tbl = Table(rows, colWidths=[28 * mm, width - 28 * mm])
        tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        story += _section("Skills", [tbl], st)

    # ---------------------------------------------------------------- projects
    projects = data.get("projects") or []
    if "projects" in sections and projects:
        items = []
        for p in projects:
            parts = [Paragraph(_t(p.get("name")), st["title"])]
            if p.get("description"):
                parts.append(Paragraph(_t(p["description"]), st["item"]))
            if p.get("technologies"):
                parts.append(Paragraph("<b>Tech:</b> " + ", ".join(_t(t) for t in p["technologies"]), st["meta"]))
            if opts["show_links"]:
                links = []
                if p.get("github_url"):
                    links.append(_link(p["github_url"], "GitHub"))
                if p.get("demo_url"):
                    links.append(_link(p["demo_url"], "Live demo"))
                if links:
                    parts.append(Paragraph("  |  ".join(links), st["meta"]))
            span = _fmt_date(p.get("start_date"))
            if p.get("end_date"):
                span += f" - {_fmt_date(p['end_date'])}"
            items.append(_entry(parts, span, st, width))
        story += _section("Projects", items, st)

    # ---------------------------------------------------------------- certificates (NO status)
    docs = data.get("docs") or []
    if "certificates" in sections and docs:
        items = []
        for d in docs:
            parts = [Paragraph(_t(d.get("title")), st["title"]),
                     Paragraph(" | ".join(x for x in (_t(d.get("organization")), _t(d.get("category"))) if x), st["meta"])]
            if opts["show_credential_ids"] and d.get("code"):
                cert_url = f"{base_url}/certificate/{d['code']}"
                parts.append(Paragraph(f"Certificate ID: {_t(d['code'])}  -  " + _link(cert_url, "view certificate"), st["meta"]))
            items.append(_entry(parts, _fmt_date(d.get("issue_date")), st, width))
        story += _section("Certificates", items, st)

    # ---------------------------------------------------------------- achievements
    achievements = data.get("achievements") or []
    if "achievements" in sections and achievements:
        items = []
        for a in achievements:
            parts = [Paragraph(f"{_t(a.get('title'))} <font size=8 color='#5b6678'>({_t(a.get('type'))})</font>", st["title"])]
            if a.get("organization"):
                parts.append(Paragraph(_t(a["organization"]), st["meta"]))
            if a.get("description"):
                parts.append(Paragraph(_t(a["description"]), st["item"]))
            items.append(_entry(parts, _fmt_date(a.get("date")), st, width))
        story += _section("Achievements", items, st)

    # ---------------------------------------------------------------- publications
    pubs = data.get("publications") or []
    if "publications" in sections and pubs:
        items = []
        for p in pubs:
            parts = [Paragraph(_t(p.get("title")), st["title"]),
                     Paragraph(" | ".join(x for x in (_t(p.get("authors")), _t(p.get("venue")), _t(p.get("type"))) if x), st["meta"])]
            if opts["show_links"] and p.get("link"):
                parts.append(Paragraph(_link(p["link"], "DOI / link"), st["meta"]))
            items.append(_entry(parts, _fmt_date(p.get("date")), st, width))
        story += _section("Publications", items, st)

    if len(story) <= 2:
        story.append(Paragraph("No public records have been added yet.", st["body"]))

    story += [Spacer(1, 10),
              Paragraph(f"Generated on {datetime.now().strftime('%d %b %Y')} from {_link(portfolio_url)}", st["meta"])]

    doc.build(story)
    return buf.getvalue()
