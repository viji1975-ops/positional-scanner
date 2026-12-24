import streamlit as st
import pandas as pd
import numpy as np
import time
import threading
from datetime import datetime
from urllib.parse import urlparse, parse_qs
from fyers_apiv3 import fyersModel
from fyers_apiv3.FyersWebsocket import data_ws

st.set_page_config(page_title="Fyers Order Flow & Absorption Scanner", layout="wide")

# ==========================================
# 1. SIDEBAR: FYERS LIVE CONNECTION (MATCHING YOUR UI)
# ==========================================
st.sidebar.header("2. Fyers Live Connection")

app_id = st.sidebar.text_input("Fyers App ID", value="D2B1MP5NVR-100")

with st.sidebar.expander("Generate Fyers Token", expanded=True):
    secret_id = st.text_input("Secret ID", type="password")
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
        st.markdown(f"**1. [Login to Fyers]({auth_url})**")

    redirected_url = st.text_input("2. Paste Redirected URL:")

    if st.button("Apply Token"):
        if redirected_url and secret_id:
            try:
                parsed = urlparse(redirected_url)
                auth_code = parse_qs(parsed.query).get("auth_code", [None])[0]
                if not auth_code and "auth_code=" in redirected_url:
                    auth_code = redirected_url.split("auth_code=")[1].split("&")[0]

                session.set_token(auth_code)
                response = session.generate_token()
                if "access_token" in response:
                    st.session_state["fyers_token"] = response["access_token"]
                    st.sidebar.success("✅ Token Applied!")
                else:
                    st.sidebar.error(f"Token Error: {response}")
            except Exception as e:
                st.sidebar.error(f"Error parsing URL: {e}")
        else:
            st.sidebar.warning("Enter Secret ID and Redirected URL first.")

# ==========================================
# 2. ORDER FLOW & FOOTPRINT ENGINE
# ==========================================
if "ticks_log" not in st.session_state:
    st.session_state["ticks_log"] = []
if "cvd" not in st.session_state:
    st.session_state["cvd"] = 0
if "ws_running" not in st.session_state:
    st.session_state["ws_running"] = False

def classify_and_build_footprint(ticks_df, tf_minutes=5, tick_size=0.05):
    """
    Aggregates live ticks into Footprint candles with:
    - Bar Delta (Ask Vol - Bid Vol)
    - Cumulative Delta (CVD)
    - Point of Control (POC)
    - 3:1 Diagonal Buying Imbalances
    - Bullish Absorption & Breakout Signals
    """
    if ticks_df.empty:
        return pd.DataFrame(), []

    ticks_df["timestamp"] = pd.to_datetime(ticks_df["timestamp"])
    ticks_df["bar_time"] = ticks_df["timestamp"].dt.floor(f"{tf_minutes}min")
    # Round price to nearest price bucket (e.g., 1.0 or 2.0 pts for SENSEX options)
    bucket_step = 2.0
    ticks_df["price_level"] = (ticks_df["ltp"] / bucket_step).round() * bucket_step

    bars_summary = []
    signals = []
    running_cvd = 0

    for bar_time, group in ticks_df.groupby("bar_time"):
        open_p = group["ltp"].iloc[0]
        high_p = group["ltp"].max()
        low_p = group["ltp"].min()
        close_p = group["ltp"].iloc[-1]

        bid_vol = group[group["side"] == "SELL"]["vol_delta"].sum()
        ask_vol = group[group["side"] == "BUY"]["vol_delta"].sum()
        bar_delta = ask_vol - bid_vol
        running_cvd += bar_delta
        total_vol = bid_vol + ask_vol

        # Build Footprint Ladder for this bar
        ladder = group.pivot_table(
            index="price_level",
            columns="side",
            values="vol_delta",
            aggfunc="sum",
            fill_value=0
        ).sort_index()

        if "BUY" not in ladder.columns:
            ladder["BUY"] = 0
        if "SELL" not in ladder.columns:
            ladder["SELL"] = 0

        ladder["Total"] = ladder["BUY"] + ladder["SELL"]
        poc_price = ladder["Total"].idxmax() if not ladder.empty else close_p

        # Detect 3:1 Diagonal Buying Imbalances (Ask[i] >= 3 * Bid[i-1])
        levels = ladder.index.tolist()
        imbalance_count = 0
        stacked_imbalances = 0
        max_stacked = 0

        for i in range(1, len(levels)):
            ask_curr = ladder.loc[levels[i], "BUY"]
            bid_prev = ladder.loc[levels[i - 1], "SELL"]
            if ask_curr > 0 and (bid_prev == 0 or ask_curr >= 3 * bid_prev):
                imbalance_count += 1
                stacked_imbalances += 1
                max_stacked = max(max_stacked, stacked_imbalances)
            else:
                stacked_imbalances = 0

        # ==========================================
        # ENTRY SIGNAL LOGIC
        # ==========================================
        signal_type = "Neutral"
        body_size = close_p - open_p
        bar_range = max(high_p - low_p, 0.05)
        lower_wick = min(open_p, close_p) - low_p

        # 1. Institutional Breakout (Like 12:20 PM Candle)
        if body_size > 0 and (body_size / bar_range) >= 0.70 and bar_delta > 5000 and max_stacked >= 3:
            signal_type = "🚀 INSTITUTIONAL BREAKOUT (Stacked Imbalance)"
            signals.append((bar_time, close_p, poc_price, signal_type, bar_delta))

        # 2. Bullish Absorption (Support Defense on Pullback)
        elif bar_delta < -2000 and close_p >= open_p and (lower_wick / bar_range) >= 0.40:
            signal_type = "🛡️ BULLISH ABSORPTION (Sellers Absorbed)"
            signals.append((bar_time, close_p, poc_price, signal_type, bar_delta))

        bars_summary.append({
            "Time": bar_time.strftime("%H:%M"),
            "Open": round(open_p, 2),
            "High": round(high_p, 2),
            "Low": round(low_p, 2),
            "Close": round(close_p, 2),
            "Bid Vol": int(bid_vol),
            "Ask Vol": int(ask_vol),
            "Bar Delta": int(bar_delta),
            "CVD": int(running_cvd),
            "POC": round(poc_price, 2),
            "Max Stacked Imb": max_stacked,
            "Signal": signal_type
        })

    return pd.DataFrame(bars_summary), signals

