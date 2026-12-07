import gzip
import json
import datetime
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
import numpy as np
import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="Upstox F&O Stocks 200 SMA + SuperTrend Scanner", layout="wide")
st.title("📊 Upstox Live F&O Stocks Scanner (5m: 200 SMA + SuperTrend)")

# ==========================================
# 1. API & DYNAMIC INSTRUMENT LOADER
# ==========================================
S = chr(47)
HOST = "a" + "p" + "i" + "." + "upstox.com"
BASE_API = "https:" + S + S + HOST + S + "v2"
CDN_HOST = "a" + "s" + "s" + "e" + "t" + "s" + "." + "upstox.com"
NSE_MASTER_URL = "https:" + S + S + CDN_HOST + S + "market-quote" + S + "instruments" + S + "exchange" + S + "NSE.json.gz"

INDEX_SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "INDIAVIX"}

def get_ist_now():
    return datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)

def is_market_hours(ist_dt):
    return ist_dt.weekday() < 5 and datetime.time(9, 15) <= ist_dt.time() <= datetime.time(15, 30)

@st.cache_data(ttl=86400)
def fetch_live_fno_universe():
    """Loads ALL ~218 active F&O stocks AND their nearest monthly CE/PE option keys from NSE master."""
    eq_map = {}
    opt_contracts = {}
    today_ms = int(datetime.datetime.combine(get_ist_now().date(), datetime.time.min).timestamp() * 1000)

    try:
        res = requests.get(NSE_MASTER_URL, timeout=25)
        if res.status_code == 200 and res.content:
            is_gz = res.content.startswith(b"\x1f\x8b")
            raw_text = gzip.decompress(res.content).decode("utf-8") if is_gz else res.text
            data = json.loads(raw_text)
            for item in data:
                seg = item.get("segment")
                itype = item.get("instrument_type")
                if seg == "NSE_EQ" and itype == "EQ":
                    sym = str(item.get("trading_symbol", "")).upper().strip()
                    if sym:
                        eq_map[sym] = item["instrument_key"]
                elif seg == "NSE_FO" and itype in ("CE", "PE"):
                    u_sym = str(item.get("underlying_symbol") or item.get("name") or "").upper().strip()
                    exp_ms = item.get("expiry", 0)
                    if u_sym and u_sym not in INDEX_SYMBOLS and exp_ms >= today_ms:
                        exp_str = datetime.datetime.fromtimestamp(exp_ms / 1000.0).strftime("%Y-%m-%d")
                        strike = float(item.get("strike_price", 0))
                        ikey = item.get("instrument_key")
                        if strike > 0 and ikey:
                            opt_contracts.setdefault(u_sym, {}).setdefault(exp_str, {}).setdefault(itype, []).append((strike, ikey))
    except Exception as e:
        st.error(f"Failed to download Upstox F&O master list: {e}")

    # Keep only the nearest active expiry per stock for fast lookup
    nearest_opt_map = {}
    for sym, exp_dict in opt_contracts.items():
        if sym in eq_map and exp_dict:
            nearest_exp = sorted(exp_dict.keys())[0]
            nearest_opt_map[sym] = {
                "expiry": nearest_exp,
                "CE": sorted(exp_dict[nearest_exp].get("CE", []), key=lambda x: x[0]),
                "PE": sorted(exp_dict[nearest_exp].get("PE", []), key=lambda x: x[0], reverse=True)
            }

    active_fno_stocks = sorted(nearest_opt_map.keys())
    return active_fno_stocks, eq_map, nearest_opt_map

ALL_FNO_STOCKS, isin_map, nearest_opt_map = fetch_live_fno_universe()

# ==========================================
# 2. SIDEBAR CONTROLS & WATCHLIST
# ==========================================
default_token = st.secrets.get("UPSTOX_ACCESS_TOKEN", "") if "UPSTOX_ACCESS_TOKEN" in st.secrets else ""
raw_token = st.sidebar.text_input(
    "Upstox Daily Access Token",
    value=default_token,
    type="password",
    help="Paste your daily Upstox Access Token here"
)
access_token = raw_token.strip()

if st.sidebar.button("🔄 Reload Master F&O List from Upstox"):
    fetch_live_fno_universe.clear()
    st.rerun()

custom_symbols = st.sidebar.text_area(
    f"Live Upstox F&O Stocks ({len(ALL_FNO_STOCKS)} Active)",
    value=", ".join(ALL_FNO_STOCKS),
    height=140
)

