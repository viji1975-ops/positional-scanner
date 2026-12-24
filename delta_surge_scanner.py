import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs
from fyers_apiv3 import fyersModel

# ==========================================
# PAGE CONFIG & DARK THEME STYLING
# ==========================================
st.set_page_config(page_title="Fyers Delta Surge & Trap Scanner", layout="wide")

st.markdown("""
<style>
    .stApp { background-color: #0e1117; color: #fafafa; }
    .metric-card {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 8px;
        padding: 15px;
    }
</style>
""", unsafe_allow_html=True)

# ==========================================
# SIDEBAR: 2. FYERS LIVE CONNECTION
# ==========================================
with st.sidebar:
    st.markdown("### 2. Fyers Live Connection")
    app_id = st.text_input("Fyers App ID", value="D2B1MP5NVR-100")

    with st.expander("Generate Fyers Token", expanded=True):
        secret_id = st.text_input("Secret ID", type="password", value="")
        redirect_uri = st.text_input("Redirect URI", value="https://127.0.0.1")

        if app_id and redirect_uri:
            session = fyersModel.SessionModel(
                client_id=app_id,
                secret_key=secret_id,
                redirect_uri=redirect_uri,
                response_type="code",
                grant_type="authorization_code"
            )
            auth_url = session.generate_authcode()
            st.markdown(f"**1.** [Login to Fyers]({auth_url})")

        redirected_url = st.text_input("2. Paste Redirected URL:", value="")
        if st.button("Apply Token"):
            try:
                parsed = urlparse(redirected_url)
                auth_code = parse_qs(parsed.query).get("auth_code", [None])[0]
                if not auth_code and "auth_code=" in redirected_url:
                    auth_code = redirected_url.split("auth_code=")[1].split("&")[0]

                if auth_code and secret_id:
                    session = fyersModel.SessionModel(
                        client_id=app_id,
                        secret_key=secret_id,
                        redirect_uri=redirect_uri,
                        response_type="code",
                        grant_type="authorization_code"
                    )
                    session.set_token(auth_code)
                    resp = session.generate_token()
                    if "access_token" in resp:
                        st.session_state["fyers_token"] = resp["access_token"]
                        st.success("Token Generated!")
                    else:
                        st.error(f"Token Error: {resp}")
                else:
                    st.warning("Enter Secret ID and valid Redirected URL.")
            except Exception as e:
                st.error(f"Error parsing URL: {e}")

    active_token = st.text_input(
        "Active Access Token",
        value=st.session_state.get("fyers_token", ""),
        type="password"
    )
    if active_token:
        st.session_state["fyers_token"] = active_token

    st.divider()
    st.markdown("### Scanner Settings")
    surge_mult = st.slider("Delta Surge Multiplier (vs Prev Bar)", 2.0, 10.0, 4.0, 0.5)
    min_ltp = st.number_input("Min Option LTP (₹)", value=20.0, step=5.0)
    strike_range = st.slider("ATM ± Strikes to Scan", 1, 8, 3)

# ==========================================
# CORE ORDER-FLOW & DELTA SURGE ENGINE
# ==========================================
def get_fyers_client():
    token = st.session_state.get("fyers_token", "")
    if not token or not app_id:
        return None
    return fyersModel.FyersModel(client_id=app_id, token=token, is_async=False, log_path="")