# ==========================================
# 3. LIVE WEBSOCKET STREAMER
# ==========================================
st.title("📊 Fyers Live Footprint & Absorption Entry Scanner")

col1, col2, col3 = st.columns([2, 1, 1])
symbol = col1.text_input("Option Symbol (Fyers Format)", value="BSE:SENSEX26D2482200CE")
tf_min = col2.selectbox("Timeframe (Min)", [1, 3, 5], index=2)
delta_thresh = col3.number_input("Min Breakout Delta", value=5000, step=1000)

last_vol_map = {}

def on_message(message):
    if "ltp" in message and "vol_traded_today" in message:
        sym = message.get("symbol", symbol)
        ltp = float(message["ltp"])
        vol_today = int(message["vol_traded_today"])
        bid_p = float(message.get("bid_price", ltp))
        ask_p = float(message.get("ask_price", ltp))

        prev_vol = last_vol_map.get(sym, vol_today)
        vol_delta = max(0, vol_today - prev_vol)
        last_vol_map[sym] = vol_today

        if vol_delta > 0:
            # Classify trade side: At/Above Ask = Aggressive Buy; At/Below Bid = Aggressive Sell
            if ltp >= ask_p:
                side = "BUY"
            elif ltp <= bid_p:
                side = "SELL"
            else:
                side = "BUY" if (ltp - bid_p) >= (ask_p - ltp) else "SELL"

            st.session_state["ticks_log"].append({
                "timestamp": datetime.now(),
                "ltp": ltp,
                "vol_delta": vol_delta,
                "side": side
            })

def start_websocket(token, sym):
    access_token = f"{app_id}:{token}"
    fyers_ws = data_ws.FyersDataSocket(
        access_token=access_token,
        log_path="",
        litemode=False,
        write_to_file=False,
        reconnect=True,
        on_message=on_message
    )
    fyers_ws.connect()
    fyers_ws.subscribe(symbols=[sym], data_type="SymbolUpdate")
    fyers_ws.keep_running()

if "fyers_token" in st.session_state:
    if st.button("▶️ Start Live Order Flow Stream") and not st.session_state["ws_running"]:
        st.session_state["ws_running"] = True
        t = threading.Thread(
            target=start_websocket,
            args=(st.session_state["fyers_token"], symbol),
            daemon=True
        )
        t.start()
        st.success(f"Streaming live ticks for {symbol}...")

    if st.button("🔄 Refresh Footprint Table"):
        df_ticks = pd.DataFrame(st.session_state["ticks_log"])
        bars_df, detected_signals = classify_and_build_footprint(df_ticks, tf_minutes=tf_min)

        if not bars_df.empty:
            st.subheader("Live Footprint Summary (Top & Bottom Metrics)")
            st.dataframe(bars_df.iloc[::-1], use_container_width=True)

            if detected_signals:
                st.subheader("🎯 Detected Institutional Entries")
                for sig in reversed(detected_signals):
                    st.info(
                        f"**{sig[0].strftime('%H:%M')}** | **{sig[3]}** | "
                        f"Entry Price: **{sig[1]}** | POC Support (SL Anchor): **{sig[2]}** | "
                        f"Bar Delta: **{sig[4]:+}**"
                    )
        else:
            st.warning("Waiting for live market ticks...")
else:
    st.info("👈 Connect your Fyers account in the sidebar first.")
