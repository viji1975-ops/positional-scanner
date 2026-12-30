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
if "trade_log" not in st.session_state:
    st.session_state.trade_log = []
if "hp_trade_log" not in st.session_state:
    st.session_state.hp_trade_log = []

# ---------------------------------------------------------
# 2. HELPER FUNCTIONS: EXPIRY, SUPERTREND & SMAs
# ---------------------------------------------------------
def get_next_expiry_prefix(index_name: str) -> str:
    today = now_ist_dt()
    month_map = {
        1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
        7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"
    }

    if index_name == "NIFTY":
        days_ahead = (1 - today.weekday()) % 7
        if days_ahead == 0 and today.hour >= 15 and today.minute >= 30:
            days_ahead = 7
        exp = today + timedelta(days=days_ahead)
        return f"NSE:NIFTY{exp.strftime('%y')}{month_map[exp.month]}{exp.strftime('%d')}"

    elif index_name == "SENSEX":
        days_ahead = (3 - today.weekday()) % 7
        if days_ahead == 0 and today.hour >= 15 and today.minute >= 30:
            days_ahead = 7
        exp = today + timedelta(days=days_ahead)
        return f"BSE:SENSEX{exp.strftime('%y')}{month_map[exp.month]}{exp.strftime('%d')}"

    else:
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


def calculate_indicators(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0) -> pd.DataFrame:
    if len(df) < period + 2:
        df["supertrend"] = np.nan
        df["st_dir"] = 0
        df["sma_100"] = np.nan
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
    df["sma_100"] = close.rolling(100, min_periods=20).mean()
    return df


# ---------------------------------------------------------
# 3. LIVE WEBSOCKET TICK COLLECTOR (DELTA & IMBALANCE ENGINE)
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
                    "buy_vol": 0.0, "sell_vol": 0.0, "delta": 0.0,
                    "buy_imbalance_ticks": 0
                }
            bar = tick_store[sym][bucket]
            bar["high"] = max(bar["high"], ltp)
            bar["low"] = min(bar["low"], ltp)
            bar["close"] = ltp
            bar["buy_vol"] += buy_v
            bar["sell_vol"] += sell_v
            bar["delta"] = bar["buy_vol"] - bar["sell_vol"]

            # Track aggressive stacked buy ticks (imbalance bursts)
            bar["buy_imbalance_ticks"] = bar.get("buy_imbalance_ticks", 0)
            if buy_v > 0 and sell_v == 0 and ltp > prev["ltp"]:
                bar["buy_imbalance_ticks"] += 1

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
    st.write("")
    scan_now = st.button("🔍 Scan Now", type="primary", use_container_width=True)
with col5:
    st.write("")
    auto_refresh = st.checkbox("Auto-Refresh (5s)", value=True)

if scan_now:
    st.cache_data.clear()

last_scan_time = now_ist_dt().strftime("%H:%M:%S IST")
ws_badge = "🟢 WebSocket Connected" if st.session_state.ws_running else "🟡 Initializing Feed..."

if auto_refresh:
    st.success(f"**STATUS: 🟢 RUNNING LIVE (Auto-Scanning every 5s)** | {ws_badge} | **Last Scan:** `{last_scan_time}`")
