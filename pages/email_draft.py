"""Email Draft 页（原 pages/email_draft.py）。

改动很小，只有两处：
1. 去掉 `import pyperclip` —— 它复制的是服务器剪贴板，不是用户电脑的；
   Streamlit 的 st.code 代码块右上角自带复制按钮，直接用它。
2. 去掉每个邮件下面的 Copy 按钮（原来点了只会复制到服务器）。
"""
import re
from datetime import date as _date

import pandas as pd
import streamlit as st

DEFAULT_YEAR = _date.today().year

SIGNATURE = ("Lili Chen\n\nOperator\nPioneer Travel\nlili@pioneertravel.co.nz")


def add_signature(text: str) -> str:
    text = text.rstrip()
    if "Best regards" not in text:
        text += "\n\nBest regards,"
    return text + "\n\n" + SIGNATURE + "\n"


def _has_year(text: str) -> bool:
    return bool(re.search(r"(?:19|20)\d{2}", text))


def with_year(value) -> str:
    """日期里没写年份就补默认年份；已经有 2027 这类年份的保持不动。"""
    s = str(value).strip()
    if not s or s.lower() in ("nan", "nat", "none"):
        return ""
    return s if _has_year(s) else f"{s} {DEFAULT_YEAR}"


_DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y",
                 "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%y", "%d-%b-%y", "%d %b %y",
                 "%d %B %y", "%b %d %Y", "%b %d, %Y")


def to_datetime(value):
    """20/11/2026、2027-11-20、20 Nov、20/12/27、Nov 20, 2027 都能解析，失败返回 NaT。"""
    s = with_year(value)
    if not s:
        return pd.NaT
    for fmt in _DATE_FORMATS:
        dt = pd.to_datetime(s, format=fmt, errors="coerce")
        if pd.notna(dt):
            return dt
    for dayfirst in (True, False):
        dt = pd.to_datetime(s, dayfirst=dayfirst, errors="coerce")
        if pd.notna(dt):
            return dt
    return pd.NaT


def fmt_date(d) -> str:
    return d.strftime("%d %B %Y") if pd.notna(d) else ""

st.subheader("📧 Generate Email Drafts from CSV")
st.markdown("""
    **Select email type and upload a CSV file.**  
    The CSV should follow the required column structure for each type.
    """)

email_type = st.selectbox("Email Type", [
    "Chinese Meal (订中餐)",
    "Western Meal (订西餐)",
    "Attraction New Booking (景点新预定)",
    "Attraction Amendment (景点Amend)",
    "Hotel New Booking (酒店新预定)",
    "Hotel Room List (酒店名单)",
    "Hotel Amendment (酒店Amendment)",
    "Attraction Reconfirm (景点Reconfirm)",
    "Reconfirm / Chase (催复)",
])

uploaded_file = st.file_uploader("Choose CSV file", type=["csv"])

