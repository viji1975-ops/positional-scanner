import streamlit as st
import pandas as pd
import requests
import gzip
import json
import urllib.parse
from datetime import datetime, date
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="SENSEX O=L / O=H Scanner", layout="wide")
st.title("📊 SENSEX 5-Min Open=Low vs. Open=High Divergence Scanner")

# Initialize session state to store generated Fyers Access Token
if "fyers_token" not in st.session_state:
    st.session_state["fyers_token"] = ""


# ==========================================
# HELPER: FORMAT FYERS EXPIRY (WEEKLY & MONTHLY)
# ==========================================
def format_fyers_expiry(exp_date: date, is_monthly: bool = False) -> str:
    yy = exp_date.strftime("%y")
    if is_monthly:
        # Monthly format: YY + MMM (e.g., 26DEC)
        mmm = exp_date.strftime("%b").upper()
        return f"{yy}{mmm}"
    else:
        # Weekly format: YY + M(1-9, O, N, D) + DD (e.g., 26D03)
        month_map = {
            1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
            7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"
        }
        m_code = month_map[exp_date.month]
        dd = exp_date.strftime("%d")
        return f"{yy}{m_code}{dd}"


# ==========================================
# SIDEBAR: BROKER & TOKEN CONFIGURATION
# ==========================================
with st.sidebar:
    st.header("1. Select Broker API")
    broker = st.selectbox("Broker", ["Fyers API v3", "Upstox API v2"])

    if broker == "Fyers API v3":
        fyers_client_id = st.text_input("Fyers App ID (e.g., XXXXX-100)")

        # --- Built-in Fyers Token Generator ---
        with st.expander("🔑 Generate Fyers Access Token"):
            fyers_secret_key = st.text_input("Fyers Secret Key", type="password")
            fyers_redirect_uri = st.text_input(
                "Redirect URI (must match Fyers App Dashboard)",
                value="https://fyers.in"
            )

            if fyers_client_id and fyers_secret_key and fyers_redirect_uri:
                session = fyersModel.SessionModel(
                    client_id=fyers_client_id,
                    secret_key=fyers_secret_key,
                    redirect_uri=fyers_redirect_uri,
                    response_type="code",
                    grant_type="authorization_code"
                )
                auth_url = session.generate_authcode()
                st.markdown(f"**Step 1:** [👉 Click Here to Login to Fyers]({auth_url})")

                redirected_input = st.text_input(
                    "Step 2: Paste Full Redirect URL (or just auth_code)",
                    placeholder="https://...?s=ok&code=200&auth_code=eyJ..."
                )
                
                if st.button("Generate & Apply Token"):
                    try:
                        raw = redirected_input.strip()
                        if "auth_code=" in raw:
                            # Extract strictly between 'auth_code=' and the next '&'
                            auth_code = raw.split("auth_code=")[1].split("&")[0]
                        else:
                            # Strip '&state=...' if user copied from the middle of the URL
                            auth_code = raw.split("&")[0]

                        session.set_token(auth_code)
                        token_resp = session.generate_token()

                        if token_resp.get("s") == "ok" and "access_token" in token_resp:
                            st.session_state["fyers_token"] = token_resp["access_token"]
                            st.success("✅ Token generated and applied!")
                        else:
                            st.error(f"Token Error: {token_resp}")
                    except Exception as e:
                        st.error(f"Failed to extract auth_code: {e}")
            else:
                st.info("Enter App ID, Secret Key, and Redirect URI above to get your login link.")

        fyers_access_token = st.text_input(
            "Fyers Access Token",
            value=st.session_state["fyers_token"],
            type="password"
        )
    else:
        upstox_access_token = st.text_input("Upstox Access Token", type="password")

    st.header("2. Expiry & Strike Settings")
    expiry_date = st.date_input(
        "Option Expiry Date",
        value=date(2026, 12, 3),
        help="Pick the contract expiry date from the calendar"
    )
    is_monthly_expiry = st.checkbox(
        "Monthly Expiry Contract (e.g., 26DEC)",
        value=False,
        help="Check this ONLY if the selected date is the final monthly expiry of the month"
    )

    fyers_expiry_code = format_fyers_expiry(expiry_date, is_monthly_expiry)
    upstox_expiry_date = expiry_date.strftime("%Y-%m-%d")
    st.caption(f"Symbol Code: Fyers `{fyers_expiry_code}` | Upstox `{upstox_expiry_date}`")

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
    df = df[(df["segment"] == "BSE_FO") & (df["name"] == "SENSEX")]
    df["expiry_str"] = pd.to_datetime(df["expiry"], unit="ms").dt.strftime("%Y-%m-%d")
    return df


def fetch_upstox_5m_candles(instrument_key, token, target_date):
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

    # Resample 1-minute candles into 5-minute OHLCV bars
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
                progress.progress((idx + 1) / len(strikes))
                continue
            ce_df = fetch_upstox_5m_candles(ce_row.iloc["instrument_key"], upstox_access_token, scan_date)
            pe_df = fetch_upstox_5m_candles(pe_row.iloc["instrument_key"], upstox_access_token, scan_date)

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
