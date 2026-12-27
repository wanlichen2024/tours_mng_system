# -*- coding: utf-8 -*-
"""预订台账：操作表 → 一行一个预订 → 确认进度看板 + 催复导出。"""
from __future__ import annotations

import io
import pathlib
import sys
from datetime import date

import pandas as pd
import streamlit as st

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import extract, register  # noqa: E402

st.markdown("""
<style>
  .stTabs [data-baseweb="tab"] {font-size: 0.95rem;}
  div[data-testid="stMetricValue"] {font-size: 1.5rem;}
</style>
""", unsafe_allow_html=True)

st.title("🗂️ 预订台账")
st.caption("上传操作表 → 自动拆成一条预订一行 → 看确认进度、催复、导出台账。"
           "已取消的行会保留但排除在统计之外。")

f = st.file_uploader("上传操作表（.xlsx）", type=["xlsx"], key="bt_file")

sig = (f.name, getattr(f, "size", None) or len(f.getvalue())) if f else ()
if f and sig != st.session_state.get("bt_sig"):
    ops = extract.parse_ops(f.getvalue())
    rows, stats = register.build_register(ops)
    st.session_state["bt_sig"] = sig
    st.session_state["bt_rows"] = rows
    st.session_state["bt_tour"] = ops.tour_code
    st.session_state["bt_ops"] = ops
    st.session_state["bt_stats"] = stats
    st.session_state["bt_ver"] = 0

rows: list[dict] = st.session_state.get("bt_rows", [])
if not rows:
    st.info("上传操作表开始。")
    st.stop()

ops = st.session_state["bt_ops"]
stats = st.session_state.get("bt_stats", {})
tour_code = st.session_state.get("bt_tour", "") or "tour"

c0, c1 = st.columns([3, 1])
with c0:
    st.markdown(
        f"**{tour_code}**　·　{ops.pax_header or '—'}　·　领队 {ops.tour_leader or '—'}"
        f"　·　已排除：取消 {stats.get('cancelled', 0)} 行 / 无效 {stats.get('blank', 0)} 行"
        f" / 备注 {stats.get('notes', 0)} 行")
if c1.button("重置本表"):
    st.session_state.pop("bt_rows", None)
    st.session_state.pop("bt_sig", None)
    st.rerun()

# ---------------------------------------------------------------- 指标
s = register.summary(rows)
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("有效预订", s["total"])
m2.metric("已确认", s["confirmed"])
m3.metric("待确认", s["pending"])
m4.metric("确认率", f"{s['rate']:.0f}%")
m5.metric("超期未回", s["overdue"], help="发出超过 2 天仍为待确认")

# ---------------------------------------------------------------- 台账表格
st.markdown("#### 台账（可直接编辑状态与日期）")
df = pd.DataFrame(rows)
editable = ["选中", "状态", "发出日", "催复日", "确认日", "金额", "备注"]
disabled = [c for c in register.COLUMNS if c not in editable]

ver = st.session_state.get("bt_ver", 0)
edited = st.data_editor(
    df, key=f"bt_editor_{ver}", hide_index=True, use_container_width=True,
    disabled=disabled, num_rows="fixed",
    column_config={
        "选中": st.column_config.CheckboxColumn(width=36),
        "序号": st.column_config.NumberColumn(width=44),
        "类型": st.column_config.TextColumn(width=56),
        "日期": st.column_config.TextColumn(width=92),
        "供应商": st.column_config.TextColumn(width=170),
        "项目": st.column_config.TextColumn(width=190),
        "时间": st.column_config.TextColumn(width=70),
        "ADT": st.column_config.NumberColumn(width=46),
        "TL": st.column_config.NumberColumn(width=40),
        "GUIDE": st.column_config.NumberColumn(width=52),
        "房间": st.column_config.TextColumn(width=140),
        "确认号": st.column_config.TextColumn(width=120),
        "状态": st.column_config.SelectboxColumn(options=register.STATUSES, width=78),
        "发出日": st.column_config.TextColumn(width=92, help="YYYY-MM-DD"),
        "催复日": st.column_config.TextColumn(width=92),
        "确认日": st.column_config.TextColumn(width=92),
        "金额": st.column_config.TextColumn(width=78),
        "备注": st.column_config.TextColumn(width=180),
    },
)
rows = edited.to_dict("records")
st.session_state["bt_rows"] = rows

today = date.today().isoformat()
b1, b2, b3 = st.columns(3)
if b1.button("选中行 → 已确认", use_container_width=True):
    for r in rows:
        if r.get("选中"):
            r["状态"] = "已确认"
            r["确认日"] = r["确认日"] or today
    st.session_state["bt_rows"] = rows
    st.session_state["bt_ver"] = ver + 1
    st.rerun()
if b2.button("选中行 → 记录发出日", use_container_width=True):
    for r in rows:
        if r.get("选中"):
            r["发出日"] = r["发出日"] or today
    st.session_state["bt_rows"] = rows
    st.session_state["bt_ver"] = ver + 1
    st.rerun()
if b3.button("选中行 → 记录催复", use_container_width=True):
    for r in rows:
        if r.get("选中"):
            r["催复日"] = today
            if not r.get("发出日"):
                r["发出日"] = today
    st.session_state["bt_rows"] = rows
    st.session_state["bt_ver"] = ver + 1
    st.rerun()

# ---------------------------------------------------------------- 待确认
st.markdown("#### 待确认（按供应商）")
pending_sup = register.pending_by_supplier(rows)
if pending_sup:
    st.dataframe(pd.DataFrame(pending_sup), hide_index=True, use_container_width=True)
else:
    st.success("没有待确认的预订。")

pend = [r for r in rows if r["状态"] in ("待确认", "已改")]
if pend:
    st.caption(f"共 {len(pend)} 条待确认；催复 CSV 会把酒店连续入住合并成一封邮件。")

# ---------------------------------------------------------------- 导出
st.markdown("#### 导出")
e1, e2 = st.columns(2)

buf = io.BytesIO()
with pd.ExcelWriter(buf, engine="openpyxl") as xw:
    pd.DataFrame(rows)[register.COLUMNS].to_excel(xw, index=False, sheet_name="预订台账")
    pd.DataFrame(pending_sup).to_excel(xw, index=False, sheet_name="待确认")
e1.download_button("⬇️ 下载台账（xlsx）", buf.getvalue(),
                   file_name=f"{tour_code} 预订台账.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   use_container_width=True)

cs = register.chase_csv(rows)
e2.download_button("⬇️ 下载催复 CSV（给 Email Draft）", cs.encode("utf-8-sig"),
                   file_name=f"{tour_code} chase.csv", mime="text/csv",
                   use_container_width=True,
                   disabled=not bool(pend))
st.caption("催复 CSV 列：Type / Supplier / Date / Time / Product / No. of Pax / Reference，"
           "在 Email Draft 里选「Reconfirm / Chase (催复)」上传即可。")
