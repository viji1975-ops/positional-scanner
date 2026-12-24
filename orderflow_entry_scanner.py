import streamlit as st
import pandas as pd
import numpy as np
import threading
import calendar
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs
from fyers_apiv3 import fyersModel
from fyers_apiv3.FyersWebsocket import data_ws

st.set_page_config(page_title="Fyers Multi-Index Order Flow Scanner", layout="wide")

# ==========================================
# 0. THREAD-SAFE SHARED STORE (LIVE + POST-MARKET)
# ==========================================
@st.cache_resource
def get_shared_store():
    return {
        "ticks": [],
        "last_vol": {},
        "ws_running": False,
        "active_symbols": []
    }

store = get_shared_store()

# ==========================================
# 1. SIDEBAR: FYERS LIVE CONNECTION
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
# 2. EXPIRY & FYERS SYMBOL BUILDER
# ==========================================
MONTH_CODE_WEEKLY = {
    1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
    7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"
}

def get_next_weekday(target_weekday):
    today = datetime.now().date()
    days_ahead = (target_weekday - today.weekday() + 7) % 7
    # If today is expiry day and market is closed (>15:30), roll to next week
    if days_ahead == 0 and datetime.now().hour >= 16:
        days_ahead = 7
    return today + timedelta(days=days_ahead)

def get_last_weekday_of_month(target_weekday):
    today = datetime.now().date()
    for offset in [0, 1]:
        year = today.year + (today.month + offset - 1) // 12
        month = (today.month + offset - 1) % 12 + 1
        last_day = calendar.monthrange(year, month)[1]
        dt = datetime(year, month, last_day).date()
        while dt.weekday() != target_weekday:
            dt -= timedelta(days=1)
        if dt > today or (dt == today and datetime.now().hour < 16):
            return dt
    return today

def is_last_weekday_of_month(dt, target_weekday):
    last_day = calendar.monthrange(dt.year, dt.month)[1]
    check = datetime(dt.year, dt.month, last_day).date()
    while check.weekday() != target_weekday:
        check -= timedelta(days=1)
    return dt == check

def build_fyers_option_symbols(index_name, spot_price, strike_range=2):
    yy_str = lambda d: str(d.year)[-2:]
    mmm_str = lambda d: d.strftime("%b").upper()

    if index_name == "NIFTY":
        step = 50
        expiry = get_next_weekday(1)  # Tuesday
        atm = round(spot_price / step) * step
        strikes = [atm + i * step for i in range(-strike_range, strike_range + 1)]
        if is_last_weekday_of_month(expiry, 1):
            prefix = f"NSE:NIFTY{yy_str(expiry)}{mmm_str(expiry)}"
        else:
            prefix = f"NSE:NIFTY{yy_str(expiry)}{MONTH_CODE_WEEKLY[expiry.month]}{expiry.day:02d}"

    elif index_name == "SENSEX":
        step = 100
        expiry = get_next_weekday(3)  # Thursday
        atm = round(spot_price / step) * step
        strikes = [atm + i * step for i in range(-strike_range, strike_range + 1)]
        if is_last_weekday_of_month(expiry, 3):
            prefix = f"BSE:SENSEX{yy_str(expiry)}{mmm_str(expiry)}"
        else:
            prefix = f"BSE:SENSEX{yy_str(expiry)}{MONTH_CODE_WEEKLY[expiry.month]}{expiry.day:02d}"

    elif index_name == "BANKNIFTY":
        step = 100
        expiry = get_last_weekday_of_month(1)  # Last Tuesday of month
        atm = round(spot_price / step) * step
        strikes = [atm + i * step for i in range(-strike_range, strike_range + 1)]
        prefix = f"NSE:BANKNIFTY{yy_str(expiry)}{mmm_str(expiry)}"

    symbols = []
    for k in strikes:
        symbols.append(f"{prefix}{int(k)}CE")
        symbols.append(f"{prefix}{int(k)}PE")
    return symbols, expiry

