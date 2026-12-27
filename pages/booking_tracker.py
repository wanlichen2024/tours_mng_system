# -*- coding: utf-8 -*-
"""预订台账：直接读写 Google Sheet 的 中餐/西餐/景点/hotel 四个工作表。

状态列（状态/发出日/催复日/确认日/金额/备注）写在各自工作表末尾，
模板列不动；页面负责汇总、批量改状态、生成催复 CSV。
"""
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

from core import register, sheets  # noqa: E402

SCOPES = ["https://www.googleapis.com/auth/spreadsheets",
          "https://www.googleapis.com/auth/drive"]
EDIT_FIELDS = ["状态", "发出日", "催复日", "确认日", "金额", "备注"]

st.markdown("""
<style>
  .stTabs [data-baseweb="tab"] {font-size: 0.95rem;}
  div[data-testid="stMetricValue"] {font-size: 1.5rem;}
</style>
""", unsafe_allow_html=True)


def _secret(key: str, default=""):
    try:
        val = st.secrets[key]
    except Exception:
        return default
    return val


def _creds_info() -> dict | None:
    raw = _secret("GDRIVE_CREDENTIALS")
    if raw is None or raw == "":
        raw = _secret("gcp_service_account")
    if raw is None or raw == "":
        return None
    if isinstance(raw, str):
        import json
        try:
            return json.loads(raw)
        except Exception:
            return None
    return dict(raw)


def _secret_keys() -> str:
    try:
        return ", ".join(sorted(str(k) for k in st.secrets.keys()))
    except Exception:
        return "（读取不到）"


def get_client():
    info = _creds_info()
    if not info:
        return None, (
            "Streamlit secrets 里找不到 GDRIVE_CREDENTIALS。"
            "注意：仓库里的 .streamlit/secrets.toml 只对本机运行生效，"
            "线上要在 Streamlit Cloud → 你的 App → Settings → Secrets 里添加，"
            "并放在文件最顶部（不要写在 [xxx] 段落下面）。"
            f"当前读到的一级键：{_secret_keys()}。")
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError:
        return None, "缺少依赖：pip install gspread google-auth（并加入 requirements.txt）。"
    try:
        creds = Credentials.from_service_account_info(info, scopes=SCOPES)
        return gspread.authorize(creds), None
    except Exception as e:  # noqa: BLE001
        return None, f"Google 认证失败：{e}"


st.title("🗂️ 预订台账")
st.caption("读取你 Google Sheet 里的 中餐 / 西餐 / 景点 / hotel 四个工作表，改状态后写回原表。"
           "首次保存会在每个工作表末尾追加 6 列：状态、发出日、催复日、确认日、金额、备注。")

client, err = get_client()
if err:
    st.warning(err + " 配置好之后刷新页面。")

default_url = str(_secret("SHEET_URL", "") or st.session_state.get("bt_url", ""))
if "你的团工作簿ID" in default_url:
    default_url = ""
url = st.text_input("Google Sheet 链接", value=default_url,
                    placeholder="https://docs.google.com/spreadsheets/d/...")
c1, c2 = st.columns([1, 3])
if c1.button("读取工作表", type="primary", use_container_width=True, disabled=client is None):
    norm = sheets.normalize_url(url)
    if not norm:
        st.error("链接格式不对。请粘贴完整的 Google Sheet 链接，或只填工作表 ID。")
    else:
        try:
            with st.spinner("读取中…"):
                rows, meta = sheets.read_all(client, norm)
            st.session_state["bt_rows"] = rows
            st.session_state["bt_orig"] = [dict(r) for r in rows]
            st.session_state["bt_meta"] = meta
            st.session_state["bt_url"] = norm
            st.session_state["bt_ver"] = 0
            if meta.get("missing"):
                st.warning("没找到这些工作表：" + "、".join(meta["missing"]))
        except Exception as e:  # noqa: BLE001
            st.error(f"读取失败：{e}")

flash = st.session_state.pop("bt_flash", None)
if flash:
    st.success(flash)

rows: list[dict] = st.session_state.get("bt_rows", [])
if not rows:
    st.info("填好链接后点「读取工作表」。")
    st.stop()

meta = st.session_state.get("bt_meta", {})
orig = st.session_state.get("bt_orig", [])
tour_code = meta.get("tour_code") or "tour"
st.markdown(f"**{tour_code}**　·　{meta.get('title', '')}　·　共 {len(rows)} 条")
st.caption("工作表：" + "、".join(sorted({r["tab"] for r in rows})))


