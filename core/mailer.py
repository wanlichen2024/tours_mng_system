# -*- coding: utf-8 -*-
"""把预订行拼成邮件，并通过 Gmail SMTP 发到自己的工作邮箱（方便转发给供应商）。"""
from __future__ import annotations

import html as _html
import smtplib
import ssl
from datetime import date, datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

DEFAULT_FONT = "Arial, 'Helvetica Neue', Helvetica, sans-serif"
DEFAULT_SIZE = "14px"


def html_body(text: str, font: str = DEFAULT_FONT, size: str = DEFAULT_SIZE) -> str:
    """把纯文本正文包成 HTML，指定字体字号，保留换行。"""
    return ('<div style="font-family:%s;font-size:%s;line-height:1.7;'
            'color:#222222;white-space:pre-wrap;">%s</div>'
            % (font, size, _html.escape(text)))

from .checking import pax_text


def _d(s: str) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _short(s: str) -> str:
    d = _d(s)
    return d.strftime("%d/%m/%Y") if d else str(s)


def _long(d: date | None) -> str:
    return d.strftime("%d %B %Y") if d else ""


SIGNATURE = """Best regards,

Lili Chen

Operator
Pioneer Travel
lili@pioneertravel.co.nz"""

TEMPLATES = [
    "Chinese Meal (订中餐)",
    "Western Meal (订西餐)",
    "Attraction New Booking (景点新预定)",
    "Attraction Amendment (景点Amend)",
    "Attraction Reconfirm (景点Reconfirm)",
    "Hotel New Booking (酒店新预定)",
    "Hotel Room List (酒店名单)",
    "Hotel Amendment (酒店Amendment)",
    "Reconfirm / Chase (催复)",
]


def default_template(kind: str, has_ref: bool) -> str:
    if kind == "酒店":
        return "Hotel Amendment (酒店Amendment)" if has_ref else "Hotel New Booking (酒店新预定)"
    if kind == "景点":
        return "Attraction Amendment (景点Amend)" if has_ref else "Attraction New Booking (景点新预定)"
    if kind == "西餐":
        return "Western Meal (订西餐)"
    return "Chinese Meal (订中餐)"


def _meal_subject(tour: str, supplier: str, mode: str) -> str:
    word = "New Booking" if mode == "new" else "Amendment"
    return f"{tour} {word} - {supplier}"


def _ref_line(rows: list[dict]) -> str:
    refs = [str(r.get("确认号", "")).strip() for r in rows if r.get("确认号")]
    return f"Reference: {refs[0]}\n" if refs else ""


