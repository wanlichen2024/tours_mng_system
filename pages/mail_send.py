# -*- coding: utf-8 -*-
"""把 Checking List 里核对好的人数转成预订/调整邮件，经 Gmail 发到自己的工作邮箱。"""
from __future__ import annotations

import pathlib
import sys

import pandas as pd
import streamlit as st

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import mailer  # noqa: E402




def _secret(key: str, default=""):
    try:
        return str(st.secrets[key])
    except Exception:
        return default


st.title("✉️ Gmail 发信")
st.caption("把核对好的预订/调整邮件，通过你的 Gmail 发到工作邮箱，你在工作邮箱里直接转发给供应商。")

gmail = _secret("GMAIL_ADDRESS") or _secret("GMAIL_USER")
app_pw = _secret("GMAIL_APP_PASSWORD")
work = _secret("WORK_EMAIL")
email_font = _secret("EMAIL_FONT") or mailer.DEFAULT_FONT
email_size = _secret("EMAIL_FONT_SIZE") or mailer.DEFAULT_SIZE

if not (gmail and app_pw and work):
    st.warning("还缺 Gmail 配置。到 Streamlit Cloud → Settings → Secrets 加：\n"
               "`GMAIL_ADDRESS`（你的 Gmail）、`GMAIL_APP_PASSWORD`（Google 账号 → 安全性 → 应用专用密码，"
               "需要先开两步验证）、`WORK_EMAIL`（接收邮件的公司邮箱）。")

rows: list[dict] = st.session_state.get("mail_rows", [])
meta = st.session_state.get("mail_meta", {})
if not rows:
    st.info("还没有数据。先去「Checking List → 操作表」页转换并核对，再点「去 Gmail 发信」。")
    st.stop()

tour = meta.get("tour_code", "") or "tour"
st.markdown(f"**{tour}**　·　{len(rows)} 行　·　通过 Gmail 发到 `{work or '（未配置）'}`")

# Checking List 页传过来的行没有「选中」/「模版」列，这里补上，否则整表会被判为只读
for r in rows:
    r.setdefault("选中", False)
    r.setdefault("模版", mailer.default_template(
        r.get("类型", "餐饮"), bool(str(r.get("确认号", "")).strip())))

st.markdown("#### 邮件模版")
tpl_override = st.selectbox(
    "统一套用模版（可选，应用到已勾选的行）",
    ["不统一（按行设置）"] + mailer.TEMPLATES, key="ms_tpl_override")
st.caption("下面表格里的「模版」列可以逐行改；同一供应商的酒店连续入住会按同一模版合并成一封。")

df = pd.DataFrame(rows)
editable = ["选中", "模版", "ADT", "CHD", "TL", "GUIDE"]
disabled = [c for c in df.columns if c not in editable]
edited = st.data_editor(
    df, key="ms_editor", hide_index=True, use_container_width=True,
    disabled=disabled, num_rows="fixed",
    column_config={
        "选中": st.column_config.CheckboxColumn(width=48, help="勾选要发送的行"),
        "模版": st.column_config.SelectboxColumn(options=mailer.TEMPLATES, width=210),
        "类型": st.column_config.TextColumn(width=56),
        "日期": st.column_config.TextColumn(width=92),
        "时间": st.column_config.TextColumn(width=66),
        "供应商": st.column_config.TextColumn(width=200),
        "项目": st.column_config.TextColumn(width=180),
        "ADT": st.column_config.NumberColumn(width=48),
        "CHD": st.column_config.NumberColumn(width=48),
        "TL": st.column_config.NumberColumn(width=42),
        "GUIDE": st.column_config.NumberColumn(width=52),
        "房型": st.column_config.TextColumn(width=120),
        "确认号": st.column_config.TextColumn(width=100),
        "备注": st.column_config.TextColumn(width=120),
    },
)
rows = edited.to_dict("records")
st.session_state["mail_rows"] = rows

if tpl_override != "不统一（按行设置）":
    for r in rows:
        if r.get("选中"):
            r["模版"] = tpl_override
    st.session_state["mail_rows"] = rows
    st.info(f"本次发送统一使用模版：{tpl_override}（不改变表格里的逐行设置）")

selected = [r for r in rows if r.get("选中")]
st.caption(f"已选 {len(selected)} 行；酒店连续入住会合并成一封，其余一行一封。")

if not selected:
    st.stop()

jobs = mailer.group_jobs(selected)
emails = [mailer.build_email(j, tour) for j in jobs]

with st.expander(f"预览 {len(emails)} 封邮件", expanded=False):
    for subject, body in emails:
        st.markdown(f"**{subject}**")
        st.markdown(mailer.html_body(body, email_font, email_size), unsafe_allow_html=True)
        st.divider()

c1, c2 = st.columns([1, 1])
if c1.button(f"📨 发送 {len(emails)} 封到我的工作邮箱", type="primary", use_container_width=True):
    if not (gmail and app_pw and work):
        st.error("缺 Gmail 配置，无法发送。")
    else:
        with st.spinner("正在通过 Gmail 发送…"):
            sent, errors = mailer.send_gmail(gmail, app_pw, work, emails,
                                             font=email_font, size=email_size)
        if sent:
            st.success(f"已发送 {sent} 封到 {work}。去工作邮箱直接转发给对应供应商即可。")
        for e in errors[:10]:
            st.error(e)

if c2.button("🔄 清空选择", use_container_width=True):
    st.session_state["mail_rows"] = [{**r, "选中": False} for r in rows]
    st.rerun()
