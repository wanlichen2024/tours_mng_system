# 把 Final Check 并进你现有的 Streamlit 应用

目标：去掉日历首页，只保留 **Email Draft**，再加一页 **Final Check**。

## 改完之后的目录

```
your-app/
├── app.py                     ← 换成导航入口（见下）
├── pages/
│   ├── email_draft.py         ← 保留，改两处（见下）
│   ├── checking_list.py       ← 新增（Checking List PDF → 操作表）
│   ├── mail_send.py           ← 新增（核对后经 Gmail 发到工作邮箱）
│   ├── mail_assistant.py      ← 新增（邮件助手：上传→摘要→对话）
│   └── final_check.py         ← 新增
├── core/                      ← 新增（整个目录复制过去）
│   ├── __init__.py
│   ├── extract.py
│   ├── check.py
│   ├── ai.py
│   ├── report.py
│   ├── pipeline.py
│   ├── checking.py            ← Checking List 解析 / 操作表生成
│   ├── mailer.py              ← 邮件拼装 + Gmail SMTP 发送
│   ├── mail.py                ← 邮件解析 / 分类 / 检索问答
│   ├── llm.py                 ← 通用 LLM 调用
│   └── models.py
├── archive/
│   └── calendar.py            ← 原 app.py 的日历代码挪到这里（可选）
├── utils/db.py                ← 不动
├── requirements.txt           ← 加 4 个包
└── .streamlit/secrets.toml    ← 加 3 个 key
```

`archive/` 不要写成 `pages/archive/`，只要不在 `pages/` 下就不会被当成页面。

## 1. 替换 app.py

原 app.py 里的日历、KPI、Supabase 查询全部搬走，入口只保留导航：

```python
import streamlit as st

st.set_page_config(page_title="Operations Toolkit", page_icon="🧭", layout="wide")

pages = [
    st.Page("pages/email_draft.py", title="Email Draft", icon="📧", default=True),
    st.Page("pages/checking_list.py", title="Checking List", icon="📄"),
    st.Page("pages/mail_send.py", title="Gmail 发信", icon="✉️"),
    st.Page("pages/mail_assistant.py", title="邮件助手", icon="📥"),
    st.Page("pages/final_check.py", title="Final Check", icon="🧭"),
]
st.navigation(pages).run()
```

三点要注意：

- `st.set_page_config()` **只能出现一次**，放在入口。页里再调用会报 `set_page_config() can only be called once`。
- 用了 `st.navigation` 之后，`pages/` 里没有被 `st.Page` 引用的文件不会再自动出现在侧边栏——日历代码就算留在 `pages/` 也不显示，但建议还是移走，避免误导。
- 需要 **Streamlit ≥ 1.36**。你的代码用了 `st.container(border=True)`，说明至少 1.29；先 `streamlit --version` 确认一下。

<details>
<summary>版本 < 1.36 的备选方案（传统多页）</summary>

把 `pages/email_draft.py` 的**全部内容**粘进 `app.py`（它就成了首页），`pages/` 下只保留 `final_check.py`。
侧边栏会显示两个条目，首页名字取自脚本名（`app`），无法自定义，可接受就用这个方案。
</details>

## 2. 新增 pages/final_check.py

直接用 `integrate/pages/final_check.py`。它和独立版只有三处差别：

1. 删掉了 `st.set_page_config`（交给入口）。
2. 加了 `sys.path` 引导 —— `pages/` 下的脚本默认不在项目根目录的 `sys.path` 上，不补就会 `ModuleNotFoundError: No module named 'core'`。
3. `st.session_state["res"]` 改成 `"fc_res"`，避免和 email 页的 key 撞车。

## 3. 改 pages/email_draft.py（两处）

**a) 删掉 `import pyperclip` 和复制按钮**

`pyperclip` 复制的是**服务器**的剪贴板，你在浏览器里点不会有任何反应，在 Streamlit Cloud 上还会因为无剪贴板环境报错。改成：

```python
st.success(f"Generated {len(emails)} email(s).")
st.caption("点击每个代码块右上角的复制图标即可复制到本机剪贴板。")
with st.expander("View generated emails", expanded=True):
    for email in emails:
        st.code(email, language="text")
```

`st.code` 代码块右上角自带复制按钮，是浏览器端复制的，能真正复制到你电脑。

**b) 顺手修掉的三个小问题**

| 位置 | 原来 | 改成 |
|---|---|---|
| 开头 | `import streamlit as st` 写了两次 | 保留一次 |
| 结尾 | `"\n" + "="*50 + "\n".join(emails)`（分隔线只在最前面出现一次） | `("\n" + "="*50 + "\n").join(emails)`，每封之间都有分隔线 |
| 入口 | `print("DEBUG: st.secrets keys:", ...)` | 删掉（会打到服务器日志，且暴露 key 名称） |

## 4. requirements.txt

```txt
streamlit>=1.36
pandas
supabase
python-docx>=1.1
openpyxl>=3.1
pdfplumber>=0.11
pypdf>=4.2
```

`pyperclip` 可以从依赖里删掉。邮件助手不需要新依赖，只用标准库解析 eml。
（预订台账页已撤除，不再需要 gspread / google-auth / GDRIVE_CREDENTIALS。）

Gmail 发信页需要三个 secrets：`GMAIL_ADDRESS`、`GMAIL_APP_PASSWORD`（Google 账号 → 安全性 → 应用专用密码，
需先开两步验证）、`WORK_EMAIL`（接收邮件的公司邮箱）。

## 5. secrets

```toml
SUPABASE_URL = "..."
SUPABASE_KEY = "..."
DEEPSEEK_API_KEY = "sk-..."
AI_BASE_URL = "https://api.deepseek.com"
AI_MODEL = "deepseek-chat"
```

Final Check 页的 AI 开关默认按有没有 key 决定；没填 key 也能用，只是退化成纯规则核对（人数、房数、时间、确认号、漏发券、航班时刻仍会查）。

## 6. 验证

```bash
streamlit run app.py
```

- 侧边栏出现 Email Draft / Final Check 两项，默认进 Email Draft。
- Email Draft 选一个类型、传 CSV，能生成邮件、能点代码块复制、能下载 txt。
- Final Check 传「中文行程 + 操作表 + Voucher PDF」，点开始核对，出现四级指标与四个 tab。

## 常见问题

**`ModuleNotFoundError: No module named 'core'`**
`pages/final_check.py` 顶部的 `sys.path` 那几行被删了，或 `core/` 没有放在项目根目录。

**页面串味 / 上一次结果还在**
两页共用 `st.session_state`。Final Check 用的 key 是 `fc_res`，email 页不要再定义同名 key。想清空结果，侧边栏加个按钮 `st.session_state.pop("fc_res", None); st.rerun()`。

**`st.set_page_config() can only be called once`**
`final_check.py` 里还留着那行，删掉。

**PDF 解析报错**
优先装 `pdfplumber`；装不上会自动退回系统 `pdftotext`，再退回 `pypdf`。Streamlit Cloud 上 `pdfplumber` 一般都能装上。
