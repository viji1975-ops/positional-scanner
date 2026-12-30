import time
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, parse_qs

import numpy as np
import pandas as pd
import streamlit as st
from fyers_apiv3 import fyersModel
from fyers_apiv3.FyersWebsocket import data_ws

st.set_page_config(page_title="Fyers OFA Option Scanner", layout="wide")

st.set_page_config(page_title="Fyers OFA Option Scanner", layout="wide")

IST = timezone(timedelta(hours=5, minutes=30))

def now_ist_dt() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)

# ---------------------------------------------------------
# 1. SESSION STATE INITIALIZATION
# ---------------------------------------------------------
if "access_token" not in st.session_state:
    st.session_state.access_token = ""
if "tick_store" not in st.session_state:
    st.session_state.tick_store = {}
if "ws_running" not in st.session_state:
    st.session_state.ws_running = False

# ---------------------------------------------------------
# 2. HELPER FUNCTIONS: EXPIRY & SYMBOL FORMATTING
# ---------------------------------------------------------
def get_next_expiry_prefix(index_name: str) -> str:
    """
    Returns Fyers weekly/monthly symbol prefix:
    NIFTY -> Weekly Tuesday (YYMDD)
    SENSEX -> Weekly Thursday (YYMDD)
    BANKNIFTY -> Monthly Last Tuesday (YYMMM)
    """
    today = now_ist_dt()
    month_map = {
        1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
        7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"
    }

    if index_name == "NIFTY":
        # Weekly Tuesday (weekday == 1)
        days_ahead = (1 - today.weekday()) % 7
        if days_ahead == 0 and today.hour >= 15 and today.minute >= 30:
            days_ahead = 7
        exp = today + timedelta(days=days_ahead)
        return f"NSE:NIFTY{exp.strftime('%y')}{month_map[exp.month]}{exp.strftime('%d')}"

    elif index_name == "SENSEX":
        # Weekly Thursday (weekday == 3)
        days_ahead = (3 - today.weekday()) % 7
        if days_ahead == 0 and today.hour >= 15 and today.minute >= 30:
            days_ahead = 7
        exp = today + timedelta(days=days_ahead)
        return f"BSE:SENSEX{exp.strftime('%y')}{month_map[exp.month]}{exp.strftime('%d')}"

    else:  # BANKNIFTY Monthly (Last Tuesday)
        next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        last_day = next_month - timedelta(days=1)
        while last_day.weekday() != 1:
            last_day -= timedelta(days=1)
        if last_day.date() < today.date():
            next_month2 = (last_day.replace(day=28) + timedelta(days=4)).replace(day=1)
            last_day = next_month2 - timedelta(days=1)
            while last_day.weekday() != 1:
                last_day -= timedelta(days=1)
        return f"NSE:BANKNIFTY{last_day.strftime('%y%b').upper()}"


def calculate_supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0) -> pd.DataFrame:
    if len(df) < period + 2:
        df["supertrend"] = np.nan
        df["st_dir"] = 0
        return df

    high, low, close = df["high"], df["low"], df["close"]
    tr1 = high - low
    tr2 = (high - close.shift(1)).abs()
    tr3 = (low - close.shift(1)).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()

    hl2 = (high + low) / 2
    upperband = hl2 + (multiplier * atr)
    lowerband = hl2 - (multiplier * atr)

    st_val = np.zeros(len(df))
    st_dir = np.ones(len(df))

    for i in range(1, len(df)):
        if close.iloc[i] > upperband.iloc[i - 1]:
            st_dir[i] = 1
        elif close.iloc[i] < lowerband.iloc[i - 1]:
            st_dir[i] = -1
        else:
            st_dir[i] = st_dir[i - 1]
            if st_dir[i] == 1 and lowerband.iloc[i] < lowerband.iloc[i - 1]:
                lowerband.iloc[i] = lowerband.iloc[i - 1]
            if st_dir[i] == -1 and upperband.iloc[i] > upperband.iloc[i - 1]:
                upperband.iloc[i] = upperband.iloc[i - 1]

        st_val[i] = lowerband.iloc[i] if st_dir[i] == 1 else upperband.iloc[i]

    df["supertrend"] = st_val
    df["st_dir"] = st_dir
    return df


