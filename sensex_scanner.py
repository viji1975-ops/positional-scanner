import streamlit as st
import pandas as pd
import requests
import gzip
import json
from datetime import datetime, date
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="SENSEX O=L / O=H Scanner", layout="wide")
st.title("📊 SENSEX 5-Min Open=Low vs. Open=High Divergence Scanner")

# ==========================================
# SCAN BUTTON AT THE VERY TOP (ALWAYS VISIBLE)
# ==========================================
scan_clicked = st.button("🚀 Scan 5-Min Candles", type="primary")

if "fyers_token" not in st.session_state:
    st.session_state["fyers_token"] = ""


def format_fyers_expiry(exp_date: date, is_monthly: bool = False) -> str:
    yy = exp_date.strftime("%y")
    if is_monthly:
        return f"{yy}{exp_date.strftime('%b').upper()}"
    month_map = {
        1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
        7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"
    }
    return f"{yy}{month_map[exp_date.month]}{exp_date.strftime('%d')}"


with st.sidebar:
    st.header("1. Select Broker API")
    broker = st.selectbox("Broker", ["Fyers API v3", "Upstox API v2"])

    if broker == "Fyers API v3":
        fyers_client_id = st.text_input("Fyers App ID (e.g., XXXXX-100)")

        with st.expander("🔑 Generate Fyers Access Token"):
            fyers_secret_key = st.text_input("Fyers Secret Key", type="password")
            fyers_redirect_uri = st.text_input("Redirect URI", value="https://127.0.0.1")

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

                redirected_input = st.text_input("Step 2: Paste Full Redirect URL")
                
                if st.button("Generate & Apply Token"):
                    try:
                        raw = redirected_input.strip()
                        match = re.search(r"auth_code=([^&]+)", raw)
                        if match:
                            auth_code = match.group(1)
                        else:
                            auth_code = re.sub(r"&.*$", "", raw)

                        session.set_token(auth_code)
                        token_resp = session.generate_token()

                        if token_resp.get("s") == "ok" and "access_token" in token_resp:
                            st.session_state["fyers_token"] = token_resp["access_token"]
                            st.success("✅ Token generated and applied!")
                        else:
                            st.error(f"Token Error: {token_resp}")
                    except Exception as e:
                        st.error(f"Error: {e}")

        fyers_access_token = st.text_input(
            "Fyers Access Token",
            value=st.session_state["fyers_token"],
            type="password"
        )
    else:
        upstox_access_token = st.text_input("Upstox Access Token", type="password")

    st.header("2. Expiry & Strike Settings")
    expiry_date = st.date_input("Option Expiry Date", value=date(2026, 12, 3))
    is_monthly_expiry = st.checkbox("Monthly Expiry Contract (e.g., 26DEC)", value=False)

    fyers_expiry_code = format_fyers_expiry(expiry_date, is_monthly_expiry)
    upstox_expiry_date = expiry_date.strftime("%Y-%m-%d")
    st.caption(f"Symbol Code: Fyers `{fyers_expiry_code}` | Upstox `{upstox_expiry_date}`")

    center_strike = st.number_input("Center Strike (ATM)", value=83300, step=100)
    strike_range = st.slider("Plus/Minus Strikes (e.g. 5 = 11 strikes)", 1, 10, 5)
    tolerance = st.number_input("Tick Tolerance (₹)", value=0.05, step=0.05, format="%.2f")
    scan_date = st.date_input("Trading Date", value=date(2026, 11, 30))