def fetch_5m_candles(fyers, symbol):
    today = datetime.now().strftime("%Y-%m-%d")
    yesterday = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")
    data = {
        "symbol": symbol,
        "resolution": "5",
        "date_format": "1",
        "range_from": yesterday,
        "range_to": today,
        "cont_flag": "1"
    }
    resp = fyers.history(data=data)
    if resp.get("s") != "ok" or not resp.get("candles"):
        return pd.DataFrame()

    df = pd.DataFrame(resp["candles"], columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["datetime"] = pd.to_datetime(df["timestamp"], unit="s").dt.tz_localize("UTC").dt.tz_convert("Asia/Kolkata")

    # 1. Estimated Bar Delta (Intrabar Buying vs Selling Pressure)
    bar_range = (df["high"] - df["low"]).replace(0, np.nan)
    buy_ratio = (df["close"] - df["low"]) / bar_range
    buy_ratio = buy_ratio.fillna(0.5)
    df["bar_delta"] = df["volume"] * (2 * buy_ratio - 1)

    # 2. Cumulative Delta (CD) per session
    df["date"] = df["datetime"].dt.date
    df["cum_delta"] = df.groupby("date")["bar_delta"].cumsum()

    # 3. Intraday VWAP for Trend Confirmation
    typical_price = (df["high"] + df["low"] + df["close"]) / 3
    df["vwap"] = (
        df.groupby("date")
        .apply(lambda g: (typical_price.loc[g.index] * g["volume"]).cumsum() / g["volume"].cumsum())
        .reset_index(level=0, drop=True)
    )

    # 4. Upper Wick % (Detects Trapped Buyers on Opposite Leg)
    df["upper_wick_pct"] = (df["high"] - df[["open", "close"]].max(axis=1)) / bar_range.fillna(1)
    return df

def evaluate_pair(ce_df, pe_df, strike, index_name, multiplier):
    if len(ce_df) < 5 or len(pe_df) < 5:
        return []

    signals = []
    # Check the last 2 completed/active bars
    for idx in [-2, -1]:
        c_curr, c_prev = ce_df.iloc[idx], ce_df.iloc[idx - 1]
        p_curr, p_prev = pe_df.iloc[idx], pe_df.iloc[idx - 1]

        # --- CHECK CE DELTA SURGE + PE TRAPPED BUYERS ---
        ce_surge = (
            c_curr["close"] > c_prev["high"] and
            c_curr["bar_delta"] > 0 and
            c_curr["bar_delta"] >= abs(c_prev["bar_delta"]) * multiplier and
            c_curr["close"] > c_curr["vwap"]
        )
        pe_trapped = (
            p_curr["close"] < p_curr["open"] and
            (p_curr["upper_wick_pct"] > 0.35 or p_curr["bar_delta"] < 0)
        )

        if ce_surge:
            grade = "A+ (Surge + Opposite Trap)" if pe_trapped else "B (Delta Surge Only)"
            signals.append({
                "Time": c_curr["datetime"].strftime("%H:%M"),
                "Index": index_name,
                "Strike": strike,
                "Leg": "CE BUY",
                "Grade": grade,
                "LTP": round(c_curr["close"], 2),
                "Prev Delta": f"{int(c_prev['bar_delta']):,}",
                "Curr Delta": f"{int(c_curr['bar_delta']):,}",
                "Surge Ratio": f"{round(c_curr['bar_delta'] / max(abs(c_prev['bar_delta']), 1), 1)}x",
                "VWAP Status": "Above VWAP",
                "Stop Loss": round(c_prev["low"], 2)
            })

        # --- CHECK PE DELTA SURGE + CE TRAPPED BUYERS ---
        pe_surge = (
            p_curr["close"] > p_prev["high"] and
            p_curr["bar_delta"] > 0 and
            p_curr["bar_delta"] >= abs(p_prev["bar_delta"]) * multiplier and
            p_curr["close"] > p_curr["vwap"]
        )
        ce_trapped = (
            c_curr["close"] < c_curr["open"] and
            (c_curr["upper_wick_pct"] > 0.35 or c_curr["bar_delta"] < 0)
        )

        if pe_surge:
            grade = "A+ (Surge + Opposite Trap)" if ce_trapped else "B (Delta Surge Only)"
            signals.append({
                "Time": p_curr["datetime"].strftime("%H:%M"),
                "Index": index_name,
                "Strike": strike,
                "Leg": "PE BUY",
                "Grade": grade,
                "LTP": round(p_curr["close"], 2),
                "Prev Delta": f"{int(p_prev['bar_delta']):,}",
                "Curr Delta": f"{int(p_curr['bar_delta']):,}",
                "Surge Ratio": f"{round(p_curr['bar_delta'] / max(abs(p_prev['bar_delta']), 1), 1)}x",
                "VWAP Status": "Above VWAP",
                "Stop Loss": round(p_prev["low"], 2)
            })

    return signals

# ==========================================
# MAIN DASHBOARD UI
# ==========================================
st.title("⚡ Institutional Delta Surge & Opposite-Leg Trap Scanner")
st.caption("Detects 4x–10x Bar Delta Surges + Exhaustion Absorption + Opposite-Leg Trapped Buyers")

col1, col2, col3 = st.columns([2, 2, 1])
with col1:
    selected_indices = st.multiselect(
        "Select Indices",
        ["NIFTY", "BANKNIFTY", "SENSEX"],
        default=["NIFTY", "SENSEX"]
    )
with col2:
    expiry_code = st.text_input(
        "Fyers Expiry Prefix (e.g., 26D24 for weekly or 26DEC for monthly)",
        value="26DEC"
    )
with col3:
    st.write("")
    st.write("")
    run_scan = st.button("🔍 Scan Live Now", use_container_width=True)

INDEX_MAP = {
    "NIFTY": {"spot": "NSE:NIFTY50-INDEX", "prefix": "NSE:NIFTY", "step": 50},
    "BANKNIFTY": {"spot": "NSE:NIFTYBANK-INDEX", "prefix": "NSE:BANKNIFTY", "step": 100},
    "SENSEX": {"spot": "BSE:SENSEX-INDEX", "prefix": "BSE:SENSEX", "step": 100},
}

if run_scan:
    fyers = get_fyers_client()
    if not fyers:
        st.error("Please generate or paste your Active Access Token in the sidebar first.")
    else:
        all_results = []
        progress = st.progress(0)
        total_steps = len(selected_indices)

        for i, idx_name in enumerate(selected_indices):
            cfg = INDEX_MAP[idx_name]
            quote = fyers.quotes(data={"symbols": cfg["spot"]})
            if quote.get("s") != "ok":
                st.warning(f"Could not fetch spot for {idx_name}")
                continue

            spot_ltp = quote["d"][0]["v"]["lp"]
            atm = round(spot_ltp / cfg["step"]) * cfg["step"]
            strikes = [atm + (s * cfg["step"]) for s in range(-strike_range, strike_range + 1)]

            for strike in strikes:
                ce_sym = f"{cfg['prefix']}{expiry_code}{strike}CE"
                pe_sym = f"{cfg['prefix']}{expiry_code}{strike}PE"

                ce_df = fetch_5m_candles(fyers, ce_sym)
                pe_df = fetch_5m_candles(fyers, pe_sym)

                if not ce_df.empty and not pe_df.empty:
                    if ce_df.iloc[-1]["close"] >= min_ltp or pe_df.iloc[-1]["close"] >= min_ltp:
                        found = evaluate_pair(ce_df, pe_df, strike, idx_name, surge_mult)
                        all_results.extend(found)

            progress.progress((i + 1) / total_steps)

        if all_results:
            res_df = pd.DataFrame(all_results)
            # Prioritize A+ setups first
            res_df = res_df.sort_values(by=["Grade", "Time"], ascending=[True, False])
            st.success(f"Found {len(res_df)} Active Delta Surge Setups!")
            st.dataframe(res_df, use_container_width=True, hide_index=True)
        else:
            st.info("No Delta Surge + Trap setups triggered on the latest 5-minute candles.")
