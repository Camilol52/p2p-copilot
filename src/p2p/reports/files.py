"""Turns a built report into a PDF to hand to a manager, or an Excel workbook to keep working with the numbers."""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties
from reportlab.graphics.shapes import Drawing, Line, Path, Rect, String
from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from p2p.reports.build import fmt, number

BLUE, INK, GREY, LIGHT, LINE = (HexColor(c) for c in ("#257de0", "#14161b", "#646a78", "#f3f5f9", "#dfe3ea"))
GOOD, BAD = HexColor("#0b7a24"), HexColor("#c02b2c")
W = A4[0] - 36 * mm


def _style(name, size, color=INK, bold=False, lead=1.3, **k) -> ParagraphStyle:
    return ParagraphStyle(name, fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size, leading=size * lead, textColor=color, **k)


H1, H2 = _style("h1", 22, bold=True, lead=1.15), _style("h2", 11.5, bold=True)
BODY, SMALL, CELL = _style("b", 10.5, lead=1.45), _style("s", 8, GREY, lead=1.4), _style("c", 8, lead=1.25)
CELL_R, HEAD, HEAD_R = _style("cr", 8, lead=1.25, alignment=TA_RIGHT), _style("h", 7.5, GREY, bold=True), _style("hr", 7.5, GREY, bold=True, alignment=TA_RIGHT)
BOLD, BOLD_R = _style("bo", 8, bold=True, lead=1.25), _style("br", 8, bold=True, lead=1.25, alignment=TA_RIGHT)


def _p(text, style) -> Paragraph:
    """Every value is escaped: supplier and product names come from outside and must never be read as markup."""
    return Paragraph(escape(str(text)), style)


def _nice(v: float) -> float:
    if v <= 0:
        return 1.0
    p = 10 ** (len(str(int(v))) - 1) if v >= 1 else 0.1
    return next(m * p for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 20) if m * p >= v)


def _axis(v: float, unit: str, lang: str) -> str:
    if unit == "pct":
        return fmt(v, "pct", lang).replace(",0", "").replace(".0", "")
    if abs(v) >= 1e6:
        return number(v / 1e6, lang, 1) + " M"
    if abs(v) >= 1e3:
        return number(v / 1e3, lang, 1 if v % 1000 else 0) + (" mil" if lang == "es" else "K")
    return number(v, lang)


