# -*- coding: utf-8 -*-
"""Checking List（PDF）→ 预订行 / 操作表 → 发邮件所需的行。

一个团一个工作簿的四个模板：中餐 / 西餐 / 景点 / hotel。
"""
from __future__ import annotations

import io
import re
from datetime import date, timedelta

MONTHS = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
          "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}

KIND_SHEET = {"酒店": "hotel", "景点": "景点"}

_WESTERN = ("course", "steak", "fish", "chips", "burger", "combo", "cafe lunch",
            "tomahawk", "2 course", "bbq lunch", "lunch & beer")
_ATTRACTION = ("scenic flight", "buffet lunch", "experience", "whale watch",
               "admission", "movie set tour", "farm tour", "self- tour", "self-tour",
               "fishing", "charter", "cruise", "jet boat")


_HOTEL_RE = re.compile(r"^(bbt|bb|dbb)\b", re.I)
_ATTR_SUPPLIERS = ("agrodome", "hobbiton", "hermitage", "opera", "helicopter",
                   "air kaikoura", "wai-o-tapu", "waiotapu")
_WEST_SUPPLIERS = ("speight", "sudima", "coopers", "mcdonald", "aorangi")


def guess_kind(supplier: str, product: str) -> tuple[str, str]:
    """返回 (类型, 工作表)。类型：酒店/景点/餐饮。"""
    sup, p = supplier.lower(), product.lower()

    # 景点（含其自带的午餐/导览）
    if any(k in sup for k in _ATTR_SUPPLIERS):
        if "cafe lunch" in p:
            return "餐饮", "西餐"
        if "buffet dinner" in p:
            return "餐饮", "中餐"
        return "景点", "景点"

    if _HOTEL_RE.match(p) or ("hotel" in sup and "standard" in p) \
            or any(k in p for k in ("bedroom", "apartment", "motel", "homestay")):
        return "酒店", "hotel"

    if any(k in p for k in _ATTRACTION):
        return "景点", "景点"

    if "chinese" not in sup and any(k in sup for k in ("cafe", "bakery", " bar")):
        return "餐饮", "西餐"
    if any(k in p for k in _WESTERN) or any(k in sup for k in _WEST_SUPPLIERS):
        return "餐饮", "西餐"
    return "餐饮", "中餐"


def _lines(words: list[dict], tol: float = 2.0) -> list[list[dict]]:
    """按 y 坐标聚成行；同一行里 y 有 0.5~1px 抖动，不能用整数分桶。"""
    words = sorted(words, key=lambda w: (w["top"], w["x0"]))
    lines, cur, cur_top = [], [], None
    for w in words:
        if cur_top is not None and abs(w["top"] - cur_top) > tol:
            lines.append(cur)
            cur, cur_top = [], None
        cur.append(w)
        if cur_top is None:
            cur_top = w["top"]
    if cur:
        lines.append(cur)
    return [sorted(l, key=lambda x: x["x0"]) for l in lines]


def _cols(words: list[dict]) -> dict[str, str]:
    """按 x 坐标把一行词分组。返回 time/nites/supplier/product/phone/st/kk。"""
    out = {k: [] for k in ("time", "nites", "supplier", "product", "phone", "st", "kk")}
    for w in words:
        x = w["x0"]
        if x < 110:
            out["time"].append(w["text"])
        elif x < 138:
            out["nites"].append(w["text"])
        elif x < 352:
            out["supplier"].append(w["text"])
        elif x < 470:
            out["product"].append(w["text"])
        elif x < 550:
            out["phone"].append(w["text"])
        elif x < 566:
            out["st"].append(w["text"])
        else:
            out["kk"].append(w["text"])
    return {k: re.sub(r"\s+", " ", " ".join(v)).strip() for k, v in out.items()}


