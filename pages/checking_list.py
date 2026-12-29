# -*- coding: utf-8 -*-
"""Checking List PDF → 操作表格式（可先核对调整人数/房型，再导出或发信）。"""
from __future__ import annotations

import pathlib
import sys

import pandas as pd
import streamlit as st

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import checking  # noqa: E402

st.markdown("""
<style>
  div[data-testid="stMetricValue"] {font-size: 1.5rem;}
</style>
""", unsafe_allow_html=True)

st.title("📄 Checking List → 操作表")
st.caption("上传系统导出的 Checking List，转成 操作表 + 中餐/西餐/景点/hotel 四个模板页；"
           "酒店会按 Nites 展开成每晚一行。人数、房型、类型都可以在这里改，改完再导出或发邮件。")

f = st.file_uploader("上传 Checking List（.pdf）", type=["pdf"], key="cl_file")

sig = (f.name, getattr(f, "size", None) or len(f.getvalue())) if f else ()
if f and sig != st.session_state.get("cl_sig"):
    try:
        meta, rows = checking.parse_pdf(f.getvalue())
        rows = checking.expand_rows(rows, meta)
        st.session_state["cl_meta"] = meta
        st.session_state["cl_rows"] = rows
        st.session_state["cl_sig"] = sig
    except Exception as e:  # noqa: BLE001
        st.error(f"解析失败：{e}")

meta: dict | None = st.session_state.get("cl_meta")
rows: list[dict] = st.session_state.get("cl_rows", [])
if not rows:
    st.info("上传 Checking List 开始。")
    st.stop()

pax = meta.get("pax", {})
rooms = {k: v for k, v in meta.get("rooms", {}).items() if v}

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("团号", meta.get("tour_code") or "—")
c2.metric("客人", f"{pax.get('ADT', 0)} 成人" + (f" + {pax.get('CHD', 0)} 儿童" if pax.get("CHD") else ""))
c3.metric("领队/导游", f"{pax.get('TL', 0)} T/L")
c4.metric("房间", " + ".join(f"{v} {k}" for k, v in rooms.items()) or "—")
c5.metric("预订行", len(rows))

st.caption(f"Agent：{meta.get('agent') or '—'}　·　Tour Leader：{meta.get('leader') or '—'}　·　"
           f"原表 Booking Ref：{meta.get('booking_ref') or '—'}")

st.markdown("#### 逐行核对（可编辑人数 / 房型 / 类型）")
df = pd.DataFrame(rows)
editable = ["类型", "工作表", "日期", "时间", "供应商", "项目", "ADT", "CHD", "TL", "GUIDE",
            "房型", "确认号", "备注"]
disabled = [c for c in df.columns if c not in editable]

edited = st.data_editor(
    df, key="cl_editor", hide_index=True, use_container_width=True,
    disabled=disabled, num_rows="fixed",
    column_config={
        "类型": st.column_config.SelectboxColumn(options=["酒店", "景点", "餐饮"], width=70),
        "工作表": st.column_config.SelectboxColumn(options=["中餐", "西餐", "景点", "hotel"], width=78),
        "日期": st.column_config.TextColumn(width=92),
        "时间": st.column_config.TextColumn(width=66),
        "供应商": st.column_config.TextColumn(width=220),
        "项目": st.column_config.TextColumn(width=200),
        "ADT": st.column_config.NumberColumn(width=52),
        "CHD": st.column_config.NumberColumn(width=52, help="儿童人数，含占床与不占床"),
        "CHD_WZ": st.column_config.NumberColumn(width=60, help="CHD(Wz Bed)"),
        "CHD_NO": st.column_config.NumberColumn(width=60, help="CHD(No Bed)"),
        "TL": st.column_config.NumberColumn(width=44),
        "GUIDE": st.column_config.NumberColumn(width=56),
        "Nites": st.column_config.NumberColumn(width=52),
        "房型": st.column_config.TextColumn(width=140),
        "确认号": st.column_config.TextColumn(width=110),
        "状态": st.column_config.TextColumn(width=52),
        "备注": st.column_config.TextColumn(width=140),
        "电话": st.column_config.TextColumn(width=110),
    },
)
rows = edited.to_dict("records")
# data_editor 会把空值变成 NaN、把整数变成 float，导出前统一清洗
for r in rows:
    for k, v in list(r.items()):
        if v is None or (isinstance(v, float) and pd.isna(v)):
            r[k] = ""
        elif isinstance(v, float) and v.is_integer():
            r[k] = int(v)
st.session_state["cl_rows"] = rows

b1, b2, b3 = st.columns([1, 1, 1.2])
try:
    xlsx = checking.to_workbook(meta, rows)
except Exception as e:  # noqa: BLE001
    xlsx = None
    st.error(f"生成失败：{e}")

if xlsx:
    b1.download_button("⬇️ 下载操作表（xlsx）", xlsx,
                       file_name=f"{meta.get('tour_code') or 'tour'} 操作表.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       use_container_width=True)

if b2.button("✉️ 去 Gmail 发信 →", use_container_width=True):
    st.session_state["mail_rows"] = rows
    st.session_state["mail_meta"] = meta
    st.switch_page("pages/mail_send.py")

b3.caption("导出后是 操作表 + 中餐/西餐/景点/hotel 四个模板页，航班和 Route 需补。")

with st.expander("原始检查（系统里可能还没改的地方）"):
    st.markdown(
        "- 人数：Checking List 的 `2 T/L` 通常是「领队 + 导游」，景点默认按 1 TL 出票、餐饮按 2 TL；\n"
        "- 房型：每个酒店都会填成表头的 Room No，若某晚不同请逐行改；\n"
        "- 类似 `tomahawk steak? only`、`2 course meal` 这类系统里的待确认描述，建议先回系统改再导出。")