# ---------------------------------------------------------
# 3. LIVE WEBSOCKET TICK COLLECTOR (DELTA ENGINE)
# ---------------------------------------------------------
def start_fyers_ws(client_id: str, access_token: str, symbols: list, tick_store: dict):
    full_token = f"{client_id}:{access_token}"
    last_state = {}

    def on_message(msg):
        if not isinstance(msg, dict) or "symbol" not in msg or "ltp" not in msg:
            return
        sym = msg["symbol"]
        ltp = float(msg["ltp"])
        vol_traded = float(msg.get("vol_traded_today", 0))
        bid = float(msg.get("bid_price", 0))
        ask = float(msg.get("ask_price", 0))
        now = now_ist_dt()

        prev = last_state.get(sym, {"ltp": ltp, "vol": vol_traded})
        tick_vol = max(0.0, vol_traded - prev["vol"]) if prev["vol"] > 0 else 0.0

        # Classify Aggressive Buy vs Sell using Bid/Ask & Tick Rule
        if tick_vol > 0:
            if ask > 0 and ltp >= ask:
                buy_v, sell_v = tick_vol, 0.0
            elif bid > 0 and ltp <= bid:
                buy_v, sell_v = 0.0, tick_vol
            elif ltp > prev["ltp"]:
                buy_v, sell_v = tick_vol, 0.0
            elif ltp < prev["ltp"]:
                buy_v, sell_v = 0.0, tick_vol
            else:
                buy_v, sell_v = tick_vol * 0.5, tick_vol * 0.5

            bucket = now.replace(second=0, microsecond=0)
            bucket = bucket - timedelta(minutes=bucket.minute % 5)

            if sym not in tick_store:
                tick_store[sym] = {}
            if bucket not in tick_store[sym]:
                tick_store[sym][bucket] = {
                    "open": ltp, "high": ltp, "low": ltp, "close": ltp,
                    "buy_vol": 0.0, "sell_vol": 0.0, "delta": 0.0
                }
            bar = tick_store[sym][bucket]
            bar["high"] = max(bar["high"], ltp)
            bar["low"] = min(bar["low"], ltp)
            bar["close"] = ltp
            bar["buy_vol"] += buy_v
            bar["sell_vol"] += sell_v
            bar["delta"] = bar["buy_vol"] - bar["sell_vol"]

        last_state[sym] = {"ltp": ltp, "vol": vol_traded}

    def on_connect():
        fyers_ws.subscribe(symbols=symbols, data_type="SymbolUpdate")
        fyers_ws.keep_running()

    fyers_ws = data_ws.FyersDataSocket(
        access_token=full_token,
        log_path="",
        litemode=False,
        write_to_file=False,
        reconnect=True,
        on_connect=on_connect,
        on_message=on_message
    )
    fyers_ws.connect()


# ---------------------------------------------------------
# 4. SIDEBAR: FYERS LIVE CONNECTION
# ---------------------------------------------------------
with st.sidebar:
    st.header("Fyers Live Connection")
    client_id = st.text_input("App ID (Client ID)", placeholder="e.g. XXXXXXXX-100")
    secret_key = st.text_input("Secret ID", type="password", placeholder="Enter Secret ID")
    redirect_uri = st.text_input("Redirect URI", value="https://fyers.in")

    if client_id and redirect_uri:
        session = fyersModel.SessionModel(
            client_id=client_id.strip(),
            secret_key=secret_key.strip(),
            redirect_uri=redirect_uri.strip(),
            response_type="code",
            grant_type="authorization_code"
        )
        auth_url = session.generate_authcode()
        st.markdown(f"**[1. Login to Fyers]({auth_url})**")

    redirected_url = st.text_input("2. Paste Redirected URL", placeholder="Paste URL with ?auth_code=...")

    if st.button("Apply Token", type="primary", use_container_width=True):
        if not (client_id and secret_key and redirected_url):
            st.error("Fill in App ID, Secret ID, and Redirected URL.")
        else:
            parsed = urlparse(redirected_url.strip())
            auth_code = parse_qs(parsed.query).get("auth_code", [None])[0] or redirected_url.strip()
            session = fyersModel.SessionModel(
                client_id=client_id.strip(),
                secret_key=secret_key.strip(),
                redirect_uri=redirect_uri.strip(),
                response_type="code",
                grant_type="authorization_code"
            )
            session.set_token(auth_code)
            res = session.generate_token()
            if "access_token" in res:
                st.session_state.access_token = res["access_token"]
                st.success("Access Token Active!")
            else:
                st.error(f"Failed: {res}")

    if st.session_state.access_token:
        st.divider()
        st.text_area("Active Access Token", value=st.session_state.access_token, height=90)

