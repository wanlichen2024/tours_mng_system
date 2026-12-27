# -*- coding: utf-8 -*-
"""把操作表转换成「预订台账」并做确认进度统计。

一条预订一行，状态可编辑；已取消的行保留但排除在统计/催复之外。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .models import OpsSheet, parse_pax

STATUSES = ["待确认", "已确认", "已改", "已取消"]
TYPE_LABEL = {"hotel": "酒店", "meal": "餐饮", "attraction": "景点"}

COLUMNS = ["选中", "序号", "类型", "日期", "供应商", "项目", "时间",
           "ADT", "TL", "GUIDE", "房间", "确认号", "状态",
           "发出日", "催复日", "确认日", "金额", "备注"]


def _blank(b) -> bool:
    sup = str(b.supplier or "").strip().upper()
    prod = str(b.product or "").strip()
    rooms = str(b.rooms or "").strip()
    if sup in ("", "N/A", "NA", "-"):
        return True
    if rooms in ("0", "0.0") and prod in ("0", "0.0", ""):
        return True
    return False


def _is_cancelled(b) -> bool:
    note = str(b.note or "")
    return "取消" in note or "cancel" in note.lower()


def build_register(ops: OpsSheet) -> tuple[list[dict], dict]:
    rows, stats = [], {"cancelled": 0, "blank": 0, "notes": 0}
    for i, b in enumerate(ops.bookings, start=1):
        if b.kind == "meal_note":
            stats["notes"] += 1
            continue
        if _blank(b):
            stats["blank"] += 1
            continue

        pax = parse_pax(b.pax)
        cancelled = _is_cancelled(b)
        if cancelled:
            stats["cancelled"] += 1

        rows.append({
            "选中": False,
            "序号": len(rows) + 1,
            "类型": TYPE_LABEL.get(b.kind, b.kind),
            "日期": b.date.isoformat() if b.date else "",
            "供应商": b.supplier,
            "项目": b.product,
            "时间": b.time,
            "ADT": pax.get("ADT", 0),
            "TL": pax.get("TL", 0),
            "GUIDE": pax.get("GUIDE", 0),
            "房间": b.rooms,
            "确认号": b.ref,
            "状态": "已取消" if cancelled else ("已确认" if b.ref else "待确认"),
            "发出日": "",
            "催复日": "",
            "确认日": "",
            "金额": "",
            "备注": b.note,
        })

    # 同确认号整单取消：一个 ref 下任意一行标了取消，其余行一并标记
    by_ref: dict[tuple, list] = {}
    for r in rows:
        if r["确认号"]:
            by_ref.setdefault((r["供应商"], str(r["确认号"])), []).append(r)
    for group in by_ref.values():
        if any(r["状态"] == "已取消" for r in group):
            for r in group:
                if r["状态"] != "已取消":
                    r["状态"] = "已取消"
                    r["备注"] = ((r["备注"] + " / " if r["备注"] else "")
                               + "同确认号整单取消")
    stats["cancelled"] = sum(1 for r in rows if r["状态"] == "已取消")
    return rows, stats


def _d(s) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _fmt(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def summary(rows: list[dict]) -> dict:
    active = [r for r in rows if r["状态"] != "已取消"]
    total = len(active)
    confirmed = sum(1 for r in active if r["状态"] == "已确认")
    amended = sum(1 for r in active if r["状态"] == "已改")
    pending = [r for r in active if r["状态"] in ("待确认", "已改")]

    today = date.today()
    overdue = 0
    for r in pending:
        sent = _d(r.get("发出日"))
        if sent and (today - sent).days > 2:
            overdue += 1
        fu = _d(r.get("催复日"))
        if fu and (today - fu).days > 2 and not sent:
            overdue += 1

    by_type = {}
    for r in active:
        t = r["类型"]
        by_type.setdefault(t, {"total": 0, "ok": 0})
        by_type[t]["total"] += 1
        if r["状态"] == "已确认":
            by_type[t]["ok"] += 1

    return {"total": total, "confirmed": confirmed, "amended": amended,
            "pending": len(pending), "overdue": overdue,
            "rate": (confirmed / total * 100) if total else 0,
            "cancelled": sum(1 for r in rows if r["状态"] == "已取消"),
            "by_type": by_type}


def pending_by_supplier(rows: list[dict]) -> list[dict]:
    today = date.today()
    groups: dict[str, dict] = {}
    for r in rows:
        if r["状态"] not in ("待确认", "已改"):
            continue
        g = groups.setdefault(r["供应商"], {"供应商": r["供应商"], "待确认": 0,
                                           "最早发出": "", "最长等待": 0})
        g["待确认"] += 1
        sent = _d(r.get("发出日"))
        if sent:
            key = sent.isoformat()
            if not g["最早发出"] or key < g["最早发出"]:
                g["最早发出"] = key
            g["最长等待"] = max(g["最长等待"], (today - sent).days)
    return sorted(groups.values(), key=lambda x: (-x["最长等待"], -x["待确认"]))


def chase_rows(rows: list[dict]) -> list[dict]:
    """生成催复 CSV 的行：酒店按连续入住合并，餐饮/景点逐条。"""
    out = []

    # 酒店：同供应商 + 同确认号 + 连续日期合并成一段入住
    hotels = sorted([r for r in rows if r["类型"] == "酒店" and r["状态"] in ("待确认", "已改")],
                    key=lambda r: (r["供应商"], r["日期"]))
    i = 0
    while i < len(hotels):
        run = [hotels[i]]
        while i + 1 < len(hotels) and hotels[i + 1]["供应商"] == hotels[i]["供应商"] \
                and hotels[i + 1]["确认号"] == hotels[i]["确认号"]:
            d1, d2 = _d(hotels[i]["日期"]), _d(hotels[i + 1]["日期"])
            if d1 and d2 and (d2 - d1).days == 1:
                run.append(hotels[i + 1])
                i += 1
            else:
                break
        first, last = run[0], run[-1]
        d_in, d_out = _d(first["日期"]), _d(last["日期"])
        out.append({
            "Type": "酒店", "Supplier": first["供应商"],
            "Date": f"{_fmt(d_in)} to {_fmt(d_out + timedelta(days=1)) if d_out else ''}",
            "Time": "", "Product": f"{first['房间']} {first['项目']}".strip(),
            "No. of Pax": "", "Reference": first["确认号"],
        })
        i += 1

    for r in rows:
        if r["类型"] == "酒店" or r["状态"] not in ("待确认", "已改"):
            continue
        pax = " + ".join(x for x in (
            f"{r['ADT']} ADT" if r.get("ADT") else "",
            f"{r['TL']} TL" if r.get("TL") else "",
            f"{r['GUIDE']} GUIDE" if r.get("GUIDE") else "") if x)
        out.append({
            "Type": r["类型"], "Supplier": r["供应商"],
            "Date": _fmt(_d(r["日期"])), "Time": r["时间"],
            "Product": r["项目"], "No. of Pax": pax, "Reference": r["确认号"],
        })
    return out


def register_csv(rows: list[dict]) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def chase_csv(rows: list[dict]) -> str:
    import csv
    import io
    cols = ["Type", "Supplier", "Date", "Time", "Product", "No. of Pax", "Reference"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    for r in chase_rows(rows):
        w.writerow(r)
    return buf.getvalue()
