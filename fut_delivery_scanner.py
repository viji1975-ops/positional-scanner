import streamlit as st
import pandas as pd
import numpy as np
import zipfile
import io
import re
import time
import urllib.parse
import datetime as dt
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed
from fyers_apiv3 import fyersModel

# ==========================================
# PAGE CONFIG & CUSTOM UI STYLING
# ==========================================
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

# ==========================================
# SESSION STATE INITIALIZATION
# ==========================================
if "fyers_jwt_token" not in st.session_state:
    st.session_state["fyers_jwt_token"] = ""

# ==========================================
# HELPER: DATES, MARKET HOURS & FYERS LOT SIZES
# ==========================================
def get_default_active_date(today_dt: dt.date) -> dt.date:
    if today_dt.weekday() == 5:
        return today_dt - dt.timedelta(days=1)
    elif today_dt.weekday() == 6:
        return today_dt - dt.timedelta(days=2)
    return today_dt

def is_eod_finalized(target_dt: dt.date) -> bool:
    """Returns True only if target_dt is in the past, or today after 15:30 IST."""
    now_ist = dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    today_ist = now_ist.date()
    if target_dt < today_ist:
        return True
    if target_dt == today_ist and now_ist.time() >= dt.time(15, 30):
        return True
    return False

def is_live_market_session(target_dt: dt.date) -> bool:
    """Returns True if target_dt is today and IST time is between 09:15 and 15:30."""
    now_ist = dt.datetime.now(ZoneInfo("Asia/Kolkata"))
    if target_dt != now_ist.date():
        return False
    return dt.time(9, 15) <= now_ist.time() < dt.time(15, 30)

@st.cache_data(ttl=86400, show_spinner=False)
def fetch_fyers_lot_sizes() -> dict:
    """Fetches exact NSE F&O lot sizes from Fyers public symbol master."""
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

