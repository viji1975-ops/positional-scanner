import gzip
import json
import calendar
import datetime
import urllib.parse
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

@st.cache_data(ttl=86400)
def fetch_live_fno_universe():
    eq_map = {}
    fno_underlyings = set()
    try:
        res = requests.get(NSE_MASTER_URL, timeout=25)
        if res.status_code == 200 and res.content:
            raw_text = gzip.decompress(res.content).decode("utf-8") if res.content[:2] == b"\x1f\x8b" else res.text
            data = json.loads(raw_text)
            for item in data:
                seg = item.get("segment")
                itype = item.get("instrument_type")
                if seg == "NSE_EQ" and itype == "EQ":
                    sym = str(item.get("trading_symbol", "")).upper().strip()
                    if sym:
                        eq_map[sym] = item["instrument_key"]
                elif seg == "NSE_FO" and itype in ("FUT", "CE", "PE"):
                    u_sym = str(item.get("underlying_symbol") or item.get("name") or "").upper().strip()
                    if u_sym and u_sym not in INDEX_SYMBOLS:
                        fno_underlyings.add(u_sym)
    except Exception as e:
        st.error(f"Failed to download Upstox F&O master list: {e}")

    active_fno_stocks = sorted([s for s in fno_underlyings if s in eq_map])
    return active_fno_stocks, eq_map

ALL_FNO_STOCKS, isin_map = fetch_live_fno_universe()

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
    height=140,
    help="Automatically synced with Upstox NSE_FO master list. Add/remove symbols if needed."
)

view_mode = st.sidebar.radio(
    "📌 Display Filter",
    options=["Today's Signals Only", "Full List (All Watchlist)"],
    index=0,
    help="Toggle between signals triggered today vs. all scanned stocks/options"
)

show_only_matched_stocks = st.sidebar.checkbox(
    "Show Only Aligned Bullish/Bearish Stocks (in Full List)",
    value=False
)
auto_refresh = st.sidebar.checkbox("⏱️ Auto-Refresh Every 60s (Market Hours)", value=True)

if st.sidebar.button("🚀 Run Stock Scan Now", type="primary"):
    st.rerun()

if not access_token:
    st.warning("⚠️ Please enter your Upstox Access Token in the left sidebar to start scanning F&O stocks.")
    st.stop()

if not ALL_FNO_STOCKS:
    st.error("⚠️ Could not load F&O stocks from Upstox CDN. Click 'Reload Master F&O List from Upstox' in the sidebar.")
    st.stop()

HEADERS = {"Accept": "application/json", "Authorization": f"Bearer {access_token}"}

# ==========================================
# 3. HELPER & OPTION CHAIN FUNCTIONS
# ==========================================
def get_ist_now():
    return datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)

def is_market_hours(ist_dt):
    return ist_dt.weekday() < 5 and datetime.time(9, 15) <= ist_dt.time() <= datetime.time(15, 30)

def get_monthly_candidate_expiries():
    ist_today = get_ist_now().date()
    candidates = list()
    for m_offset in (0, 1):
        m = ist_today.month + m_offset
        y = ist_today.year + (1 if m > 12 else 0)
        m = m if m <= 12 else 1
        _, last_day = calendar.monthrange(y, m)
        for day in range(last_day, max(0, last_day - 10), -1):
            d = datetime.date(y, m, day)
            if d >= ist_today and d.weekday() < 5:
                candidates.append(d.strftime("%Y-%m-%d"))
    return list(dict.fromkeys(candidates))

def safe_get_json(url, params=None):
    try:
        res = requests.get(url, headers=HEADERS, params=params, timeout=12, allow_redirects=False)
        if not res.text.strip():
            return None, f"HTTP {res.status_code}: Empty response"
        data = res.json()
        if res.status_code != 200 or data.get("status") != "success":
            return None, f"HTTP {res.status_code}: {data}"
        return data, None
    except Exception as e:
        return None, str(e)

@st.cache_data(ttl=1800)
def fetch_stock_option_chain_cached(symbol, eq_key, date_str):
    url = f"{BASE_API}{S}option{S}chain"
    candidates = get_monthly_candidate_expiries()
    last_err = "No active F&O option chain found"
    for exp in candidates:
        data, err = safe_get_json(url, params={"instrument_key": eq_key, "expiry_date": exp})
        if err:
            last_err = err
        if data and data.get("data"):
            return exp, data["data"], None
    return next(iter(candidates), "-"), list(), last_err

def get_stock_strikes_from_chain(chain_data, spot_price, option_type="CE"):
    opt_list = list()
    for item in chain_data:
        strike = float(item["strike_price"])
        if option_type == "CE" and strike >= spot_price * 0.995 and "call_options" in item:
            opt_list.append((strike, item["call_options"]["instrument_key"]))
        elif option_type == "PE" and strike <= spot_price * 1.005 and "put_options" in item:
            opt_list.append((strike, item["put_options"]["instrument_key"]))
    opt_list.sort(reverse=(option_type == "PE"))
    return opt_list[:3]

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
    atr = tr.ewm(alpha=1/period, min_periods=1, adjust=False).mean()
    hl2 = (high + low) / 2
    upperband, lowerband = hl2 + (multiplier * atr), hl2 - (multiplier * atr)
    in_uptrend = [True] * len(df)
    for i in range(1, len(df)):
        if close.iat[i] > upperband.iat[i - 1]:
            in_uptrend[i] = True
        elif close.iat[i] < lowerband.iat[i - 1]:
            in_uptrend[i] = False
        else:
            in_uptrend[i] = in_uptrend[i - 1]
            if in_uptrend[i] and lowerband.iat[i] < lowerband.iat[i - 1]:
                lowerband.iat[i] = lowerband.iat[i - 1]
            if not in_uptrend[i] and upperband.iat[i] > upperband.iat[i - 1]:
                upperband.iat[i] = upperband.iat[i - 1]
    return pd.Series(np.where(in_uptrend, 1, -1), index=df.index), atr

def find_occurrence_timestamp(df, condition_series):
    if not bool(condition_series.iat[-1]):
        return "-"
    start_ts = df.index[-1]
    for idx in range(len(condition_series) - 1, -1, -1):
        if bool(condition_series.iat[idx]):
            start_ts = df.index[idx]
        else:
            break
    return start_ts.strftime("%d-%b %H:%M")

def detect_open_low_high(df):
    last_date = df.index[-1].date()
    today_df = df[df.index.date == last_date]
    if today_df.empty:
        return "-"
    day_open = float(today_df["open"].iat[0])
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
    recent_df = df.iloc[-6:]
