"""Generate a clean, low-text 6-slide Ally presentation for Team TechForage.
Font: Times New Roman throughout.
Output: d:/48/TechForage_Ally_Clean.pptx
"""

from __future__ import annotations

from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

# Editorial Navy + Warm Off-White + Muted Teal
NAVY = RGBColor(0x14, 0x26, 0x3C)
NAVY_SOFT = RGBColor(0x1E, 0x36, 0x52)
TEAL = RGBColor(0x0F, 0x76, 0x6E)
TEAL_LIGHT = RGBColor(0x7D, 0xD3, 0xC8)
TEAL_TINT = RGBColor(0xE8, 0xF3, 0xF1)
BG_CREAM = RGBColor(0xF9, 0xF9, 0xF6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
TEXT_DARK = RGBColor(0x1E, 0x24, 0x2B)
TEXT_MUTED = RGBColor(0x55, 0x60, 0x6E)
BORDER = RGBColor(0xD2, 0xD7, 0xDC)
PANEL = RGBColor(0xEE, 0xF2, 0xF4)
ROSE_BG = RGBColor(0xFB, 0xEC, 0xEE)
ROSE_BORDER = RGBColor(0xB4, 0x3C, 0x4A)
ROSE_TEXT = RGBColor(0x8B, 0x1E, 0x2B)

FONT = "Times New Roman"
SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


def set_slide_bg(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def set_line_end_arrow(connector) -> None:
    ln = connector.line._get_or_add_ln()
    tail = OxmlElement("a:tailEnd")
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    ln.append(tail)


def set_dashed(shape) -> None:
    ln = shape._element.spPr.find(qn("a:ln"))
    if ln is not None:
        prst = OxmlElement("a:prstDash")
        prst.set("val", "dash")
        ln.append(prst)


def clear_shadow(shape) -> None:
    spPr = shape._element.spPr
    old = spPr.find(qn("a:effectLst"))
    if old is not None:
        spPr.remove(old)
    spPr.append(OxmlElement("a:effectLst"))


def add_rect(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    fill_color: RGBColor | None = None,
    line_color: RGBColor | None = None,
    line_pt: float = 0.8,
    shape_type=MSO_SHAPE.RECTANGLE,
    radius: float | None = None,
):
    shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius is not None and shape_type == MSO_SHAPE.ROUNDED_RECTANGLE:
        try:
            shp.adjustments[0] = radius
        except Exception:
            pass
    if fill_color is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill_color
    if line_color is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line_color
        shp.line.width = Pt(line_pt)
    shp.shadow.inherit = False
    clear_shadow(shp)
    return shp


def add_text(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    size: float = 13,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor = TEXT_DARK,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    line_spacing: float = 1.22,
):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    run = p.add_run()
    run.text = text
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    return tb


def add_box_text(
    shape,
    text: str,
    size: float = 11,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor = TEXT_DARK,
    align=PP_ALIGN.CENTER,
    valign=MSO_ANCHOR.MIDDLE,
    line_spacing: float = 1.16,
    margin_lr: float = 0.08,
) -> None:
    tf = shape.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(margin_lr)
    tf.margin_right = Inches(margin_lr)
    tf.margin_top = Inches(0.03)
    tf.margin_bottom = Inches(0.03)
    lines = text.split("\n")
    for idx, line in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        run = p.add_run()
        run.text = line
        run.font.name = FONT
        run.font.size = Pt(size if idx == 0 else max(size - 1.5, 8.5))
        run.font.bold = bold if idx == 0 else False
        run.font.italic = italic
        run.font.color.rgb = color


def add_arrow(
    slide, x1: float, y1: float, x2: float, y2: float,
    color: RGBColor = NAVY, width_pt: float = 1.5, dashed: bool = False,
):
    conn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    conn.line.color.rgb = color
    conn.line.width = Pt(width_pt)
    if dashed:
        set_dashed(conn)
    set_line_end_arrow(conn)
    clear_shadow(conn)
    return conn


def add_line(
    slide, x1: float, y1: float, x2: float, y2: float,
    color: RGBColor = BORDER, width_pt: float = 0.9, dashed: bool = False,
):
    conn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    conn.line.color.rgb = color
    conn.line.width = Pt(width_pt)
    if dashed:
        set_dashed(conn)
    clear_shadow(conn)
    return conn


def add_header_footer(slide, kicker: str, title: str, page_num: str) -> None:
    set_slide_bg(slide, BG_CREAM)
    add_rect(slide, 0, 0, 13.333, 0.08, fill_color=NAVY)
    add_text(slide, 0.72, 0.36, 8.0, 0.28, kicker, size=10, bold=True, color=TEAL)
    add_text(slide, 0.72, 0.64, 10.6, 0.60, title, size=30, bold=True, color=NAVY)
    add_text(slide, 11.90, 0.46, 0.70, 0.48, page_num, size=18, bold=True, color=TEXT_MUTED, align=PP_ALIGN.RIGHT)
    add_line(slide, 0.72, 1.32, 12.60, 1.32, color=BORDER, width_pt=0.9)
    add_rect(slide, 0.72, 1.30, 1.30, 0.04, fill_color=TEAL)
    # Minimal footer
    add_line(slide, 0.72, 7.00, 12.60, 7.00, color=BORDER, width_pt=0.6)
    add_text(slide, 0.72, 7.07, 5.0, 0.26, "Ally  ·  Team TechForage", size=9.5, italic=True, color=TEXT_MUTED)
    add_text(slide, 8.60, 7.07, 4.0, 0.26, "Voice Assistant Inside Any Phone Call", size=9.5, color=TEXT_MUTED, align=PP_ALIGN.RIGHT)


def add_bullets(
    slide, x: float, y: float, w: float, h: float,
    items: list[tuple[str, str]], size: float = 14, space_after: float = 14,
) -> None:
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    for i, (lead, body) in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.line_spacing = 1.25
        p.space_after = Pt(space_after)
        rb = p.add_run()
        rb.text = "▪  "
        rb.font.name = FONT
        rb.font.size = Pt(size)
        rb.font.color.rgb = TEAL
        if lead:
            rl = p.add_run()
            rl.text = lead + " "
            rl.font.name = FONT
            rl.font.size = Pt(size)
            rl.font.bold = True
            rl.font.color.rgb = NAVY
        rt = p.add_run()
        rt.text = body
        rt.font.name = FONT
        rt.font.size = Pt(size)
        rt.font.color.rgb = TEXT_DARK


def build_presentation(output_path: Path) -> None:
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    blank = prs.slide_layouts[6]

    # =========================================================================
    # SLIDE 1 — TITLE & TEAM
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    set_slide_bg(s1, NAVY)

    for diam, col in [(5.8, NAVY_SOFT), (4.4, RGBColor(0x22, 0x3D, 0x5C)), (3.0, TEAL)]:
        cx, cy = 11.45, 3.25
        add_rect(
            s1, cx - diam / 2, cy - diam / 2, diam, diam,
            fill_color=None, line_color=col, line_pt=1.3 if diam > 3.2 else 1.6,
            shape_type=MSO_SHAPE.OVAL,
        )
    add_rect(s1, 11.45 - 0.16, 3.25 - 0.16, 0.32, 0.32, fill_color=TEAL_LIGHT, shape_type=MSO_SHAPE.OVAL)
    add_rect(s1, 0.85, 1.55, 0.08, 3.25, fill_color=TEAL_LIGHT)

    add_text(s1, 1.20, 1.56, 7.6, 0.34, "HACKATHON PROTOTYPE   |   OPEN INNOVATION", size=10.5, bold=True, color=TEAL_LIGHT)
    add_text(s1, 1.18, 2.02, 7.6, 1.15, "Ally", size=68, bold=True, color=WHITE, line_spacing=1.0)
    add_text(s1, 1.20, 3.24, 7.6, 0.85, "A Smart Voice Assistant Inside\nAny Normal Phone Call", size=24, color=RGBColor(0xDC, 0xE5, 0xEE), line_spacing=1.22)
    add_text(s1, 1.20, 4.34, 7.6, 0.45, "“No app, no internet, just talk.”", size=16.5, italic=True, color=TEAL_LIGHT)

    add_line(s1, 0.85, 5.65, 12.48, 5.65, color=RGBColor(0x33, 0x4C, 0x68), width_pt=0.9)
    add_text(s1, 0.85, 5.90, 2.0, 0.28, "TEAM", size=9.5, bold=True, color=TEAL_LIGHT)
    add_text(s1, 0.85, 6.18, 4.5, 0.50, "TechForage", size=25, bold=True, color=WHITE)
    add_text(s1, 5.85, 5.90, 2.8, 0.28, "LANGUAGES", size=9.5, bold=True, color=TEAL_LIGHT)
    add_text(s1, 5.85, 6.22, 3.0, 0.40, "Telugu  &  English", size=16, color=RGBColor(0xDC, 0xE5, 0xEE))
    add_text(s1, 9.45, 5.90, 3.0, 0.28, "DATE", size=9.5, bold=True, color=TEAL_LIGHT)
    add_text(s1, 9.45, 6.22, 3.0, 0.40, "December 2026", size=16, color=RGBColor(0xDC, 0xE5, 0xEE))

    # =========================================================================
    # SLIDE 2 — PROBLEM STATEMENT (Clean, punchy, airy)
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    add_header_footer(s2, "01   /   PROBLEM STATEMENT", "Voice Assistants Miss Everyday Callers", "02")

    # Left: 3 crisp bullets
    add_bullets(
        s2, 0.72, 1.88, 6.50, 2.15,
        [
            ("High Barrier:", "Alexa and apps need Wi-Fi, hardware, and English."),
            ("One-Way Helplines:", "Rigid IVR menus forget you after every call."),
            ("No Follow-Through:", "Systems cannot call back with reminders or alerts."),
        ],
        size=15.5, space_after=18,
    )

    # 2x2 minimalist audience tags
    add_text(s2, 0.72, 4.22, 4.0, 0.28, "WHO NEEDS THIS MOST", size=9.5, bold=True, color=TEAL)
    audiences = [
        ("Older Adults", "Simple voice check-ins & tablet reminders"),
        ("Farmers", "Regional rain alerts & market prices"),
        ("Shopkeepers", "Hands-free notes & follow-ups"),
        ("Families", "Daily reminders without smart speakers"),
    ]
    for (ax, ay), (at, ad) in zip([(0.72, 4.62), (4.05, 4.62), (0.72, 5.62), (4.05, 5.62)], audiences):
        add_rect(s2, ax, ay, 0.42, 0.04, fill_color=TEAL)
        add_text(s2, ax, ay + 0.12, 3.05, 0.30, at, size=14.5, bold=True, color=NAVY)
        add_text(s2, ax, ay + 0.44, 3.05, 0.38, ad, size=11.5, color=TEXT_MUTED)

    # Right: Official Verified Data panel
    add_rect(s2, 7.80, 1.72, 4.80, 4.78, fill_color=PANEL, line_color=BORDER, line_pt=0.8)
    add_rect(s2, 7.80, 1.72, 4.80, 0.06, fill_color=NAVY)
    add_text(s2, 8.15, 1.98, 4.10, 0.26, "VERIFIED INDIA DATA", size=9.5, bold=True, color=NAVY)

    stats = [
        ("1,374.69 M", "Telephone subscribers  ·  560.75 M rural", "TRAI / PIB, Oct 2026"),
        ("149 M → 347 M", "Elderly (60+) from 2022 to 2050", "UNFPA Ageing Report 2023 / NITI Aayog"),
        ("86% – 89%", "Small & marginal farmers (<2 ha)", "Agri Census (MoA&FW) & NSSO / PIB"),
    ]
    sy = 2.46
    for idx, (num, desc, src) in enumerate(stats):
        add_text(s2, 8.15, sy, 4.15, 0.54, num, size=31, bold=True, color=TEAL)
        add_text(s2, 8.15, sy + 0.54, 4.15, 0.30, desc, size=12, color=TEXT_DARK)
        add_text(s2, 8.15, sy + 0.84, 4.15, 0.22, src, size=9, italic=True, color=TEXT_MUTED)
        if idx < 2:
            add_line(s2, 8.15, sy + 1.18, 12.25, sy + 1.18, color=BORDER, width_pt=0.75)
        sy += 1.34

    # =========================================================================
    # SLIDE 3 — ABSTRACT (Minimal & executive)
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    add_header_footer(s3, "02   /   ABSTRACT", "One Number. Real Tasks. Local Language.", "03")

    add_rect(s3, 0.72, 1.88, 0.08, 1.12, fill_color=TEAL)
    add_text(
        s3, 1.05, 1.90, 11.45, 1.10,
        "Ally brings the convenience of a smart voice assistant into a regular phone call. "
        "Anyone can dial one number and speak naturally in Telugu or English — no app, smart speaker, "
        "or internet required.",
        size=18.5, color=TEXT_DARK, line_spacing=1.36, valign=MSO_ANCHOR.MIDDLE,
    )

    pillars = [
        ("I", "Persistent Memory", "Remembers name, language, and past talks by phone number."),
        ("II", "Alexa-Style Tasks", "Call-back reminders, notes, live weather, and price lookups."),
        ("III", "Modes & Safety", "Daily, Elder, Agri, and Shop modes. Risky queries alert a human."),
    ]
    for idx, (roman, ptitle, pdesc) in enumerate(pillars):
        px = 0.72 + idx * 4.10
        add_text(s3, px, 3.68, 1.0, 0.45, roman + ".", size=26, bold=True, color=TEAL)
        add_text(s3, px, 4.18, 3.60, 0.36, ptitle, size=18, bold=True, color=NAVY)
        add_line(s3, px, 4.62, px + 0.95, 4.62, color=TEAL, width_pt=1.8)
        add_text(s3, px, 4.82, 3.55, 0.85, pdesc, size=13.5, color=TEXT_DARK, line_spacing=1.32)
        if idx < 2:
            add_line(s3, px + 3.84, 3.78, px + 3.84, 5.56, color=BORDER, width_pt=0.8)

    # Bottom clean Navy line
    add_rect(s3, 0.72, 6.08, 11.88, 0.64, fill_color=NAVY)
    add_text(
        s3, 1.00, 6.12, 11.30, 0.56,
        "Demo: Live Android phone via Windows Phone Link (₹0 telecom)   ·   Scale: Ready for Exotel / Cloud SIP",
        size=13, color=WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE,
    )

    # =========================================================================
    # SLIDE 4 — METHODOLOGY & SYSTEM DESIGN (with Tech Stack)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    add_header_footer(s4, "03   /   METHODOLOGY & SYSTEM DESIGN", "Architecture & Technology Stack", "04")

    add_text(s4, 0.72, 1.62, 6.0, 0.26, "4-LAYER ARCHITECTURE", size=9.5, bold=True, color=TEAL)

    layers = [
        ("LAYER 1  ·  CALL ENTRY", "Android Phone  →  Phone Link  →  2 Virtual Cables", NAVY, WHITE, TEAL_LIGHT),
        ("LAYER 2  ·  SPEECH BRIDGE", "Python VAD (16 kHz)  +  Sarvam AI STT / TTS", TEAL, WHITE, RGBColor(0xD2, 0xEE, 0xEA)),
        ("LAYER 3  ·  AI & SAFETY CORE", "FastAPI  →  Safety Guard  →  Gemini / Groq LLM", PANEL, NAVY, TEAL),
        ("LAYER 4  ·  MEMORY & TOOLS", "SQLite  ·  Scheduler  ·  Open-Meteo  ·  React UI", WHITE, NAVY, TEAL),
    ]
    ly = 1.98
    for idx, (tag, main, bg, fg, tcol) in enumerate(layers):
        add_rect(
            s4, 0.72, ly, 6.20, 0.84, fill_color=bg,
            line_color=BORDER if bg in (PANEL, WHITE) else None,
            line_pt=0.9, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.07,
        )
        add_text(s4, 0.98, ly + 0.13, 5.70, 0.22, tag, size=8.5, bold=True, color=tcol)
        add_text(s4, 0.98, ly + 0.37, 5.70, 0.32, main, size=13.2, bold=True, color=fg)
        if idx < 3:
            add_arrow(s4, 3.82, ly + 0.84, 3.82, ly + 1.08, color=TEAL, width_pt=1.5)
        ly += 1.10

    # Right: Clean Tech Stack Table
    add_text(s4, 7.36, 1.62, 5.0, 0.26, "TECH STACK", size=9.5, bold=True, color=TEAL)

    rows_data = [
        ("Layer", "Technology"),
        ("Backend", "Python 3.11 · FastAPI · WebSockets"),
        ("Frontend", "React 18 · Vite · TypeScript · Tailwind"),
        ("Speech", "Sarvam AI (Telugu & English)"),
        ("LLM", "Gemini 2.5 Flash / Groq Llama 3.3"),
        ("Database", "SQLite (Persistent Memory)"),
        ("Live APIs", "Open-Meteo · AGMARKNET"),
        ("Audio", "Phone Link · VB-CABLE · sounddevice"),
        ("Scale Path", "Cloud SIP Adapter (Exotel / Twilio)"),
    ]
    tbl_shape = s4.shapes.add_table(len(rows_data), 2, Inches(7.36), Inches(2.02), Inches(5.24), Inches(4.02))
    tbl = tbl_shape.table
    tbl.columns[0].width = Inches(1.48)
    tbl.columns[1].width = Inches(3.76)

    for r_idx, (c1, c2) in enumerate(rows_data):
        for c_idx, val in enumerate((c1, c2)):
            cell = tbl.cell(r_idx, c_idx)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.12)
            cell.margin_right = Inches(0.08)
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY if r_idx == 0 else (WHITE if r_idx % 2 == 1 else PANEL)
            p = cell.text_frame.paragraphs[0]
            r = p.add_run()
            r.text = val
            r.font.name = FONT
            r.font.size = Pt(11 if r_idx > 0 else 11.5)
            r.font.bold = (r_idx == 0 or c_idx == 0)
            r.font.color.rgb = WHITE if r_idx == 0 else (NAVY if c_idx == 0 else TEXT_DARK)

    # Single clean bottom note
    add_text(
        s4, 0.72, 6.46, 11.88, 0.30,
        "2-Cable Audio: Cable A carries Caller → AI   ·   Cable B carries AI → Caller (zero echo)   ·   Deterministic tools prevent guessing.",
        size=10.5, italic=True, color=TEXT_MUTED, align=PP_ALIGN.CENTER,
    )

    # =========================================================================
    # SLIDE 5 — CLEAN VECTOR FLOWCHART
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    add_header_footer(s5, "04   /   FLOWCHART", "End-to-End Call Flow", "05")

    # Row 1
    b_start = add_rect(s5, 0.65, 1.92, 1.55, 0.76, fill_color=NAVY, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.45)
    add_box_text(b_start, "START\nIncoming Call", size=11, bold=True, color=WHITE)

    b_pl = add_rect(s5, 2.65, 1.92, 1.88, 0.76, fill_color=WHITE, line_color=NAVY, line_pt=1.2, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
    add_box_text(b_pl, "Phone Link\n+ Cable A", size=11, bold=True, color=NAVY)

    d_db = add_rect(s5, 4.98, 1.72, 1.74, 1.16, fill_color=TEAL_TINT, line_color=TEAL, line_pt=1.3, shape_type=MSO_SHAPE.DIAMOND)
    add_box_text(d_db, "Known\nCaller?", size=10.8, bold=True, color=NAVY, margin_lr=0.14)

    b_load = add_rect(s5, 7.26, 1.92, 1.98, 0.76, fill_color=WHITE, line_color=NAVY, line_pt=1.2, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
    add_box_text(b_load, "Load Profile\n& Memory", size=11, bold=True, color=NAVY)

    b_stt = add_rect(s5, 9.75, 1.92, 2.15, 0.76, fill_color=TEAL, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
    add_box_text(b_stt, "STT (te / en)\nAudio → Text", size=11, bold=True, color=WHITE)

    add_arrow(s5, 2.20, 2.30, 2.65, 2.30)
    add_arrow(s5, 4.53, 2.30, 4.98, 2.30)
    add_arrow(s5, 6.72, 2.30, 7.26, 2.30)
    add_text(s5, 6.79, 1.98, 0.42, 0.24, "Yes", size=9.5, bold=True, color=TEAL)
    add_arrow(s5, 9.24, 2.30, 9.75, 2.30)

    # Onboarding branch
    b_onb = add_rect(s5, 4.86, 3.10, 1.98, 0.62, fill_color=PANEL, line_color=BORDER, line_pt=1.0, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
    add_box_text(b_onb, "Voice Onboarding\nName & Mode", size=10, bold=True, color=NAVY)
    add_arrow(s5, 5.85, 2.88, 5.85, 3.10, color=TEAL)
    add_text(s5, 5.95, 2.86, 0.38, 0.22, "No", size=9.5, bold=True, color=TEAL)
    add_line(s5, 6.84, 3.41, 8.25, 3.41, color=NAVY, width_pt=1.2)
    add_arrow(s5, 8.25, 3.41, 8.25, 2.68, color=NAVY, width_pt=1.2)

    # Down to Safety diamond
    add_arrow(s5, 10.825, 2.68, 10.825, 3.74, color=NAVY, width_pt=1.5)

    # Row 2
    d_safe = add_rect(s5, 9.88, 3.74, 1.89, 1.12, fill_color=ROSE_BG, line_color=ROSE_BORDER, line_pt=1.3, shape_type=MSO_SHAPE.DIAMOND)
    add_box_text(d_safe, "Risky\nQuery?", size=10.8, bold=True, color=ROSE_TEXT, margin_lr=0.14)

    b_esc = add_rect(s5, 9.72, 5.34, 2.21, 0.74, fill_color=ROSE_BG, line_color=ROSE_BORDER, line_pt=1.2, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
    add_box_text(b_esc, "Human Alert\nNo Guessing", size=10.5, bold=True, color=ROSE_TEXT)
    add_arrow(s5, 10.825, 4.86, 10.825, 5.34, color=ROSE_BORDER)
    add_text(s5, 10.94, 4.95, 0.42, 0.24, "Yes", size=9.5, bold=True, color=ROSE_BORDER)

    b_llm = add_rect(s5, 7.12, 3.92, 2.15, 0.76, fill_color=NAVY, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
    add_box_text(b_llm, "LLM + Mode\nTool Router", size=11, bold=True, color=WHITE)
    add_arrow(s5, 9.88, 4.30, 9.27, 4.30, color=NAVY)
    add_text(s5, 9.40, 3.99, 0.38, 0.24, "No", size=9.5, bold=True, color=TEAL)

    # 4 Tool pills
    add_rect(s5, 0.65, 3.92, 5.88, 0.76, fill_color=PANEL, line_color=BORDER, line_pt=0.9, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
    tx = 0.80
    for tl in ["Reminders", "Notes / Lists", "Live Weather", "Mandi Info"]:
        tb = add_rect(s5, tx, 4.07, 1.32, 0.46, fill_color=WHITE, line_color=TEAL, line_pt=1.0, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.14)
        add_box_text(tb, tl, size=9.8, bold=True, color=NAVY, margin_lr=0.04)
        tx += 1.42
    add_arrow(s5, 7.12, 4.30, 6.53, 4.30, color=TEAL)

    # Row 3
    b_tts = add_rect(s5, 0.65, 5.34, 2.25, 0.74, fill_color=TEAL, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
    add_box_text(b_tts, "TTS Reply\nCable B → Caller", size=10.5, bold=True, color=WHITE)

    b_end = add_rect(s5, 3.58, 5.34, 2.40, 0.74, fill_color=NAVY, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.40)
    add_box_text(b_end, "End Call\nSave Memory", size=10.5, bold=True, color=WHITE)

    b_sch = add_rect(s5, 6.66, 5.34, 2.40, 0.74, fill_color=TEAL_TINT, line_color=TEAL, line_pt=1.3, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
    set_dashed(b_sch)
    add_box_text(b_sch, "Scheduler\nCall-Back Loop", size=10.5, bold=True, color=NAVY)

    add_arrow(s5, 1.775, 4.68, 1.775, 5.34, color=TEAL)
    add_arrow(s5, 2.90, 5.71, 3.58, 5.71, color=NAVY)
    add_arrow(s5, 5.98, 5.71, 6.66, 5.71, color=TEAL, dashed=True)

    # Single clean dashed return line from Human Alert -> TTS
    add_line(s5, 10.825, 6.08, 10.825, 6.40, color=ROSE_BORDER, width_pt=1.1, dashed=True)
    add_line(s5, 10.825, 6.40, 1.775, 6.40, color=ROSE_BORDER, width_pt=1.1, dashed=True)
    add_arrow(s5, 1.775, 6.40, 1.775, 6.08, color=ROSE_BORDER, width_pt=1.1, dashed=True)
    add_text(s5, 4.5, 6.46, 3.8, 0.24, "Confirm alert to caller", size=9, italic=True, color=ROSE_TEXT, align=PP_ALIGN.CENTER)

    # Minimal legend
    add_text(
        s5, 0.65, 6.72, 12.0, 0.22,
        "Navy = Core/Exit   ·   Teal = Voice I/O   ·   Diamond = Decision   ·   Rose = Escalation   ·   Dashed = Async Loop",
        size=9, color=TEXT_MUTED, align=PP_ALIGN.CENTER,
    )

    # =========================================================================
    # SLIDE 6 — CONCLUSION & ROADMAP (Ultra clean)
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    add_header_footer(s6, "05   /   CONCLUSION", "Practical Today. Scalable Tomorrow.", "06")

    add_text(s6, 0.72, 1.70, 5.0, 0.26, "KEY OUTCOMES", size=9.5, bold=True, color=TEAL)
    add_bullets(
        s6, 0.72, 2.08, 5.70, 1.95,
        [
            ("Working Core:", "FastAPI + SQLite memory + React live console."),
            ("4 Audience Modes:", "Daily, Elder, Agri, and Shop on one engine."),
            ("Verified Safety:", "Live weather, reminders, and human alerts."),
            ("Real-Phone Demo:", "Phone Link bridge — zero KYC needed."),
        ],
        size=13.5, space_after=12,
    )

    add_rect(s6, 6.86, 1.66, 5.74, 2.30, fill_color=PANEL, line_color=BORDER, line_pt=0.8)
    add_rect(s6, 6.86, 1.66, 5.74, 0.06, fill_color=NAVY)
    add_text(s6, 7.18, 1.88, 5.10, 0.26, "COMMERCIAL VIABILITY (B2B2C)", size=9.5, bold=True, color=NAVY)
    add_bullets(
        s6, 7.18, 2.26, 5.10, 1.55,
        [
            ("Elder Care:", "Monthly family subscription."),
            ("Agri & Rural:", "FPO / NGO seasonal packs."),
            ("Cloud Cost:", "~₹2–₹4 per 2-min call (est.)."),
        ],
        size=13.2, space_after=12,
    )

    # Roadmap
    add_text(s6, 0.72, 4.30, 4.0, 0.26, "ROADMAP", size=9.5, bold=True, color=TEAL)
    phases = [
        ("PHASE 1  ·  NOW", "Hackathon Demo", "Phone Link, 4 modes, te/en.", NAVY),
        ("PHASE 2  ·  3 MONTHS", "Cloud Pilot", "Exotel / SIP + more languages.", TEAL),
        ("PHASE 3  ·  SCALE", "Regional Rollout", "District packs + human handoff.", RGBColor(0x36, 0x4E, 0x6B)),
    ]
    rx = 0.72
    for idx, (ptag, ptitle, pdesc, pcol) in enumerate(phases):
        add_rect(s6, rx, 4.64, 3.74, 1.08, fill_color=WHITE, line_color=BORDER, line_pt=0.8)
        add_rect(s6, rx, 4.64, 3.74, 0.06, fill_color=pcol)
        add_text(s6, rx + 0.22, 4.82, 3.30, 0.22, ptag, size=8.5, bold=True, color=pcol)
        add_text(s6, rx + 0.22, 5.06, 3.30, 0.28, ptitle, size=14.5, bold=True, color=NAVY)
        add_text(s6, rx + 0.22, 5.36, 3.30, 0.26, pdesc, size=11, color=TEXT_MUTED)
        if idx < 2:
            add_arrow(s6, rx + 3.74, 5.18, rx + 4.07, 5.18, color=TEAL, width_pt=1.4)
        rx += 4.07

    # Closing banner
    add_rect(s6, 0.72, 6.02, 11.88, 0.80, fill_color=NAVY)
    add_text(s6, 1.02, 6.08, 7.2, 0.68, "“Any phone. Any language. Always there.”", size=17, italic=True, color=WHITE, valign=MSO_ANCHOR.MIDDLE)
    add_text(s6, 8.30, 6.08, 4.0, 0.68, "Thank You  ·  Team TechForage", size=16.5, bold=True, color=TEAL_LIGHT, align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    print(f"Saved clean deck: {output_path} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    build_presentation(Path("d:/48/TechForage_Ally_Clean.pptx"))