# ==========================================
# 3. POST-MARKET HISTORICAL INTRADAY BACKFILL
# ==========================================
def fetch_post_market_ticks(fyers, symbols_list, lookback_days=4):
    """
    Reconstructs sub-bar order flow ticks from 1-minute intraday candles
    so the scanner works identically after market close (3:30 PM IST).
    """
    end_dt = datetime.now().date()
    start_dt = end_dt - timedelta(days=lookback_days)
    synthetic_ticks = []

    for sym in symbols_list:
        data = {
            "symbol": sym,
            "resolution": "1",
            "date_format": "1",
            "range_from": start_dt.strftime("%Y-%m-%d"),
            "range_to": end_dt.strftime("%Y-%m-%d"),
            "cont_flag": "1"
        }
        res = fyers.history(data=data)
        if res.get("s") == "ok" and res.get("candles"):
            df = pd.DataFrame(res["candles"], columns=["ts", "open", "high", "low", "close", "volume"])
            df["dt"] = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
            # Keep only the most recent trading session
            latest_session = df["dt"].dt.date.max()
            df = df[df["dt"].dt.date == latest_session]

            for _, row in df.iterrows():
                vol = int(row["volume"])
                if vol <= 0:
                    continue
                rng = max(row["high"] - row["low"], 0.05)
                # Close Location Value (CLV) splits 1-min volume into aggressive Ask (Buy) vs Bid (Sell)
                buy_ratio = np.clip((row["close"] - row["low"]) / rng, 0.10, 0.90)
                ask_vol = int(vol * buy_ratio)
                bid_vol = vol - ask_vol

                if ask_vol > 0:
                    synthetic_ticks.append({
                        "timestamp": row["dt"],
                        "symbol": sym,
                        "ltp": float(row["close"]),
                        "vol_delta": ask_vol,
                        "side": "BUY"
                    })
                if bid_vol > 0:
                    synthetic_ticks.append({
                        "timestamp": row["dt"],
                        "symbol": sym,
                        "ltp": float(row["open"]),
                        "vol_delta": bid_vol,
                        "side": "SELL"
                    })
    return synthetic_ticks

# ==========================================
# 4. FOOTPRINT & ABSORPTION ENGINE
# ==========================================
def analyze_multi_symbol_footprint(ticks_df, tf_minutes=5, min_delta=5000):
    if ticks_df.empty:
        return pd.DataFrame(), []

    ticks_df["timestamp"] = pd.to_datetime(ticks_df["timestamp"])
    ticks_df["bar_time"] = ticks_df["timestamp"].dt.floor(f"{tf_minutes}min")
    ticks_df["price_level"] = (ticks_df["ltp"] / 2.0).round() * 2.0

    summary_rows = []
    alerts = []

    for sym, sym_df in ticks_df.groupby("symbol"):
        running_cvd = 0
        for bar_time, group in sym_df.groupby("bar_time"):
            open_p = group["ltp"].iloc[0]
            high_p = group["ltp"].max()
            low_p = group["ltp"].min()
            close_p = group["ltp"].iloc[-1]

            bid_vol = group[group["side"] == "SELL"]["vol_delta"].sum()
            ask_vol = group[group["side"] == "BUY"]["vol_delta"].sum()
            bar_delta = ask_vol - bid_vol
            running_cvd += bar_delta

            ladder = group.pivot_table(
                index="price_level", columns="side", values="vol_delta",
                aggfunc="sum", fill_value=0
            ).sort_index()
            for col in ["BUY", "SELL"]:
                if col not in ladder.columns:
                    ladder[col] = 0

            ladder["Total"] = ladder["BUY"] + ladder["SELL"]
            poc_price = ladder["Total"].idxmax() if not ladder.empty else close_p

            levels = ladder.index.tolist()
            stacked, max_stacked = 0, 0
            for i in range(1, len(levels)):
                ask_curr = ladder.loc[levels[i], "BUY"]
                bid_prev = ladder.loc[levels[i - 1], "SELL"]
                if ask_curr > 0 and (bid_prev == 0 or ask_curr >= 3 * bid_prev):
                    stacked += 1
                    max_stacked = max(max_stacked, stacked)
                else:
                    stacked = 0

            body = close_p - open_p
            rng = max(high_p - low_p, 0.05)
            lower_wick = min(open_p, close_p) - low_p

            signal = "Neutral"
            if body > 0 and (body / rng) >= 0.65 and bar_delta >= min_delta and max_stacked >= 2:
                signal = "🚀 INSTITUTIONAL BREAKOUT"
                alerts.append((bar_time, sym, close_p, poc_price, signal, bar_delta))
            elif bar_delta <= -(min_delta * 0.4) and close_p >= open_p and (lower_wick / rng) >= 0.35:
                signal = "🛡️ BULLISH ABSORPTION"
                alerts.append((bar_time, sym, close_p, poc_price, signal, bar_delta))

            summary_rows.append({
                "Time": bar_time.strftime("%Y-%m-%d %H:%M"),
                "Symbol": sym,
                "Open": round(open_p, 2),
                "High": round(high_p, 2),
                "Low": round(low_p, 2),
                "Close": round(close_p, 2),
                "Bid Vol": int(bid_vol),
                "Ask Vol": int(ask_vol),
                "Bar Delta": int(bar_delta),
                "CVD": int(running_cvd),
                "POC (SL)": round(poc_price, 2),
                "Stacked Imb": max_stacked,
                "Signal": signal
            })

    return pd.DataFrame(summary_rows), alerts

# ==========================================
# 5. STREAMLIT UI & MULTI-INDEX STREAMER
# ==========================================
st.title("📊 Multi-Index Live & Post-Market Footprint Scanner")

