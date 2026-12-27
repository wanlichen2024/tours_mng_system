# -*- coding: utf-8 -*-
"""Google Sheet 读写：一个团一个工作簿，四个工作表（中餐/西餐/景点/hotel）。

- 读取：把四个工作表里的预订行统一成台账行（保留原始行号用于写回）
- 写回：只在各工作表末尾追加 6 列状态，按行号写回，不动模板列
"""
from __future__ import annotations

import re
from datetime import datetime

TABS = ["中餐", "西餐", "景点", "hotel"]

_URL_RE = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{20,}$")


def normalize_url(u: str) -> str | None:
    """接受完整链接或纯 ID，返回标准链接；格式不对返回 None。"""
    u = (u or "").strip()
    m = _URL_RE.search(u)
    if m:
        return f"https://docs.google.com/spreadsheets/d/{m.group(1)}/edit"
    if _ID_RE.match(u):
        return f"https://docs.google.com/spreadsheets/d/{u}/edit"
    return None
TAB_TYPE = {"中餐": "餐饮", "西餐": "餐饮", "景点": "景点", "hotel": "酒店"}

# (工作表列名, 台账字段名, 写回值来源键)
STATUS_COLS = [
    ("状态", "状态", "status"),
    ("发出日", "发出日", "sent"),
    ("催复日", "催复日", "followup"),
    ("确认日", "确认日", "confirmed"),
    ("金额", "金额", "amount"),
    ("备注", "备注", "note"),
]

SKIP_SUPPLIERS = {"酒店", "自理"}

_COL_ALIASES = {
    "date": "date", "route": "route",
    "restaurant": "supplier", "attraction": "supplier", "hotel": "supplier",
    "product": "product", "time": "time",
    "no. of pax": "pax", "no of pax": "pax", "pax": "pax",
    "no. of room": "rooms", "no of room": "rooms", "rooms": "rooms",
    "reference": "ref", "ref": "ref",
}


def _norm(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def _norm_date(s: str) -> str:
    s = _norm(s)
    if not s:
        return ""
    part = s.split(" ")[0]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y",
                "%d/%m/%y", "%d %b %Y", "%d-%b-%Y", "%b %d %Y"):
        try:
            return datetime.strptime(part, fmt).date().isoformat()
        except ValueError:
            continue
    return s


def _col_letter(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _a1(row: int, col: int) -> str:
    return f"{_col_letter(col)}{row}"


def _header_map(header: list[str]) -> dict[str, int]:
    m: dict[str, int] = {}
    for i, h in enumerate(header):
        k = _norm(h).lower()
        if k in _COL_ALIASES:
            m.setdefault(_COL_ALIASES[k], i)
    for name, field, _ in STATUS_COLS:
        if name in header:
            m[field] = header.index(name)
    return m


def _cell(row: list[str], idx: int | None) -> str:
    if idx is None or idx >= len(row):
        return ""
    return _norm(row[idx])


def read_all(client, url: str) -> tuple[list[dict], dict]:
    """读取工作簿中四个工作表，返回台账行和元信息。"""
    wb = client.open_by_url(url)
    by_name = {ws.title.strip().lower(): ws for ws in wb.worksheets()}

    rows: list[dict] = []
    missing: list[str] = []
    for tab in TABS:
        ws = by_name.get(tab.lower())
        if ws is None:
            missing.append(tab)
            continue
        values = ws.get_all_values()
        if not values:
            continue
        header = [_norm(h) for h in values[0]]
        cmap = _header_map(header)

        for i, raw in enumerate(values[1:], start=2):
            date_val = _norm_date(_cell(raw, cmap.get("date")))
            supplier = _cell(raw, cmap.get("supplier"))
            if not date_val or not supplier or supplier in SKIP_SUPPLIERS:
                continue

            pax_text = _cell(raw, cmap.get("pax"))
            from .models import parse_pax
            pax = parse_pax(pax_text)

            row = {
                "tab": tab, "row": i, "序号": len(rows) + 1, "类型": TAB_TYPE[tab],
                "日期": date_val, "供应商": supplier,
                "项目": _cell(raw, cmap.get("product")),
                "时间": _cell(raw, cmap.get("time")),
                "ADT": pax.get("ADT", 0), "TL": pax.get("TL", 0),
                "GUIDE": pax.get("GUIDE", 0),
                "房间": _cell(raw, cmap.get("rooms")),
                "确认号": _cell(raw, cmap.get("ref")),
                "状态": _cell(raw, cmap.get("状态")),
                "发出日": _cell(raw, cmap.get("发出日")),
                "催复日": _cell(raw, cmap.get("催复日")),
                "确认日": _cell(raw, cmap.get("确认日")),
                "金额": _cell(raw, cmap.get("金额")),
                "备注": _cell(raw, cmap.get("备注")),
                "选中": False,
            }
            if not row["状态"]:
                row["状态"] = "已确认" if row["确认号"] else "待确认"
            rows.append(row)

    # 团号：优先读「操作表」A1，否则取工作簿标题第一个词
    tour_code = ""
    if "操作表" in by_name:
        try:
            tour_code = _norm(by_name["操作表"].acell("A1").value)
        except Exception:
            tour_code = ""
    if not tour_code:
        tour_code = _norm(wb.title).split(" ")[0] if wb.title else ""

    meta = {"tour_code": tour_code, "title": getattr(wb, "title", ""),
            "url": url, "rows": len(rows), "missing": missing}
    return rows, meta


def save_changes(client, url: str, changes: list[dict]) -> int:
    """把状态列写回 Google Sheet。changes 为台账行（含 tab/row）。"""
    if not changes:
        return 0

    wb = client.open_by_url(url)
    by_name = {ws.title.strip().lower(): ws for ws in wb.worksheets()}
    grouped: dict[str, list[dict]] = {}
    for r in changes:
        grouped.setdefault(r["tab"], []).append(r)

    written = 0
    for tab, items in grouped.items():
        ws = by_name.get(tab.lower())
        if ws is None:
            continue
        header = [_norm(h) for h in ws.row_values(1)]
        col: dict[str, int] = {}
        for name, field, key in STATUS_COLS:
            if name in header:
                col[key] = header.index(name) + 1
            else:
                c = len(header) + 1
                ws.update_cell(1, c, name)
                header.append(name)
                col[key] = c

        updates = []
        for r in items:
            for name, field, key in STATUS_COLS:
                updates.append({
                    "range": _a1(int(r["row"]), col[key]),
                    "values": [[str(r.get(field, "") or "")]],
                })
        if updates:
            ws.batch_update(updates, value_input_option="USER_ENTERED")
            written += len(items)
    return written