def _meta_from_words(words: list[dict], meta: dict) -> None:
    for ws in _lines(words):
        text = " ".join(w["text"] for w in ws)
        if "Booking" in text and "Ref" in text:
            m = re.search(r"Ref:\s*([A-Za-z0-9][A-Za-z0-9_-]*)\((\d+)\)", text)
            if m:
                meta["tour_code"] = m.group(1)
                meta["booking_ref"] = f"{m.group(1)}({m.group(2)})"
        elif text.startswith("Agent:"):
            meta["agent"] = text.split(":", 1)[1].strip()
        elif "Pax" in text and "No:" in text and "ADT" in text:
            for key in ("ADT", "CHD", "INF"):
                m = re.search(r"(\d+)\s*" + key, text)
                if m:
                    meta["pax"][key] = int(m.group(1))
            m = re.search(r"(\d+)\s*T/L", text)
            if m:
                meta["pax"]["TL"] = int(m.group(1))
            m = re.search(r"(\d+)\s*L/G", text)
            if m:
                meta["pax"]["LG"] = int(m.group(1))
            m = re.search(r"(\d+)\s*CHD\s*\(\s*Wz\s*Bed\s*\)", text, re.I)
            meta["pax"]["CHD_WZ"] = int(m.group(1)) if m else 0
            m = re.search(r"(\d+)\s*CHD\s*\(\s*No\s*Bed\s*\)", text, re.I)
            meta["pax"]["CHD_NO"] = int(m.group(1)) if m else 0
            meta["pax"]["CHD"] = meta["pax"]["CHD_WZ"] + meta["pax"]["CHD_NO"]
        elif "Room" in text and "No:" in text:
            for key in ("SGL", "TWN", "DBL", "TRP", "Quad", "Suite"):
                m = re.search(r"(\d+)\s*" + key, text)
                if m:
                    meta["rooms"][key] = int(m.group(1))
        elif text.startswith("Tour Leader:"):
            rest = text.split(":", 1)[1].strip()
            m = re.match(r"([^\d]+?)\s*(\d[\d\s-]{6,})", rest)
            meta["leader"] = (m.group(1).strip() if m else rest)
        elif text.startswith("Guide:"):
            meta["guide"] = text.split(":", 1)[1].strip()


def _cell(c) -> str:
    return re.sub(r"\s+", " ", str(c or "")).strip()


def _row_from_cells(cells: dict, current_date: str, meta: dict) -> dict | None:
    if not current_date:
        return None
    supplier, product = cells.get("supplier", ""), cells.get("product", "")
    if not supplier:
        return None
    kind, sheet = guess_kind(supplier, product)
    nites = 1
    try:
        if cells.get("nites"):
            nites = int(float(cells["nites"]))
    except ValueError:
        nites = 1
    return {
        "日期": current_date, "时间": cells.get("time", ""), "Nites": nites,
        "供应商": supplier, "项目": product, "电话": cells.get("phone", ""),
        "类型": kind, "工作表": sheet,
        "ADT": meta["pax"]["ADT"],
        "CHD": meta["pax"].get("CHD", 0),
        "CHD_WZ": meta["pax"].get("CHD_WZ", 0),
        "CHD_NO": meta["pax"].get("CHD_NO", 0),
        "TL": (meta["pax"]["TL"] + meta["pax"]["LG"]) if kind == "餐饮"
              else (meta["pax"]["TL"] if kind == "景点" else 0),
        "GUIDE": 0, "房型": "", "确认号": cells.get("kk", ""),
        "状态": cells.get("st", ""), "备注": "",
    }


def _rows_from_table(table: list[list], meta: dict, current_date: str) -> tuple[list[dict], str]:
    """pdfplumber 的 table 已按列解析好，多行单元格也合并了，优先用它。"""
    header = [_cell(h).lower() for h in table[0]]

    def idx(*names):
        for n in names:
            if n in header:
                return header.index(n)
        return None

    i_time, i_nites = idx("date/time", "time"), idx("nites")
    i_sup, i_prod = idx("supplier name", "supplier"), idx("product")
    i_phone, i_st, i_kk = idx("phone"), idx("st"), idx("kk")
    if i_time is None or i_sup is None:
        return [], current_date

    rows = []
    for r in table[1:]:
        c0 = _cell(r[i_time]) if i_time < len(r) else ""
        m = re.match(r"^(Mon|Tue|Tues|Wed|Thu|Thur|Thurs|Fri|Sat|Sun),\s+(\d{1,2})\s+([A-Z]{3})\s+(\d{4})", c0)
        if m:
            try:
                current_date = date(int(m.group(4)), MONTHS[m.group(3)], int(m.group(2))).isoformat()
            except Exception:
                pass
            continue
        tm = re.match(r"^(\d{1,2}):(\d{2})", c0)
        if not tm:
            continue

        def get(i):
            if i is None or i >= len(r):
                return ""
            return _cell(r[i])

        row = _row_from_cells({
            "time": f"{int(tm.group(1)):02d}:{tm.group(2)}",
            "nites": get(i_nites), "supplier": get(i_sup), "product": get(i_prod),
            "phone": get(i_phone), "st": get(i_st), "kk": get(i_kk),
        }, current_date, meta)
        if row:
            rows.append(row)
    return rows, current_date


