# -*- coding: utf-8 -*-
"""把预订行拼成邮件，并通过 Gmail SMTP 发到自己的工作邮箱（方便转发给供应商）。"""
from __future__ import annotations

import smtplib
import ssl
from datetime import date, datetime, timedelta
from email.mime.text import MIMEText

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


def _meal_subject(tour: str, supplier: str, mode: str) -> str:
    word = "New Booking" if mode == "new" else "Amendment"
    return f"{tour} {word} - {supplier}"


def _ref_line(rows: list[dict]) -> str:
    refs = [str(r.get("确认号", "")).strip() for r in rows if r.get("确认号")]
    return f"Reference: {refs[0]}\n" if refs else ""


def build_email(job: dict, tour: str) -> tuple[str, str]:
    """job: {'kind': 中餐/西餐/景点/酒店, 'supplier': ..., 'rows': [...], 'mode': new/amend}"""
    rows = job["rows"]
    r0 = rows[0]
    kind, supplier, mode = job["kind"], job["supplier"], job.get("mode", "new")
    word = "New Booking" if mode == "new" else "Amendment"
    date_s, time_s = _short(r0["日期"]), (r0.get("时间") or "").strip()
    when = f"{time_s} at {date_s}" if time_s else date_s
    pax = pax_text(r0)

    if kind == "酒店":
        dates = sorted({r["日期"] for r in rows})
        check_in = _long(_d(dates[0]))
        check_out = _long((_d(dates[-1]) + timedelta(days=1)) if _d(dates[-1]) else None)
        rooms = " + ".join(dict.fromkeys(
            str(r.get("房型", "")).strip() for r in rows if str(r.get("房型", "")).strip()))
        product = str(r0.get("项目", "")).strip()
        room_line = " ".join(x for x in (rooms, product) if x)
        subject = f"{tour} {word} - {supplier}"
        if mode == "new":
            body = f"""Subject: {subject}

Dear reservation,

Please kindly check the below date room availability.
I look forward to your response.

Tour code: {tour}
Check in: {check_in}
Check out: {check_out}
Room Type: {room_line}

"""
        else:
            body = f"""Subject: {subject}

Dear reservation:

Please kindly amend the below booking.
I look forward to your confirmation.

Tour code: {tour}
Check in: {check_in}
Check out: {check_out}
{_ref_line(rows)}Room Type: {room_line}

Best regards

"""
        return subject, body

    if kind == "中餐":
        head = ("Hello, 请订餐:" if mode == "new" else "Hello, 请改以下预订:")
        subject = _meal_subject(tour, supplier, mode)
        body = f"""Restaurant: ********{supplier}*******

{head}

Tour code: {tour}
{_ref_line(rows)}Date: {when}
Product: {r0.get('项目', '')}
Pax: {pax}

"""
        return subject, body

    if kind == "西餐":
        subject = _meal_subject(tour, supplier, mode)
        intro = ("Please kindly process the below new booking." if mode == "new"
                 else "Please kindly amend the below booking.")
        body = f"""Restaurant: ********{supplier}*******

Subject: {subject}

Dear reservation,

{intro}
I look forward to your confirmation.

Tour code: {tour}
{_ref_line(rows)}Date and Time: {when}
Product: {r0.get('项目', '')}
Pax: {pax}

Best regards

"""
        return subject, body

    # 景点
    subject = f"{tour} {word} - {supplier}"
    intro = ("Please kindly process the below new booking." if mode == "new"
             else "Please kindly amend the below booking.")
    body = f"""Company: ********{supplier}*******

Subject: {subject}

Dear reservation,

{intro}
I look forward to your confirmation.

Tour code: {tour}
{_ref_line(rows)}Date and Time: {when}
Product: {r0.get('项目', '')}
Pax: {pax}

Best regards

"""
    return subject, body


def group_jobs(rows: list[dict], modes: dict[int, str]) -> list[dict]:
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
            if nxt.get("供应商") != r.get("供应商") or nxt.get("确认号") != r.get("确认号"):
                continue
            d_last, d_next = _d(run[-1]["日期"]), _d(nxt["日期"])
            if d_last and d_next and (d_next - d_last).days == 1:
                run.append(nxt)
                used.add(id(nxt))
        jobs.append({"kind": "酒店", "supplier": r["供应商"], "rows": run,
                     "mode": modes.get(id(r), "new")})

    for r in rows:
        if r.get("类型") == "酒店":
            continue
        jobs.append({"kind": r.get("类型", "餐饮"), "supplier": r.get("供应商", ""),
                     "rows": [r], "mode": modes.get(id(r), "new")})
    return jobs


def send_gmail(user: str, app_password: str, to: str,
               emails: list[tuple[str, str]]) -> tuple[int, list[str]]:
    """通过 Gmail SMTP 发送多封邮件。返回 (成功数, 错误列表)。"""
    sent, errors = 0, []
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465,
                              context=ssl.create_default_context(), timeout=30) as s:
            s.login(user, app_password)
            for subject, body in emails:
                msg = MIMEText(body, "plain", "utf-8")
                msg["Subject"] = subject
                msg["From"] = user
                msg["To"] = to
                try:
                    s.send_message(msg)
                    sent += 1
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{subject}: {e}")
    except Exception as e:  # noqa: BLE001
        errors.append(f"Gmail 登录失败：{e}")
    return sent, errors