def build_email(job: dict, tour: str) -> tuple[str, str]:
    """job: {'kind', 'supplier', 'rows', 'template'}"""
    rows = job["rows"]
    r0 = rows[0]
    kind, supplier = job["kind"], job["supplier"]
    tpl = job.get("template") or default_template(kind, bool(str(r0.get("确认号", "")).strip()))
    date_s, time_s = _short(r0["日期"]), (r0.get("时间") or "").strip()
    when = f"{time_s} at {date_s}" if time_s else date_s
    pax = pax_text(r0)
    refs = [str(r.get("确认号", "")).strip() for r in rows if str(r.get("确认号", "")).strip()]
    ref = refs[0] if refs else ""
    product = str(r0.get("项目", "")).strip()

    # ---- 酒店 ----
    if kind == "酒店":
        dates = sorted({r["日期"] for r in rows})
        d_in, d_out = _d(dates[0]), (_d(dates[-1]) + timedelta(days=1)) if _d(dates[-1]) else None
        rooms = " + ".join(dict.fromkeys(
            str(r.get("房型", "")).strip() for r in rows if str(r.get("房型", "")).strip()))
        room_line = " ".join(x for x in (rooms, product) if x)

        if tpl == "Hotel New Booking (酒店新预定)":
            subject = f"{tour} New Booking - {supplier}"
            body = f"""Dear reservation,

Please kindly check the below date room availability.
I look forward to your response.

Tour code: {tour}
Check in: {_long(d_in)}
Check out: {_long(d_out)}
Room Type: {room_line}

{SIGNATURE}

"""
        elif tpl == "Hotel Room List (酒店名单)":
            subject = f"{tour} Room list - {supplier}"
            body = f"""Dear reservation,

Please kindly find the below room list.
I look forward to your confirmation.

Tour code: {tour}
Check in: {_long(d_in)}
Check out: {_long(d_out)}
Item : {product}
Reference: {ref or 'N/A'}
Room Type: {rooms or room_line}

{SIGNATURE}

"""
        else:  # Hotel Amendment
            subject = f"{tour} Amendment - {supplier}"
            body = f"""Dear reservation,

Please kindly amend the below booking.
I look forward to your confirmation.

Tour code: {tour}
Check in: {_long(d_in)}
Check out: {_long(d_out)}
Reference: {ref or 'N/A'}
Room Type: {rooms or room_line}

{SIGNATURE}

"""
        return subject, body

    # ---- 餐饮 ----
    if kind in ("中餐", "西餐"):
        if tpl == "Western Meal (订西餐)":
            subject = f"{tour} New Booking - {supplier}"
            body = f"""Dear reservation,

Please kindly process the below new booking.
I look forward to your confirmation.

Tour code: {tour}
Date and Time: {when}
Product: {product}
Pax: {pax}

{SIGNATURE}

"""
            return subject, body
        subject = f"{tour} New Booking - {supplier}"
        body = f"""Hello, 请订餐:

Tour code: {tour}
Date: {when}
Product: {product}
Pax: {pax}

{SIGNATURE}

"""
        return subject, body

    # ---- 景点 ----
    if tpl == "Attraction Amendment (景点Amend)":
        subject = f"{tour} Amendment - {supplier}"
        body = f"""Dear reservation,

Please kindly amend the below booking.
I look forward to your confirmation.

Tour code: {tour}
Reference: {ref or 'N/A'}
Date and Time: {when}
Product: {product}
Pax: {pax}

{SIGNATURE}

"""
        return subject, body

    if tpl == "Attraction Reconfirm (景点Reconfirm)":
        subject = f"{tour} Reconfirm - {supplier}"
        body = f"""Dear reservation,

Please kindly reconfirm the below booking detail.
I look forward to your confirmation.

Tour code: {tour}
Reference: {ref or 'N/A'}
Date and Time: {when}
Product: {product}
Pax: {pax}

{SIGNATURE}

"""
        return subject, body

    if tpl == "Reconfirm / Chase (催复)":
        subject = f"{tour} Reconfirm - {supplier}"
        lines = [f"Date: {when}", f"Product: {product}"]
        if pax:
            lines.append(f"Pax: {pax}")
        if ref:
            lines.append(f"Reference: {ref}")
        body = (f"Dear reservation,\n\n"
                "Could you kindly reconfirm the below booking? We have not yet received your confirmation.\n"
                "I look forward to your reply.\n\n"
                f"Tour code: {tour}\nSupplier: {supplier}\n" + "\n".join(lines) +
                f"\n\n{SIGNATURE}\n\n")
        return subject, body

    # 景点新预定
    subject = f"{tour} New Booking - {supplier}"
    body = f"""Dear reservation,

Please kindly process the below new booking.
I look forward to your confirmation.

Tour code: {tour}
Date and Time: {when}
Product: {product}
Pax: {pax}

{SIGNATURE}

"""
    return subject, body


def group_jobs(rows: list[dict], modes: dict[int, str] | None = None) -> list[dict]:
    """酒店按「同供应商 + 同确认号 + 连续日期」合并，其余一行一封。modes 为行号→new/amend。"""
    jobs = []
    hotels = [r for r in rows if r.get("类型") == "酒店"]
    used = set()
    for r in sorted(hotels, key=lambda x: (x.get("供应商", ""), x.get("日期", ""))):
        if id(r) in used:
            continue
        run = [r]
        used.add(id(r))
        for nxt in sorted(hotels, key=lambda x: x.get("日期", "")):
            if id(nxt) in used:
                continue
            if nxt.get("供应商") != r.get("供应商") or nxt.get("确认号") != r.get("确认号") \
                or nxt.get("模版") != r.get("模版"):
                continue
            d_last, d_next = _d(run[-1]["日期"]), _d(nxt["日期"])
            if d_last and d_next and (d_next - d_last).days == 1:
                run.append(nxt)
                used.add(id(nxt))
        jobs.append({"kind": "酒店", "supplier": r["供应商"], "rows": run,
                     "template": r.get("模版")})

    for r in rows:
        if r.get("类型") == "酒店":
            continue
        jobs.append({"kind": r.get("类型", "餐饮"), "supplier": r.get("供应商", ""),
                     "rows": [r], "template": r.get("模版")})
    return jobs


def send_gmail(user: str, app_password: str, to: str,
               emails: list[tuple[str, str]],
               font: str = DEFAULT_FONT, size: str = DEFAULT_SIZE) -> tuple[int, list[str]]:
    """通过 Gmail SMTP 发送多封邮件（纯文本 + HTML 两种格式）。返回 (成功数, 错误列表)。"""
    sent, errors = 0, []
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465,
                              context=ssl.create_default_context(), timeout=30) as s:
            s.login(user, app_password)
            for subject, body in emails:
                msg = MIMEMultipart("alternative")
                msg["Subject"] = subject
                msg["From"] = user
                msg["To"] = to
                msg.attach(MIMEText(body, "plain", "utf-8"))
                msg.attach(MIMEText(html_body(body, font, size), "html", "utf-8"))
                try:
                    s.send_message(msg)
                    sent += 1
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{subject}: {e}")
    except Exception as e:  # noqa: BLE001
        errors.append(f"Gmail 登录失败：{e}")
    return sent, errors