def _save() -> int:
    current = st.session_state.get("bt_rows", [])
    base = st.session_state.get("bt_orig", [])
    changed = [r for r, o in zip(current, base)
               if any(str(r.get(f, "")) != str(o.get(f, "")) for f in EDIT_FIELDS)]
    if not changed:
        return 0
    n = sheets.save_changes(client, st.session_state["bt_url"], changed)
    st.session_state["bt_orig"] = [dict(r) for r in current]
    return n


# ---------------------------------------------------------------- 指标
s = register.summary(rows)
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("有效预订", s["total"])
m2.metric("已确认", s["confirmed"])
m3.metric("待确认", s["pending"])
m4.metric("确认率", f"{s['rate']:.0f}%")
m5.metric("超期未回", s["overdue"], help="发出超过 2 天仍为待确认")

# ---------------------------------------------------------------- 台账
st.markdown("#### 台账（改完记得保存）")
df = pd.DataFrame(rows)
editable = ["选中", "状态", "发出日", "催复日", "确认日", "金额", "备注"]
disabled = [c for c in register.COLUMNS if c not in editable]

ver = st.session_state.get("bt_ver", 0)
edited = st.data_editor(
    df, key=f"bt_editor_{ver}", hide_index=True, use_container_width=True,
    disabled=disabled, num_rows="fixed",
    column_config={
        "选中": st.column_config.CheckboxColumn(width=36),
        "序号": st.column_config.NumberColumn(width=40),
        "类型": st.column_config.TextColumn(width=52),
        "日期": st.column_config.TextColumn(width=88),
        "供应商": st.column_config.TextColumn(width=150),
        "项目": st.column_config.TextColumn(width=170),
        "时间": st.column_config.TextColumn(width=64),
        "ADT": st.column_config.NumberColumn(width=44),
        "TL": st.column_config.NumberColumn(width=40),
        "GUIDE": st.column_config.NumberColumn(width=50),
        "房间": st.column_config.TextColumn(width=120),
        "确认号": st.column_config.TextColumn(width=110),
        "状态": st.column_config.SelectboxColumn(options=register.STATUSES, width=76),
        "发出日": st.column_config.TextColumn(width=88, help="YYYY-MM-DD"),
        "催复日": st.column_config.TextColumn(width=88),
        "确认日": st.column_config.TextColumn(width=88),
        "金额": st.column_config.TextColumn(width=70),
        "备注": st.column_config.TextColumn(width=150),
    },
)
rows = edited.to_dict("records")
st.session_state["bt_rows"] = rows

today = date.today().isoformat()
b1, b2, b3, b4 = st.columns([1, 1, 1, 1.2])
if b1.button("选中 → 已确认", use_container_width=True):
    for r in rows:
        if r.get("选中"):
            r["状态"] = "已确认"
            r["确认日"] = r["确认日"] or today
    st.session_state["bt_rows"] = rows
    st.session_state["bt_ver"] = ver + 1
    n = _save()
    st.session_state["bt_flash"] = f"已写回 {n} 行" if n else "没有改动"
    st.rerun()
if b2.button("选中 → 记录发出日", use_container_width=True):
    for r in rows:
        if r.get("选中"):
            r["发出日"] = r["发出日"] or today
    st.session_state["bt_rows"] = rows
    st.session_state["bt_ver"] = ver + 1
    n = _save()
    st.session_state["bt_flash"] = f"已写回 {n} 行" if n else "没有改动"
    st.rerun()
if b3.button("选中 → 记录催复", use_container_width=True):
    for r in rows:
        if r.get("选中"):
            r["催复日"] = today
            r["发出日"] = r["发出日"] or today
    st.session_state["bt_rows"] = rows
    st.session_state["bt_ver"] = ver + 1
    n = _save()
    st.session_state["bt_flash"] = f"已写回 {n} 行" if n else "没有改动"
    st.rerun()
if b4.button("💾 保存到 Google Sheet", use_container_width=True, disabled=client is None):
    n = _save()
    st.session_state["bt_flash"] = f"已写回 {n} 行" if n else "没有改动"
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
    st.caption(f"共 {len(pend)} 条待确认；催复 CSV 会把酒店连续入住合并成一封。")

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
                   use_container_width=True, disabled=not bool(pend))
st.caption("催复 CSV 列：Type / Supplier / Date / Time / Product / No. of Pax / Reference；"
           "在 Email Draft 选「Reconfirm / Chase (催复)」上传。")
