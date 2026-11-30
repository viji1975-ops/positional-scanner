import streamlit as st
import pandas as pd
import requests
import gzip
import json
from datetime import datetime, timedelta
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="SENSEX O=L / O=H Scanner", layout="wide")
st.title("📊 SENSEX 5-Min Open=Low vs. Open=High Divergence Scanner")

# ==========================================
# SIDEBAR: BROKER & SCANNER CONFIGURATION
# ==========================================
with st.sidebar:
    st.header("1. Select Broker API")
    broker = st.selectbox("Broker", ["Fyers API v3", "Upstox API v2"])

    if broker == "Fyers API v3":
        fyers_client_id = st.text_input("Fyers App ID (e.g., XXXXX-100)")
        fyers_access_token = st.text_input("Fyers Access Token", type="password")
        fyers_expiry_code = st.text_input(
            "Fyers Expiry Code (YY + M + DD)", 
            value="26D03",
            help="Format: YY + MonthCode (1-9, O, N, D) + DD. Example: 26D03 for 03 Dec 2026"
        )
    else:
        upstox_access_token = st.text_input("Upstox Access Token", type="password")
        upstox_expiry_date = st.text_input(
            "Upstox Expiry Date (YYYY-MM-DD)", 
            value="2026-12-03"
        )

    st.header("2. Strike & Condition Settings")
    center_strike = st.number_input("Center Strike (ATM)", value=83300, step=100)
    strike_range = st.slider("Plus/Minus Strikes (e.g. 5 = 11 strikes)", 1, 10, 5)
    tolerance = st.number_input(
        "Tick Tolerance (₹)", 
        value=0.05, 
        step=0.05, 
        format="%.2f",
        help="0.00 = Exact Open==Low/High. 0.05 or 0.10 allows 1-2 ticks slip."
    )
    scan_date = st.date_input("Trading Date", value=datetime.now().date())

# Generate list of strikes (e.g., 82800 to 83800)
strikes = [center_strike + (i * 100) for i in range(-strike_range, strike_range + 1)]


# ==========================================
# HELPER 1: UPSTOX BSE INSTRUMENT MASTER
# ==========================================
@st.cache_data(ttl=3600)
def load_upstox_bse_instruments():
    url = "https://upstox.com"
    resp = requests.get(url)
    data = json.loads(gzip.decompress(resp.content).decode("utf-8"))
    df = pd.DataFrame(data)
    # Filter only SENSEX Options
    df = df[(df["segment"] == "BSE_FO") & (df["name"] == "SENSEX")]
    df["expiry_str"] = pd.to_datetime(df["expiry"], unit="ms").dt.strftime("%Y-%m-%d")
    return df


def fetch_upstox_5m_candles(instrument_key, token, target_date):
    # Upstox v2 intraday endpoint supports 1minute; resample to 5minute for exact alignment
    today_str = datetime.now().strftime("%Y-%m-%d")
    target_str = target_date.strftime("%Y-%m-%d")
    
    headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
    if target_str == today_str:
        url = f"https://upstox.com{instrument_key}/1minute"
    else:
        url = f"https://upstox.com{instrument_key}/1minute/{target_str}/{target_str}"

    res = requests.get(url, headers=headers).json()
    candles = res.get("data", {}).get("candles", [])
    if not candles:
        return pd.DataFrame()

    df = pd.DataFrame(candles, columns=["timestamp", "open", "high", "low", "close", "volume", "oi"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").set_index("timestamp")

    # Resample 1-minute candles into 5-minute OHLCV candles
    df_5m = df.resample("5min").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum"
    }).dropna()
    return df_5m