view_mode = st.sidebar.radio(
    "📌 Display Filter",
    options=["Today's Signals Only", "Full List (All Watchlist)"],
    index=0
)

show_only_matched_stocks = st.sidebar.checkbox(
    "Show Only Aligned Bullish/Bearish Stocks (in Full List)",
    value=False
)
auto_refresh = st.sidebar.checkbox("⏱️ Auto-Refresh Every 60s (Market Hours)", value=True)

only_morning_drive = st.sidebar.checkbox(
    "⚡ Filter Only 9:15–9:30 Morning Drive / ORB",
    value=False,
    help="Show only stocks & options with a 9:15 Bull/Bear Drive or 9:30 ORB breakout"
)

only_morning_drive = st.sidebar.checkbox(
    "⚡ Filter Only 9:15–9:30 Morning Drive / ORB",
    value=False,
    help="Show only stocks & options with a 9:15 Bull/Bear Drive or 9:30 ORB breakout"
)

if st.sidebar.button("🚀 Run Stock Scan Now", type="primary"):
    st.rerun()

if not access_token:
    st.warning("⚠️ Please enter your Upstox Access Token in the left sidebar to start scanning.")
    st.stop()

if not ALL_FNO_STOCKS:
    st.error("⚠️ Could not load F&O stocks from Upstox CDN. Click 'Reload Master F&O List from Upstox'.")
    st.stop()

HEADERS = {"Accept": "application/json", "Authorization": f"Bearer {access_token}"}

# ==========================================
# 3. CANDLE & STRIKE SELECTOR FUNCTIONS
# ==========================================
def safe_get_json(url, params=None):
    try:
        res = requests.get(url, headers=HEADERS, params=params, timeout=10, allow_redirects=False)
        if not res.text.strip():
            return None, f"HTTP {res.status_code}: Empty response"
        data = res.json()
        if res.status_code != 200 or data.get("status") != "success":
            return None, f"HTTP {res.status_code}: {data}"
        return data, None
    except Exception as e:
        return None, str(e)

def get_strikes_from_master(symbol, spot_price, option_type="CE"):
    info = nearest_opt_map.get(symbol)
    if not info:
        return "-", []
    expiry = info["expiry"]
    strikes = info.get(option_type, [])
    if not strikes:
        return expiry, []

    if option_type == "CE":
        itm = [(s, k) for s, k in strikes if s < spot_price * 0.995]
        atm_otm = [(s, k) for s, k in strikes if s >= spot_price * 0.995]
        selected = (itm[-1:] if itm else []) + atm_otm[:2]
    else:
        itm = [(s, k) for s, k in strikes if s > spot_price * 1.005]
        atm_otm = [(s, k) for s, k in strikes if s <= spot_price * 1.005]
        selected = (itm[-1:] if itm else []) + atm_otm[:2]

    return expiry, selected