# ---------------------------------------------------------
# 5. MAIN DASHBOARD: TOP CONTROL BAR & LIVE STATUS
# ---------------------------------------------------------
st.title("OFA Option Buying Scanner (Absorption • Breakout • Delta Surge)")

if not st.session_state.access_token:
    st.info("Connect your Fyers account in the sidebar to begin scanning.")
    st.stop()

fyers = fyersModel.FyersModel(
    client_id=client_id.strip(),
    is_async=False,
    token=st.session_state.access_token,
    log_path=""
)

col1, col2, col3, col4, col5 = st.columns([1.1, 1.4, 1.0, 1.0, 1.0])
with col1:
    index_choice = st.selectbox("Index", ["NIFTY", "SENSEX", "BANKNIFTY"])
with col2:
    default_prefix = get_next_expiry_prefix(index_choice)
    expiry_prefix = st.text_input("Expiry Prefix (Editable)", value=default_prefix)
with col3:
    strike_range = st.slider("ATM ± Strikes", 1, 6, 3)
with col4:
    st.write("")  # Vertical alignment spacer
    scan_now = st.button("🔍 Scan Now", type="primary", use_container_width=True)
with col5:
    st.write("")  # Vertical alignment spacer
    auto_refresh = st.checkbox("Auto-Refresh (5s)", value=True)

# Clear historical cache on manual "Scan Now" click so fresh candles pull immediately
if scan_now:
    st.cache_data.clear()

# Live Scanner Status Banner (Running vs Idle + Last Scan Timestamp)
last_scan_time = now_ist_dt().strftime("%H:%M:%S IST")
ws_badge = "🟢 WebSocket Connected" if st.session_state.ws_running else "🟡 Initializing Feed..."

if auto_refresh:
    st.success(f"**STATUS: 🟢 RUNNING LIVE (Auto-Scanning every 5s)** | {ws_badge} | **Last Scan:** `{last_scan_time}`")
else:
    st.warning(f"**STATUS: ⏸️ IDLE / PAUSED (Manual Mode)** | {ws_badge} | **Last Scan:** `{last_scan_time}` — Click **🔍 Scan Now** or enable **Auto-Refresh (5s)**")

# Fetch Spot Price & Build Strike Pair List
spot_map = {"NIFTY": "NSE:NIFTY50-INDEX", "SENSEX": "BSE:SENSEX-INDEX", "BANKNIFTY": "NSE:NIFTYBANK-INDEX"}
step_map = {"NIFTY": 50, "SENSEX": 100, "BANKNIFTY": 100}

quote_res = fyers.quotes({"symbols": spot_map[index_choice]})
if quote_res.get("s") != "ok":
    st.error(f"Error fetching spot quote: {quote_res}")
    st.stop()

spot_ltp = quote_res["d"][0]["v"]["lp"]
step = step_map[index_choice]
atm_strike = round(spot_ltp / step) * step

strikes = [atm_strike + (i * step) for i in range(-strike_range, strike_range + 1)]
symbols_to_watch = []
for s in strikes:
    symbols_to_watch.append(f"{expiry_prefix}{s}CE")
    symbols_to_watch.append(f"{expiry_prefix}{s}PE")

