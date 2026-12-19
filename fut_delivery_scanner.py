import streamlit as st
import os
import pandas as pd
import numpy as np
import zipfile
import io
import re
import json
import time
import urllib.parse
import datetime as dt
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed
from fyers_apiv3 import fyersModel

st.set_page_config(
    page_title="Fut & Delivery AI Scanner",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    .block-container { padding-top: 1.2rem; padding-bottom: 2rem; }
    .section-card {
        background-color: #1e293b;
        color: #f8fafc;
        border: 1px solid #334155;
        border-radius: 10px;
        padding: 14px 18px;
        margin-bottom: 12px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.2);
    }
    .badge-count {
        background-color: #1d4ed8;
        color: #ffffff;
        border: 1px solid #3b82f6;
        padding: 3px 12px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 600;
        float: right;
    }
</style>
""", unsafe_allow_html=True)

if "fyers_jwt_token" not in st.session_state:
    st.session_state["fyers_jwt_token"] = ""

def get_default_active_date(today_dt: dt.date) -> dt.date:
    if today_dt.weekday() == 5:
        return today_dt - dt.timedelta(days=1)
    elif today_dt.weekday() == 6:
        return today_dt - dt.timedelta(days=2)
    return today_dt

def is_eod_finalized(target_dt: dt.date) -> bool:
    now_ist = dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    today_ist = now_ist.date()
    if target_dt < today_ist:
        return True
    if target_dt == today_ist and now_ist.time() >= dt.time(15, 30):
        return True
    return False

def is_live_market_session(target_dt: dt.date) -> bool:
    now_ist = dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    if target_dt != now_ist.date():
        return False
    return dt.time(9, 15) <= now_ist.time() < dt.time(15, 30)

@st.cache_data(ttl=86400, show_spinner=False)
@st.cache_data(ttl=86400, show_spinner=False)
def fetch_fyers_lot_sizes() -> dict:
    try:
        url = "https://fyers.in"
        df_sym = pd.read_csv(url, header=None, low_memory=False)
        fut_rows = df_sym[df_sym[9].astype(str).str.endswith("FUT", na=False)].copy()
        fut_rows["sym"] = fut_rows[13].astype(str).str.strip()
        fut_rows["lot"] = pd.to_numeric(fut_rows[3], errors="coerce").fillna(1.0)
        fut_rows = fut_rows[fut_rows["lot"] > 1]
        return fut_rows.groupby("sym")["lot"].first().to_dict()
    except Exception:
        return {}

def extract_date_from_filename(filename: str):
    m_dmy = re.search(r'(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)', filename)
    if m_dmy:
        try:
            return dt.date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))
        except ValueError:
            pass
    m_ymd = re.search(r'(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)', filename)
    if m_ymd:
        try:
            return dt.date(int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3)))
        except ValueError:
            pass
    return None

def read_uploaded_csv_or_zip(uploaded_file):
    name = uploaded_file.name.lower()
    raw_bytes = uploaded_file.read()
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            csv_names = [f for f in zf.namelist() if f.lower().endswith((".csv", ".dat"))]
            if not csv_names:
                return None, uploaded_file.name
            with zf.open(csv_names[0]) as f:
                return f.read(), csv_names[0]
    return raw_bytes, uploaded_file.name

def parse_fo_udiff(raw_bytes: bytes, filename: str) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw_bytes), low_memory=False)
    df.columns = [c.strip() for c in df.columns]

    col_aliases = {
        "FinInstrmTp": ["FinInstrmTp", "INSTRUMENT"],
        "TckrSymb": ["TckrSymb", "SYMBOL"],
        "TradDt": ["TradDt", "TIMESTAMP"],
        "XpryDt": ["XpryDt", "EXPIRY_DT"],
        "ClsPric": ["ClsPric", "CLOSE"],
        "PrvsClsgPric": ["PrvsClsgPric", "PREV_CL", "PRVS_CLSG_PRIC"],
        "OpnIntrst": ["OpnIntrst", "OPEN_INT"],
        "ChngInOpnIntrst": ["ChngInOpnIntrst", "CHG_IN_OI"],
        "TtlTradgVol": ["TtlTradgVol", "CONTRACTS", "TTL_TRADG_VOL"],
        "NewBrdLotSz": ["NewBrdLotSz", "BrdLotSz", "LOT_SIZE"]
    }

    rename_to_std = {}
    for std_col, candidates in col_aliases.items():
        for cand in candidates:
            if cand in df.columns:
                rename_to_std[cand] = std_col
                break
    df = df.rename(columns=rename_to_std)

    if "FinInstrmTp" not in df.columns or "TckrSymb" not in df.columns:
        return pd.DataFrame()

    fut = df[df["FinInstrmTp"].isin(["STF", "IDF", "FUTSTK", "FUTIDX"])].copy()
    if fut.empty:
        return pd.DataFrame()

    fut["FinInstrmTp"] = fut["FinInstrmTp"].replace({"FUTSTK": "STF", "FUTIDX": "IDF"})
    fut["TradDt"] = pd.to_datetime(fut["TradDt"]).dt.date
    fut["XpryDt"] = pd.to_datetime(fut["XpryDt"]).dt.date
    fut["TckrSymb"] = fut["TckrSymb"].astype(str).str.strip()

    for col in ["ClsPric", "PrvsClsgPric", "HghPric", "LwPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "NewBrdLotSz"]:
        if col not in fut.columns:
            fut[col] = 0.0
        else:
            fut[col] = pd.to_numeric(fut[col], errors="coerce").fillna(0.0)

    fut = fut.sort_values(["TradDt", "TckrSymb", "XpryDt"])
    fut["ExpRank"] = fut.groupby(["TradDt", "TckrSymb"]).cumcount() + 1

    near = fut[fut["ExpRank"] == 1].copy()
    near["Price_Chg_Pct"] = np.where(
        near["PrvsClsgPric"] > 0,
        ((near["ClsPric"] - near["PrvsClsgPric"]) / near["PrvsClsgPric"]) * 100.0,
        0.0
    )

    near_clean = near[[
        "TradDt", "TckrSymb", "FinInstrmTp", "XpryDt", "ClsPric", "HghPric", "LwPric", "Price_Chg_Pct",
        "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "NewBrdLotSz"
    ]].rename(columns={
        "XpryDt": "Near_Expiry",
        "ClsPric": "Near_Close",
        "HghPric": "Near_High",
        "LwPric": "Near_Low",
        "OpnIntrst": "Near_OI",
        "ChngInOpnIntrst": "Near_OI_Chg",
        "TtlTradgVol": "Near_Vol",
        "NewBrdLotSz": "Lot_Size"
    })

    comb = fut[fut["ExpRank"].isin([1, 2])].groupby(["TradDt", "TckrSymb"], as_index=False).agg(
        Comb_OI=("OpnIntrst", "sum"),
        Comb_OI_Chg=("ChngInOpnIntrst", "sum"),
        Comb_Vol=("TtlTradgVol", "sum")
    )

    nxt = fut[fut["ExpRank"] == 2][["TradDt", "TckrSymb", "XpryDt"]].rename(columns={"XpryDt": "Next_Expiry"})
    return near_clean.merge(comb, on=["TradDt", "TckrSymb"], how="left").merge(nxt, on=["TradDt", "TckrSymb"], how="left")

def parse_cm_delivery(raw_bytes: bytes, filename: str) -> pd.DataFrame:
    """Parses sec_bhavdata_full_*.csv and MTO_*.DAT deliverable position files."""
    text = raw_bytes.decode("utf-8", errors="ignore")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return pd.DataFrame()

    file_dt = extract_date_from_filename(filename)
    header_upper = lines[0].upper()

    if "SYMBOL" in header_upper and ("DELIV_QTY" in header_upper or "DELIV_PER" in header_upper):
        try:
            df = pd.read_csv(io.BytesIO(raw_bytes), low_memory=False)
            df.columns = [c.strip().upper() for c in df.columns]

            if "SERIES" in df.columns:
                df = df[df["SERIES"].astype(str).str.strip().isin(["EQ", "BE"])].copy()

            df["TckrSymb"] = df["SYMBOL"].astype(str).str.strip()
            if "DATE1" in df.columns:
                df["TradDt"] = pd.to_datetime(df["DATE1"].astype(str).str.strip(), dayfirst=True, errors="coerce").dt.date
                df["TradDt"] = df["TradDt"].fillna(file_dt)
            else:
                df["TradDt"] = file_dt

            df["CM_Close"] = pd.to_numeric(df.get("CLOSE_PRICE", np.nan), errors="coerce")
            df["CM_PrevClose"] = pd.to_numeric(df.get("PREV_CLOSE", np.nan), errors="coerce")
            df["CM_Traded_Qty"] = pd.to_numeric(df.get("TTL_TRD_QNTY", 0), errors="coerce").fillna(0.0)
            df["Deliv_Qty"] = pd.to_numeric(df.get("DELIV_QTY", 0), errors="coerce").fillna(0.0)
            df["Deliv_Pct"] = pd.to_numeric(df.get("DELIV_PER", 0), errors="coerce").fillna(0.0)
            df["CM_Price_Chg_Pct"] = np.where(
                df["CM_PrevClose"].notna() & (df["CM_PrevClose"] > 0),
                ((df["CM_Close"] - df["CM_PrevClose"]) / df["CM_PrevClose"]) * 100.0,
                np.nan
            )
            return df[["TradDt", "TckrSymb", "CM_Close", "CM_Price_Chg_Pct", "CM_Traded_Qty", "Deliv_Qty", "Deliv_Pct"]].dropna(subset=["TradDt"])
        except Exception:
            pass

    # MTO_DDMMYYYY.DAT format (Record Type 20)
    records = []
    for line in lines:
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 7 and parts[0] == "20":
            sym = parts[2]
            series = parts[3]
            if series not in ["EQ", "BE"]:
                continue
            try:
                trd_qty = float(parts[4])
                deliv_qty = float(parts[5])
                deliv_pct = float(parts[6])
                records.append({
                    "TradDt": file_dt,
                    "TckrSymb": sym,
                    "CM_Close": np.nan,
                    "CM_Price_Chg_Pct": np.nan,
                    "CM_Traded_Qty": trd_qty,
                    "Deliv_Qty": deliv_qty,
                    "Deliv_Pct": deliv_pct
                })
            except ValueError:
                continue
    return pd.DataFrame(records).dropna(subset=["TradDt"]) if records else pd.DataFrame()

@st.cache_data(show_spinner=False)
def process_fo_files(file_payloads):
    fo_list = [parse_fo_udiff(b, n) for n, b in file_payloads]
    fo_list = [d for d in fo_list if not d.empty]
    return pd.concat(fo_list, ignore_index=True).drop_duplicates(subset=["TradDt", "TckrSymb"]) if fo_list else pd.DataFrame()

@st.cache_data(show_spinner=False)
def process_cm_files(file_payloads):
    cm_list = [parse_cm_delivery(b, n) for n, b in file_payloads]
    cm_list = [d for d in cm_list if not d.empty]
    return pd.concat(cm_list, ignore_index=True).drop_duplicates(subset=["TradDt", "TckrSymb"]) if cm_list else pd.DataFrame()

MONTH_MAP = {
    1: "JAN", 2: "FEB", 3: "MAR", 4: "APR", 5: "MAY", 6: "JUN",
    7: "JUL", 8: "AUG", 9: "SEP", 10: "OCT", 11: "NOV", 12: "DEC"
}

def build_fyers_fut_symbol(symbol: str, expiry_date: dt.date) -> str:
    if pd.isna(expiry_date):
        return ""
    yy = str(expiry_date.year)[-2:]
    mmm = MONTH_MAP[expiry_date.month]
    return f"NSE:{symbol}{yy}{mmm}FUT"

def extract_auth_code(raw_input: str) -> str:
    val = raw_input.strip()
    if "auth_code=" in val:
        parsed = urllib.parse.urlparse(val)
        qs = urllib.parse.parse_qs(parsed.query)
        if "auth_code" in qs:
            return qs["auth_code"][0]
    return val

def compute_ema_supertrend_status(cdf: pd.DataFrame) -> str:
    """Computes 200-EMA & SuperTrend (10, 3) alignment on 15-min candles."""
    if len(cdf) < 20:
        return "Insufficient Bars"
    df = cdf.copy()
    df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()

    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([
        high - low,
        (high - close.shift(1)).abs(),
        (low - close.shift(1)).abs()
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/10, adjust=False).mean()
    hl2 = (high + low) / 2.0
    upper = hl2 + 3.0 * atr
    lower = hl2 - 3.0 * atr

    in_uptrend = True
    for i in range(1, len(df)):
        if close.iloc[i] > upper.iloc[i - 1]:
            in_uptrend = True
        elif close.iloc[i] < lower.iloc[i - 1]:
            in_uptrend = False
        else:
            if in_uptrend and lower.iloc[i] < lower.iloc[i - 1]:
                lower.iloc[i] = lower.iloc[i - 1]
            if not in_uptrend and upper.iloc[i] > upper.iloc[i - 1]:
                upper.iloc[i] = upper.iloc[i - 1]

    last_close = close.iloc[-1]
    last_ema = df["ema200"].iloc[-1]
    if in_uptrend and last_close > last_ema:
        return "🟢 Bullish (Above ST & 200EMA)"
    elif not in_uptrend and last_close < last_ema:
        return "🔴 Bearish (Below ST & 200EMA)"
    return "🟡 Mixed / Pullback"

def fetch_dual_tf_trend(fyers, f_sym: str, active_dt: dt.date, trend_15m: str) -> str:
    """Combines 15-min ST+200EMA with 5-min ST+200EMA on the active session."""
    if "Bullish" not in trend_15m and "Bearish" not in trend_15m:
        return trend_15m
    try:
        r_from = (active_dt - dt.timedelta(days=5)).strftime("%Y-%m-%d")
        r_to = active_dt.strftime("%Y-%m-%d")
        res5 = fyers.history(data={
            "symbol": f_sym, "resolution": "5", "date_format": "1",
            "range_from": r_from, "range_to": r_to, "cont_flag": "1"
        })
        if res5.get("s") == "ok" and res5.get("candles"):
            c5 = pd.DataFrame(res5["candles"], columns=["ts", "open", "high", "low", "close", "volume"])
            t5 = compute_ema_supertrend_status(c5)
            if "Bullish" in trend_15m and "Bullish" in t5:
                return "🟢 5m+15m Bullish (ST+200EMA)"
            elif "Bearish" in trend_15m and "Bearish" in t5:
                return "🔴 5m+15m Bearish (ST+200EMA)"
    except Exception:
        pass
    return trend_15m

def fetch_single_symbol_intraday(fyers, sym: str, near_exp: dt.date, next_exp: dt.date, lot_size: float, prev_dt: dt.date, active_dt: dt.date, mode: str):
    symbols_to_fetch = [build_fyers_fut_symbol(sym, near_exp)]
    if mode == "Combined (Near + Next Month)" and pd.notna(next_exp):
        symbols_to_fetch.append(build_fyers_fut_symbol(sym, next_exp))

    divisor = float(lot_size) if (pd.notna(lot_size) and float(lot_size) > 1) else 1.0
    # Fetch 12 calendar days so 200-EMA on 15-min candles is well-warmed
    range_from = (prev_dt - dt.timedelta(days=12)).strftime("%Y-%m-%d")
    range_to = active_dt.strftime("%Y-%m-%d")

    tot_prev_late_vol = tot_prev_late_oi_chg = 0.0
    tot_morn_vol = tot_morn_oi_chg = 0.0
    tot_eve_vol = tot_eve_oi_chg = 0.0
    prev_close = morn_end_close = day_end_close = np.nan
    trend_status = "—"

    for f_sym in symbols_to_fetch:
        if not f_sym:
            continue
        payload = {
            "symbol": f_sym,
            "resolution": "15",
            "date_format": "1",
            "range_from": range_from,
            "range_to": range_to,
            "cont_flag": "1",
            "oi_flag": "1"
        }
        try:
            res = fyers.history(data=payload)
            if res.get("s") != "ok" or not res.get("candles"):
                continue

            cols = ["ts", "open", "high", "low", "close", "volume", "oi"]
            sample_len = len(res["candles"][0])
            cdf = pd.DataFrame(res["candles"], columns=cols[:sample_len])
            if "oi" not in cdf.columns:
                cdf["oi"] = 0.0

            cdf["dt_ist"] = pd.to_datetime(cdf["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
            cdf["date"] = cdf["dt_ist"].dt.date
            cdf["time"] = cdf["dt_ist"].dt.time
            cdf = cdf.sort_values("dt_ist").reset_index(drop=True)
            cdf["oi_chg"] = cdf["oi"].diff().fillna(0.0)

            p_late = cdf[(cdf["date"] == prev_dt) & (cdf["time"] >= dt.time(14, 0)) & (cdf["time"] <= dt.time(15, 40))]
            tot_prev_late_vol += p_late["volume"].sum()
            tot_prev_late_oi_chg += p_late["oi_chg"].sum()

            a_morn = cdf[(cdf["date"] == active_dt) & (cdf["time"] >= dt.time(9, 15)) & (cdf["time"] < dt.time(14, 0))]
            tot_morn_vol += a_morn["volume"].sum()
            tot_morn_oi_chg += a_morn["oi_chg"].sum()

            a_eve = cdf[(cdf["date"] == active_dt) & (cdf["time"] >= dt.time(14, 0)) & (cdf["time"] <= dt.time(15, 40))]
            tot_eve_vol += a_eve["volume"].sum()
            tot_eve_oi_chg += a_eve["oi_chg"].sum()

            if f_sym == symbols_to_fetch[0]:
                prev_day_df = cdf[cdf["date"] == prev_dt]
                act_day_df = cdf[cdf["date"] == active_dt]
                if not prev_day_df.empty:
                    prev_close = prev_day_df["close"].iloc[-1]
                if not a_morn.empty:
                    morn_end_close = a_morn["close"].iloc[-1]
                if not act_day_df.empty:
                    day_end_close = act_day_df["close"].iloc[-1]
                trend_status = compute_ema_supertrend_status(cdf[cdf["date"] <= active_dt])
                trend_status = fetch_dual_tf_trend(fyers, f_sym, active_dt, trend_status)
        except Exception:
            continue

    morn_price_chg = ((morn_end_close - prev_close) / prev_close * 100.0) if (pd.notna(morn_end_close) and pd.notna(prev_close) and prev_close > 0) else np.nan
    eod_price_chg = ((day_end_close - prev_close) / prev_close * 100.0) if (pd.notna(day_end_close) and pd.notna(prev_close) and prev_close > 0) else np.nan

    return {
        "Symbol": sym,
        "Date": active_dt.strftime("%d/%m/%Y"),
        "Lot_Size": int(divisor),
        "Trend (ST+200EMA)": trend_status,
        "Fyers_Prev_Close": round(prev_close, 2) if pd.notna(prev_close) else np.nan,
        "Fyers_Act_Close": round(day_end_close, 2) if pd.notna(day_end_close) else np.nan,
        "Morn Price Chg %": round(morn_price_chg, 2) if pd.notna(morn_price_chg) else np.nan,
        "Price Chg %": round(eod_price_chg, 2) if pd.notna(eod_price_chg) else np.nan,
        "Prev Late Vol (2-3:40)": int(round(tot_prev_late_vol / divisor)),
        "Prev Late OI (2-3:40)": int(round(tot_prev_late_oi_chg / divisor)),
        "Morning Vol Chg (9:15-2:00)": int(round(tot_morn_vol / divisor)),
        "Morning OI Chg (9:15-2:00)": int(round(tot_morn_oi_chg / divisor)),
        "Late Vol Chg (2:00-3:40)": int(round(tot_eve_vol / divisor)),
        "Late OI Chg (2:00-3:40)": int(round(tot_eve_oi_chg / divisor)),
    }

def run_fyers_batch_scan(fyers, ref_df: pd.DataFrame, prev_dt: dt.date, active_dt: dt.date, mode: str) -> pd.DataFrame:
    results = []
    progress = st.progress(0, text=f"Fetching Fyers intraday data for {active_dt.strftime('%d/%m/%Y')} vs {prev_dt.strftime('%d/%m/%Y')}...")
    rows = ref_df.to_dict("records")
    total = len(rows)

    batch_size = 8
    for i in range(0, total, batch_size):
        batch = rows[i:i + batch_size]
        with ThreadPoolExecutor(max_workers=batch_size) as executor:
            futures = [
                executor.submit(
                    fetch_single_symbol_intraday,
                    fyers,
                    r["TckrSymb"],
                    r["Near_Expiry"],
                    r.get("Next_Expiry", pd.NaT),
                    r.get("Lot_Size", 1.0),
                    prev_dt,
                    active_dt,
                    mode
                )
                for r in batch
            ]
            for fut in as_completed(futures):
                results.append(fut.result())
        progress.progress(min((i + batch_size) / total, 1.0), text=f"Scanned {min(i + batch_size, total)}/{total} F&O symbols...")
        time.sleep(0.35)

    progress.empty()
    return pd.DataFrame(results)
ACTIONABLE_SETUPS = [
    "🚀 Strong Long Buildup",
    "🔥 Short Covering Squeeze",
    "🔻 Strong Short Buildup",
    "⚠️ Long Unwinding"
]
ALL_SETUPS = ACTIONABLE_SETUPS + ["Watchlist / Choppy"]

def classify_intraday_setup(price_pct, oi_pct):
    if pd.isna(price_pct) or pd.isna(oi_pct):
        return "Watchlist / Choppy"
    if price_pct >= 1.2 and oi_pct >= 3.0:
        return "🚀 Strong Long Buildup"
    elif price_pct >= 1.5 and oi_pct <= -2.5:
        return "🔥 Short Covering Squeeze"
    elif price_pct <= -1.2 and oi_pct >= 3.0:
        return "🔻 Strong Short Buildup"
    elif price_pct <= -1.5 and oi_pct <= -2.5:
        return "⚠️ Long Unwinding"
    return "Watchlist / Choppy"

def color_pos_neg(val):
    if pd.isna(val) or not isinstance(val, (int, float, np.integer, np.floating)):
        return ""
    if val > 0:
        return "color: #22c55e; font-weight: 600;"
    elif val < 0:
        return "color: #ef4444; font-weight: 600;"
    return "color: #94a3b8;"

# ==========================================
# SIDEBAR: FYERS AUTH & SEPARATE FILE UPLOADERS
# ==========================================
with st.sidebar:
    st.header("1. Fyers API Connection")

    fyers_client_id = st.text_input(
        "Fyers App ID (Client ID)",
        placeholder="e.g. XC4XXXXM-100"
    )

    with st.expander("🔑 Generate Today's Fyers Access Token", expanded=True):
        fyers_secret_id = st.text_input("Fyers Secret ID", type="password")
        redirect_uri = st.text_input("Redirect URI", value="https://127.0.0.1")

        if fyers_client_id and fyers_secret_id and redirect_uri:
            try:
                session_model = fyersModel.SessionModel(
                    client_id=fyers_client_id.strip(),
                    secret_key=fyers_secret_id.strip(),
                    redirect_uri=redirect_uri.strip(),
                    response_type="code",
                    grant_type="authorization_code"
                )
                login_url = session_model.generate_authcode()
                st.link_button("1. Login to Fyers & Get Auth Code", login_url, use_container_width=True)

                pasted_auth = st.text_input(
                    "2. Paste Redirect URL or Auth Code",
                    placeholder="Paste full redirected URL or auth_code..."
                )
                if st.button("3. Generate & Apply Access Token", type="primary", use_container_width=True):
                    clean_code = extract_auth_code(pasted_auth)
                    if not clean_code:
                        st.error("Please paste the redirected URL or auth code first.")
                    else:
                        session_model.set_token(clean_code)
                        resp = session_model.generate_token()
                        if resp.get("s") == "ok" and "access_token" in resp:
                            st.session_state["fyers_jwt_token"] = resp["access_token"]
                            st.success("Access Token generated and applied!")
                        else:
                            st.error(f"Token Error: {resp.get('message', resp)}")
            except Exception as e:
                st.error(f"Auth setup error: {e}")
        else:
            st.caption("Enter **App ID**, **Secret ID**, and **Redirect URI** to get the Fyers login link.")

    fyers_access_token = st.text_input(
        "Fyers Access Token (Daily JWT)",
        value=st.session_state["fyers_jwt_token"],
        type="password"
    )
    st.session_state["fyers_jwt_token"] = fyers_access_token

    auto_skip_expired = st.checkbox("Auto-Skip Expired Contracts (Bhavcopy)", value=True)

    st.divider()
    st.header("2A. Upload F&O Bhavcopy Files")
    st.caption("Upload 20–25 days of NSE F&O UDiFF Bhavcopy (`.zip` or `.csv`).")
    uploaded_fo_files = st.file_uploader(
        "Drop F&O Bhavcopy Files (.zip, .csv)",
        type=["csv", "zip"],
        accept_multiple_files=True,
        key="fo_uploader"
    )

    st.header("2B. Upload CM Delivery Files")
    st.caption("Upload `sec_bhavdata_full_*.csv` (**Full Bhavcopy and Security Deliverable data**) or `MTO_*.DAT`.")
    uploaded_cm_files = st.file_uploader(
        "Drop CM Delivery Files (.csv, .dat, .zip)",
        type=["csv", "dat", "zip"],
        accept_multiple_files=True,
        key="cm_uploader"
    )

    st.divider()
    st.header("3. Scanner Settings (Contracts / Lots)")
    oi_mode = st.radio(
        "Futures OI Calculation Mode",
        ["Current Month Futures", "Combined (Near + Next Month)"],
        index=0
    )
    min_morn_oi_lots = st.number_input("Min Morning OI Chg (Lots)", value=1500, step=100)
    morn_top_n = st.number_input("Morning Scanner Max Stocks", value=30, step=5)
    min_eve_oi_lots = st.number_input("Min Evening Late OI Chg (Lots)", value=1300, step=100)
    min_deliv_pct = st.slider("Min Delivery % (Delivery Scanner)", 20, 80, 45)
    
    st.divider()
    st.header("4. Stop-Loss & Target %")
    intra_sl_pct = st.number_input("Intraday SL % (Tab 1)", value=1.0, step=0.25, format="%.2f")
    intra_tgt_pct = st.number_input("Intraday Target % (Tab 1)", value=2.0, step=0.5, format="%.2f")
    swing_sl_pct = st.number_input("Swing SL % (Tabs 2 & 3)", value=2.5, step=0.5, format="%.2f")
    swing_tgt_pct = st.number_input("Swing Target % (Tabs 2 & 3)", value=5.0, step=0.5, format="%.2f")

# ==========================================
# TOP BANNER & FILE PROCESSING
# ==========================================
st.markdown("## 📊 Fut & Delivery AI Scanner")

if not uploaded_fo_files:
    st.info("👈 Upload your 20–25 days of **NSE F&O UDiFF Bhavcopy** files in **2A** (and **Full Bhavcopy and Security Deliverable data** in **2B**) in the sidebar to begin.")
    st.stop()

fo_payloads = [read_uploaded_csv_or_zip(uf) for uf in uploaded_fo_files]
fo_payloads = [(n, b) for b, n in fo_payloads if b]

cm_payloads = []
if uploaded_cm_files:
    raw_cm = [read_uploaded_csv_or_zip(uf) for uf in uploaded_cm_files]
    cm_payloads = [(n, b) for b, n in raw_cm if b]

fo_df = process_fo_files(fo_payloads)
cm_df = process_cm_files(cm_payloads) if cm_payloads else pd.DataFrame()

if fo_df.empty:
    st.error("No valid NSE F&O UDiFF Bhavcopy files detected in **2A**. Ensure files contain `FinInstrmTp` and `TckrSymb`.")
    st.stop()

fyers_lots_map = fetch_fyers_lot_sizes()
if fyers_lots_map:
    fo_df["Lot_Size"] = np.where(
        fo_df["Lot_Size"] > 1,
        fo_df["Lot_Size"],
        fo_df["TckrSymb"].map(fyers_lots_map).fillna(1.0)
    )

available_dates = sorted(fo_df["TradDt"].unique())
latest_bhav_date = available_dates[-1]

# ==========================================
# TOP DATE PICKERS (LIVE + HOLIDAY BACKTESTING)
# ==========================================
d_col1, d_col2, d_col3, d_col4 = st.columns([1.4, 1.4, 1.6, 1.4])

with d_col1:
    default_act = get_default_active_date(dt.date.today())
    active_date = st.date_input(
        "Active Date (Live / Backtest Day)",
        value=default_act,
        help="Pick today/next trading day for live prep, or pick any past trading day to backtest."
    )

prior_bhav_dates = [d for d in available_dates if d < active_date]
default_prev_date = prior_bhav_dates[-1] if prior_bhav_dates else latest_bhav_date

with d_col2:
    prev_ref_date = st.date_input(
        "Previous Reference Date (EOD Base)",
        value=default_prev_date,
        help="The prior trading day's EOD baseline."
    )

with d_col3:
    st.markdown(
        f"<div style='padding-top:28px; font-size:14px;'>"
        f"<b>Loaded Days:</b> <code>{len(available_dates)} F&O</code> / <code>{cm_df['TradDt'].nunique() if not cm_df.empty else 0} CM</code>"
        f"</div>",
        unsafe_allow_html=True
    )

with d_col4:
    data_source_mode = st.selectbox(
        "Data Mode",
        ["Live / Fyers Intraday Backtest", "EOD Bhavcopy Replay"]
    )

valid_snap_dates = [d for d in available_dates if d <= prev_ref_date]
snap_date_to_use = valid_snap_dates[-1] if valid_snap_dates else available_dates[0]

latest_fo_snap = fo_df[(fo_df["TradDt"] == snap_date_to_use) & (fo_df["FinInstrmTp"] == "STF")].copy()
if auto_skip_expired:
    latest_fo_snap = latest_fo_snap[latest_fo_snap["Near_Expiry"] >= active_date].copy()

prev_eod_col_label = f"EOD Price ({prev_ref_date.strftime('%d/%m/%Y')})"
act_eod_col_label = f"EOD Price ({active_date.strftime('%d/%m/%Y')})"
live_ltp_col_label = "Live Price (LTP)"

def attach_sl_target(df: pd.DataFrame, price_col: str, setup_col: str, sl_pct: float, tgt_pct: float) -> pd.DataFrame:
    out = df.copy()
    is_short = out[setup_col].astype(str).str.contains("Short Buildup|Distribution|Unwinding", case=False, na=False)
    ref_p = pd.to_numeric(out[price_col], errors="coerce")

    out["Stop Loss"] = np.where(
        ref_p.isna(), np.nan,
        np.where(is_short, ref_p * (1 + sl_pct / 100.0), ref_p * (1 - sl_pct / 100.0))
    ).round(2)

    out["Target"] = np.where(
        ref_p.isna(), np.nan,
        np.where(is_short, ref_p * (1 - tgt_pct / 100.0), ref_p * (1 + tgt_pct / 100.0))
    ).round(2)
    return out

prev_bhav_close_map = fo_df[(fo_df["TradDt"] == prev_ref_date) & (fo_df["FinInstrmTp"] == "STF")].set_index("TckrSymb")["Near_Close"].to_dict()
act_bhav_close_map = fo_df[(fo_df["TradDt"] == active_date) & (fo_df["FinInstrmTp"] == "STF")].set_index("TckrSymb")["Near_Close"].to_dict()

prev_bhav_close_map = fo_df[(fo_df["TradDt"] == prev_ref_date) & (fo_df["FinInstrmTp"] == "STF")].set_index("TckrSymb")["Near_Close"].to_dict()
act_bhav_close_map = fo_df[(fo_df["TradDt"] == active_date) & (fo_df["FinInstrmTp"] == "STF")].set_index("TckrSymb")["Near_Close"].to_dict()

def render_watchlist_buttons(symbols_series, prefix: str, date_obj: dt.date):
    syms = symbols_series.dropna().unique().tolist()
    if not syms:
        return
    c1, c2 = st.columns(2)
    with c1:
        txt_data = ",".join([f"NSE:{s}-EQ" for s in syms])
        st.download_button(
            label=f"📥 TradingView Watchlist (.txt) [{len(syms)}]",
            data=txt_data,
            file_name=f"tv_{prefix}_{date_obj.strftime('%Y%m%d')}.txt",
            mime="text/plain",
            use_container_width=True,
            key=f"tv_btn_{prefix}_{date_obj}"
        )
    with c2:
        json_data = json.dumps({
            "name": f"{prefix.upper()}_{date_obj.strftime('%d_%b')}",
            "symbols": [f"NSE:{s}-EQ" for s in syms]
        }, indent=2)
        st.download_button(
            label=f"📥 Fyers Watchlist (.json) [{len(syms)}]",
            data=json_data,
            file_name=f"fyers_{prefix}_{date_obj.strftime('%Y%m%d')}.json",
            mime="application/json",
            use_container_width=True,
            key=f"fy_btn_{prefix}_{date_obj}"
        )

def attach_sl_target(df: pd.DataFrame, price_col: str, setup_col: str, sl_pct: float, tgt_pct: float) -> pd.DataFrame:
    out = df.copy()
    is_short = out[setup_col].astype(str).str.contains("Short Buildup|Distribution|Unwinding", case=False, na=False)
    ref_p = pd.to_numeric(out[price_col], errors="coerce")

    out["Stop Loss"] = np.where(
        ref_p.isna(), np.nan,
        np.where(is_short, ref_p * (1 + sl_pct / 100.0), ref_p * (1 - sl_pct / 100.0))
    ).round(2)

    out["Target"] = np.where(
        ref_p.isna(), np.nan,
        np.where(is_short, ref_p * (1 - tgt_pct / 100.0), ref_p * (1 + tgt_pct / 100.0))
    ).round(2)
    return out
       
# ==========================================
# TAB NAVIGATION
# ==========================================
tab1, tab2, tab3, tab4 = st.tabs(["📊 Fut AI Summary", "📦 Delivery AI Summary", "🔍 Delivery Scanner", "📒 Trade Journal & Backtest Log"])

# ==========================================
# TAB 1: FUT AI SUMMARY
# ==========================================
with tab1:
    if data_source_mode == "Live / Fyers Intraday Backtest":
        btn_label = f"🚀 Run Fyers Intraday Scan ({active_date.strftime('%d/%m/%Y')} vs {prev_ref_date.strftime('%d/%m/%Y')})"
        run_btn = st.button(btn_label, type="primary")
        if run_btn:
            if not fyers_client_id or not fyers_access_token:
                st.warning("Please enter your **Fyers App ID** and **Access Token (Daily JWT)** in the sidebar.")
            elif active_date <= prev_ref_date:
                st.warning("**Active Date** must be after **Previous Reference Date**.")
            else:
                fyers = fyersModel.FyersModel(client_id=fyers_client_id.strip(), token=fyers_access_token.strip(), is_async=False, log_path="")
                scan_df = run_fyers_batch_scan(fyers, latest_fo_snap, prev_ref_date, active_date, oi_mode)
                st.session_state["live_scan_df"] = scan_df

        scan_df = st.session_state.get("live_scan_df", pd.DataFrame()).copy()
        if not scan_df.empty and "Trend (ST+200EMA)" not in scan_df.columns:
            scan_df["Trend (ST+200EMA)"] = "—"
    else:
        oi_col = "Near_OI_Chg" if oi_mode == "Current Month Futures" else "Comb_OI_Chg"
        vol_col = "Near_Vol" if oi_mode == "Current Month Futures" else "Comb_Vol"
        replay_act_dt = active_date if active_date in available_dates else latest_bhav_date
        act_snap = fo_df[(fo_df["TradDt"] == replay_act_dt) & (fo_df["FinInstrmTp"] == "STF")].copy()
        prev_snap = fo_df[fo_df["TradDt"] == snap_date_to_use][["TckrSymb", oi_col, vol_col, "Near_Close"]].rename(
            columns={oi_col: "Prev_OI_Chg", vol_col: "Prev_Vol", "Near_Close": "Prev_Close_Val"}
        )
        replay = act_snap.merge(prev_snap, on="TckrSymb", how="left")
        lots = replay["Lot_Size"].replace(0, 1).fillna(1)
        scan_df = pd.DataFrame({
            "Symbol": replay["TckrSymb"],
            "Date": replay_act_dt.strftime("%d/%m/%Y"),
            "Lot_Size": lots.astype(int),
            "Trend (ST+200EMA)": "EOD Mode",
            "Fyers_Prev_Close": replay["Prev_Close_Val"],
            "Fyers_Act_Close": replay["Near_Close"],
            "Morn Price Chg %": replay["Price_Chg_Pct"].round(2),
            "Price Chg %": replay["Price_Chg_Pct"].round(2),
            "Prev Late Vol (2-3:40)": (replay["Prev_Vol"].fillna(0) / lots).round().astype(int),
            "Prev Late OI (2-3:40)": (replay["Prev_OI_Chg"].fillna(0) / lots).round().astype(int),
            "Morning Vol Chg (9:15-2:00)": (replay[vol_col] / lots).round().astype(int),
            "Morning OI Chg (9:15-2:00)": (replay[oi_col] / lots).round().astype(int),
            "Late Vol Chg (2:00-3:40)": (replay[vol_col] * 0.35 / lots).round().astype(int),
            "Late OI Chg (2:00-3:40)": (replay[oi_col] * 0.35 / lots).round().astype(int),
        })

    if not scan_df.empty:
        prev_from_bhav = scan_df["Symbol"].map(prev_bhav_close_map)
        prev_from_fyers = scan_df["Fyers_Prev_Close"] if "Fyers_Prev_Close" in scan_df.columns else np.nan
        scan_df[prev_eod_col_label] = prev_from_bhav.fillna(prev_from_fyers)

        eod_ready = is_eod_finalized(active_date)
        live_session = is_live_market_session(active_date)

        if eod_ready:
            act_from_bhav = scan_df["Symbol"].map(act_bhav_close_map)
            act_from_fyers = scan_df["Fyers_Act_Close"] if "Fyers_Act_Close" in scan_df.columns else np.nan
            scan_df[act_eod_col_label] = act_from_bhav.fillna(act_from_fyers)
            scan_df[live_ltp_col_label] = np.nan
        elif live_session:
            scan_df[act_eod_col_label] = np.nan
            scan_df[live_ltp_col_label] = scan_df["Fyers_Act_Close"] if "Fyers_Act_Close" in scan_df.columns else np.nan
        else:
            scan_df[act_eod_col_label] = np.nan
            scan_df[live_ltp_col_label] = np.nan

        price_cols_to_show = [prev_eod_col_label, act_eod_col_label]
        if not eod_ready:
            price_cols_to_show.append(live_ltp_col_label)

        eod_oi_col = "Near_OI" if oi_mode == "Current Month Futures" else "Comb_OI"
        eod_oi_map = latest_fo_snap.set_index("TckrSymb")[eod_oi_col].to_dict()
        eod_lot_map = latest_fo_snap.set_index("TckrSymb")["Lot_Size"].replace(0, 1).fillna(1).to_dict()

        scan_df["EOD_Total_OI_Lots"] = (
            scan_df["Symbol"].map(eod_oi_map) / scan_df["Symbol"].map(eod_lot_map)
        ).replace(0, np.nan)

        scan_df["Morn_OI_Pct"] = ((scan_df["Morning OI Chg (9:15-2:00)"] / scan_df["EOD_Total_OI_Lots"]) * 100).round(2)
        scan_df["Late_OI_Pct"] = ((scan_df["Late OI Chg (2:00-3:40)"] / scan_df["EOD_Total_OI_Lots"]) * 100).round(2)

        scan_df["Morning Setup"] = scan_df.apply(lambda r: classify_intraday_setup(r["Morn Price Chg %"], r["Morn_OI_Pct"]), axis=1)
        scan_df["Evening Setup"] = scan_df.apply(lambda r: classify_intraday_setup(r["Price Chg %"], r["Late_OI_Pct"]), axis=1)
        scan_df["Intraday Setup"] = scan_df.apply(lambda r: classify_intraday_setup(r["Price Chg %"], r["Morn_OI_Pct"]), axis=1)
        scan_df["Conviction Score"] = (scan_df["Price Chg %"].abs() * 15 + scan_df["Morn_OI_Pct"].abs() * 10).round(1)

        sniper_df = (
            scan_df[scan_df["Intraday Setup"].isin(ACTIONABLE_SETUPS)]
            .sort_values("Conviction Score", ascending=False)
            .head(5)
        )
        ref_price_col = live_ltp_col_label if (live_ltp_col_label in scan_df.columns and scan_df[live_ltp_col_label].notna().any()) else prev_eod_col_label
        sniper_df = attach_sl_target(sniper_df, ref_price_col, "Intraday Setup", intra_sl_pct, intra_tgt_pct)

        st.markdown(f"""
        <div class="section-card">
            <span class="badge-count">Top {len(sniper_df)} High-Conviction Trades</span>
            <h4 style="margin:0; color:#f8fafc;">🎯 Live Intraday Sniper Picks (Price + OI % Surge + 15m ST/200EMA)</h4>
        </div>
        """, unsafe_allow_html=True)

        base_price_fmt = {
            prev_eod_col_label: "{:,.2f}",
            act_eod_col_label: lambda x: f"{x:,.2f}" if pd.notna(x) else "",
            live_ltp_col_label: lambda x: f"{x:,.2f}" if pd.notna(x) else "",
            "Stop Loss": lambda x: f"{x:,.2f}" if pd.notna(x) else "",
            "Target": lambda x: f"{x:,.2f}" if pd.notna(x) else "",
        }

        if not sniper_df.empty:
            sniper_cols = (
                ["Symbol", "Intraday Setup", "Trend (ST+200EMA)", "Conviction Score"]
                + price_cols_to_show
                + ["Stop Loss", "Target", "Price Chg %", "Morn_OI_Pct", "Late_OI_Pct", "Morning OI Chg (9:15-2:00)", "Late OI Chg (2:00-3:40)"]
            )

            sniper_fmt = {
                **base_price_fmt,
                "Conviction Score": "{:.1f}",
                "Price Chg %": "{:.2f}%",
                "Morn_OI_Pct": "{:.2f}%",
                "Late_OI_Pct": "{:.2f}%",
                "Morning OI Chg (9:15-2:00)": "{:,}",
                "Late OI Chg (2:00-3:40)": "{:,}",
            }
            st.dataframe(
                sniper_df[sniper_cols].style
                .map(color_pos_neg, subset=["Price Chg %", "Morn_OI_Pct", "Late_OI_Pct"])
                .format(sniper_fmt),
                use_container_width=True,
                hide_index=True
            )
            w_col1, w_col2 = st.columns(2)
            with w_col1:
                watchlist_txt = ",".join([f"NSE:{s}-EQ" for s in sniper_df["Symbol"]])
                st.download_button(
                    label="📥 Download TradingView Watchlist (.txt)",
                    data=watchlist_txt,
                    file_name=f"tv_sniper_{active_date.strftime('%Y%m%d')}.txt",
                    mime="text/plain",
                    use_container_width=True
                )
            with w_col2:
                fyers_json = json.dumps({
                    "name": f"Sniper_{active_date.strftime('%d_%b')}",
                    "symbols": [f"NSE:{s}-EQ" for s in sniper_df["Symbol"]]
                }, indent=2)
                st.download_button(
                    label="📥 Download Fyers Watchlist (.json)",
                    data=fyers_json,
                    file_name=f"fyers_sniper_{active_date.strftime('%Y%m%d')}.json",
                    mime="application/json",
                    use_container_width=True
                )
        else:
            st.info("No stocks currently meet the strict ≥1.2% Price + ≥3.0% OI Surge Sniper threshold.")

        st.markdown("<div style='margin-top: 16px;'></div>", unsafe_allow_html=True)
        selected_setups = st.multiselect(
            "Filter Morning & Evening Scanners by Intraday Setup (Watchlist / Choppy hidden by default)",
            options=ALL_SETUPS,
            default=ACTIONABLE_SETUPS
        )

        # MORNING SCANNER
        morn_df = scan_df[
            (scan_df["Morning OI Chg (9:15-2:00)"] >= min_morn_oi_lots)
            & (scan_df["Morning Setup"].isin(selected_setups))
        ].copy()
        morn_df = morn_df.sort_values(by="Morning OI Chg (9:15-2:00)", ascending=False).head(int(morn_top_n))
        morn_df["Price Chg %"] = morn_df["Morn Price Chg %"]
        morn_df = attach_sl_target(morn_df, ref_price_col, "Intraday Setup", intra_sl_pct, intra_tgt_pct)

        morn_cols = (
            ["Symbol", "Date", "Intraday Setup"]
            + price_cols_to_show
            + ["Stop Loss", "Target", "Price Chg %", "Prev Late Vol (2-3:40)", "Prev Late OI (2-3:40)", "Morning Vol Chg (9:15-2:00)", "Morning OI Chg (9:15-2:00)"]
        )

        morn_fmt = {
            **base_price_fmt,
            "Price Chg %": "{:.2f}%",
            "Prev Late Vol (2-3:40)": "{:,}",
            "Prev Late OI (2-3:40)": "{:,}",
            "Morning Vol Chg (9:15-2:00)": "{:,}",
            "Morning OI Chg (9:15-2:00)": "{:,}",
        }

        st.markdown(f"""
        <div class="section-card" style="margin-top: 12px;">
            <span class="badge-count">{len(morn_df)} Stocks Found</span>
            <h4 style="margin:0; color:#f8fafc;">Morning Scanner (9:15 - 2:00 Session)</h4>
        </div>
        """, unsafe_allow_html=True)

        st.dataframe(
            morn_df[morn_cols].style
            .map(color_pos_neg, subset=["Price Chg %", "Prev Late OI (2-3:40)", "Morning OI Chg (9:15-2:00)"])
            .format(morn_fmt),
            use_container_width=True,
            hide_index=True,
            height=380
        )

        # EVENING SCANNER
        eve_df = scan_df[
            (scan_df["Late OI Chg (2:00-3:40)"] >= min_eve_oi_lots)
            & (scan_df["Evening Setup"].isin(selected_setups))
        ].copy()
        eve_df = eve_df.sort_values(by="Late OI Chg (2:00-3:40)", ascending=False)
        eve_df = attach_sl_target(eve_df, ref_price_col, "Intraday Setup", intra_sl_pct, intra_tgt_pct)

        eve_cols = (
            ["Symbol", "Date", "Intraday Setup"]
            + price_cols_to_show
            + ["Stop Loss", "Target", "Price Chg %", "Morning OI Chg (9:15-2:00)", "Late OI Chg (2:00-3:40)", "Morning Vol Chg (9:15-2:00)", "Late Vol Chg (2:00-3:40)"]
        )

        eve_fmt = {
            **base_price_fmt,
            "Price Chg %": "{:.2f}%",
            "Morning OI Chg (9:15-2:00)": "{:,}",
            "Late OI Chg (2:00-3:40)": "{:,}",
            "Morning Vol Chg (9:15-2:00)": "{:,}",
            "Late Vol Chg (2:00-3:40)": "{:,}",
        }

        st.markdown(f"""
        <div class="section-card" style="margin-top: 20px;">
            <span class="badge-count">{len(eve_df)} Stocks Found</span>
            <h4 style="margin:0; color:#f8fafc;">Evening Scanner (2:00 - 3:40 Session)</h4>
        </div>
        """, unsafe_allow_html=True)

        st.dataframe(
            eve_df[eve_cols].style
            .map(color_pos_neg, subset=["Price Chg %", "Morning OI Chg (9:15-2:00)", "Late OI Chg (2:00-3:40)"])
            .format(eve_fmt),
            use_container_width=True,
            hide_index=True,
            height=350
        )
    else:
        st.info(f"Click **Run Fyers Intraday Scan ({active_date.strftime('%d/%m/%Y')} vs {prev_ref_date.strftime('%d/%m/%Y')})** above to fetch the `9:15–2:00` and `2:00–3:40` sessions.")

# ==========================================
# HELPER: DELIVERY ANALYTICS (SYNCED TO ACTIVE DATE + CONSECUTIVE SURGE)
# ==========================================
def build_delivery_analytics(fo_data: pd.DataFrame, cm_data: pd.DataFrame, mode: str, target_date: dt.date) -> pd.DataFrame:
    if cm_data.empty:
        return pd.DataFrame()

    oi_col = "Near_OI_Chg" if mode == "Current Month Futures" else "Comb_OI_Chg"
    tot_oi_col = "Near_OI" if mode == "Current Month Futures" else "Comb_OI"

    fo_stf = fo_data[fo_data["FinInstrmTp"] == "STF"].copy()
    merged = fo_stf.merge(cm_data, on=["TradDt", "TckrSymb"], how="inner")
    if merged.empty:
        return pd.DataFrame()

    merged = merged.sort_values(["TckrSymb", "TradDt"]).reset_index(drop=True)

    # 20-day rolling baseline
    merged["Avg_20D_Deliv_Qty"] = merged.groupby("TckrSymb")["Deliv_Qty"].transform(lambda s: s.rolling(20, min_periods=1).mean())
    merged["Avg_20D_Deliv_Pct"] = merged.groupby("TckrSymb")["Deliv_Pct"].transform(lambda s: s.rolling(20, min_periods=1).mean())
    merged["Deliv_Spike_X"] = np.where(merged["Avg_20D_Deliv_Qty"] > 0, merged["Deliv_Qty"] / merged["Avg_20D_Deliv_Qty"], 1.0)
    merged["OI_Chg_Pct"] = np.where((merged[tot_oi_col] - merged[oi_col]) > 0, (merged[oi_col] / (merged[tot_oi_col] - merged[oi_col])) * 100.0, 0.0)

    # Consecutive Days Delivery Volume > 1.2x 20D Avg
    merged["Is_Surge"] = (merged["Deliv_Spike_X"] >= 1.2).astype(int)
    def calc_streak(s):
        streak = []
        cnt = 0
        for v in s:
            cnt = cnt + 1 if v == 1 else 0
            streak.append(cnt)
        return streak
    merged["Surge_Days"] = merged.groupby("TckrSymb")["Is_Surge"].transform(calc_streak)

    def classify_setup(row):
        p = row["Price_Chg_Pct"]
        oi = row[oi_col]
        dspk = row["Deliv_Spike_X"]
        if p > 0.5 and oi > 0 and dspk >= 1.3:
            return "Strong Long + Cash Accumulation"
        elif p > 0.5 and oi > 0:
            return "Long Buildup"
        elif p > 0.5 and oi < 0:
            return "Short Covering"
        elif p < -0.5 and oi > 0 and dspk >= 1.3:
            return "Heavy Short + Cash Distribution"
        elif p < -0.5 and oi > 0:
            return "Short Buildup"
        elif p < -0.5 and oi < 0:
            return "Long Unwinding"
        return "Neutral / Consolidation"

    merged["AI_Signal"] = merged.apply(classify_setup, axis=1)

    merged["AI_Score"] = (
        merged["Deliv_Spike_X"].clip(0, 4) * 15
        + (merged["Deliv_Pct"] / 100.0) * 25
        + merged["OI_Chg_Pct"].abs().clip(0, 15) * 1.5
        + merged["Surge_Days"].clip(0, 5) * 4
    ).round(1)

    # Sync to target_date (or latest available date <= target_date)
    valid_dts = [d for d in merged["TradDt"].unique() if d <= target_date]
    eval_dt = max(valid_dts) if valid_dts else merged["TradDt"].max()
    return merged[merged["TradDt"] == eval_dt].copy()

# ==========================================
# TAB 2: DELIVERY AI SUMMARY
# ==========================================
with tab2:
    if cm_df.empty:
        st.warning("Upload **Full Bhavcopy and Security Deliverable data** (`sec_bhavdata_full_*.csv`) or `MTO_*.DAT` in **2B** to unlock Delivery AI Summary.")
    else:
        deliv_summary = build_delivery_analytics(fo_df, cm_df, oi_mode, active_date)
        if deliv_summary.empty:
            st.warning("No overlapping dates found between your F&O Bhavcopy files (2A) and CM Delivery files (2B).")
        else:
            oi_col = "Near_OI_Chg" if oi_mode == "Current Month Futures" else "Comb_OI_Chg"
            top_ai = deliv_summary.sort_values(by="AI_Score", ascending=False).head(30)

            disp_cols = [
                "TckrSymb", "TradDt", "AI_Signal", "AI_Score", "Near_Close", "Surge_Days",
                "Price_Chg_Pct", "OI_Chg_Pct", oi_col,
                "Deliv_Pct", "Avg_20D_Deliv_Pct", "Deliv_Spike_X"
            ]
            rename_map = {
                "TckrSymb": "Symbol",
                "TradDt": "Date",
                "AI_Signal": "AI Institutional Setup",
                "AI_Score": "AI Score",
                "Near_Close": "EOD Close",
                "Surge_Days": "Surge Streak (Days)",
                "Price_Chg_Pct": "Price Chg %",
                "OI_Chg_Pct": "Fut OI Chg %",
                oi_col: "Fut OI Chg",
                "Deliv_Pct": "Deliv %",
                "Avg_20D_Deliv_Pct": "20D Avg Deliv %",
                "Deliv_Spike_X": "Deliv Vol Spike (x)"
            }
            out_df = top_ai[disp_cols].rename(columns=rename_map)
            out_df = attach_sl_target(out_df, "EOD Close", "AI Institutional Setup", swing_sl_pct, swing_tgt_pct)

            ordered_tab2_cols = [
                "Symbol", "Date", "AI Institutional Setup", "AI Score",
                "EOD Close", "Stop Loss", "Target", "Surge Streak (Days)",
                "Price Chg %", "Fut OI Chg %", "Fut OI Chg",
                "Deliv %", "20D Avg Deliv %", "Deliv Vol Spike (x)"
            ]

            st.markdown(f"""
            <div class="section-card">
                <span class="badge-count">{len(out_df)} High-Conviction Stocks</span>
                <h4 style="margin:0; color:#f8fafc;">Delivery + Futures AI Institutional Summary (Synced to {out_df['Date'].iloc[0]})</h4>
            </div>
            """, unsafe_allow_html=True)

            st.dataframe(
                out_df[ordered_tab2_cols].style
                .map(color_pos_neg, subset=["Price Chg %", "Fut OI Chg %", "Fut OI Chg"])
                .format({
                    "AI Score": "{:.1f}",
                    "EOD Close": "{:,.2f}",
                    "Stop Loss": "{:,.2f}",
                    "Target": "{:,.2f}",
                    "Price Chg %": "{:.2f}%",
                    "Fut OI Chg %": "{:.2f}%",
                    "Fut OI Chg": "{:,.0f}",
                    "Deliv %": "{:.2f}%",
                    "20D Avg Deliv %": "{:.2f}%",
                    "Deliv Vol Spike (x)": "{:.2f}x",
                }),
                use_container_width=True,
                hide_index=True,
                height=500
            )
            render_watchlist_buttons(out_df["Symbol"], "delivery_ai", active_date)  # <-- ADD HERE (12 spaces)

# ==========================================
# TAB 3: DELIVERY SCANNER (PRESETS + CUSTOM FILTERS + 200-EMA PLAYBOOK)
# ==========================================
with tab3:
    if cm_df.empty:
        st.warning("Upload **Full Bhavcopy and Security Deliverable data** (`sec_bhavdata_full_*.csv`) or `MTO_*.DAT` in **2B** to use the Delivery Scanner.")
    else:
        deliv_all = build_delivery_analytics(fo_df, cm_df, oi_mode, active_date)
        if not deliv_all.empty:
            # 1-Click Institutional Preset Selector
            preset_mode = st.radio(
                "⚡ Quick Institutional Scanner Presets",
                [
                    "Custom Manual Filters",
                    "🚀 Bullish Multi-Day Accumulation (2D+ Surge & Long/Covering)",
                    "🔻 Bearish Institutional Distribution (2D+ Surge & Short Buildup)",
                    "💎 High-Conviction Cash Delivery (Deliv % ≥ 55% & Spike ≥ 1.8x)"
                ],
                horizontal=True
            )

            all_available_setups = deliv_all["AI_Signal"].unique().tolist()

            if preset_mode == "🚀 Bullish Multi-Day Accumulation (2D+ Surge & Long/Covering)":
                def_spike, def_streak, eff_deliv_pct = 1.3, 2, min_deliv_pct
                def_setups = [s for s in ["Strong Long + Cash Accumulation", "Long Buildup", "Short Covering"] if s in all_available_setups]
                def_sort = "Surge Streak (Days)"
            elif preset_mode == "🔻 Bearish Institutional Distribution (2D+ Surge & Short Buildup)":
                def_spike, def_streak, eff_deliv_pct = 1.3, 2, min_deliv_pct
                def_setups = [s for s in ["Heavy Short + Cash Distribution", "Short Buildup"] if s in all_available_setups]
                def_sort = "Surge Streak (Days)"
            elif preset_mode == "💎 High-Conviction Cash Delivery (Deliv % ≥ 55% & Spike ≥ 1.8x)":
                def_spike, def_streak, eff_deliv_pct = 1.8, 1, max(min_deliv_pct, 55)
                def_setups = all_available_setups
                def_sort = "Deliv Vol Spike (x)"
            else:
                def_spike, def_streak, eff_deliv_pct = 1.4, 1, min_deliv_pct
                def_setups = all_available_setups
                def_sort = "Deliv Vol Spike (x)"

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                min_spike = st.slider("Min Delivery Vol Spike (x)", 1.0, 5.0, float(def_spike), 0.1)
            with c2:
                min_streak = st.number_input("Min Consecutive Surge Days", min_value=0, max_value=10, value=int(def_streak), step=1)
            with c3:
                setup_filter = st.multiselect(
                    "Filter by AI Setup",
                    options=all_available_setups,
                    default=def_setups if def_setups else all_available_setups
                )
            with c4:
                sort_options = ["Deliv Vol Spike (x)", "Surge Streak (Days)", "Deliv %", "Price Chg %", "Fut OI Chg %"]
                sort_col = st.selectbox("Sort By", sort_options, index=sort_options.index(def_sort))

            # Next-Morning 200-EMA Opening Execution Rule Note
            st.info(
                "**📌 Next-Morning 200-EMA Opening Filter (5m / 15m Execution Rule):**\n"
                "- **Bullish Accumulation (`Long Buildup` / `2D+ Surge`):** Enter **Long** only if price opens and holds **above the 5m/15m 200-EMA** (e.g., *BAJAJ-AUTO, MPHASIS, LODHA*).\n"
                "- **Short Covering (`-Fut OI %`):** Book profits early on the morning gap-up; exit immediately if price breaks back **below the 200-EMA** (e.g., *AUBANK*).\n"
                "- **Heavy Short + Distribution:** Enter **Short** only if price opens and stays rejected **below the falling 200-EMA** (e.g., *TATAELXSI*)."
            )

            filtered = deliv_all[
                (deliv_all["Deliv_Pct"] >= eff_deliv_pct) &
                (deliv_all["Deliv_Spike_X"] >= min_spike) &
                (deliv_all["Surge_Days"] >= min_streak) &
                (deliv_all["AI_Signal"].isin(setup_filter))
            ].copy()

            scanner_table = filtered[[
                "TckrSymb", "TradDt", "Near_Close", "Price_Chg_Pct", "Surge_Days", "Deliv_Qty", "Avg_20D_Deliv_Qty",
                "Deliv_Spike_X", "Deliv_Pct", "Avg_20D_Deliv_Pct", "OI_Chg_Pct", "AI_Signal"
            ]].rename(columns={
                "TckrSymb": "Symbol",
                "TradDt": "Date",
                "Near_Close": "EOD Close",
                "Price_Chg_Pct": "Price Chg %",
                "Surge_Days": "Surge Streak (Days)",
                "Deliv_Qty": "Deliverable Qty",
                "Avg_20D_Deliv_Qty": "20D Avg Deliv Qty",
                "Deliv_Spike_X": "Deliv Vol Spike (x)",
                "Deliv_Pct": "Deliv %",
                "Avg_20D_Deliv_Pct": "20D Avg Deliv %",
                "OI_Chg_Pct": "Fut OI Chg %",
                "AI_Signal": "Setup"
            }).sort_values(by=sort_col, ascending=False)

            scanner_table = attach_sl_target(scanner_table, "EOD Close", "Setup", swing_sl_pct, swing_tgt_pct)

            ordered_tab3_cols = [
                "Symbol", "Date", "Setup", "EOD Close", "Stop Loss", "Target",
                "Price Chg %", "Surge Streak (Days)", "Deliverable Qty", "20D Avg Deliv Qty",
                "Deliv Vol Spike (x)", "Deliv %", "20D Avg Deliv %", "Fut OI Chg %"
            ]

            st.markdown(f"""
            <div class="section-card">
                <span class="badge-count">{len(scanner_table)} Stocks Matched</span>
                <h4 style="margin:0; color:#f8fafc;">20-Day Delivery & Futures Breakout Scanner (Synced to {deliv_all['TradDt'].iloc[0]})</h4>
            </div>
            """, unsafe_allow_html=True)

            st.dataframe(
                scanner_table[ordered_tab3_cols].style
                .map(color_pos_neg, subset=["Price Chg %", "Fut OI Chg %"])
                .format({
                    "EOD Close": "{:,.2f}",
                    "Stop Loss": "{:,.2f}",
                    "Target": "{:,.2f}",
                    "Price Chg %": "{:.2f}%",
                    "Deliverable Qty": "{:,.0f}",
                    "20D Avg Deliv Qty": "{:,.0f}",
                    "Deliv Vol Spike (x)": "{:.2f}x",
                    "Deliv %": "{:.2f}%",
                    "20D Avg Deliv %": "{:.2f}%",
                    "Fut OI Chg %": "{:.2f}%",
                }),
                use_container_width=True,
                hide_index=True,
                height=500
            )
            render_watchlist_buttons(scanner_table["Symbol"], "delivery_scan", active_date)

# ==========================================
# TAB 4: DAILY TRADE JOURNAL & BACKTEST LOG
# ==========================================
JOURNAL_FILE = "trade_journal_log.csv"
JOURNAL_COLS = [
    "Signal Date", "Symbol", "Source Tab", "Setup", "Direction",
    "Entry Price", "Exit Price (Manual)", "Notes"
]

def load_journal_df() -> pd.DataFrame:
    if os.path.exists(JOURNAL_FILE):
        try:
            df = pd.read_csv(JOURNAL_FILE)
            for c in JOURNAL_COLS:
                if c not in df.columns:
                    df[c] = ""
            return df[JOURNAL_COLS]
        except Exception:
            pass
    return pd.DataFrame(columns=JOURNAL_COLS)

def save_journal_df(df: pd.DataFrame):
    df.to_csv(JOURNAL_FILE, index=False)

with tab4:
    st.markdown("""
    <div class="section-card">
        <h4 style="margin:0; color:#f8fafc;">📒 Daily Trade Journal & Automated Bhavcopy Backtest Log</h4>
    </div>
    """, unsafe_allow_html=True)

    if "trade_journal" not in st.session_state:
        st.session_state["trade_journal"] = load_journal_df()

    # Build quick-pick candidates from current Delivery & Intraday scans
    quick_picks = {}
    if not cm_df.empty:
        d_snap = build_delivery_analytics(fo_df, cm_df, oi_mode, active_date)
        if not d_snap.empty:
            for _, r in d_snap.iterrows():
                sym = r["TckrSymb"]
                sig = r["AI_Signal"]
                direction = "SHORT" if ("Short Buildup" in sig or "Distribution" in sig or "Unwinding" in sig) else "LONG"
                quick_picks[f"{sym} — {sig} (Delivery)"] = {
                    "Symbol": sym,
                    "Signal Date": r["TradDt"],
                    "Source Tab": "Delivery Scanner",
                    "Setup": sig,
                    "Direction": direction,
                    "Entry Price": float(r["Near_Close"])
                }

    live_cached = st.session_state.get("live_scan_df", pd.DataFrame())
    if not live_cached.empty and "Symbol" in live_cached.columns:
        for _, r in live_cached.iterrows():
            sym = r["Symbol"]
            sig = r.get("Intraday Setup", "Intraday Setup")
            if sig == "Watchlist / Choppy":
                continue
            direction = "SHORT" if ("Short Buildup" in sig or "Unwinding" in sig) else "LONG"
            ep = r.get("Fyers_Act_Close", r.get("Fyers_Prev_Close", 0.0))
            quick_picks[f"{sym} — {sig} (Intraday)"] = {
                "Symbol": sym,
                "Signal Date": active_date,
                "Source Tab": "Fut AI Summary",
                "Setup": sig,
                "Direction": direction,
                "Entry Price": float(ep) if pd.notna(ep) else 0.0
            }

    with st.expander("➕ Log a New Trade / Scanner Pick", expanded=True):
        pick_choice = st.selectbox(
            "Quick-Fill from Today's Scanner Signals (or choose Manual Entry)",
            options=["Manual Entry"] + sorted(list(quick_picks.keys()))
        )

        if pick_choice != "Manual Entry":
            preset = quick_picks[pick_choice]
            def_sym = preset["Symbol"]
            def_dt = preset["Signal Date"]
            def_src = preset["Source Tab"]
            def_setup = preset["Setup"]
            def_dir = preset["Direction"]
            def_entry = preset["Entry Price"]
        else:
            def_sym = "MPHASIS"
            def_dt = active_date
            def_src = "Delivery Scanner"
            def_setup = "Strong Long + Cash Accumulation"
            def_dir = "LONG"
            def_entry = 0.0

        f1, f2, f3, f4 = st.columns([1.2, 1.2, 1.2, 1.4])
        with f1:
            j_sym = st.text_input("Symbol", value=def_sym).strip().upper()
        with f2:
            j_date = st.date_input("Signal / Entry Date", value=def_dt, key="j_date_input")
        with f3:
            j_dir = st.selectbox("Direction", ["LONG", "SHORT"], index=0 if def_dir == "LONG" else 1)
        with f4:
            j_src = st.selectbox(
                "Source Tab",
                ["Delivery Scanner", "Delivery AI Summary", "Fut AI Summary (Morning)", "Fut AI Summary (Evening)", "Manual"],
                index=0 if "Delivery" in def_src else 2
            )

        f5, f6, f7, f8 = st.columns([1.5, 1.1, 1.1, 1.5])
        with f5:
            j_setup = st.text_input("Setup Tag", value=def_setup)
        with f6:
            j_entry = st.number_input("Entry Price", min_value=0.0, value=float(def_entry), step=0.5, format="%.2f")
        with f7:
            j_exit = st.number_input("Manual Exit Price (0 = Auto Bhavcopy)", min_value=0.0, value=0.0, step=0.5, format="%.2f")
        with f8:
            j_notes = st.text_input("Notes (e.g. Above 200-EMA on 5m)", placeholder="Optional trade note...")

        if st.button("✅ Save Trade to Journal", type="primary"):
            if not j_sym or j_entry <= 0:
                st.warning("Please enter a valid **Symbol** and **Entry Price > 0**.")
            else:
                new_row = pd.DataFrame([{
                    "Signal Date": j_date.strftime("%Y-%m-%d"),
                    "Symbol": j_sym,
                    "Source Tab": j_src,
                    "Setup": j_setup,
                    "Direction": j_dir,
                    "Entry Price": round(j_entry, 2),
                    "Exit Price (Manual)": round(j_exit, 2) if j_exit > 0 else np.nan,
                    "Notes": j_notes
                }])
                updated_j = pd.concat([st.session_state["trade_journal"], new_row], ignore_index=True)
                st.session_state["trade_journal"] = updated_j
                save_journal_df(updated_j)
                st.success(f"Logged **{j_sym} ({j_dir})** at `₹{j_entry:,.2f}`!")
                
    # Compute Automated SL, Target, High/Low Hit Check & Returns
    j_df = st.session_state["trade_journal"].copy()
    if not j_df.empty:
        fo_stf_lookup = fo_df[fo_df["FinInstrmTp"] == "STF"].sort_values("TradDt")

        sl_prices, tgt_prices = [], []
        t1_prices, t1_returns, latest_prices, latest_returns, trade_outcomes = [], [], [], [], []

        for _, row in j_df.iterrows():
            sym = str(row["Symbol"]).strip().upper()
            sig_dt = pd.to_datetime(row["Signal Date"]).date()
            entry_p = float(row["Entry Price"])
            man_exit = pd.to_numeric(row["Exit Price (Manual)"], errors="coerce")
            is_long = (row["Direction"] == "LONG")
            mult = 1.0 if is_long else -1.0

            # Pick Intraday vs Swing SL/Target % based on Source Tab
            is_intraday = "Fut AI" in str(row["Source Tab"])
            sl_p = intra_sl_pct if is_intraday else swing_sl_pct
            tgt_p = intra_tgt_pct if is_intraday else swing_tgt_pct

            sl_val = round(entry_p * (1 - sl_p / 100.0), 2) if is_long else round(entry_p * (1 + sl_p / 100.0), 2)
            tgt_val = round(entry_p * (1 + tgt_p / 100.0), 2) if is_long else round(entry_p * (1 - tgt_p / 100.0), 2)
            sl_prices.append(sl_val)
            tgt_prices.append(tgt_val)

            sym_hist = fo_stf_lookup[(fo_stf_lookup["TckrSymb"] == sym) & (fo_stf_lookup["TradDt"] > sig_dt)]
            t1_close = sym_hist["Near_Close"].iloc[0] if not sym_hist.empty else np.nan
            lat_close = sym_hist["Near_Close"].iloc[-1] if not sym_hist.empty else np.nan

            # Check day-by-day High/Low after entry to detect 🎯 Target Hit vs 🛑 SL Hit
            hit_badge = ""
            hit_exit_price = np.nan
            if not sym_hist.empty:
                for _, h_row in sym_hist.iterrows():
                    day_high = h_row.get("Near_High", h_row["Near_Close"])
                    day_low = h_row.get("Near_Low", h_row["Near_Close"])
                    if day_high <= 0:
                        day_high = h_row["Near_Close"]
                    if day_low <= 0:
                        day_low = h_row["Near_Close"]

                    if is_long:
                        if day_low <= sl_val:
                            hit_badge = f"🛑 SL Hit ({h_row['TradDt'].strftime('%d/%m')})"
                            hit_exit_price = sl_val
                            break
                        elif day_high >= tgt_val:
                            hit_badge = f"🎯 Target Hit ({h_row['TradDt'].strftime('%d/%m')})"
                            hit_exit_price = tgt_val
                            break
                    else:
                        if day_high >= sl_val:
                            hit_badge = f"🛑 SL Hit ({h_row['TradDt'].strftime('%d/%m')})"
                            hit_exit_price = sl_val
                            break
                        elif day_low <= tgt_val:
                            hit_badge = f"🎯 Target Hit ({h_row['TradDt'].strftime('%d/%m')})"
                            hit_exit_price = tgt_val
                            break

            # Priority for Exit Price: Manual Exit > SL/Target Hit Price > Latest Bhavcopy Close
            if pd.notna(man_exit) and man_exit > 0:
                eval_exit = man_exit
            elif pd.notna(hit_exit_price):
                eval_exit = hit_exit_price
            else:
                eval_exit = lat_close

            t1_ret = ((t1_close - entry_p) / entry_p * 100.0 * mult) if (pd.notna(t1_close) and entry_p > 0) else np.nan
            lat_ret = ((eval_exit - entry_p) / entry_p * 100.0 * mult) if (pd.notna(eval_exit) and entry_p > 0) else np.nan

            t1_prices.append(t1_close)
            t1_returns.append(round(t1_ret, 2) if pd.notna(t1_ret) else np.nan)
            latest_prices.append(eval_exit)
            latest_returns.append(round(lat_ret, 2) if pd.notna(lat_ret) else np.nan)

            if hit_badge:
                trade_outcomes.append(hit_badge)
            elif pd.isna(lat_ret):
                trade_outcomes.append("⏳ Pending Next Day")
            elif lat_ret > 0.3:
                trade_outcomes.append("🟢 Running Profit")
            elif lat_ret < -0.3:
                trade_outcomes.append("🔴 Running Loss")
            else:
                trade_outcomes.append("➖ Flat / Open")

        j_df["Stop Loss"] = sl_prices
        j_df["Target"] = tgt_prices
        j_df["T+1 Close"] = t1_prices
        j_df["T+1 Return %"] = t1_returns
        j_df["Exit / Latest Close"] = latest_prices
        j_df["Net Return %"] = latest_returns
        j_df["Outcome"] = trade_outcomes

        # Summary KPI Metrics
        closed_rets = j_df["Net Return %"].dropna()
        tgt_hits = j_df["Outcome"].str.contains("Target Hit").sum()
        sl_hits = j_df["Outcome"].str.contains("SL Hit").sum()

        m1, m2, m3, m4, m5 = st.columns(5)
        with m1:
            st.metric("Total Logged Trades", len(j_df))
        with m2:
            win_rate = ((closed_rets > 0).sum() / len(closed_rets) * 100.0) if len(closed_rets) > 0 else 0.0
            st.metric("Win Rate", f"{win_rate:.1f}%")
        with m3:
            st.metric("🎯 Target / 🛑 SL Hits", f"{tgt_hits} / {sl_hits}")
        with m4:
            avg_ret = closed_rets.mean() if len(closed_rets) > 0 else 0.0
            st.metric("Avg Return / Trade", f"{avg_ret:+.2f}%")
        with m5:
            cum_ret = closed_rets.sum() if len(closed_rets) > 0 else 0.0
            st.metric("Cumulative Return %", f"{cum_ret:+.2f}%")

        ordered_j_cols = [
            "Signal Date", "Symbol", "Direction", "Source Tab", "Setup",
            "Entry Price", "Stop Loss", "Target", "Outcome",
            "T+1 Close", "T+1 Return %", "Exit / Latest Close", "Net Return %", "Notes"
        ]

        st.dataframe(
            j_df[ordered_j_cols].style
            .map(color_pos_neg, subset=["T+1 Return %", "Net Return %"])
            .format({
                "Entry Price": "{:,.2f}",
                "Stop Loss": "{:,.2f}",
                "Target": "{:,.2f}",
                "T+1 Close": lambda x: f"{x:,.2f}" if pd.notna(x) else "—",
                "T+1 Return %": lambda x: f"{x:+.2f}%" if pd.notna(x) else "—",
                "Exit / Latest Close": lambda x: f"{x:,.2f}" if pd.notna(x) else "—",
                "Net Return %": lambda x: f"{x:+.2f}%" if pd.notna(x) else "—",
            }),
            use_container_width=True,
            hide_index=True,
            height=400
        )
    
        b1, b2, b3 = st.columns([1.5, 1.5, 1])
        with b1:
            st.download_button(
                label="📥 Export Trade Journal (.csv)",
                data=st.session_state["trade_journal"].to_csv(index=False),
                file_name=f"trade_journal_{dt.date.today().strftime('%Y%m%d')}.csv",
                mime="text/csv",
                use_container_width=True
            )
        with b2:
            restored_csv = st.file_uploader("Restore Journal Backup (.csv)", type=["csv"], label_visibility="collapsed")
            if restored_csv is not None:
                restored_df = pd.read_csv(restored_csv)
                st.session_state["trade_journal"] = restored_df
                save_journal_df(restored_df)
                st.rerun()
        with b3:
            if st.button("🗑️ Clear Journal", use_container_width=True):
                empty_j = pd.DataFrame(columns=JOURNAL_COLS)
                st.session_state["trade_journal"] = empty_j
                save_journal_df(empty_j)
                st.rerun()
    else:
        st.info("No trades logged yet. Select a stock from **Quick-Fill from Today's Scanner Signals** above and click **Save Trade to Journal** to start tracking returns!")