# ==========================================
# HELPER 2: FYERS V3 CANDLE FETCHER
# ==========================================
def fetch_fyers_5m_candles(symbol, client_id, token, target_date):
    fyers = fyersModel.FyersModel(client_id=client_id, token=token, is_async=False, log_path="")
    date_str = target_date.strftime("%Y-%m-%d")
    data = {
        "symbol": symbol,
        "resolution": "5",
        "date_format": "1",
        "range_from": date_str,
        "range_to": date_str,
        "cont_flag": "1"
    }
    res = fyers.history(data=data)
    candles = res.get("candles", [])
    if not candles:
        return pd.DataFrame()

    df = pd.DataFrame(candles, columns=["epoch", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["epoch"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
    df = df.set_index("timestamp")
    return df[["open", "high", "low", "close", "volume"]]


# ==========================================
# CORE SCANNER LOGIC
# ==========================================
def run_scanner():
    signals = []
    upstox_df = pd.DataFrame()

    if broker == "Upstox API v2":
        with st.spinner("Downloading Upstox BSE contract master..."):
            upstox_df = load_upstox_bse_instruments()

    progress = st.progress(0)
    for idx, strike in enumerate(strikes):
        if broker == "Fyers API v3":
            ce_sym = f"BSE:SENSEX{fyers_expiry_code}{strike}CE"
            pe_sym = f"BSE:SENSEX{fyers_expiry_code}{strike}PE"
            ce_df = fetch_fyers_5m_candles(ce_sym, fyers_client_id, fyers_access_token, scan_date)
            pe_df = fetch_fyers_5m_candles(pe_sym, fyers_client_id, fyers_access_token, scan_date)
        else:
            sub = upstox_df[(upstox_df["strike_price"] == strike) & (upstox_df["expiry_str"] == upstox_expiry_date)]
            ce_row = sub[sub["instrument_type"] == "CE"]
            pe_row = sub[sub["instrument_type"] == "PE"]
            if ce_row.empty or pe_row.empty:
                continue
            ce_df = fetch_upstox_5m_candles(ce_row.iloc[0]["instrument_key"], upstox_access_token, scan_date)
            pe_df = fetch_upstox_5m_candles(pe_row.iloc[0]["instrument_key"], upstox_access_token, scan_date)

        if ce_df.empty or pe_df.empty:
            progress.progress((idx + 1) / len(strikes))
            continue

        # Merge CE and PE candles on exact 5-minute timestamps
        merged = ce_df.join(pe_df, lsuffix="_ce", rsuffix="_pe", how="inner")
        merged["ce_chg_%"] = ((merged["close_ce"] - merged["open_ce"]) / merged["open_ce"] * 100).round(2)
        merged["pe_chg_%"] = ((merged["close_pe"] - merged["open_pe"]) / merged["open_pe"] * 100).round(2)

        for ts, row in merged.iterrows():
            ce_ol = abs(row["open_ce"] - row["low_ce"]) <= tolerance
            ce_oh = abs(row["open_ce"] - row["high_ce"]) <= tolerance
            pe_ol = abs(row["open_pe"] - row["low_pe"]) <= tolerance
            pe_oh = abs(row["open_pe"] - row["high_pe"]) <= tolerance

            # Condition 1: CE Open=Low AND PE Open=High (Bullish Call / Bearish Put)
            if ce_ol and pe_oh:
                signals.append({
                    "Signal Time": ts.strftime("%H:%M"),
                    "Strike": strike,
                    "Setup": "CE O=L  |  PE O=H",
                    "CE Signal": f"OL ({row['ce_chg_%']:+.2f}%)",
                    "PE Signal": f"OH ({row['pe_chg_%']:+.2f}%)",
                    "CE Open/Close": f"{row['open_ce']} → {row['close_ce']}",
                    "PE Open/Close": f"{row['open_pe']} → {row['close_pe']}",
                    "CE Vol": int(row["volume_ce"]),
                    "PE Vol": int(row["volume_pe"])
                })

            # Condition 2: CE Open=High AND PE Open=Low (Bearish Call / Bullish Put)
            elif ce_oh and pe_ol:
                signals.append({
                    "Signal Time": ts.strftime("%H:%M"),
                    "Strike": strike,
                    "Setup": "CE O=H  |  PE O=L",
                    "CE Signal": f"OH ({row['ce_chg_%']:+.2f}%)",
                    "PE Signal": f"OL ({row['pe_chg_%']:+.2f}%)",
                    "CE Open/Close": f"{row['open_ce']} → {row['close_ce']}",
                    "PE Open/Close": f"{row['open_pe']} → {row['close_pe']}",
                    "CE Vol": int(row["volume_ce"]),
                    "PE Vol": int(row["volume_pe"])
                })

        progress.progress((idx + 1) / len(strikes))

    return pd.DataFrame(signals)


# ==========================================
# DISPLAY OUTPUT TABLE & MATRIX VIEW
# ==========================================
if st.button("🚀 Scan 5-Min Candles", type="primary"):
    result_df = run_scanner()

    if result_df.empty:
        st.warning("No matching Open=Low / Open=High pairs found for the selected date and tolerance.")
    else:
        st.success(f"Found {len(result_df)} matching divergence signals across {len(strikes)} strikes!")

        # Tab 1: Detailed Signal Log Table
        # Tab 2: Matrix Grid View (Matching your TradingView Screenshot)
        tab1, tab2 = st.tabs(["📋 Detailed Signal Table", "🟩 Strike × Time Matrix Grid"])

        with tab1:
            st.dataframe(result_df.sort_values(["Signal Time", "Strike"]), use_container_width=True)

        with tab2:
            matrix_df = result_df.pivot(index="Strike", columns="Signal Time", values="Setup").fillna("-")
            st.dataframe(matrix_df, use_container_width=True)