st.caption(f"**{index_choice} Spot:** `{spot_ltp}` | **ATM:** `{atm_strike}` | **Monitoring:** `{len(symbols_to_watch)}` CE/PE Contracts")

# Start WebSocket Thread Once
if not st.session_state.ws_running:
    t = threading.Thread(
        target=start_fyers_ws,
        args=(client_id.strip(), st.session_state.access_token, symbols_to_watch, st.session_state.tick_store),
        daemon=True
    )
    t.start()
    st.session_state.ws_running = True
    st.toast("Live OFA WebSocket Feed Started!")

# ---------------------------------------------------------
# 6. CACHED HISTORICAL WARMUP + LIVE WEBSOCKET MERGE
# ---------------------------------------------------------
@st.cache_data(ttl=60, show_spinner=False)
def fetch_today_history(sym: str, today_str: str):
    hist = fyers.history({
        "symbol": sym,
        "resolution": "5",
        "date_format": "1",
        "range_from": today_str,
        "range_to": today_str,
        "cont_flag": "1"
    })
    if hist.get("s") != "ok" or not hist.get("candles"):
        return pd.DataFrame()
    df = pd.DataFrame(hist["candles"], columns=["ts", "open", "high", "low", "close", "volume"])
    df["dt"] = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return df


def analyze_strike_pair(strike: int):
    ce_sym = f"{expiry_prefix}{strike}CE"
    pe_sym = f"{expiry_prefix}{strike}PE"
    today_str = now_ist_dt().strftime("%Y-%m-%d")

    results = {}
    for leg, sym in [("CE", ce_sym), ("PE", pe_sym)]:
        df = fetch_today_history(sym, today_str).copy()
        if df.empty:
            return None

        bar_range = (df["high"] - df["low"]).replace(0, np.nan)
        buy_ratio = ((df["close"] - df["low"]) / bar_range).fillna(0.5)
        df["delta"] = df["volume"] * (2 * buy_ratio - 1)

        live_bars = st.session_state.tick_store.get(sym, {})
        for idx, row in df.iterrows():
            b_time = row["dt"]
            if b_time in live_bars:
                df.at[idx, "delta"] = live_bars[b_time]["delta"]
                df.at[idx, "high"] = max(row["high"], live_bars[b_time]["high"])
                df.at[idx, "low"] = min(row["low"], live_bars[b_time]["low"])
                df.at[idx, "close"] = live_bars[b_time]["close"]

        df["cum_delta"] = df["delta"].cumsum()
        df = calculate_supertrend(df)
        results[leg] = df

    return results

# ---------------------------------------------------------
# 7. EVALUATE SETUPS, LOG HISTORY & TRACK TGT / SL HITS
# ---------------------------------------------------------
if "trade_log" not in st.session_state:
    st.session_state.trade_log = []

# Reset log only if user switches Index or Expiry Prefix
current_context = f"{index_choice}_{expiry_prefix}"
if st.session_state.get("trade_context") != current_context:
    st.session_state.trade_log = []
    st.session_state.trade_context = current_context

scanner_rows = []
now_ist = now_ist_dt().strftime("%H:%M:%S")