def get_candles(instrument_key):
    encoded_key = urllib.parse.quote(instrument_key, safe="")
    ist_today = get_ist_now().date()
    to_date = ist_today.strftime("%Y-%m-%d")
    from_date = (ist_today - datetime.timedelta(days=12)).strftime("%Y-%m-%d")

    hist_res, hist_err = safe_get_json(f"{BASE_API}{S}historical-candle{S}{encoded_key}{S}1minute{S}{to_date}{S}{from_date}")
    intra_res, intra_err = safe_get_json(f"{BASE_API}{S}historical-candle{S}intraday{S}{encoded_key}{S}1minute")

    candles = list()
    if hist_res and hist_res.get("data", {}).get("candles"):
        candles.extend(hist_res["data"]["candles"])
    if intra_res and intra_res.get("data", {}).get("candles"):
        candles.extend(intra_res["data"]["candles"])
    if not candles:
        return None, hist_err or intra_err

    df = pd.DataFrame(candles, columns=["timestamp", "open", "high", "low", "close", "volume", "oi"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").set_index("timestamp")
    return df.resample("5min").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(), None
# ==========================================
# 4. INDICATOR, OPEN=LOW/HIGH & INSTITUTIONAL LOGIC
# ==========================================
def calculate_supertrend(df, period=10, multiplier=3):
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, min_periods=1, adjust=False).mean()
    hl2 = (high + low) / 2.0
    upperband = (hl2 + (multiplier * atr)).tolist()
    lowerband = (hl2 - (multiplier * atr)).tolist()
    close_vals = close.tolist()
    in_uptrend = [True] * len(close_vals)

    for i in range(1, len(close_vals)):
        prev = i - 1
        if close_vals[i] > upperband[prev]:
            in_uptrend[i] = True
        elif close_vals[i] < lowerband[prev]:
            in_uptrend[i] = False
        else:
            in_uptrend[i] = in_uptrend[prev]
            if in_uptrend[i] and lowerband[i] < lowerband[prev]:
                lowerband[i] = lowerband[prev]
            if not in_uptrend[i] and upperband[i] > upperband[prev]:
                upperband[i] = upperband[prev]
    return pd.Series(np.where(in_uptrend, 1, -1), index=df.index), atr

def find_occurrence_timestamp(df, condition_series):
    cond_vals = condition_series.tolist()
    if not cond_vals or not bool(cond_vals[-1]):
        return "-"
    idx_list = df.index.tolist()
    start_ts = idx_list[-1]
    for idx in range(len(cond_vals) - 1, -1, -1):
        if bool(cond_vals[idx]):
            start_ts = idx_list[idx]
        else:
            break
    return start_ts.strftime("%d-%b %H:%M")

def detect_open_low_high(df):
    last_date = df.index[-1].date()
    today_df = df[df.index.date == last_date]
    if today_df.empty:
        return "-"
    day_open = float(today_df["open"].tolist()[0])
    day_high = float(today_df["high"].max())
    day_low = float(today_df["low"].min())
    if day_open <= 0:
        return "-"
    tol = day_open * 0.0005
    is_open_low = abs(day_open - day_low) <= tol
    is_open_high = abs(day_open - day_high) <= tol
    if is_open_low and is_open_high:
        return "⚪ Flat / Doji"
    elif is_open_low:
        return "🟢 OPEN = LOW"
    elif is_open_high:
        return "🔴 OPEN = HIGH"
    return "-"

def detect_institutional_activity(df, atr):
    if len(df) < 20:
        return "-"
    vol_ma = df["volume"].rolling(20, min_periods=5).mean()
    body = (df["close"] - df["open"]).abs()

    r_vol = df["volume"].tail(6).tolist()
    r_vavg = vol_ma.tail(6).tolist()
    r_body = body.tail(6).tolist()
    r_atr = atr.tail(6).tolist()
    r_close = df["close"].tail(6).tolist()
    r_open = df["open"].tail(6).tolist()
    r_times = df.tail(6).index.tolist()

    for idx in range(len(r_vol) - 1, -1, -1):
        v = float(r_vol[idx])
        v_avg = float(r_vavg[idx])
        b = float(r_body[idx])
        a = float(r_atr[idx])
        c = float(r_close[idx])
        o = float(r_open[idx])
        ts = r_times[idx].strftime("%H:%M")
        if v_avg > 0 and v >= (2.5 * v_avg) and a > 0 and b >= (1.5 * a):
            mult = round(v / v_avg, 1)
            if c > o:
                return f"🏦 Inst. Buying ({mult}x Vol @ {ts})"
            elif c < o:
                return f"🏦 Inst. Selling ({mult}x Vol @ {ts})"
    return "-"

def detect_morning_momentum(df):
    """Detects explosive 09:15-09:30 AM opening drives and ORB breakouts."""
    last_date = df.index[-1].date()
    today_df = df[df.index.date == last_date]
    if today_df.empty:
        return "-"

    vol_ma = df["volume"].rolling(20, min_periods=5).mean()
    today_vol_ma = vol_ma[df.index.date == last_date]

    first_bar = today_df.iloc[0]
    f_open = float(first_bar["open"])
    f_close = float(first_bar["close"])
    f_high = float(first_bar["high"])
    f_low = float(first_bar["low"])
    f_vol = float(first_bar["volume"])
    f_vavg = float(today_vol_ma.iat[0]) if not today_vol_ma.empty else 0.0

    if f_open <= 0:
        return "-"

    pct_move = ((f_close - f_open) / f_open) * 100.0
    vol_ratio = round(f_vol / f_vavg, 1) if f_vavg > 0 else 0.0
    curr_close = float(today_df["close"].iat[-1])

    # Check 09:15-09:20 / 09:30 Opening Drive
    if pct_move >= 0.8 and vol_ratio >= 1.8:
        orb_status = " + Above 9:15 High" if curr_close > f_high else ""
        return f"⚡ 9:15 Bull Drive (+{pct_move:.1f}%, {vol_ratio}x Vol{orb_status})"
    elif pct_move <= -0.8 and vol_ratio >= 1.8:
        orb_status = " + Below 9:15 Low" if curr_close < f_low else ""
        return f"⚡ 9:15 Bear Drive ({pct_move:.1f}%, {vol_ratio}x Vol{orb_status})"

    # Check 15-min ORB Breakout (09:15-09:30 range)
    if len(today_df) >= 4:
        orb_15_high = float(today_df["high"].iloc[:3].max())
        orb_15_low = float(today_df["low"].iloc[:3].min())
        if curr_close > orb_15_high:
            return f"🔓 Above 9:30 ORB High ({orb_15_high:g})"
        elif curr_close < orb_15_low:
            return f"🔓 Below 9:30 ORB Low ({orb_15_low:g})"

    return "-"

def detect_morning_momentum(df):
    last_date = df.index[-1].date()
    today_df = df[df.index.date == last_date]
    if today_df.empty:
        return "-"

    vol_ma = df["volume"].rolling(20, min_periods=5).mean()
    today_vol_ma = vol_ma[df.index.date == last_date]

    first_bar = today_df.iloc[0]
    f_open = float(first_bar["open"])
    f_close = float(first_bar["close"])
    f_high = float(first_bar["high"])
    f_low = float(first_bar["low"])
    f_vol = float(first_bar["volume"])
    f_vavg = float(today_vol_ma.iat[0]) if not today_vol_ma.empty else 0.0

    if f_open <= 0:
        return "-"

    pct_move = ((f_close - f_open) / f_open) * 100.0
    vol_ratio = round(f_vol / f_vavg, 1) if f_vavg > 0 else 0.0
    curr_close = float(today_df["close"].iat[-1])

    if pct_move >= 0.8 and vol_ratio >= 1.8:
        orb_status = " + Above 9:15 High" if curr_close > f_high else ""
        return f"⚡ 9:15 Bull Drive (+{pct_move:.1f}%, {vol_ratio}x Vol{orb_status})"
    elif pct_move <= -0.8 and vol_ratio >= 1.8:
        orb_status = " + Below 9:15 Low" if curr_close < f_low else ""
        return f"⚡ 9:15 Bear Drive ({pct_move:.1f}%, {vol_ratio}x Vol{orb_status})"

    if len(today_df) >= 4:
        orb_15_high = float(today_df["high"].iloc[:3].max())
        orb_15_low = float(today_df["low"].iloc[:3].min())
        if curr_close > orb_15_high:
            return f"🔓 Above 9:30 ORB High ({orb_15_high:g})"
        elif curr_close < orb_15_low:
            return f"🔓 Below 9:30 ORB Low ({orb_15_low:g})"

    return "-"

def evaluate_setup(df, check_bearish=False):
    if df is None or len(df) < 15:
        return "NONE", "-", {
            "close": "-", "sma200": "-", "st": "No Trades Yet",
            "sma_cross": "-", "st_cross": "-", "open_lh": "-",
            "inst": "-", "morning_move": "-"
        }

    df["SMA_200"] = df["close"].rolling(window=200, min_periods=20).mean()
    df["ST_DIR"], atr = calculate_supertrend(df, period=10, multiplier=3)

    above_sma = df["close"] > df["SMA_200"]
    below_sma = df["close"] < df["SMA_200"]
    st_bull_series = df["ST_DIR"] == 1
    st_bear_series = df["ST_DIR"] == -1

    bull_cond = above_sma & st_bull_series
    bear_cond = below_sma & st_bear_series

    close_price = float(df["close"].tolist()[-1])
    sma_200 = float(df["SMA_200"].tolist()[-1])
    st_bull = bool(df["ST_DIR"].tolist()[-1] == 1)

    if bool(above_sma.tolist()[-1]):
        sma_cross_str = f"🟢 Above ({find_occurrence_timestamp(df, above_sma)})"
    elif bool(below_sma.tolist()[-1]):
        sma_cross_str = f"🔴 Below ({find_occurrence_timestamp(df, below_sma)})"
    else:
        sma_cross_str = "-"

    if st_bull:
        st_cross_str = f"🟢 Bull ({find_occurrence_timestamp(df, st_bull_series)})"
    else:
        st_cross_str = f"🔴 Bear ({find_occurrence_timestamp(df, st_bear_series)})"

    info = {
        "close": round(close_price, 2),
        "sma200": round(sma_200, 2),
        "st": "🟢 Bullish" if st_bull else "🔴 Bearish",
        "sma_cross": sma_cross_str,
        "st_cross": st_cross_str,
        "open_lh": detect_open_low_high(df),
        "inst": detect_institutional_activity(df, atr),
        "morning_move": detect_morning_momentum(df)
    }

    if bool(bull_cond.tolist()[-1]):
        return "BULLISH", find_occurrence_timestamp(df, bull_cond), info
    if check_bearish and bool(bear_cond.tolist()[-1]):
        return "BEARISH", find_occurrence_timestamp(df, bear_cond), info
    return "NONE", "-", info

# ==========================================
# 5. PARALLEL SCANNER WORKERS & UI RENDER
# ==========================================
def scan_single_stock(symbol, eq_key, today_prefix):
    df_stock, err = get_candles(eq_key)
    if df_stock is None:
        return None, err
    signal_dir, occ_time, info = evaluate_setup(df_stock, check_bearish=True)
    spot_price = info["close"] if isinstance(info["close"], float) else float(df_stock["close"].tolist()[-1])
    opt_type = "PE" if signal_dir == "BEARISH" else "CE"
    is_today_signal = occ_time.startswith(today_prefix)
    return {
        "symbol": symbol,
        "eq_key": eq_key,
        "spot_price": spot_price,
        "opt_type": opt_type,
        "signal_dir": signal_dir,
        "occ_time": occ_time,
        "is_today_signal": is_today_signal,
        "info": info
    }, None

def scan_single_option(task):
    symbol, opt_type, strike, expiry, occ_time, opt_key, today_prefix = task
    df_opt, _ = get_candles(opt_key)
    opt_dir, opt_occ_time, opt_info = evaluate_setup(df_opt, check_bearish=False)
    opt_aligned = (opt_dir == "BULLISH")
    opt_is_today = opt_occ_time.startswith(today_prefix)
    return {
        "symbol": symbol,
        "opt_type": opt_type,
        "strike": strike,
        "expiry": expiry,
        "occ_time": occ_time,
        "opt_info": opt_info,
        "opt_aligned": opt_aligned,
        "opt_is_today": opt_is_today,
        "opt_occ_time": opt_occ_time
    }

now_ist = get_ist_now()
today_prefix = now_ist.strftime("%d-%b")
only_today = (view_mode == "Today's Signals Only")

live_mode = auto_refresh and is_market_hours(now_ist)
if live_mode:
    st_autorefresh(interval=60 * 1000, key="fno_stocks_scanner_refresh")

st.caption(
    f"Last scanned: **{now_ist.strftime('%Y-%m-%d %H:%M:%S')} IST** | "
    f"Mode: **{'🟢 LIVE AUTO-REFRESH (60s)' if live_mode else '⏸️ MANUAL / MARKET CLOSED'}** | "
    f"Filter: **{view_mode}** | Active F&O Stocks: **{len(ALL_FNO_STOCKS)}**"
)

watchlist = [s.strip().upper() for s in custom_symbols.split(",") if s.strip()]
valid_tasks = [(sym, isin_map[sym]) for sym in watchlist if sym in isin_map]

STATUS_MAP = {"BULLISH": "🟢 BULLISH (Look for CE)", "BEARISH": "🔴 BEARISH (Look for PE)"}
stock_rows = list()
matched_stocks = list()

progress = st.progress(0, text=f"Scanning {len(valid_tasks)} F&O Stocks in parallel...")
completed = 0
total = max(1, len(valid_tasks))
results_by_symbol = {}

with ThreadPoolExecutor(max_workers=12) as executor:
    future_map = {executor.submit(scan_single_stock, sym, key, today_prefix): sym for sym, key in valid_tasks}
    for future in as_completed(future_map):
        sym = future_map[future]
        completed += 1
        progress.progress(completed / total, text=f"Scanned {completed}/{total} F&O Stocks...")
        res_data, _ = future.result()
        if res_data:
            results_by_symbol[sym] = res_data

progress.empty()

for sym, _ in valid_tasks:
    res = results_by_symbol.get(sym)
    if not res:
        continue
    signal_dir = res["signal_dir"]
    occ_time = res["occ_time"]
    info = res["info"]
    is_today_signal = res["is_today_signal"]
    has_morning_move = info["morning_move"] != "-"

    include_in_table_1 = False
    if only_today:
        include_in_table_1 = (signal_dir in ("BULLISH", "BEARISH")) and is_today_signal
    else:
        include_in_table_1 = (not show_only_matched_stocks) or (signal_dir in ("BULLISH", "BEARISH"))

    if only_morning_drive and not has_morning_move:
        include_in_table_1 = False

    if include_in_table_1:
        stock_rows.append({
            "Stock": sym,
            "Close": info["close"],
            "200 SMA": info["sma200"],
            "SuperTrend (10,3)": info["st"],
            "Open = Low / High": info["open_lh"],
            "9:15–9:30 Momentum": info["morning_move"],
            "Institutional Activity": info["inst"],
            "200 SMA Crossed": info["sma_cross"],
            "SuperTrend Crossed": info["st_cross"],
            "Setup Status": STATUS_MAP.get(signal_dir, "⏳ Waiting (Mixed)"),
            "Signal Since (IST)": occ_time
        })

    if signal_dir in ("BULLISH", "BEARISH"):
        if not only_morning_drive or has_morning_move:
            matched_stocks.append({
                "symbol": sym,
                "spot_price": res["spot_price"],
                "opt_type": res["opt_type"],
                "occ_time": occ_time,
                "is_today": is_today_signal
            })

todays_matches = [m for m in matched_stocks if m["is_today"]]
header_count_text = (
    f"{len(todays_matches)} Today's Signals out of {len(valid_tasks)} Scanned" if only_today
    else f"{len(matched_stocks)} Aligned out of {len(valid_tasks)} Scanned"
)
st.subheader(f"1. F&O Stocks Status ({header_count_text})")
if stock_rows:
    stock_rows.sort(key=lambda x: (0 if "⚡" in x["9:15–9:30 Momentum"] else 1, x["Stock"]))
    st.dataframe(pd.DataFrame(stock_rows), use_container_width=True, hide_index=True)
else:
    st.info(f"No F&O stocks matched for '{view_mode}'.")

st.subheader(f"2. Matching Call (CE) & Put (PE) Options Status ({view_mode})")
scan_targets = todays_matches if only_today else (todays_matches if todays_matches else matched_stocks[:20])

opt_tasks = list()
for item in scan_targets:
    expiry, strike_pairs = get_strikes_from_master(item["symbol"], item["spot_price"], item["opt_type"])
    for strike, opt_key in strike_pairs:
        opt_tasks.append((item["symbol"], item["opt_type"], strike, expiry, item["occ_time"], opt_key, today_prefix))

option_rows = list()
if opt_tasks:
    opt_progress = st.progress(0, text=f"Scanning {len(opt_tasks)} option contracts in parallel...")
    opt_done = 0
    opt_total = len(opt_tasks)
    opt_results = list()

    with ThreadPoolExecutor(max_workers=12) as executor:
        futures = [executor.submit(scan_single_option, t) for t in opt_tasks]
        for future in as_completed(futures):
            opt_done += 1
            opt_progress.progress(opt_done / opt_total, text=f"Scanned {opt_done}/{opt_total} option contracts...")
            opt_results.append(future.result())

    opt_progress.empty()
    opt_results.sort(key=lambda x: (x["symbol"], x["strike"]))

    for r in opt_results:
        if only_today and not (r["opt_aligned"] and r["opt_is_today"]):
            continue
        opt_info = r["opt_info"]
        if only_morning_drive and opt_info["morning_move"] == "-":
            continue
        opt_type = r["opt_type"]
        option_rows.append({
            "Stock": r["symbol"],
            "Direction": "🟢 CALL (CE)" if opt_type == "CE" else "🔴 PUT (PE)",
            "Contract": f"{r['strike']:g} {opt_type}",
            "Expiry": r["expiry"],
            "Stock Signal Since": r["occ_time"],
            "Opt Close": opt_info["close"],
            "Opt 200 SMA": opt_info["sma200"],
            "Opt SuperTrend": opt_info["st"],
            "Open = Low / High": opt_info["open_lh"],
            "9:15–9:30 Momentum": opt_info["morning_move"],
            "Institutional Activity": opt_info["inst"],
            "200 SMA Crossed": opt_info["sma_cross"],
            "SuperTrend Crossed": opt_info["st_cross"],
            "Signal": f"🚀 CONFIRMED BUY {opt_type}" if r["opt_aligned"] else f"⏳ {opt_type} Not Aligned",
            "Opt Signal Since (IST)": r["opt_occ_time"]
        })

if option_rows:
    option_rows.sort(key=lambda x: (0 if "⚡" in x["9:15–9:30 Momentum"] else 1, x["Stock"], x["Contract"]))
    st.dataframe(pd.DataFrame(option_rows), use_container_width=True, hide_index=True)
else:
    st.info(f"No matching F&O Stock CE/PE options found for '{view_mode}'.")