else:
    st.warning(f"**STATUS: ⏸️ IDLE / PAUSED (Manual Mode)** | {ws_badge} | **Last Scan:** `{last_scan_time}` — Click **🔍 Scan Now** or enable **Auto-Refresh (5s)**")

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
    # Fetch last 3 days so 100-SMA & Supertrend warm up cleanly even at 09:20 AM
    from_str = (datetime.strptime(today_str, "%Y-%m-%d") - timedelta(days=4)).strftime("%Y-%m-%d")
    hist = fyers.history({
        "symbol": sym,
        "resolution": "5",
        "date_format": "1",
        "range_from": from_str,
        "range_to": today_str,
        "cont_flag": "1"
    })
    if hist.get("s") != "ok" or not hist.get("candles"):
        return pd.DataFrame()
    df = pd.DataFrame(hist["candles"], columns=["ts", "open", "high", "low", "close", "volume"])
    df["dt"] = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    df["date_only"] = df["dt"].dt.strftime("%Y-%m-%d")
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
        df["buy_vol"] = df["volume"] * buy_ratio
        df["sell_vol"] = df["volume"] * (1 - buy_ratio)
        df["delta"] = df["buy_vol"] - df["sell_vol"]
        df["imb_ticks"] = 0

        live_bars = st.session_state.tick_store.get(sym, {})
        for idx, row in df.iterrows():
            b_time = row["dt"]
            if b_time in live_bars:
                bar_data = live_bars[b_time]
                df.at[idx, "buy_vol"] = bar_data.get("buy_vol", df.at[idx, "buy_vol"])
                df.at[idx, "sell_vol"] = bar_data.get("sell_vol", df.at[idx, "sell_vol"])
                df.at[idx, "delta"] = bar_data.get("delta", df.at[idx, "delta"])
                df.at[idx, "imb_ticks"] = bar_data.get("buy_imbalance_ticks", 0)
                df.at[idx, "high"] = max(row["high"], bar_data.get("high", row["high"]))
                df.at[idx, "low"] = min(row["low"], bar_data.get("low", row["low"]))
                df.at[idx, "close"] = bar_data.get("close", row["close"])

        # Calculate Intraday Cumulative Delta (resets at start of today)
        today_mask = df["date_only"] == today_str
        df["cum_delta"] = 0.0
        df.loc[today_mask, "cum_delta"] = df.loc[today_mask, "delta"].cumsum()

        df = calculate_indicators(df)
        results[leg] = df[today_mask].reset_index(drop=True)

    # Compute 09:15 5m Cross-Strike Pivot (CE + PE mid at 09:15)
    df_ce, df_pe = results["CE"], results["PE"]
    ce_0915 = df_ce[df_ce["dt"].dt.strftime("%H:%M") == "09:15"]
    pe_0915 = df_pe[df_pe["dt"].dt.strftime("%H:%M") == "09:15"]
    if not ce_0915.empty and not pe_0915.empty:
        cross_pivot = round((ce_0915.iloc[0]["close"] + pe_0915.iloc[0]["close"]) / 2.0, 2)
    elif not df_ce.empty and not df_pe.empty:
        cross_pivot = round((df_ce.iloc[0]["open"] + df_pe.iloc[0]["open"]) / 2.0, 2)
    else:
        cross_pivot = np.nan

    results["cross_pivot"] = cross_pivot
    return results


# Reset logs if context changes
current_context = f"{index_choice}_{expiry_prefix}"
if st.session_state.get("trade_context") != current_context:
    st.session_state.trade_log = []
    st.session_state.hp_trade_log = []
    st.session_state.trade_context = current_context

# Pre-fetch all strike pairs once per refresh cycle
all_pairs = {}
for s in strikes:
    p_data = analyze_strike_pair(s)
    if p_data:
        all_pairs[s] = p_data

now_ist = now_ist_dt().strftime("%H:%M:%S")

# ---------------------------------------------------------
# 7. CREATE SEPARATE TABS
# ---------------------------------------------------------
tab1, tab2 = st.tabs([
    "⚡ Tab 1: Standard OFA Scanner",
    "🎯 Tab 2: High-Probability OFA + Pivot Setup"
])

# =========================================================
# TAB 1: YOUR EXISTING SCANNER (UNCHANGED)
# =========================================================
with tab1:
    scanner_rows = []

    for s, pair_data in all_pairs.items():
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

            is_first_reversal = (
                (prev["st_dir"] == -1 and curr["st_dir"] == 1) or
                (prev["cum_delta"] <= 0 and curr["cum_delta"] > 0)
            )
            freshness = "🔥 FRESH" if is_first_reversal else "⚡ CONTINUATION"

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

            if curr["close"] > prior_3_high and curr["st_dir"] == 1 and opp_curr["close"] < opp_prev["low"]:
                setup_tag = "2. BREAKOUT + ST FLIP"
                entry_val = round(curr["close"], 1)
                sl_val = round(prev["low"], 1)
                t1_val = round(entry_val + (entry_val - sl_val) * 1.5, 1)

            if is_green and curr["st_dir"] == 1 and curr["delta"] > 0 and curr["delta"] > abs(prev["delta"]) * 1.5 and opp_red:
                setup_tag = "3. DELTA SURGE"
                entry_val = round(curr["close"], 1)
                sl_val = round(prev["low"], 1)
                t1_val = round(entry_val + (entry_val - sl_val) * 1.5, 1)

            open_entry = next(
                (t for t in st.session_state.trade_log if t["Strike"] == contract_key and t["Status"] == "⏳ OPEN"),
                None
            )

            if setup_tag != "WAIT" and open_entry is None:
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