for s in strikes:
    pair_data = analyze_strike_pair(s)
    if not pair_data:
        continue

    for active_leg, opp_leg in [("PE", "CE"), ("CE", "PE")]:
        df_act = pair_data[active_leg]
        df_opp = pair_data[opp_leg]

        if len(df_act) < 4 or len(df_opp) < 4:
            continue

        curr = df_act.iloc[-1]
        prev = df_act.iloc[-2]
        opp_curr = df_opp.iloc[-1]
        opp_prev = df_opp.iloc[-2]

        contract_key = f"{s} {active_leg}"
        bar_time_str = curr["dt"].strftime("%H:%M")
        is_green = curr["close"] > curr["open"]
        opp_red = opp_curr["close"] < opp_curr["open"]
        prior_3_high = df_act.iloc[-4:-1]["high"].max()
        prior_3_low = df_act.iloc[-4:-1]["low"].min()

        setup_tag = "WAIT"
        entry_val, sl_val, t1_val = None, None, None
        efficiency_score = int(round(curr["delta"] / max(curr["close"], 1), 0))

        # Strict First-Bar Reversal Check
        is_first_reversal = (
            (prev["st_dir"] == -1 and curr["st_dir"] == 1) or
            (prev["cum_delta"] <= 0 and curr["cum_delta"] > 0)
        )
        freshness = "🔥 FRESH" if is_first_reversal else "⚡ CONTINUATION"

        # SETUP 1: ABSORPTION BASE (Only fires when price breaks prior bar high + Cum Delta > 0 or ST Bullish)
        if (
            is_green
            and curr["delta"] < 0
            and curr["low"] >= prior_3_low
            and curr["close"] > prev["high"]
            and (curr["st_dir"] == 1 or curr["cum_delta"] > 0)
            and opp_red
        ):
            setup_tag = "1. ABSORPTION BASE"
            entry_val = round(curr["close"], 1)
            sl_val = round(prior_3_low, 1)
            t1_val = round(entry_val + (entry_val - sl_val) * 1.5, 1)

        # SETUP 2: INITIATION BREAKOUT + SUPERTREND FLIP
        if curr["close"] > prior_3_high and curr["st_dir"] == 1 and opp_curr["close"] < opp_prev["low"]:
            setup_tag = "2. BREAKOUT + ST FLIP"
            entry_val = round(curr["close"], 1)
            sl_val = round(prev["low"], 1)
            t1_val = round(entry_val + (entry_val - sl_val) * 1.5, 1)

        # SETUP 3: DELTA SURGE MOMENTUM
        if is_green and curr["st_dir"] == 1 and curr["delta"] > 0 and curr["delta"] > abs(prev["delta"]) * 1.5 and opp_red:
            setup_tag = "3. DELTA SURGE"
            entry_val = round(curr["close"], 1)
            sl_val = round(prev["low"], 1)
            t1_val = round(entry_val + (entry_val - sl_val) * 1.5, 1)

        # Check if this contract currently has an OPEN trade in the log
        open_entry = next(
            (t for t in st.session_state.trade_log if t["Strike"] == contract_key and t["Status"] == "⏳ OPEN"),
            None
        )

        # Add a new log entry if setup triggers and no OPEN trade exists for this strike
        if setup_tag != "WAIT" and open_entry is None:
            # Avoid duplicate logging on the exact same candle
            already_logged_bar = any(
                t["Strike"] == contract_key and t["Signal Time"] == bar_time_str
                for t in st.session_state.trade_log
            )
            if not already_logged_bar:
                new_rec = {
                    "Signal Time": bar_time_str,
                    "Strike": contract_key,
                    "Freshness": freshness,
                    "Setup": setup_tag,
                    "Entry": entry_val,
                    "SL": sl_val,
                    "Target (T1)": t1_val,
                    "Live LTP": round(curr["close"], 2),
                    "Status": "⏳ OPEN",
                    "Outcome Detail": "In Progress",
                    "Hit Time": "-"
                }
                st.session_state.trade_log.insert(0, new_rec)
                open_entry = new_rec

        # Update ALL OPEN trades for this contract against live LTP / High / Low
        ltp = round(curr["close"], 2)
        bar_hi = curr["high"]
        bar_lo = curr["low"]

        for t in st.session_state.trade_log:
            if t["Strike"] == contract_key and t["Status"] == "⏳ OPEN":
                t["Live LTP"] = ltp
                if bar_hi >= t["Target (T1)"] or ltp >= t["Target (T1)"]:
                    pts = round(t["Target (T1)"] - t["Entry"], 1)
                    t["Status"] = "🎯 TGT HIT"
                    t["Outcome Detail"] = f"🎯 TGT HIT (+{pts} pts)"
                    t["Hit Time"] = now_ist
                elif bar_lo <= t["SL"] or ltp <= t["SL"]:
                    pts = round(t["Entry"] - t["SL"], 1)
                    t["Status"] = "🛑 SL HIT"
                    t["Outcome Detail"] = f"🛑 SL HIT (-{pts} pts)"
                    t["Hit Time"] = now_ist

        # Prepare row for Live Matrix
        latest_rec = next((t for t in st.session_state.trade_log if t["Strike"] == contract_key), None)
        scanner_rows.append({
            "Strike": contract_key,
            "LTP": ltp,
            "5m Bar Delta": int(curr["delta"]),
            "Cum Delta (CΔ)": int(curr["cum_delta"]),
            "Flow Score": efficiency_score,
            "Supertrend": "BULLISH" if curr["st_dir"] == 1 else "BEARISH",
            "Opp Leg": f"{opp_leg} {opp_curr['close']:.1f} ({'RED' if opp_red else 'GREEN'})",
            "Freshness": freshness if (setup_tag != "WAIT" or open_entry) else "-",
            "OFA Setup Signal": open_entry["Setup"] if open_entry else setup_tag,
            "Trade Plan (Entry / SL / T1)": (
                f"Entry {open_entry['Entry']:.1f} | SL {open_entry['SL']:.1f} | T1 {open_entry['Target (T1)']:.1f}"
                if open_entry else "-"
            ),
            "Latest Status": (
                f"{latest_rec['Outcome Detail']} @ {latest_rec['Hit Time']}"
                if latest_rec and latest_rec["Status"] != "⏳ OPEN"
                else ("⏳ OPEN" if open_entry else "-")
            )
        })