def _rows_from_words(words: list[dict], meta: dict, current_date: str) -> tuple[list[dict], str]:
    """没有表格结构时的兜底（旧版 Checking List 布局）。"""
    rows = []
    for ws in _lines(words):
        text = " ".join(w["text"] for w in ws)
        m = re.match(r"^(Mon|Tue|Tues|Wed|Thu|Thur|Thurs|Fri|Sat|Sun),\s+(\d{1,2})\s+([A-Z]{3})\s+(\d{4})", text)
        if m:
            try:
                current_date = date(int(m.group(4)), MONTHS[m.group(3)], int(m.group(2))).isoformat()
            except Exception:
                pass
            continue
        tm = re.match(r"^(\d{1,2}):(\d{2})\s+\d*\s*(.*)$", text)
        if not (tm and current_date):
            continue
        c = _cols(ws)
        row = _row_from_cells({
            "time": f"{int(tm.group(1)):02d}:{tm.group(2)}",
            "nites": c["nites"], "supplier": c["supplier"], "product": c["product"],
            "phone": c["phone"], "st": c["st"], "kk": c["kk"],
        }, current_date, meta)
        if row:
            rows.append(row)
    return rows, current_date


def parse_pdf(data: bytes) -> tuple[dict, list[dict]]:
    """解析 Checking List PDF，返回 (meta, rows)。

    优先用 pdfplumber.extract_tables（多行单元格能合并），取不到表格再退回按坐标取词。
    """
    import pdfplumber

    meta = {"tour_code": "", "booking_ref": "", "agent": "", "leader": "",
            "guide": "", "pax": {"ADT": 0, "CHD": 0, "CHD_WZ": 0, "CHD_NO": 0,
                                "INF": 0, "TL": 0, "LG": 0},
            "rooms": {"SGL": 0, "TWN": 0, "DBL": 0, "TRP": 0, "Quad": 0, "Suite": 0}}
    rows: list[dict] = []
    current_date = ""

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            words = page.extract_words()
            _meta_from_words(words, meta)

            tables = page.extract_tables()
            handled = False
            for t in tables or []:
                if not t or not t[0]:
                    continue
                head = " ".join(_cell(h).lower() for h in t[0])
                if "supplier" not in head and "date/time" not in head:
                    continue
                got, current_date = _rows_from_table(t, meta, current_date)
                rows.extend(got)
                handled = True
            if not handled:
                got, current_date = _rows_from_words(words, meta, current_date)
                rows.extend(got)

            # 纯文字行里也可能有日期（表格没识别到的分页）
            if not rows:
                for ws in _lines(words):
                    txt = " ".join(w["text"] for w in ws)
                    m = re.match(r"^(Mon|Tue|Tues|Wed|Thu|Thur|Thurs|Fri|Sat|Sun),\s+(\d{1,2})\s+([A-Z]{3})\s+(\d{4})", txt)
                    if m:
                        try:
                            current_date = date(int(m.group(4)), MONTHS[m.group(3)], int(m.group(2))).isoformat()
                        except Exception:
                            pass
    return meta, rows


def _rooms_text(rooms: dict) -> str:
    parts = [f"{v} {k}" for k, v in rooms.items() if v]
    return " + ".join(parts)


def pax_text(r: dict) -> str:
    parts = []
    if r.get("ADT"):
        parts.append(f"{r['ADT']} ADT")
    if r.get("CHD"):
        parts.append(f"{r['CHD']} CHD")
    if r.get("TL"):
        parts.append(f"{r['TL']} TL")
    if r.get("GUIDE"):
        parts.append(f"{r['GUIDE']} GUIDE")
    return " + ".join(parts)