strikes = [center_strike + (i * 100) for i in range(-strike_range, strike_range + 1)]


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
        return pd.DataFrame(), res

    df = pd.DataFrame(candles, columns=["timestamp", "open", "high", "low", "close", "volume", "oi"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").set_index("timestamp")

    df_5m = df.resample("5min").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum"
    }).dropna()
    return df_5m, res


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
        return pd.DataFrame(), res

    df = pd.DataFrame(candles, columns=["epoch", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["epoch"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
    df = df.set_index("timestamp")
    return df[["open", "high", "low", "close", "volume"]], res


def run_scanner():
    signals = []
    debug_log = []
    upstox_df = pd.DataFrame()

    if broker == "Upstox API v2":
        with st.spinner("Downloading Upstox BSE contract master..."):
            upstox_df = load_upstox_bse_instruments()

    progress = st.progress(0)
    for idx, strike in enumerate(strikes):
        if broker == "Fyers API v3":
            ce_sym = f"BSE:SENSEX{fyers_expiry_code}{strike}CE"
            pe_sym = f"BSE:SENSEX{fyers_expiry_code}{strike}PE"
            ce_df, ce_raw = fetch_fyers_5m_candles(ce_sym, fyers_client_id, fyers_access_token, scan_date)
            pe_df, pe_raw = fetch_fyers_5m_candles(pe_sym, fyers_client_id, fyers_access_token, scan_date)
            if ce_df.empty or pe_df.empty:
                debug_log.append(f"{ce_sym}: {ce_raw} | {pe_sym}: {pe_raw}")
                progress.progress((idx + 1) / len(strikes))
                continue
        else:
            sub = upstox_df[(upstox_df["strike_price"] == strike) & (upstox_df["expiry_str"] == upstox_expiry_date)]
            ce_row = sub[sub["instrument_type"] == "CE"]
            pe_row = sub[sub["instrument_type"] == "PE"]
            if ce_row.empty or pe_row.empty:
                debug_log.append(f"Strike {strike} not found in Upstox master")
                progress.progress((idx + 1) / len(strikes))
                continue
            ce_key = ce_row.iloc["instrument_key"]
            pe_key = pe_row.iloc["instrument_key"]
            ce_df, ce_raw = fetch_upstox_5m_candles(ce_key, upstox_access_token, scan_date)
            pe_df, pe_raw = fetch_upstox_5m_candles(pe_key, upstox_access_token, scan_date)
            if ce_df.empty or pe_df.empty:
                debug_log.append(f"Strike {strike}: {ce_raw} | {pe_raw}")
                progress.progress((idx + 1) / len(strikes))
                continue

        merged = ce_df.join(pe_df, lsuffix="_ce", rsuffix="_pe", how="inner")
        merged["ce_chg_%"] = ((merged["close_ce"] - merged["open_ce"]) / merged["open_ce"] * 100).round(2)
        merged["pe_chg_%"] = ((merged["close_pe"] - merged["open_pe"]) / merged["open_pe"] * 100).round(2)

        for ts, row in merged.iterrows():
            ce_ol = abs(row["open_ce"] - row["low_ce"]) <= tolerance
            ce_oh = abs(row["open_ce"] - row["high_ce"]) <= tolerance
            pe_ol = abs(row["open_pe"] - row["low_pe"]) <= tolerance
            pe_oh = abs(row["open_pe"] - row["high_pe"]) <= tolerance

            if ce_ol and pe_oh:
                signals.append({
                    "Signal Time": ts.strftime("%H:%M"),
                    "Strike": strike,
                    "Setup": "CE O=L | PE O=H",
                    "CE Signal": f"OL ({row['ce_chg_%']:+.2f}%)",
                    "PE Signal": f"OH ({row['pe_chg_%']:+.2f}%)",
                    "CE Open/Close": f"{row['open_ce']} → {row['close_ce']}",
                    "PE Open/Close": f"{row['open_pe']} → {row['close_pe']}",
                    "CE Vol": int(row["volume_ce"]),
                    "PE Vol": int(row["volume_pe"])
                })
            elif ce_oh and pe_ol:
                signals.append({
                    "Signal Time": ts.strftime("%H:%M"),
                    "Strike": strike,
                    "Setup": "CE O=H | PE O=L",
                    "CE Signal": f"OH ({row['ce_chg_%']:+.2f}%)",
                    "PE Signal": f"OL ({row['pe_chg_%']:+.2f}%)",
                    "CE Open/Close": f"{row['open_ce']} → {row['close_ce']}",
                })