# =========================================================
# TAB 2: HIGH-PROBABILITY 4-PILLAR OFA + PIVOT SETUP
# =========================================================
with tab2:
    st.markdown(
        "**4-Pillar Institutional Trend Setup:** "
        "① **Prior Absorption Base** (Price Higher Low while `CΔ` was negative) • "
        "② **Supertrend (10,3) Bullish Flip** • "
        "③ **09:15 Cross-Strike Pivot Reclaim** • "
        "④ **Stacked Buy Imbalance & Delta Surge** (`Buy/Sell ≥ 2.5x` + Top-25% Close)"
    )

    fcol1, fcol2, fcol3 = st.columns(3)
    with fcol1:
        min_delta_k = st.number_input("Min Breakout 5m Delta (K)", min_value=10, max_value=1000, value=100, step=10)
    with fcol2:
        min_imb_ratio = st.number_input("Min Buy/Sell Imbalance Ratio", min_value=1.5, max_value=5.0, value=2.5, step=0.25)
    with fcol3:
        rr_mult = st.selectbox("Target 1 Risk:Reward", [1.5, 2.0, 2.5], index=1)

    hp_rows = []

    for s, pair_data in all_pairs.items():
        cross_pivot = pair_data["cross_pivot"]

        for active_leg, opp_leg in [("PE", "CE"), ("CE", "PE")]:
            df_act = pair_data[active_leg]
            df_opp = pair_data[opp_leg]

            if len(df_act) < 6 or len(df_opp) < 6:
                continue

            curr = df_act.iloc[-1]
            prev = df_act.iloc[-2]
            opp_curr = df_opp.iloc[-1]

            contract_key = f"{s} {active_leg}"
            bar_time_str = curr["dt"].strftime("%H:%M")
            ltp = round(curr["close"], 2)

            # Pillar 1: Prior Absorption Base (Recent swing low >= earlier intraday low while CΔ dipped negative)
            session_low = df_act["low"].min()
            recent_6 = df_act.iloc[-6:-1]
            recent_low = recent_6["low"].min()
            had_neg_cd = (df_act["cum_delta"].min() < 0)
            p1_absorption = (recent_low >= session_low) and had_neg_cd

            # Pillar 2: Supertrend (10,3) Bullish
            p2_supertrend = (curr["st_dir"] == 1)

            # Pillar 3: Cross-Strike Pivot Reclaim (Close > 09:15 Cross Pivot)
            p3_pivot_reclaim = (not np.isnan(cross_pivot)) and (curr["close"] > cross_pivot)

            # Pillar 4: Stacked Buy Imbalance + Strong Close in Top 25% + Delta Threshold
            bar_range = max(curr["high"] - curr["low"], 0.05)
            close_pos = (curr["close"] - curr["low"]) / bar_range
            buy_sell_ratio = round(curr["buy_vol"] / max(curr["sell_vol"], 1.0), 2)
            p4_imbalance = (
                (curr["close"] > curr["open"])
                and (close_pos >= 0.70)
                and (curr["delta"] >= min_delta_k * 1000)
                and (buy_sell_ratio >= min_imb_ratio or curr["imb_ticks"] >= 3)
            )

            opp_confirm = opp_curr["close"] < opp_curr["open"]
            score = sum([p1_absorption, p2_supertrend, p3_pivot_reclaim, p4_imbalance])

            # Check if this is the exact breakout bar crossing above Cross-Strike Pivot or Supertrend
            just_reclaimed_pivot = (not np.isnan(cross_pivot)) and (prev["close"] <= cross_pivot < curr["close"])
            just_flipped_st = (prev["st_dir"] == -1 and curr["st_dir"] == 1)

            if score == 4 and opp_confirm:
                hp_signal = "🔥 A+ CONFLUENCE BREAKOUT"
            elif score >= 3 and p2_supertrend and p3_pivot_reclaim and (curr["delta"] > 0):
                hp_signal = "✅ B+ TREND CONTINUATION"
            else:
                hp_signal = f"⏳ WATCH ({score}/4)"

            # Trade Plan Calculation (SL at Breakout Candle Low or Supertrend)
            sl_candidate = min(curr["low"], round(curr["supertrend"], 1)) if not np.isnan(curr["supertrend"]) else curr["low"]
            entry_px = round(curr["close"], 1)
            sl_px = round(sl_candidate, 1)
            risk_pts = max(entry_px - sl_px, 5.0)
            t1_px = round(entry_px + risk_pts * rr_mult, 1)
            t2_px = round(curr["sma_100"], 1) if (not np.isnan(curr["sma_100"]) and curr["sma_100"] > entry_px) else round(entry_px + risk_pts * (rr_mult + 1.5), 1)

            # Log A+ Signals Automatically
            hp_open = next(
                (t for t in st.session_state.hp_trade_log if t["Strike"] == contract_key and t["Status"] == "⏳ OPEN"),
                None
            )

            if "A+" in hp_signal and hp_open is None:
                already_logged = any(
                    t["Strike"] == contract_key and t["Signal Time"] == bar_time_str
                    for t in st.session_state.hp_trade_log
                )
                if not already_logged:
                    new_hp = {
                        "Signal Time": bar_time_str,
                        "Strike": contract_key,
                        "Trigger": "PIVOT RECLAIM" if (just_reclaimed_pivot or just_flipped_st) else "MOMENTUM SURGE",
                        "Cross Pivot": cross_pivot,
                        "Entry": entry_px,
                        "SL (ST/Low)": sl_px,
                        "Target 1": t1_px,
                        "Target 2 (Trail)": t2_px,
                        "Live LTP": ltp,
                        "Status": "⏳ OPEN",
                        "Outcome": "In Progress",
                        "Hit Time": "-"
                    }
                    st.session_state.hp_trade_log.insert(0, new_hp)
                    hp_open = new_hp

            # Update Open A+ Trades
            for t in st.session_state.hp_trade_log:
                if t["Strike"] == contract_key and t["Status"] == "⏳ OPEN":
                    t["Live LTP"] = ltp
                    if curr["high"] >= t["Target 1"] or ltp >= t["Target 1"]:
                        pts = round(t["Target 1"] - t["Entry"], 1)
                        t["Status"] = "🎯 T1 HIT"
                        t["Outcome"] = f"🎯 T1 HIT (+{pts} pts)"
                        t["Hit Time"] = now_ist
                    elif curr["low"] <= t["SL (ST/Low)"] or ltp <= t["SL (ST/Low)"]:
                        pts = round(t["Entry"] - t["SL (ST/Low)"], 1)
                        t["Status"] = "🛑 SL HIT"
                        t["Outcome"] = f"🛑 SL HIT (-{pts} pts)"
                        t["Hit Time"] = now_ist

            hp_rows.append({
                "Strike": contract_key,
                "LTP": ltp,
                "09:15 Cross Pivot": cross_pivot,
                "Supertrend": f"{curr['supertrend']:.1f} ({'🟢' if p2_supertrend else '🔴'})" if not np.isnan(curr["supertrend"]) else "-",
                "5m Delta": int(curr["delta"]),
                "Buy/Sell Imb": f"{buy_sell_ratio}x ({curr['imb_ticks']}t)",
                "① Absorp": "✅" if p1_absorption else "❌",
                "② ST": "✅" if p2_supertrend else "❌",
                "③ Pivot": "✅" if p3_pivot_reclaim else "❌",
                "④ Imb/Close": "✅" if p4_imbalance else "❌",
                "Score": f"{score}/4",
                "Setup Verdict": hp_signal,
                "Trade Plan": f"E: {entry_px} | SL: {sl_px} | T1: {t1_px}" if score >= 3 else "-"
            })

    hp_df = pd.DataFrame(hp_rows)

    if not hp_df.empty:
        a_plus = hp_df[hp_df["Setup Verdict"].str.contains("A\\+|B\\+", regex=True)].sort_values(
            by=["Score", "5m Delta"], ascending=[False, False]
        )
        if not a_plus.empty:
            best = a_plus.iloc[0]
            st.success(
                f"🏆 **Highest-Probability Setup:** **{best['Strike']}** @ **{best['LTP']}** | "
                f"**{best['Setup Verdict']}** (`{best['Score']}`) | "
                f"Cross Pivot: `{best['09:15 Cross Pivot']}` | **{best['Trade Plan']}**"
            )
            st.dataframe(a_plus, use_container_width=True, hide_index=True)
        else:
            st.info("No 3/4 or 4/4 High-Probability Confluence setups active on this bar. Monitoring live...")

    st.divider()
    hcol1, hcol2 = st.columns([4, 1])
    with hcol1:
        st.subheader("🎯 A+ Confluence Trade Log (4/4 Alignment Only)")
    with hcol2:
        if st.button("Clear A+ Log", use_container_width=True):
            st.session_state.hp_trade_log = []
            st.rerun()

    hp_log_cols = ["Signal Time", "Strike", "Trigger", "Cross Pivot", "Entry", "SL (ST/Low)", "Target 1", "Target 2 (Trail)", "Live LTP", "Status", "Outcome", "Hit Time"]
    hp_log_df = pd.DataFrame(st.session_state.hp_trade_log) if st.session_state.hp_trade_log else pd.DataFrame(columns=hp_log_cols)
    st.dataframe(hp_log_df, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("📊 Full 4-Pillar Confluence Checklist Matrix")
    st.dataframe(hp_df, use_container_width=True, hide_index=True)