# ==========================================
# FILE PARSERS (F&O UDiFF + CM DELIVERY)
# ==========================================
def extract_date_from_filename(filename: str):
    """Safely extracts DDMMYYYY or YYYYMMDD using non-digit boundaries."""
    # Check DDMMYYYY first (e.g., CSQR_M_17112026.csv, MTO_17112026.DAT, sec_bhavdata_full_17112026.csv)
    m_dmy = re.search(r'(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)', filename)
    if m_dmy:
        try:
            return dt.date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))
        except ValueError:
            pass

    # Check YYYYMMDD (e.g., BhavCopy_NSE_FO_0_0_0_20261218_F_0000.csv)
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

    for col in ["ClsPric", "PrvsClsgPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "NewBrdLotSz"]:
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
        "TradDt", "TckrSymb", "FinInstrmTp", "XpryDt", "ClsPric", "Price_Chg_Pct",
        "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "NewBrdLotSz"
    ]].rename(columns={
        "XpryDt": "Near_Expiry",
        "ClsPric": "Near_Close",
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
    merged = near_clean.merge(comb, on=["TradDt", "TckrSymb"], how="left").merge(nxt, on=["TradDt", "TckrSymb"], how="left")
    return merged

def parse_cm_delivery(raw_bytes: bytes, filename: str) -> pd.DataFrame:
    """Supports sec_bhavdata_full_*.csv, CSQR_M_*.csv, and MTO_*.DAT formats."""
    text = raw_bytes.decode("utf-8", errors="ignore")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return pd.DataFrame()

    file_dt = extract_date_from_filename(filename)

    # Check if CSV has headers (sec_bhavdata_full or CSQR_M)
    header_upper = lines[0].upper()
    if "SYMBOL" in header_upper or "SECURITY" in header_upper or "DELIV" in header_upper or "QTY" in header_upper:
        try:
            df = pd.read_csv(io.BytesIO(raw_bytes), low_memory=False)
            df.columns = [c.strip().upper() for c in df.columns]

            # Filter EQ / BE series if series column exists
            series_col = next((c for c in ["SERIES", "SERIES_CODE", "SCTY_SRS"] if c in df.columns), None)
            if series_col:
                df = df[df[series_col].astype(str).str.strip().isin(["EQ", "BE"])].copy()

            sym_col = next((c for c in ["SYMBOL", "TCKRSYMB", "SECURITY_SYMBOL", "SECURITY"] if c in df.columns), None)
            trd_col = next((c for c in ["TTL_TRD_QNTY", "TRADED_QTY", "QTY_TRADED", "TOTTRDQTY"] if c in df.columns), None)
            deliv_qty_col = next((c for c in ["DELIV_QTY", "DELIVERABLE_QTY", "DLV_QTY"] if c in df.columns), None)
            deliv_pct_col = next((c for c in ["DELIV_PER", "DELIVERABLE_PER", "PCT_DELIV", "%_DLV_TO_TRADED_QTY"] if c in df.columns), None)

            if sym_col and deliv_qty_col:
                df["TckrSymb"] = df[sym_col].astype(str).str.strip()
                date_col = next((c for c in ["DATE1", "TRADDT", "DATE", "TIMESTAMP"] if c in df.columns), None)
                if date_col:
                    df["TradDt"] = pd.to_datetime(df[date_col].astype(str).str.strip(), dayfirst=True, errors="coerce").dt.date
                    df["TradDt"] = df["TradDt"].fillna(file_dt)
                else:
                    df["TradDt"] = file_dt

                df["CM_Close"] = pd.to_numeric(df.get("CLOSE_PRICE", df.get("CLOSE", np.nan)), errors="coerce")
                df["CM_PrevClose"] = pd.to_numeric(df.get("PREV_CLOSE", df.get("PREVCLOSE", np.nan)), errors="coerce")
                df["CM_Traded_Qty"] = pd.to_numeric(df[trd_col], errors="coerce").fillna(0.0) if trd_col else 0.0
                df["Deliv_Qty"] = pd.to_numeric(df[deliv_qty_col], errors="coerce").fillna(0.0)
                if deliv_pct_col:
                    df["Deliv_Pct"] = pd.to_numeric(df[deliv_pct_col], errors="coerce").fillna(0.0)
                else:
                    df["Deliv_Pct"] = np.where(df["CM_Traded_Qty"] > 0, (df["Deliv_Qty"] / df["CM_Traded_Qty"]) * 100.0, 0.0)

                df["CM_Price_Chg_Pct"] = np.where(
                    df["CM_PrevClose"].notna() & (df["CM_PrevClose"] > 0),
                    ((df["CM_Close"] - df["CM_PrevClose"]) / df["CM_PrevClose"]) * 100.0,
                    np.nan
                )
                return df[["TradDt", "TckrSymb", "CM_Close", "CM_Price_Chg_Pct", "CM_Traded_Qty", "Deliv_Qty", "Deliv_Pct"]].dropna(subset=["TradDt"])
        except Exception:
            pass

    # Fallback: Headerless MTO / CSQR record-20 format (e.g., 20,SrNo,SYMBOL,EQ,TradedQty,DelivQty,DelivPct)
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
    fo_list = []
    for fname, fbytes in file_payloads:
        df_fo = parse_fo_udiff(fbytes, fname)
        if not df_fo.empty:
            fo_list.append(df_fo)
    return pd.concat(fo_list, ignore_index=True).drop_duplicates(subset=["TradDt", "TckrSymb"]) if fo_list else pd.DataFrame()

@st.cache_data(show_spinner=False)
def process_cm_files(file_payloads):
    cm_list = []
    for fname, fbytes in file_payloads:
        df_cm = parse_cm_delivery(fbytes, fname)
        if not df_cm.empty:
            cm_list.append(df_cm)
    return pd.concat(cm_list, ignore_index=True).drop_duplicates(subset=["TradDt", "TckrSymb"]) if cm_list else pd.DataFrame()

# ==========================================
# FYERS SYMBOL FORMATTER & INTRADAY FETCH (IN LOTS)
# ==========================================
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

def fetch_single_symbol_intraday(fyers, sym: str, near_exp: dt.date, next_exp: dt.date, lot_size: float, prev_dt: dt.date, active_dt: dt.date, mode: str):
    symbols_to_fetch = [build_fyers_fut_symbol(sym, near_exp)]
    if mode == "Combined (Near + Next Month)" and pd.notna(next_exp):
        symbols_to_fetch.append(build_fyers_fut_symbol(sym, next_exp))

    divisor = float(lot_size) if (pd.notna(lot_size) and float(lot_size) > 1) else 1.0

    range_from = (prev_dt - dt.timedelta(days=4)).strftime("%Y-%m-%d")
    range_to = active_dt.strftime("%Y-%m-%d")

    tot_prev_late_vol = 0.0
    tot_prev_late_oi_chg = 0.0
    tot_morn_vol = 0.0
    tot_morn_oi_chg = 0.0
    tot_eve_vol = 0.0
    tot_eve_oi_chg = 0.0

    prev_close = np.nan
    morn_end_close = np.nan
    day_end_close = np.nan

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

        except Exception:
            continue

    morn_price_chg = ((morn_end_close - prev_close) / prev_close * 100.0) if (pd.notna(morn_end_close) and pd.notna(prev_close) and prev_close > 0) else np.nan
    eod_price_chg = ((day_end_close - prev_close) / prev_close * 100.0) if (pd.notna(day_end_close) and pd.notna(prev_close) and prev_close > 0) else np.nan

    return {
        "Symbol": sym,
        "Date": active_dt.strftime("%d/%m/%Y"),
        "Lot_Size": int(divisor),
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
    st.caption("Upload `CSQR_M_*.csv`, `sec_bhavdata_full_*.csv`, or `MTO_*.DAT` for Delivery AI & Scanner.")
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

# ==========================================
# TOP BANNER & FILE PROCESSING
# ==========================================
st.markdown("## 📊 Fut & Delivery AI Scanner")

if not uploaded_fo_files:
    st.info("👈 Upload your 20–25 days of **NSE F&O UDiFF Bhavcopy** files in **2A** (and optionally CM Delivery files in **2B**) in the sidebar to begin.")
    st.stop()

fo_payloads = []
for uf in uploaded_fo_files:
    b, name = read_uploaded_csv_or_zip(uf)
    if b:
        fo_payloads.append((name, b))

cm_payloads = []
if uploaded_cm_files:
    for uf in uploaded_cm_files:
        b, name = read_uploaded_csv_or_zip(uf)
        if b:
            cm_payloads.append((name, b))

fo_df = process_fo_files(fo_payloads)
cm_df = process_cm_files(cm_payloads) if cm_payloads else pd.DataFrame()

if fo_df.empty:
    st.error("No valid NSE F&O UDiFF Bhavcopy files detected in **2A**. Ensure files contain `FinInstrmTp` and `TckrSymb`.")
    st.stop()

# Enrich missing Lot_Size from Fyers Symbol Master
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
# TOP DATE PICKERS (SUPPORTS LIVE + HOLIDAY BACKTESTING)
# ==========================================
d_col1, d_col2, d_col3, d_col4 = st.columns([1.4, 1.4, 1.6, 1.4])

with d_col1:
    default_act = get_default_active_date(dt.date.today())
    active_date = st.date_input(
        "Active Date (Live / Backtest Day)",
        value=default_act,
        help="Pick today/next trading day for live prep, or pick any past trading day (e.g. 16/12/2026) to backtest."
    )

prior_bhav_dates = [d for d in available_dates if d < active_date]
default_prev_date = prior_bhav_dates[-1] if prior_bhav_dates else latest_bhav_date

with d_col2:
    prev_ref_date = st.date_input(
        "Previous Reference Date (EOD Base)",
        value=default_prev_date,
        help="The prior trading day's EOD baseline (e.g. 15/12/2026 when testing 16/12/2026)."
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

# Dynamic EOD Price & Live Price Column Headers & Lookup Maps
prev_eod_col_label = f"EOD Price ({prev_ref_date.strftime('%d/%m/%Y')})"
act_eod_col_label = f"EOD Price ({active_date.strftime('%d/%m/%Y')})"
live_ltp_col_label = "Live Price (LTP)"

prev_bhav_close_map = fo_df[(fo_df["TradDt"] == prev_ref_date) & (fo_df["FinInstrmTp"] == "STF")].set_index("TckrSymb")["Near_Close"].to_dict()
act_bhav_close_map = fo_df[(fo_df["TradDt"] == active_date) & (fo_df["FinInstrmTp"] == "STF")].set_index("TckrSymb")["Near_Close"].to_dict()

# ==========================================
# TAB NAVIGATION
# ==========================================
tab1, tab2, tab3 = st.tabs(["📊 Fut AI Summary", "📦 Delivery AI Summary", "🔍 Delivery Scanner"])

# ==========================================
# TAB 1: FUT AI SUMMARY (SNIPER + MORNING & EVENING SCANNERS)
# ==========================================
with tab1:
    if data_source_mode == "Live / Fyers Intraday Backtest":
        btn_label = f"🚀 Run Fyers Intraday Scan ({active_date.strftime('%d/%m/%Y')} vs {prev_ref_date.strftime('%d/%m/%Y')})"
        run_btn = st.button(btn_label, type="primary")
        if run_btn:
            if not fyers_client_id or not fyers_access_token:
                st.warning("Please enter your **Fyers App ID** and **Access Token (Daily JWT)** in the sidebar.")
            elif active_date <= prev_ref_date:
                st.warning("**Active Date** must be after **Previous Reference Date** (e.g. Active: `16/12/2026`, Previous: `15/12/2026`).")
            else:
                fyers = fyersModel.FyersModel(client_id=fyers_client_id.strip(), token=fyers_access_token.strip(), is_async=False, log_path="")
                scan_df = run_fyers_batch_scan(fyers, latest_fo_snap, prev_ref_date, active_date, oi_mode)
                st.session_state["live_scan_df"] = scan_df

        scan_df = st.session_state.get("live_scan_df", pd.DataFrame()).copy()

        if not scan_df.empty and "Lot_Size" not in scan_df.columns and fyers_lots_map:
            lot_series = scan_df["Symbol"].map(fyers_lots_map).fillna(1.0)
            for col in [
                "Prev Late Vol (2-3:40)", "Prev Late OI (2-3:40)",
                "Morning Vol Chg (9:15-2:00)", "Morning OI Chg (9:15-2:00)",
                "Late Vol Chg (2:00-3:40)", "Late OI Chg (2:00-3:40)"
            ]:
                scan_df[col] = (scan_df[col] / lot_series).round().astype(int)
            scan_df["Lot_Size"] = lot_series.astype(int)
            st.session_state["live_scan_df"] = scan_df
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

        scan_df["Morning Setup"] = scan_df.apply(
            lambda r: classify_intraday_setup(r["Morn Price Chg %"], r["Morn_OI_Pct"]), axis=1
        )
        scan_df["Evening Setup"] = scan_df.apply(
            lambda r: classify_intraday_setup(r["Price Chg %"], r["Late_OI_Pct"]), axis=1
        )
        scan_df["Intraday Setup"] = scan_df.apply(
            lambda r: classify_intraday_setup(r["Price Chg %"], r["Morn_OI_Pct"]), axis=1
        )
        scan_df["Conviction Score"] = (scan_df["Price Chg %"].abs() * 15 + scan_df["Morn_OI_Pct"].abs() * 10).round(1)

        sniper_df = (
            scan_df[scan_df["Intraday Setup"].isin(ACTIONABLE_SETUPS)]
            .sort_values("Conviction Score", ascending=False)
            .head(5)
        )

        st.markdown(f"""
        <div class="section-card">
            <span class="badge-count">Top {len(sniper_df)} High-Conviction Trades</span>
            <h4 style="margin:0; color:#f8fafc;">🎯 Live Intraday Sniper Picks (Price + OI % Surge)</h4>
        </div>
        """, unsafe_allow_html=True)

        base_price_fmt = {
            prev_eod_col_label: "{:,.2f}",
            act_eod_col_label: lambda x: f"{x:,.2f}" if pd.notna(x) else "",
            live_ltp_col_label: lambda x: f"{x:,.2f}" if pd.notna(x) else "",
        }

        if not sniper_df.empty:
            sniper_cols = (
                ["Symbol", "Intraday Setup", "Conviction Score"]
                + price_cols_to_show
                + ["Price Chg %", "Morn_OI_Pct", "Late_OI_Pct", "Morning OI Chg (9:15-2:00)", "Late OI Chg (2:00-3:40)"]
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
            watchlist_str = ",".join([f"NSE:{s}-EQ" for s in sniper_df["Symbol"]])
            st.download_button(
                label="📥 Download Top 5 Sniper Watchlist (Fyers / TradingView CSV)",
                data=watchlist_str,
                file_name=f"sniper_watchlist_{active_date.strftime('%Y%m%d')}.txt",
                mime="text/plain"
            )
        else:
            st.info("No stocks currently meet the strict ≥1.2% Price + ≥3.0% OI Surge Sniper threshold.")

        st.markdown("<div style='margin-top: 16px;'></div>", unsafe_allow_html=True)
        selected_setups = st.multiselect(
            "Filter Morning & Evening Scanners by Intraday Setup (Watchlist / Choppy hidden by default)",
            options=ALL_SETUPS,
            default=ACTIONABLE_SETUPS
        )

        # --- MORNING SCANNER (9:15 - 2:00 SESSION) ---
        morn_df = scan_df[
            (scan_df["Morning OI Chg (9:15-2:00)"] >= min_morn_oi_lots)
            & (scan_df["Morning Setup"].isin(selected_setups))
        ].copy()
        morn_df = morn_df.sort_values(by="Morning OI Chg (9:15-2:00)", ascending=False).head(int(morn_top_n))
        morn_df["Price Chg %"] = morn_df["Morn Price Chg %"]
        morn_df["Intraday Setup"] = morn_df["Morning Setup"]

        morn_cols = (
            ["Symbol", "Date", "Intraday Setup"]
            + price_cols_to_show
            + ["Price Chg %", "Prev Late Vol (2-3:40)", "Prev Late OI (2-3:40)", "Morning Vol Chg (9:15-2:00)", "Morning OI Chg (9:15-2:00)"]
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

        # --- EVENING SCANNER (2:00 - 3:40 SESSION) ---
        eve_df = scan_df[
            (scan_df["Late OI Chg (2:00-3:40)"] >= min_eve_oi_lots)
            & (scan_df["Evening Setup"].isin(selected_setups))
        ].copy()
        eve_df = eve_df.sort_values(by="Late OI Chg (2:00-3:40)", ascending=False)
        eve_df["Intraday Setup"] = eve_df["Evening Setup"]

        eve_cols = (
            ["Symbol", "Date", "Intraday Setup"]
            + price_cols_to_show
            + ["Price Chg %", "Morning OI Chg (9:15-2:00)", "Late OI Chg (2:00-3:40)", "Morning Vol Chg (9:15-2:00)", "Late Vol Chg (2:00-3:40)"]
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
# HELPER: MERGE 20-25 DAY F&O + CM DELIVERY BASELINE
# ==========================================
def build_delivery_analytics(fo_data: pd.DataFrame, cm_data: pd.DataFrame, mode: str) -> pd.DataFrame:
    if cm_data.empty:
        return pd.DataFrame()

    oi_col = "Near_OI_Chg" if mode == "Current Month Futures" else "Comb_OI_Chg"
    tot_oi_col = "Near_OI" if mode == "Current Month Futures" else "Comb_OI"

    fo_stf = fo_data[fo_data["FinInstrmTp"] == "STF"].copy()
    merged = fo_stf.merge(cm_data, on=["TradDt", "TckrSymb"], how="inner")
    if merged.empty:
        return pd.DataFrame()

    merged = merged.sort_values(["TckrSymb", "TradDt"])

    merged["Avg_20D_Deliv_Qty"] = merged.groupby("TckrSymb")["Deliv_Qty"].transform(lambda s: s.rolling(20, min_periods=1).mean())
    merged["Avg_20D_Deliv_Pct"] = merged.groupby("TckrSymb")["Deliv_Pct"].transform(lambda s: s.rolling(20, min_periods=1).mean())
    merged["Deliv_Spike_X"] = np.where(merged["Avg_20D_Deliv_Qty"] > 0, merged["Deliv_Qty"] / merged["Avg_20D_Deliv_Qty"], 1.0)
    merged["OI_Chg_Pct"] = np.where((merged[tot_oi_col] - merged[oi_col]) > 0, (merged[oi_col] / (merged[tot_oi_col] - merged[oi_col])) * 100.0, 0.0)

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
    ).round(1)

    latest_dt = merged["TradDt"].max()
    return merged[merged["TradDt"] == latest_dt].copy()

# ==========================================
# TAB 2: DELIVERY AI SUMMARY
# ==========================================
with tab2:
    if cm_df.empty:
        st.warning("Upload **CM Delivery files** (`CSQR_M_*.csv`, `sec_bhavdata_full_*.csv`, or `MTO_*.DAT`) in **2B** in the sidebar to unlock Delivery AI Summary.")
    else:
        deliv_summary = build_delivery_analytics(fo_df, cm_df, oi_mode)
        if deliv_summary.empty:
            st.warning("No overlapping dates found between your F&O Bhavcopy files (2A) and CM Delivery files (2B).")
        else:
            oi_col = "Near_OI_Chg" if oi_mode == "Current Month Futures" else "Comb_OI_Chg"
            top_ai = deliv_summary.sort_values(by="AI_Score", ascending=False).head(30)

            disp_cols = [
                "TckrSymb", "TradDt", "AI_Signal", "AI_Score",
                "Price_Chg_Pct", "OI_Chg_Pct", oi_col,
                "Deliv_Pct", "Avg_20D_Deliv_Pct", "Deliv_Spike_X"
            ]
            rename_map = {
                "TckrSymb": "Symbol",
                "TradDt": "Date",
                "AI_Signal": "AI Institutional Setup",
                "AI_Score": "AI Score",
                "Price_Chg_Pct": "Price Chg %",
                "OI_Chg_Pct": "Fut OI Chg %",
                oi_col: "Fut OI Chg",
                "Deliv_Pct": "Deliv %",
                "Avg_20D_Deliv_Pct": "20D Avg Deliv %",
                "Deliv_Spike_X": "Deliv Vol Spike (x)"
            }
            out_df = top_ai[disp_cols].rename(columns=rename_map)

            st.markdown(f"""
            <div class="section-card">
                <span class="badge-count">{len(out_df)} High-Conviction Stocks</span>
                <h4 style="margin:0; color:#f8fafc;">Delivery + Futures AI Institutional Summary</h4>
            </div>
            """, unsafe_allow_html=True)

            st.dataframe(
                out_df.style
                .map(color_pos_neg, subset=["Price Chg %", "Fut OI Chg %", "Fut OI Chg"])
                .format({
                    "AI Score": "{:.1f}",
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

# ==========================================
# TAB 3: DELIVERY SCANNER (CUSTOM FILTERS)
# ==========================================
with tab3:
    if cm_df.empty:
        st.warning("Upload **CM Delivery files** (`CSQR_M_*.csv`, `sec_bhavdata_full_*.csv`, or `MTO_*.DAT`) in **2B** in the sidebar to use the Delivery Scanner.")
    else:
        deliv_all = build_delivery_analytics(fo_df, cm_df, oi_mode)
        if not deliv_all.empty:
            c1, c2, c3 = st.columns(3)
            with c1:
                min_spike = st.slider("Min Delivery Volume Spike vs 20D Avg (x)", 1.0, 5.0, 1.5, 0.1)
            with c2:
                setup_filter = st.multiselect(
                    "Filter by AI Setup",
                    options=deliv_all["AI_Signal"].unique().tolist(),
                    default=deliv_all["AI_Signal"].unique().tolist()
                )
            with c3:
                sort_col = st.selectbox("Sort By", ["Deliv Vol Spike (x)", "Deliv %", "Price Chg %", "Fut OI Chg %"])

            filtered = deliv_all[
                (deliv_all["Deliv_Pct"] >= min_deliv_pct) &
                (deliv_all["Deliv_Spike_X"] >= min_spike) &
                (deliv_all["AI_Signal"].isin(setup_filter))
            ].copy()

            scanner_table = filtered[[
                "TckrSymb", "TradDt", "Price_Chg_Pct", "Deliv_Qty", "Avg_20D_Deliv_Qty",
                "Deliv_Spike_X", "Deliv_Pct", "Avg_20D_Deliv_Pct", "OI_Chg_Pct", "AI_Signal"
            ]].rename(columns={
                "TckrSymb": "Symbol",
                "TradDt": "Date",
                "Price_Chg_Pct": "Price Chg %",
                "Deliv_Qty": "Deliverable Qty",
                "Avg_20D_Deliv_Qty": "20D Avg Deliv Qty",
                "Deliv_Spike_X": "Deliv Vol Spike (x)",
                "Deliv_Pct": "Deliv %",
                "Avg_20D_Deliv_Pct": "20D Avg Deliv %",
                "OI_Chg_Pct": "Fut OI Chg %",
                "AI_Signal": "Setup"
            }).sort_values(by=sort_col, ascending=False)

            st.markdown(f"""
            <div class="section-card">
                <span class="badge-count">{len(scanner_table)} Stocks Matched</span>
                <h4 style="margin:0; color:#f8fafc;">20-Day Delivery & Futures Breakout Scanner</h4>
            </div>
            """, unsafe_allow_html=True)

            st.dataframe(
                scanner_table.style
                .map(color_pos_neg, subset=["Price Chg %", "Fut OI Chg %"])
                .format({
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