if uploaded_file is not None:
    df = pd.read_csv(uploaded_file, dtype=str, keep_default_na=False)
    st.write("Preview (first 5 rows):")
    st.dataframe(df.head())

    st.caption(f"Detected columns: {list(df.columns)}")

    # 自动从文件名提取 tour_code（取第一个空格前的部分）
    tour_code = uploaded_file.name.replace(".csv", "").split(" ")[0]
    st.info(f"Tour Code extracted: {tour_code}")

    emails = []
    success = True

    try:
        if email_type == "Chinese Meal (订中餐)":
            required = ["Restaurant", "Date", "Time", "Product", "No. of Pax"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                st.error(f"Missing columns: {missing}")
                success = False
            else:
                for _, row in df.iterrows():
                    time_str = str(row["Time"]).replace("#", "").strip()
                    date_clean = str(row["Date"]).strip()
                    date_str = f"{time_str} at {with_year(date_clean)}"
                    pax = str(row["No. of Pax"]).strip() if pd.notna(row["No. of Pax"]) else "N/A"
                    email = f"""
Restaurant: ********{row['Restaurant']}*******

Hello, 请订餐:

Tour code: {tour_code}
Date: {date_str}
Product: {row['Product']}
Pax: {pax}

"""
                    emails.append(email)

        elif email_type == "Western Meal (订西餐)":
            required = ["Restaurant", "Date", "Time", "Product", "No. of Pax"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                st.error(f"Missing columns: {missing}")
                success = False
            else:
                for _, row in df.iterrows():
                    time_str = str(row["Time"]).replace("#", "").strip()
                    date_clean = str(row["Date"]).strip()
                    date_time_str = f"{time_str} at {with_year(date_clean)}"
                    pax = str(row["No. of Pax"]).strip() if pd.notna(row["No. of Pax"]) else "N/A"
                    email = f"""
Restaurant: ********{row['Restaurant']}*******

Subject: {tour_code} New Booking - {row['Restaurant']}

Dear reservation,

Please kindly process the below new booking.
I look forward to your confirmation.

Tour code: {tour_code}
Date and Time: {date_time_str}
Product: {row['Product']}
Pax: {pax}

Best regards

"""
                    emails.append(email)

        elif email_type == "Attraction New Booking (景点新预定)":
            required = ["Attraction", "Date", "Time", "Product", "No. of Pax"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                st.error(f"Missing columns: {missing}")
                success = False
            else:
                for _, row in df.iterrows():
                    time_str = str(row["Time"]).replace("#", "").strip()
                    date_clean = str(row["Date"]).strip()
                    date_time_str = f"{time_str} at {with_year(date_clean)}"
                    pax = str(row["No. of Pax"]).strip() if pd.notna(row["No. of Pax"]) else "N/A"
                    email = f"""
Company: ********{row['Attraction']}*******

Subject: {tour_code} New Booking - {row['Attraction']}

Dear reservation,

Please kindly process the below new booking.
I look forward to your confirmation.

Tour code: {tour_code}
Date and Time: {date_time_str}
Product: {row['Product']}
Pax: {pax}

Best regards

"""
                    emails.append(email)

        elif email_type == "Attraction Amendment (景点Amend)":
            required = ["Attraction", "Date", "Time", "Product", "No. of Pax", "Reference"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                st.error(f"Missing columns: {missing}")
                success = False
            else:
                for _, row in df.iterrows():
                    time_str = str(row["Time"]).replace("#", "").strip()
                    date_clean = str(row["Date"]).strip()
                    date_time_str = f"{time_str} at {with_year(date_clean)}"
                    pax = str(row["No. of Pax"]).strip() if pd.notna(row["No. of Pax"]) else "N/A"
                    email = f"""
Company: ********{row['Attraction']}*******

Subject: {tour_code} Amendment - {row['Attraction']}

Dear reservation,

Please kindly amend the below booking.
I look forward to your confirmation.

Tour code: {tour_code}
Reference: {row['Reference']}
Date and Time: {date_time_str}
Product: {row['Product']}
Pax: {pax}

Best regards

"""
                    emails.append(email)

        elif email_type == "Hotel New Booking (酒店新预定)":
            required = ["Hotel", "Date", "No. of Room"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                st.error(f"Missing columns: {missing}")
                success = False
            else:
                df["Date_dt"] = df["Date"].apply(to_datetime)
                bad = df["Date_dt"].isna()
                if bad.any():
                    st.warning(f"{int(bad.sum())} 行日期无法识别，已跳过：" +
                               "、".join(df.loc[bad, "Date"].astype(str).unique()[:5]))
                    df = df[~bad]
                df = df.sort_values("Date_dt")
                # 新预定没有 Reference，按酒店汇总：一个酒店一封询价邮件
                if df.empty:
                    st.warning("没有可用的日期，请检查 Date 列。")
                for hotel_name, group in df.groupby("Hotel"):
                    group_sorted = group.sort_values("Date_dt")
                    check_in = group_sorted["Date_dt"].iloc[0]
                    check_out = group_sorted["Date_dt"].iloc[-1] + pd.Timedelta(days=1)
                    room_type = " + ".join(
                        group_sorted["No. of Room"].dropna().astype(str).unique())
                    email = f"""
Subject: {tour_code} New Booking - {hotel_name}

Dear reservation,

Please kindly check the below date room availability.
I look forward to your response.

Tour code: {tour_code}
Check in: {fmt_date(check_in)}
Check out: {fmt_date(check_out)}
Room Type: {room_type}

"""
                    emails.append(email)

        elif email_type == "Hotel Room List (酒店名单)":
            required = ["Hotel", "Date", "No. of Room", "Product", "Reference"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                st.error(f"Missing columns: {missing}")
                success = False
            else:
                df["Date_dt"] = df["Date"].apply(to_datetime)
                bad = df["Date_dt"].isna()
                if bad.any():
                    st.warning(f"{int(bad.sum())} 行日期无法识别，已跳过：" +
                               "、".join(df.loc[bad, "Date"].astype(str).unique()[:5]))
                    df = df[~bad]
                df = df.sort_values("Date_dt")
                df["Ref_tmp"] = df["Reference"].fillna("")
                df.loc[df["Ref_tmp"] == "", "Ref_tmp"] = (
                    df["Hotel"] + "_" + df["No. of Room"].astype(str))
                grouped = df.groupby("Ref_tmp") if not df.empty else []
                for ref, group in grouped:
                    group_sorted = group.sort_values("Date_dt")
                    check_in = group_sorted["Date_dt"].iloc[0]
                    check_out = group_sorted["Date_dt"].iloc[-1] + pd.Timedelta(days=1)
                    room_type = " + ".join(
                        group_sorted["No. of Room"].dropna().astype(str).unique())
                    reference = (group_sorted["Reference"].iloc[0]
                                 if pd.notna(group_sorted["Reference"].iloc[0]) else "N/A")
                    hotel_name = group_sorted["Hotel"].iloc[0]
                    product = group_sorted["Product"].iloc[0]
                    email = f"""
Subject: {tour_code} Room list - {hotel_name}

Dear reservation,

Please kindly find the below room list.
I look forward to your confirmation.

Tour code: {tour_code}
Check in: {fmt_date(check_in)}
Check out: {fmt_date(check_out)}
Item : {product}
Reference: {reference}
Room Type: {room_type}

"""
                    emails.append(email)

        elif email_type == "Hotel Amendment (酒店Amendment)":
            required = ["Hotel", "Date", "No. of Room", "Product", "Reference"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                st.error(f"Missing columns: {missing}")
                success = False
            else:
                df["Date_dt"] = df["Date"].apply(to_datetime)
                bad = df["Date_dt"].isna()
                if bad.any():
                    st.warning(f"{int(bad.sum())} 行日期无法识别，已跳过：" +
                               "、".join(df.loc[bad, "Date"].astype(str).unique()[:5]))
                    df = df[~bad]
                df = df.sort_values("Date_dt")
                df["Ref_tmp"] = df["Reference"].fillna("")
                df.loc[df["Ref_tmp"] == "", "Ref_tmp"] = (
                    df["Hotel"] + "_" + df["No. of Room"].astype(str))
                grouped = df.groupby("Ref_tmp") if not df.empty else []
                for ref, group in grouped:
                    group_sorted = group.sort_values("Date_dt")
                    check_in = group_sorted["Date_dt"].iloc[0]
                    check_out = group_sorted["Date_dt"].iloc[-1] + pd.Timedelta(days=1)
                    room_type = " + ".join(
                        group_sorted["No. of Room"].dropna().astype(str).unique())
                    reference = (group_sorted["Reference"].iloc[0]
                                 if pd.notna(group_sorted["Reference"].iloc[0]) else "N/A")
                    hotel_name = group_sorted["Hotel"].iloc[0]
                    product = group_sorted["Product"].iloc[0]
                    email = f"""
Subject: {tour_code} Amendment - {hotel_name}

Dear reservation:

Please kindly amend the below booking.
I look forward to your confirmation.

Tour code: {tour_code}
Check in: {fmt_date(check_in)}
Check out: {fmt_date(check_out)}
Reference: {reference}
Room Type: {room_type}

Best regards

"""
                    emails.append(email)

        elif email_type == "Attraction Reconfirm (景点Reconfirm)":
            required = ["Attraction", "Date", "Time", "Product", "No. of Pax", "Reference"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                st.error(f"Missing columns: {missing}")
                success = False
            else:
                for _, row in df.iterrows():
                    time_str = str(row["Time"]).replace("#", "").strip()
                    date_clean = str(row["Date"]).strip()
                    date_time_str = f"{time_str} at {with_year(date_clean)}"
                    pax = str(row["No. of Pax"]).strip() if pd.notna(row["No. of Pax"]) else "N/A"
                    email = f"""
Company: ********{row['Attraction']}*******

Subject: {tour_code} Reconfirm - {row['Attraction']}

Dear reservation,

Please kindly reconfirm the below booking detail.
I look forward to your confirmation.

Tour code: {tour_code}
Reference: {row['Reference']}
Date and Time: {date_time_str}
Product: {row['Product']}
Pax: {pax}

Best regards

"""
                    emails.append(email)

        elif email_type == "Reconfirm / Chase (催复)":
            required = ["Supplier", "Date", "Product"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                st.error(f"Missing columns: {missing}")
                success = False
            else:
                for _, row in df.iterrows():
                    supplier = str(row["Supplier"]).strip()
                    lines = [f"Date: {with_year(row['Date'])}"]
                    if "Time" in df.columns and str(row.get("Time", "")).strip():
                        lines.append(f"Time: {str(row['Time']).strip()}")
                    lines.append(f"Product: {str(row['Product']).strip()}")
                    if "No. of Pax" in df.columns and str(row.get("No. of Pax", "")).strip():
                        lines.append(f"Pax: {str(row['No. of Pax']).strip()}")
                    if "Reference" in df.columns and str(row.get("Reference", "")).strip():
                        lines.append(f"Reference: {str(row['Reference']).strip()}")
                    email = f"""
Subject: {tour_code} Reconfirm - {supplier}

Dear reservation,

Could you kindly reconfirm the below booking? We have not yet received your confirmation.
I look forward to your reply.

Tour code: {tour_code}
Supplier: {supplier}
{chr(10).join(lines)}

"""
                    emails.append(email)

    except Exception as e:
        st.error(f"Error processing file: {e}")
        success = False

    if success and emails:
        emails = [add_signature(e) for e in emails]
        st.success(f"Generated {len(emails)} email(s).")
        st.caption("点击每个代码块右上角的复制图标即可复制到本机剪贴板。")
        with st.expander("View generated emails", expanded=True):
            for i, email in enumerate(emails):
                st.code(email, language="text")
        all_emails_text = ("\n" + "=" * 50 + "\n").join(emails)
        st.download_button(
            label="📥 Download all emails as .txt",
            data=all_emails_text,
            file_name=f"{email_type.replace(' ', '_')}_{tour_code}.txt",
            mime="text/plain",
        )
    elif success and not emails:
        st.warning("No valid data found in CSV. Check column names or data content.")