scan_df = pd.DataFrame(scanner_rows)

# ---------------------------------------------------------
# 8. DISPLAY TOP PICKS, PERSISTENT OUTCOME LOG & FULL MATRIX
# ---------------------------------------------------------
if not scan_df.empty:
    active_signals = scan_df[scan_df["Latest Status"] == "⏳ OPEN"].copy()

    if not active_signals.empty:
        active_signals["is_fresh"] = active_signals["Freshness"].str.contains("FRESH", na=False)
        active_signals = active_signals.sort_values(
            by=["is_fresh", "Flow Score"], ascending=[False, False]
        ).drop(columns=["is_fresh"])

        top_pick = active_signals.iloc[0]
        st.success(
            f"Open Trades: {len(active_signals)} | 🏆 Top Open Pick ({top_pick['Freshness']}): "
            f"**{top_pick['Strike']}** @ **{top_pick['LTP']}** "
            f"(5m Delta: {top_pick['5m Bar Delta']:+,} | {top_pick['Trade Plan (Entry / SL / T1)']})"
        )
        st.dataframe(active_signals, use_container_width=True, hide_index=True)

# Persistent Signal & Outcome History Section
st.divider()
log_col1, log_col2 = st.columns([4, 1])
with log_col1:
    st.subheader("📋 Signal & Outcome Log (Open • Target Hit • SL Hit)")
with log_col2:
    if st.button("Clear Log History", use_container_width=True):
        st.session_state.trade_log = []
        st.rerun()

log_cols = ["Signal Time", "Strike", "Freshness", "Setup", "Entry", "SL", "Target (T1)", "Live LTP", "Status", "Outcome Detail", "Hit Time"]
log_df = pd.DataFrame(st.session_state.trade_log) if st.session_state.trade_log else pd.DataFrame(columns=log_cols)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Total Signals", len(log_df))
m2.metric("⏳ Open", int((log_df["Status"] == "⏳ OPEN").sum()) if not log_df.empty else 0)
m3.metric("🎯 Target Hit", int((log_df["Status"] == "🎯 TGT HIT").sum()) if not log_df.empty else 0)
m4.metric("🛑 SL Hit", int((log_df["Status"] == "🛑 SL HIT").sum()) if not log_df.empty else 0)

st.dataframe(log_df, use_container_width=True, hide_index=True)

st.divider()
st.subheader("Live Strike-by-Strike OFA Matrix")
st.dataframe(scan_df, use_container_width=True, hide_index=True)