def _area(chart: dict, lang: str, short: bool = False) -> Drawing:
    data, h = chart["data"], (38 if short else 56) * mm
    d = Drawing(W, h)
    left, right, base, top = 16 * mm, 5 * mm, 8 * mm, 5 * mm
    hi, lo = max(x["value"] for x in data), min(min(x["value"] for x in data), 0)
    hi = _nice(hi) if hi > 0 else 0
    lo = -_nice(-lo) if lo < 0 else 0
    y = lambda v: base + (h - base - top) * (v - lo) / ((hi - lo) or 1)  # noqa: E731
    x = lambda i: left + (W - left - right) * (i / (len(data) - 1) if len(data) > 1 else 0.5)  # noqa: E731
    for tick in sorted({lo, 0.0, hi / 2, hi}):
        d.add(Line(left, y(tick), W - right, y(tick), strokeColor=LINE, strokeWidth=0.5))
        d.add(String(left - 5, y(tick) - 2.5, _axis(tick, chart["unit"], lang), fontSize=7, fillColor=GREY, textAnchor="end"))
    if len(data) > 1:
        fill, line = Path(fillColor=HexColor("#d9e8fa"), strokeColor=None), Path(fillColor=None, strokeColor=BLUE, strokeWidth=1.8)
        fill.moveTo(x(0), y(0))
        for i, p in enumerate(data):
            fill.lineTo(x(i), y(p["value"]))
            (line.lineTo if i else line.moveTo)(x(i), y(p["value"]))
        fill.lineTo(x(len(data) - 1), y(0))
        fill.closePath()
        d.add(fill)
        d.add(line)
    for i, p in enumerate(data):
        if len(data) <= 16:
            d.add(Rect(x(i) - 1.8, y(p["value"]) - 1.8, 3.6, 3.6, rx=1.8, ry=1.8, fillColor=BLUE, strokeColor=white, strokeWidth=0.6))
    step = -(-len(data) // 13)
    for i, p in enumerate(data):
        if i % step == 0:
            d.add(String(x(i), 2, p["label"], fontSize=7, fillColor=GREY, textAnchor="middle"))
    best = max(range(len(data)), key=lambda i: data[i]["value"])
    label = fmt(data[best]["value"], chart["unit"], lang)
    half = stringWidth(label, "Helvetica-Bold", 7.5) / 2
    lx, ly = min(max(x(best), left + half), W - half), min(y(data[best]["value"]) + 5, h - 7)
    d.add(Rect(lx - half - 2, ly - 2, 2 * half + 4, 9.5, fillColor=white, strokeColor=None))
    d.add(String(lx, ly, label, fontName="Helvetica-Bold", fontSize=7.5, fillColor=INK, textAnchor="middle"))
    return d


def _bars(chart: dict, lang: str, short: bool = False) -> Drawing:
    data = chart["data"][:12]
    row, label_w = (5.4 if short else 6.4) * mm, 55 * mm
    h = row * len(data) + 2
    d, hi = Drawing(W, h), max([x["value"] for x in data] + [0]) or 1
    for i, p in enumerate(data):
        y = h - row * (i + 1) + 2
        name = p["label"]
        while stringWidth(name, "Helvetica", 8) > label_w - 8:
            name = name[:-2].rstrip() + "…" if not name.endswith("…") else name[:-2].rstrip() + "…"
        d.add(String(0, y + 3, name, fontSize=8, fillColor=INK))
        w = max(1.5, (W - label_w - 28 * mm) * max(p["value"], 0) / hi)
        d.add(Rect(label_w, y, w, row * 0.6, rx=2, ry=2, fillColor=BLUE, strokeColor=None))
        d.add(String(label_w + w + 5, y + 3, fmt(p["value"], chart["unit"], lang), fontName="Helvetica-Bold", fontSize=8, fillColor=INK))
    return d


def to_pdf(r: dict, company: str = "", author: str = "") -> bytes:
    lang = r["lang"]
    _ = lambda en, es: es if lang == "es" else en  # noqa: E731
    out = io.BytesIO()
    sub = " · ".join([r["period"], *r["filters"]])

    def page(c, doc):
        c.saveState()
        c.setFont("Helvetica", 7.5)
        c.setFillColor(GREY)
        c.drawString(18 * mm, 10 * mm, _("Made with Riaño Intelligence. Figures computed from the company's records.", "Hecho con Riaño Intelligence. Cifras calculadas sobre los registros de la empresa."))
        c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{_('Page', 'Página')} {doc.page}")
        c.setFillColor(BLUE)
        c.rect(0, A4[1] - 3 * mm, A4[0], 3 * mm, stroke=0, fill=1)
        c.restoreState()

    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=18 * mm - 6, rightMargin=18 * mm - 6, topMargin=12 * mm, bottomMargin=15 * mm,  # 6 pt: the frame's own padding
                            title=f"{r['title']} · {sub}", author=author or "Riaño Intelligence", lang=lang)
    brief = r["kind"] == "executive"  # this one must fit on a single page
    flow = []
    if company:
        flow += [_p(company, _style("co", 9, BLUE, bold=True)), Spacer(1, 2)]
    flow += [_p(r["title"], H1), Spacer(1, 3), _p(sub, _style("sub", 10, GREY))]
    if author:
        flow.append(_p(_("Prepared by ", "Preparado por ") + author, _style("by", 8.5, GREY)))
    flow += [Spacer(1, 10), Table([[_p(r["headline"], BODY)]], colWidths=[W], style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), HexColor("#eaf3fd")), ("ROUNDEDCORNERS", [7] * 4), ("LEFTPADDING", (0, 0), (-1, -1), 11), ("RIGHTPADDING", (0, 0), (-1, -1), 11),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 9)]))]

    # KPI cards, three or four per row
    per = 3 if len(r["kpis"]) in (3, 5, 6) else 4
    gap = 6
    cw = (W - gap * (per - 1)) / per
    for k in range(0, len(r["kpis"]), per):
        cells, style = [], [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]
        for q in r["kpis"][k:k + per]:
            body = [[_p(q["label"], SMALL)], [_p(q["text"], _style("v", 14 if per == 3 else 12.5, bold=True))]]
            if q["delta"]:
                body.append([_p(q["delta"]["text"] + _(" vs last year", " vs. año anterior"), _style("d", 7.5, GOOD if q["delta"]["good"] else BAD, bold=True))])
            cells += [Table(body, colWidths=[cw], style=TableStyle([("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("ROUNDEDCORNERS", [7] * 4), ("LEFTPADDING", (0, 0), (-1, -1), 9),
                                                                     ("TOPPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, 0), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                                                                     ("BOTTOMPADDING", (0, -1), (-1, -1), 8)])), ""]
        cells = cells[:-1]
        flow += [Spacer(1, 6), Table([cells], colWidths=[cw if j % 2 == 0 else gap for j in range(len(cells))], hAlign="LEFT", style=TableStyle(style))]

    for c in r["charts"]:
        flow.append(KeepTogether([Spacer(1, 8 if brief else 12), _p(c["title"], H2), Spacer(1, 6), (_area if c["type"] == "area" else _bars)(c, lang, brief)]))

    for t in r["tables"]:
        num = [c["kind"] != "text" for c in t["columns"]]
        # every column gets what its longest word or number needs; what is left goes to the widest texts
        need = [max([stringWidth(w, "Helvetica-Bold", 7.6) for w in c["label"].split()] + [0 if not num[j] else stringWidth(x[j], "Helvetica-Bold", 8) for x in t["text"] + ([t["total_text"]] if t["total_text"] else [])]) + 11
                for j, c in enumerate(t["columns"])]
        want = [min(max([stringWidth(c["label"], "Helvetica-Bold", 7.6)] + [stringWidth(x[j], "Helvetica", 8) for x in t["text"]]), 190) + 11 for j, c in enumerate(t["columns"])]
        want = [max(a, b) for a, b in zip(need, want)]
        if sum(want) <= W:
            widths = [w + (W - sum(want)) * w / sum(want) for w in want]
        else:
            give = (sum(want) - W) / max(sum(a - b for a, b in zip(want, need)), 1)
            widths = [a - (a - b) * give for a, b in zip(want, need)]
        rows = [[_p(c["label"], HEAD_R if num[j] else HEAD) for j, c in enumerate(t["columns"])]]
        rows += [[_p(v, CELL_R if num[j] else CELL) for j, v in enumerate(x)] for x in t["text"]]
        if t["total_text"]:
            rows.append([_p(v, BOLD_R if num[j] else BOLD) for j, v in enumerate(t["total_text"])])
        tb = Table(rows, colWidths=widths, repeatRows=1, style=TableStyle([
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("LINEBELOW", (0, 0), (-1, 0), 0.8, GREY), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 1.6 if brief else 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4 if brief else 3.8), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]))
        title = [Spacer(1, 10 if brief else 14), _p(t["title"], H2), Spacer(1, 4)]
        # a short table stays in one piece; a long one may break, repeating its header
        flow += [KeepTogether([*title, tb])] if len(rows) <= 22 else [*title, tb]
    if r["notes"]:
        flow.append(KeepTogether([Spacer(1, 8 if brief else 14), _p(_("How to read it", "Cómo leerlo"), _style("n", 8.5, GREY, bold=True)), Spacer(1, 2), *[_p("• " + n, SMALL) for n in r["notes"]]]))
    doc.build(flow, onFirstPage=page, onLaterPages=page)
    return out.getvalue()


# ---------------------------------------------------------------- Excel
_NUM = {"usd": "#,##0.00", "int": "#,##0", "pct": "0.0%", "text": "General"}


def _put(ws, row: int, col: int, v, kind: str = "text", **font):
    c = ws.cell(row, col)
    c.value = v
    if isinstance(v, str):
        c.data_type = "s"  # a name that starts with "=" stays text and can never run as a formula
    c.number_format = _NUM[kind]
    if font:
        c.font = Font(**font)
    return c


def _sheet_name(wb: Workbook, title: str) -> str:
    base = "".join(ch for ch in title if ch not in r"[]:*?/\\")[:28].strip()
    name, n = base, 2
    while name in wb.sheetnames:
        name, n = f"{base[:25]} {n}", n + 1
    return name


def to_xlsx(r: dict, company: str = "", author: str = "") -> bytes:
    es = r["lang"] == "es"
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen" if es else "Summary"
    ws.sheet_view.showGridLines = False
    _put(ws, 1, 1, r["title"], size=18, bold=True)
    _put(ws, 2, 1, " · ".join(x for x in [company, r["period"], *r["filters"]] if x), color="646A78")
    if author:
        _put(ws, 3, 1, ("Preparado por " if es else "Prepared by ") + author, color="646A78")
    _put(ws, 5, 1, r["headline"]).alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A5:C5")
    ws.row_dimensions[5].height = 62
    head = PatternFill("solid", fgColor="E8F1FC")
    for j, h in enumerate(["Indicador", "Valor", "Frente al año anterior"] if es else ["Measure", "Value", "Vs. last year"], 1):
        _put(ws, 7, j, h, bold=True).fill = head
    for n, q in enumerate(r["kpis"], 8):
        _put(ws, n, 1, q["label"] + (f" ({r['currency']})" if q["kind"] == "usd" else ""))
        _put(ws, n, 2, q["value"], q["kind"], bold=True).alignment = Alignment(horizontal="right")
        _put(ws, n, 3, q["delta"]["text"] if q["delta"] else "").alignment = Alignment(horizontal="right")
    n = 10 + len(r["kpis"])
    for note in r["notes"]:
        _put(ws, n, 1, note, color="646A78", size=9).alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=n, start_column=1, end_row=n, end_column=3)
        ws.row_dimensions[n].height = 38
        n += 1
    for col, w in zip("ABC", (40, 22, 26)):
        ws.column_dimensions[col].width = w

    for c in r["charts"]:
        s = wb.create_sheet(_sheet_name(wb, c["title"].replace(f" ({r['currency']})", "")))
        _put(s, 1, 1, ("Periodo" if es else "Period") if c["type"] == "area" else ("Nombre" if es else "Name"), bold=True).fill = head
        _put(s, 1, 2, r["currency"] if c["unit"] == "usd" else "%", bold=True).fill = head
        for k, p in enumerate(c["data"], 2):
            _put(s, k, 1, p["label"])
            _put(s, k, 2, p["value"], c["unit"])
        last = len(c["data"]) + 1
        ch = LineChart() if c["type"] == "area" else BarChart()
        if c["type"] == "bar":
            ch.type, ch.gapWidth = "bar", 60
            ch.x_axis.scaling.orientation = "maxMin"
        ch.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="DFE3EA"))
        ch.title, ch.legend, ch.height, ch.width = c["title"], None, max(8, 0.75 * last if c["type"] == "bar" else 8), 20
        ch.add_data(Reference(s, min_col=2, min_row=1, max_row=last), titles_from_data=True)
        ch.set_categories(Reference(s, min_col=1, min_row=2, max_row=last))
        ch.title.overlay = False
        ch.x_axis.delete = ch.y_axis.delete = False
        ch.y_axis.number_format = "#,##0" if c["unit"] == "usd" else "0%"
        g = ch.series[0].graphicalProperties
        if c["type"] == "area":
            g.line.solidFill, g.line.width, ch.series[0].smooth = "257DE0", 28000, False
        else:
            g.solidFill = "257DE0"
        s.add_chart(ch, "D2")
        s.column_dimensions["A"].width, s.column_dimensions["B"].width = 36, 16

    for t in r["tables"]:
        s = wb.create_sheet(_sheet_name(wb, t["title"]))
        for j, c in enumerate(t["columns"], 1):
            h = _put(s, 1, j, c["label"] + (f" ({r['currency']})" if c["kind"] == "usd" else ""), bold=True)
            h.fill, h.alignment = head, Alignment(horizontal="left" if c["kind"] == "text" else "right")
            longest = max([len(c["label"]) + 6] + [len(x[j - 1]) + 2 for x in t["text"]])
            s.column_dimensions[get_column_letter(j)].width = min(longest, 46)
        for i, row in enumerate(t["rows"], 2):
            for j, v in enumerate(row, 1):
                _put(s, i, j, v, t["columns"][j - 1]["kind"])
        s.auto_filter.ref = f"A1:{get_column_letter(len(t['columns']))}{len(t['rows']) + 1}"
        if t["total"]:
            for j, v in enumerate(t["total"], 1):
                _put(s, len(t["rows"]) + 2, j, v, t["columns"][j - 1]["kind"], bold=True)
        s.freeze_panes = "A2"
    for s in wb:  # prints well without touching anything: one page wide
        s.page_setup.orientation = "landscape"
        s.page_setup.fitToWidth, s.page_setup.fitToHeight = 1, 0
        s.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