c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
selected_indices = c1.multiselect(
    "Select Indices to Scan",
    ["NIFTY", "SENSEX", "BANKNIFTY"],
    default=["NIFTY", "SENSEX", "BANKNIFTY"]
)
strike_width = c2.selectbox("Strikes Around ATM (±)", [1, 2, 3], index=1)
tf_min = c3.selectbox("Timeframe (Min)", [1, 3, 5], index=2)
min_breakout_delta = c4.number_input("Min Breakout Delta", value=5000, step=1000)

def on_message(message):
    if "ltp" in message and "vol_traded_today" in message and "symbol" in message:
        sym = message["symbol"]
        ltp = float(message["ltp"])
        vol_today = int(message["vol_traded_today"])
        bid_p = float(message.get("bid_price", ltp))
        ask_p = float(message.get("ask_price", ltp))

        prev_vol = store["last_vol"].get(sym, vol_today)
        vol_delta = max(0, vol_today - prev_vol)
        store["last_vol"][sym] = vol_today

        if vol_delta > 0:
            if ltp >= ask_p:
                side = "BUY"
            elif ltp <= bid_p:
                side = "SELL"
            else:
                side = "BUY" if (ltp - bid_p) >= (ask_p - ltp) else "SELL"

            store["ticks"].append({
                "timestamp": datetime.now(),
                "symbol": sym,
                "ltp": ltp,
                "vol_delta": vol_delta,
                "side": side
            })

def start_multi_ws(token, symbols_list):
    fyers_ws = data_ws.FyersDataSocket(
        access_token=f"{app_id}:{token}",
        log_path="",
        litemode=False,
        write_to_file=False,
        reconnect=True,
        on_message=on_message
    )
    fyers_ws.connect()
    fyers_ws.subscribe(symbols=symbols_list, data_type="SymbolUpdate")
    fyers_ws.keep_running()

if "fyers_token" in st.session_state:
    fyers = fyersModel.FyersModel(client_id=app_id, token=st.session_state["fyers_token"], is_async=False)

    col_btn1, col_btn2 = st.columns(2)

    if col_btn1.button("▶️ Fetch ATM Strikes & Start Live / Post-Market Scan"):
        spot_map = {
            "NIFTY": "NSE:NIFTY50-INDEX",
            "SENSEX": "BSE:SENSEX-INDEX",
            "BANKNIFTY": "NSE:NIFTYBANK-INDEX"
        }
        active_spot_syms = [spot_map[idx] for idx in selected_indices]
        quote_resp = fyers.quotes({"symbols": ",".join(active_spot_syms)})

        all_option_symbols = []
        if quote_resp.get("s") == "ok":
            spot_prices = {item["n"]: item["v"]["lp"] for item in quote_resp["d"]}
            for idx in selected_indices:
                lp = spot_prices.get(spot_map[idx])
                if lp:
                    opts, exp = build_fyers_option_symbols(idx, lp, strike_width)
                    all_option_symbols.extend(opts)
                    st.write(f"**{idx}** Spot: `{lp}` | Expiry: `{exp}` | Contracts: `{len(opts)}`")

            store["active_symbols"] = all_option_symbols

            # Start Live WebSocket if not already running
            if all_option_symbols and not store["ws_running"]:
                store["ws_running"] = True
                t = threading.Thread(
                    target=start_multi_ws,
                    args=(st.session_state["fyers_token"], all_option_symbols),
                    daemon=True
                )
                t.start()

            # Automatically load today's session history if market is closed or no live ticks yet
            if not store["ticks"] and all_option_symbols:
                with st.spinner("Market closed or waiting for live ticks — loading today's session intraday candles..."):
                    store["ticks"] = fetch_post_market_ticks(fyers, all_option_symbols)
                    st.info(f"Loaded {len(store['ticks'])} reconstructed order flow records from the latest trading session.")

    if col_btn2.button("🔄 Refresh Footprint Table"):
        if not store["ticks"] and store["active_symbols"]:
            store["ticks"] = fetch_post_market_ticks(fyers, store["active_symbols"])

    if store["ticks"]:
        df_ticks = pd.DataFrame(store["ticks"])
        bars_df, alerts = analyze_multi_symbol_footprint(df_ticks, tf_minutes=tf_min, min_delta=min_breakout_delta)

        if not bars_df.empty:
            if alerts:
                st.subheader("🎯 Detected Institutional Entries (Breakouts & Absorption)")
                for a in reversed(alerts):
                    st.success(
                        f"**{a[0].strftime('%Y-%m-%d %H:%M')}** | **{a[1]}** | {a[4]} | "
                        f"Entry: **{a[2]}** | POC Stop-Loss: **{a[3]}** | Bar Delta: **{a[5]:+}**"
                    )

            st.subheader("Multi-Index Option Footprint Table")
            filter_signals_only = st.checkbox("Show Only Breakout & Absorption Candles", value=False)
            display_df = bars_df[bars_df["Signal"] != "Neutral"] if filter_signals_only else bars_df
            st.dataframe(display_df.iloc[::-1], use_container_width=True)
else:
    st.info("👈 Connect your Fyers account in the sidebar first.")