def expand_rows(rows: list[dict], meta: dict) -> list[dict]:
    """酒店按 Nites 展开成每晚一行，房型取自表头的 Room No。"""
    rooms = _rooms_text(meta.get("rooms", {}))
    out = []
    for r in rows:
        if r["类型"] == "酒店" and r.get("Nites", 1) > 1:
            d0 = date.fromisoformat(r["日期"])
            for i in range(r["Nites"]):
                rr = dict(r)
                rr["日期"] = (d0 + timedelta(days=i)).isoformat()
                rr["房型"] = rooms
                out.append(rr)
        else:
            rr = dict(r)
            if r["类型"] == "酒店":
                rr["房型"] = rooms
            out.append(rr)
    return out


def to_workbook(meta: dict, rows: list[dict]) -> bytes:
    """生成操作表格式的 xlsx：操作表 + 中餐/西餐/景点/hotel 四个模板页。"""
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "操作表"
    bold = Font(bold=True)

    ws["A1"] = meta.get("tour_code", "")
    ws["A2"] = "Number of Pax"
    ws["B2"] = f"{meta['pax'].get('ADT', 0)}ADT+{meta['pax'].get('TL', 0)}TL"
    ws["A4"] = "Tour Leader"
    ws["B4"] = meta.get("leader", "")
    ws["A5"] = "Flight:"

    def block(title: str, head: list[str], body: list[list]):
        r = ws.max_row + 2
        ws.cell(row=r, column=1, value=title).font = bold
        for j, h in enumerate(head, start=1):
            ws.cell(row=r + 1, column=j, value=h).font = bold
        for i, row in enumerate(body, start=1):
            for j, v in enumerate(row, start=1):
                ws.cell(row=r + 1 + i, column=j, value=v)
        ws.column_dimensions["D"].width = 34
        ws.column_dimensions["E"].width = 30

    first_date = min((r["日期"] for r in rows if r.get("日期")), default="")

    def day_no(d: str) -> int:
        try:
            return (date.fromisoformat(d) - date.fromisoformat(first_date)).days + 1
        except Exception:
            return ""

    hotels = [r for r in rows if r["类型"] == "酒店"]
    attrs = [r for r in rows if r["类型"] == "景点"]
    meals = [r for r in rows if r["类型"] == "餐饮"]

    block("Hotel", ["Day", "Date", "Route", "Hotel", "No. of Room", "Product", "Reference", "Note"],
          [[day_no(r["日期"]), r["日期"], "", r["供应商"], r["房型"], r["项目"], r["确认号"], r["备注"]]
           for r in hotels])
    block("Attractions", ["ID", "Date", "Route", "Attraction", "Product", "No. of Pax", "Time", "Reference", "Note"],
          [[i, r["日期"], "", r["供应商"], r["项目"], pax_text(r), r["时间"], r["确认号"], r["备注"]]
           for i, r in enumerate(attrs, start=1)])
    block("Meals", ["Date", "Route", "Restaurant", "Product", "Time", "No. of Pax", "Confirm Date"],
          [[r["日期"], "", r["供应商"], r["项目"], r["时间"], pax_text(r), ""] for r in meals])

    # 四个模板页
    for name in ("中餐", "西餐", "景点", "hotel"):
        tab = wb.create_sheet(name)
        sub = [r for r in rows if r["工作表"] == name]
        if name in ("中餐", "西餐"):
            head = ["Date", "Route", "Restaurant", "Product", "Time", "No. of Pax"]
            tab.append(head)
            for r in sub:
                tab.append([r["日期"], "", r["供应商"], r["项目"], r["时间"], pax_text(r)])
        elif name == "景点":
            head = ["ID", "Date", "Route", "Attraction", "Product", "No. of Pax", "Time", "Reference"]
            tab.append(head)
            for i, r in enumerate(sub, start=1):
                tab.append([i, r["日期"], "", r["供应商"], r["项目"], pax_text(r), r["时间"], r["确认号"]])
        else:
            head = ["Date", "Route", "Hotel", "No. of Room", "Product", "Reference"]
            tab.append(head)
            for r in sub:
                tab.append([r["日期"], "", r["供应商"], r["房型"], r["项目"], r["确认号"]])
        for cell in tab[1]:
            cell.font = bold
        tab.column_dimensions["C"].width = 34

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
