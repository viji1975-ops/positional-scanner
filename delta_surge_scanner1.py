import streamlit as st
import pandas as pd
import numpy as np
import calendar
from datetime import datetime, timedelta, date
from urllib.parse import urlparse, parse_qs
from fyers_apiv3 import fyersModel

# ==========================================
# PAGE CONFIG & DARK THEME STYLING
# ==========================================
st.set_page_config(page_title="Fyers Delta Surge & Trap Scanner", layout="wide")

SCHEMA_VERSION = "v9_ema9_runner"
if st.session_state.get("schema_version") != SCHEMA_VERSION:
    st.session_state.pop("delta_surge_results", None)
    st.session_state["schema_version"] = SCHEMA_VERSION

st.markdown("""
<style>
    .stApp { background-color: #0e1117; color: #fafafa; }
    div[data-testid="stMetric"] {
        background-color: #161b22;
        border: 1px solid #30363d;
        padding: 12px 16px;
        border-radius: 8px;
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
    st.markdown("### Precision Surge & Risk Settings")
    surge_mult = st.slider("Delta Surge Multiplier (vs Prev Bar)", 2.0, 8.0, 3.0, 0.5)
    vol_mult = st.slider("Volume Spike Multiplier (vs 5-Bar Avg)", 1.2, 4.0, 1.5, 0.1)
    min_ltp = st.number_input("Min Active Leg Entry (₹)", value=70.0, step=10.0)
    min_opp_ltp = st.number_input("Min Opposite Leg LTP (₹) [Avoids Deep-ITM]", value=50.0, step=10.0)
    max_sl_pct = st.slider("Max SL Risk Cap (%)", 6.0, 20.0, 12.0, 1.0)
    strike_range = st.slider("ATM ± Strikes to Scan", 2, 8, 5)
    only_aplus = st.checkbox("A+ Setups Only (Surge + Opposite Breakdown)", value=True)

# ==========================================
# AUTO EXPIRY CALCULATOR
# ==========================================
FYERS_MONTH_CODES = {
    1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
    7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"
}

def get_next_weekday(ref_date: date, target_weekday: int) -> date:
    days_ahead = (target_weekday - ref_date.weekday()) % 7
    return ref_date + timedelta(days=days_ahead)

def get_last_weekday_of_month(year: int, month: int, target_weekday: int) -> date:
    last_day = calendar.monthrange(year, month)[1]
    d = date(year, month, last_day)
    while d.weekday() != target_weekday:
        d -= timedelta(days=1)
    return d

def get_auto_expiry_details(ref_date: date = None):
    if ref_date is None:
        ref_date = datetime.now().date()

    # 1. NIFTY Weekly (Tuesday)
    nifty_exp = get_next_weekday(ref_date, 1)
    nifty_last_tue = get_last_weekday_of_month(nifty_exp.year, nifty_exp.month, 1)
    yy_n = str(nifty_exp.year)[-2:]
    nifty_code = f"{yy_n}{nifty_exp.strftime('%b').upper()}" if nifty_exp == nifty_last_tue else f"{yy_n}{FYERS_MONTH_CODES[nifty_exp.month]}{nifty_exp.strftime('%d')}"

    # 2. BSE SENSEX Weekly (Thursday = 3)
    # Last Thursday of the month uses Monthly format (26DEC); other Thursdays use Weekly (26101)
    sensex_exp = get_next_weekday(ref_date, 3)
    sensex_last_thu = get_last_weekday_of_month(sensex_exp.year, sensex_exp.month, 3)
    yy_s = str(sensex_exp.year)[-2:]
    if sensex_exp == sensex_last_thu:
        sensex_code = f"{yy_s}{sensex_exp.strftime('%b').upper()}"
        sensex_label = f"{sensex_exp.strftime('%d-%b-%Y')} (Monthly)"
    else:
        sensex_code = f"{yy_s}{FYERS_MONTH_CODES[sensex_exp.month]}{sensex_exp.strftime('%d')}"
        sensex_label = f"{sensex_exp.strftime('%d-%b-%Y')} (Thu)"

    # 3. BANKNIFTY Monthly (Last Tuesday)
    bn_exp = get_last_weekday_of_month(ref_date.year, ref_date.month, 1)
    if bn_exp < ref_date:
        next_m = ref_date.month + 1 if ref_date.month < 12 else 1
        next_y = ref_date.year if ref_date.month < 12 else ref_date.year + 1
        bn_exp = get_last_weekday_of_month(next_y, next_m, 1)
    bn_code = f"{str(bn_exp.year)[-2:]}{bn_exp.strftime('%b').upper()}"

    return {
        "NIFTY": {"date": nifty_exp.strftime("%d-%b-%Y (Tue)"), "code": nifty_code},
        "SENSEX": {"date": sensex_label, "code": sensex_code},
        "BANKNIFTY": {"date": bn_exp.strftime("%d-%b-%Y (Monthly)"), "code": bn_code},
    }

LOT_SIZES = {"NIFTY": 75, "BANKNIFTY": 30, "SENSEX": 20}

INDEX_CONFIG = {
    "NIFTY": {"spot": "NSE:NIFTY50-INDEX", "prefix": "NSE:NIFTY", "step": 50},
    "BANKNIFTY": {"spot": "NSE:NIFTYBANK-INDEX", "prefix": "NSE:BANKNIFTY", "step": 100},
    "SENSEX": {"spot": "BSE:SENSEX-INDEX", "prefix": "BSE:SENSEX", "step": 100},
}

def build_option_symbol(index_name: str, expiry_code: str, strike: int, opt_type: str) -> str:
    cfg = INDEX_CONFIG[index_name]
    return f"{cfg['prefix']}{expiry_code}{strike}{opt_type}"

def get_fyers_client():
    token = st.session_state.get("fyers_token", "")
    if not token or not app_id:
        return None
    return fyersModel.FyersModel(client_id=app_id, token=token, is_async=False, log_path="")

import re

def get_prime_next_expiry_iso(fyers, spot_symbol: str, target_dt: date) -> str:
    """Queries FYERS Prime Get Expiry Dates API and returns the nearest valid expiry >= target_dt."""
    try:
        # Check method name in fyers_apiv3 (history_expiry_dates)
        if hasattr(fyers, "history_expiry_dates"):
            resp = fyers.history_expiry_dates(data={"symbol": spot_symbol})
            if resp.get("s") == "ok":
                raw_dates = resp.get("data", {}).get("expiry_dates", []) or resp.get("expiry_dates", [])
                valid_exps = sorted([d for d in raw_dates if d >= target_dt.strftime("%Y-%m-%d")])
                if valid_exps:
                    return valid_exps[0]
    except Exception:
        pass
    return ""

def get_verified_expired_options(fyers, spot_symbol: str, expiry_yyyy_mm_dd: str) -> dict:
    """Fetches canonical expired option symbols from FYERS Prime keyed by (strike, opt_type)."""
    try:
        resp = fyers.history_underlying_symbols(data={
            "symbol": spot_symbol,
            "expiry_date": expiry_yyyy_mm_dd
        })
        if resp.get("s") == "ok":
            opts = resp.get("data", {}).get("contracts", {}).get("options", [])
            mapping = {}
            for sym in opts:
                # Match trailing 5 or 6 digits before CE/PE (e.g., 25800CE, 62900PE, 82500CE)
                m = re.search(r"(\d{5,6})(CE|PE)$", sym)
                if m:
                    mapping[(int(m.group(1)), m.group(2))] = sym
            return mapping
        else:
            st.warning(f"Expired contracts lookup ({spot_symbol} @ {expiry_yyyy_mm_dd}): {resp.get('message', resp)}")
    except Exception as e:
        st.warning(f"Expired contracts exception ({spot_symbol}): {e}")
    return {}


def fetch_5m_candles(fyers, symbol: str, target_date: date = None, is_index_spot: bool = False) -> pd.DataFrame:
    today_dt = datetime.now().date()
    ref_dt = target_date if target_date else today_dt
    range_to = (ref_dt + timedelta(days=1)).strftime("%Y-%m-%d")
    range_from = (ref_dt - timedelta(days=7)).strftime("%Y-%m-%d")

    candles = []
    # 1. Try standard history() first (works for spot indices & active unexpired options)
    data = {
        "symbol": symbol,
        "resolution": "5",
        "date_format": "1",
        "range_from": range_from,
        "range_to": range_to,
        "cont_flag": "1"
    }
    resp = fyers.history(data=data)
    if resp.get("s") == "ok" and resp.get("candles"):
        candles = resp["candles"]
    elif not is_index_spot and ref_dt <= today_dt:
        # 2. FYERS Prime fallback for expired weekly/monthly option contracts
        exp_data = {
            "symbol": symbol,
            "resolution": "5",
            "date_format": "1",
            "range_from": range_from,
            "range_to": range_to,
            "include_oi": "0",
            "include_greeks": "0"
        }
        exp_resp = fyers.fno_historical_data(data=exp_data)
        if exp_resp.get("s") != "ok":
            st.toast(f"Prime F&O fallback msg for {symbol}: {exp_resp.get('message', exp_resp)}")
        if exp_resp.get("s") == "ok" and exp_resp.get("candles"):
            candles = [c[:6] for c in exp_resp["candles"]]

    if not candles:
        return pd.DataFrame()

    df = pd.DataFrame(candles, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["datetime"] = pd.to_datetime(df["timestamp"], unit="s").dt.tz_localize("UTC").dt.tz_convert("Asia/Kolkata")
    df["date"] = df["datetime"].dt.date

    # Intrabar Bar Delta & Cumulative Delta
    bar_range = (df["high"] - df["low"]).replace(0, np.nan)
    buy_ratio = ((df["close"] - df["low"]) / bar_range).fillna(0.5)
    df["bar_delta"] = df["volume"] * (2 * buy_ratio - 1)
    df["cum_delta"] = df.groupby("date")["bar_delta"].cumsum()

    # Rolling Volume & 9 EMA Momentum
    df["avg_vol_5"] = df["volume"].rolling(5, min_periods=1).mean().shift(1).fillna(df["volume"])
    df["ema9"] = df.groupby("date")["close"].transform(lambda s: s.ewm(span=9, adjust=False).mean())
    df["body_pct"] = (df["close"] - df["open"]).abs() / bar_range.fillna(1)

    # Intraday VWAP (Vectorized)
    df["tp_vol"] = ((df["high"] + df["low"] + df["close"]) / 3) * df["volume"]
    cum_tp_vol = df.groupby("date")["tp_vol"].cumsum()
    cum_vol = df.groupby("date")["volume"].cumsum().replace(0, np.nan)
    df["vwap"] = (cum_tp_vol / cum_vol).fillna(df["close"])
    df.drop(columns=["tp_vol"], inplace=True)

    # Upper Wick %
    df["upper_wick_pct"] = (df["high"] - df[["open", "close"]].max(axis=1)) / bar_range.fillna(1)
    return df

# ==========================================
# HIGH-PRECISION FULL-DAY SCANNER
# ==========================================
def scan_full_day(ce_df, pe_df, ce_sym, pe_sym, strike, index_name, params):
    target_dt = params.get("target_date") or datetime.now().date()
    is_backtest = params.get("is_backtest", False)

    ce_today = ce_df[ce_df["date"] == target_dt].reset_index(drop=True)
    pe_today = pe_df[pe_df["date"] == target_dt].reset_index(drop=True)

    if ce_today.empty or pe_today.empty:
        # In Historical Backtest mode, NEVER fall back to another date
        if is_backtest:
            return []
        # In Live mode on weekends/holidays, use the latest common trading date
        common_dates = sorted(set(ce_df["date"]).intersection(set(pe_df["date"])))
        if not common_dates:
            return []
        last_date = common_dates[-1]
        ce_today = ce_df[ce_df["date"] == last_date].reset_index(drop=True)
        pe_today = pe_df[pe_df["date"] == last_date].reset_index(drop=True)

    n = min(len(ce_today), len(pe_today))
    end_idx = n if params["include_forming"] else n - 1
    if end_idx < 4:
        return []

    # Precompute running session lows & combined straddle VWAP
    ce_today["session_low_prev"] = ce_today["low"].cummin().shift(1)
    pe_today["session_low_prev"] = pe_today["low"].cummin().shift(1)
    straddle_close = ce_today["close"] + pe_today["close"]
    straddle_vwap = ce_today["vwap"] + pe_today["vwap"]

    signals = []
    lot_size = LOT_SIZES[index_name]

    is_expiry_day = params.get("is_expiry_day", False)
    eff_min_ltp = params["min_ltp"] * (0.35 if is_expiry_day else (0.6 if index_name == "NIFTY" else 1.0))
    eff_min_opp_ltp = params["min_opp_ltp"] * (0.25 if is_expiry_day else (0.5 if index_name == "NIFTY" else 1.0))
    
    # Start at index 3 (after 9:30 AM opening noise settles)
    for i in range(3, end_idx):
        c_curr, c_prev, c_prev2 = ce_today.iloc[i], ce_today.iloc[i - 1], ce_today.iloc[i - 2]
        p_curr, p_prev, p_prev2 = pe_today.iloc[i], pe_today.iloc[i - 1], pe_today.iloc[i - 2]

        # Skip dead deep-ITM chases where opposite leg has no liquidity left
        if c_curr["close"] < eff_min_opp_ltp or p_curr["close"] < eff_min_opp_ltp:
            continue

        # Time & Regime metadata (for instant UI toggles)
        bar_time = c_curr["datetime"].time()
        is_morning = (bar_time >= datetime.strptime("09:30", "%H:%M").time()) and (bar_time <= datetime.strptime("11:30", "%H:%M").time())
        straddle_expanding = straddle_close.iloc[i] >= straddle_vwap.iloc[i]

        # CE/PE Crossover or Parity Status
        price_ratio = max(c_curr["close"], p_curr["close"]) / max(min(c_curr["close"], p_curr["close"]), 1.0)
        just_crossed = (c_prev["close"] <= p_prev["close"] and c_curr["close"] > p_curr["close"]) or (p_prev["close"] <= c_prev["close"] and p_curr["close"] > c_curr["close"])
        is_converging_or_crossed = just_crossed or (price_ratio <= 1.35)

        if params["crossed_only"] and not is_converging_or_crossed:
            continue

        ce_pe_label = f"{'CROSSED' if just_crossed else 'CONVERGING' if price_ratio <= 1.35 else 'ACTIVE'} ({round(c_curr['close'],1)} vs {round(p_curr['close'],1)})"

        # -------------------------------------------------------
        # 1. CE DELTA SURGE + OPPOSITE PE TRAP / BREAKDOWN
        # -------------------------------------------------------
        ce_absorption = (c_prev["bar_delta"] <= 0 or c_prev2["bar_delta"] < 0 or c_prev["close"] <= c_prev["vwap"])
        ce_base_delta = max(abs(c_prev["bar_delta"]), c_curr["avg_vol_5"] * 0.12)

        ce_surge = (
            c_curr["close"] >= eff_min_ltp and
            c_curr["close"] > c_prev["high"] and            
            c_curr["body_pct"] >= 0.45 and
            c_curr["bar_delta"] > 0 and
            c_curr["bar_delta"] >= ce_base_delta * params["surge_mult"] and
            c_curr["volume"] >= c_curr["avg_vol_5"] * params["vol_mult"] and
            c_curr["close"] > c_curr["vwap"] and
            c_curr["close"] > c_curr["ema9"] and
            ce_absorption
        )

        # Standard vs. Strict Opposite PE Breakdown
        pe_trapped = (
            p_curr["close"] < p_curr["open"] and
            (p_curr["close"] < p_prev["low"] or p_curr["close"] < p_curr["vwap"] or p_curr["upper_wick_pct"] > 0.35)
        )
        pe_strict_break = (
            p_curr["close"] < p_curr["open"] and
            p_curr["close"] < p_curr["vwap"] and
            (p_curr["close"] < p_prev["low"] or p_curr["close"] < p_curr["session_low_prev"])
        )

        if ce_surge and (not params["only_aplus"] or pe_trapped):
            row = build_trade_row(
                ce_today, i, ce_sym, strike, "CE", index_name, lot_size,
                "A+ Surge + Trap" if pe_trapped else "B Delta Surge",
                ce_pe_label, c_prev, c_curr, params["max_sl_pct"]
            )
            row["is_morning"] = is_morning
            row["straddle_expanding"] = straddle_expanding
            row["strict_opp_break"] = pe_strict_break
            signals.append(row)

        # -------------------------------------------------------
        # 2. PE DELTA SURGE + OPPOSITE CE TRAP / BREAKDOWN
        # -------------------------------------------------------
        pe_absorption = (p_prev["bar_delta"] <= 0 or p_prev2["bar_delta"] < 0 or p_prev["close"] <= p_prev["vwap"])
        pe_base_delta = max(abs(p_prev["bar_delta"]), p_curr["avg_vol_5"] * 0.12)

        pe_surge = (
            p_curr["close"] >= eff_min_ltp and
            p_curr["close"] > p_prev["high"] and
            p_curr["body_pct"] >= 0.45 and
            p_curr["bar_delta"] > 0 and
            p_curr["bar_delta"] >= pe_base_delta * params["surge_mult"] and
            p_curr["volume"] >= p_curr["avg_vol_5"] * params["vol_mult"] and
            p_curr["close"] > p_curr["vwap"] and
            p_curr["close"] > p_curr["ema9"] and
            pe_absorption
        )

        ce_trapped = (
            c_curr["close"] < c_curr["open"] and
            (c_curr["close"] < c_prev["low"] or c_curr["close"] < c_curr["vwap"] or c_curr["upper_wick_pct"] > 0.35)
        )
        ce_strict_break = (
            c_curr["close"] < c_curr["open"] and
            c_curr["close"] < c_curr["vwap"] and
            (c_curr["close"] < c_prev["low"] or c_curr["close"] < c_curr["session_low_prev"])
        )

        if pe_surge and (not params["only_aplus"] or ce_trapped):
            row = build_trade_row(
                pe_today, i, pe_sym, strike, "PE", index_name, lot_size,
                "A+ Surge + Trap" if ce_trapped else "B Delta Surge",
                ce_pe_label, p_prev, p_curr, params["max_sl_pct"]
            )
            row["is_morning"] = is_morning
            row["straddle_expanding"] = straddle_expanding
            row["strict_opp_break"] = ce_strict_break
            signals.append(row)

    return signals

def build_trade_row(df_day, idx, symbol, strike, leg, index_name, lot_size, grade, ce_pe_label, prev_bar, curr_bar, max_sl_pct):
    entry = round(float(curr_bar["close"]), 2)
    structural_sl = float(min(prev_bar["low"], curr_bar["low"]))
    max_allowed_sl = entry * (1.0 - max_sl_pct / 100.0)
    sl = round(max(structural_sl, max_allowed_sl), 2)

    risk = max(entry - sl, 3.0)
    t1 = round(entry + (1.2 * risk), 2)   # Realistic 1:1.2 first target
    t2 = round(entry + (2.0 * risk), 2)   # Extended 1:2 runner target

    future_bars = df_day.iloc[idx + 1:]
    day_high_after = round(float(future_bars["high"].max()), 2) if not future_bars.empty else entry

    # -------------------------------------------------------
    # MODE A: Standard Fixed T1 (1:1.2) / T2 (1:2) Exit
    # -------------------------------------------------------
    outcome = "Active / Open"
    net_pts = 0.0
    active_sl = sl
    t1_hit = False

    for _, fbar in future_bars.iterrows():
        if fbar["low"] <= active_sl:
            if t1_hit:
                outcome = "Hit T1 + Trail BE"
                net_pts = round(t1 - entry, 2)
            else:
                outcome = "Hit SL"
                net_pts = round(active_sl - entry, 2)
            break

        if fbar["high"] >= t2:
            outcome = "Hit T2 (1:2)"
            net_pts = round(t2 - entry, 2)
            break

        if fbar["high"] >= t1 and not t1_hit:
            t1_hit = True
            active_sl = entry  # Trail SL to cost once T1 is achieved
            outcome = "Hit T1 (1:1.2)"
            net_pts = round(t1 - entry, 2)

    # -------------------------------------------------------
    # MODE B: Hybrid 50% at T1 + 50% Trailing 9-EMA Runner
    # -------------------------------------------------------
    ema_outcome = "Active / Open"
    ema_net_pts = 0.0
    ema_sl = sl
    ema_t1_hit = False

    for _, fbar in future_bars.iterrows():
        bar_t = fbar["datetime"].time()

        # 1. Stop-loss / Breakeven check
        if fbar["low"] <= ema_sl:
            if ema_t1_hit:
                # 50% booked at T1 + 50% exited at Entry (Breakeven)
                ema_outcome = "50% T1 + 50% BE"
                ema_net_pts = round(0.5 * (t1 - entry), 2)
            else:
                ema_outcome = "Hit SL"
                ema_net_pts = round(ema_sl - entry, 2)
            break

        # 2. Check T1 hit (books 50% and moves SL to Breakeven)
        if fbar["high"] >= t1 and not ema_t1_hit:
            ema_t1_hit = True
            ema_sl = entry
            ema_outcome = "Running 9-EMA (>T1)"
            ema_net_pts = round(0.5 * (t1 - entry) + 0.5 * (float(fbar["close"]) - entry), 2)

        # 3. Once T1 is achieved, trail remaining 50% on 5m close < 9-EMA or 15:20 EOD
        if ema_t1_hit:
            f_close = float(fbar["close"])
            f_ema9 = float(fbar["ema9"])
            ema_net_pts = round(0.5 * (t1 - entry) + 0.5 * (f_close - entry), 2)

            if f_close < f_ema9:
                ema_outcome = f"50% T1 + 50% 9-EMA ({round(f_close, 1)})"
                break
            if bar_t >= datetime.strptime("15:20", "%H:%M").time():
                ema_outcome = f"50% T1 + 50% EOD ({round(f_close, 1)})"
                break

    return {
        "CE/PE Cross": ce_pe_label,
        "Signal Time": curr_bar["datetime"].strftime("%d-%b %H:%M"),
        "Index": index_name,
        "Strike": strike,
        "Leg": leg,
        "TradingView Symbol": symbol,
        "Setup Grade": grade,
        "Entry (Close)": entry,
        "SL": sl,
        "Target 1 (1:1.2)": t1,
        "Target 2 (1:2)": t2,
        "Day High After": day_high_after,
        "Outcome": outcome,
        "Net Pts": net_pts,
        "1-Lot P&L (₹)": round(net_pts * lot_size, 0),
        "EMA Outcome": ema_outcome,
        "EMA Net Pts": ema_net_pts,
        "EMA 1-Lot P&L (₹)": round(ema_net_pts * lot_size, 0),
        "Trigger Vol": int(curr_bar["volume"]),
        "Est. Bar Delta": round(float(curr_bar["bar_delta"]), 0),
        "Surge": f"{round(float(curr_bar['volume']) / max(float(curr_bar['avg_vol_5']), 1), 1)}x",
    }

def render_summary_and_table(df_view, title_label):
    st.markdown(f"### 🔥 Live Net Points & 1-Lot P&L Summary — *{title_label}*")
    if df_view.empty:
        st.info("No trades match the active filters for this index.")
        return

    closed = df_view[df_view["Outcome"] != "Active / Open"]
    wins = closed[closed["Net Pts"] > 0]
    losses = closed[closed["Net Pts"] < 0]
    t2_count = df_view["Outcome"].astype(str).str.contains("Hit T2|9-EMA|EOD", regex=True).sum()
    t1_count = df_view["Outcome"].astype(str).str.contains("Hit T1|50% BE", regex=True).sum()
    
    win_rate = (len(wins) / len(closed) * 100) if len(closed) > 0 else 0.0
    net_pts_total = df_view["Net Pts"].sum()
    net_pnl_total = df_view["1-Lot P&L (₹)"].sum()

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Closed Trades (W / L)", f"{len(closed)} ({len(wins)}W / {len(losses)}L)", f"{len(df_view) - len(closed)} Open")
    m2.metric("Win Rate (%)", f"{win_rate:.1f}%", f"T2: {t2_count} | T1: {t1_count}")
    m3.metric("Gross Points Won", f"+{wins['Net Pts'].sum():.2f} pts")
    m4.metric("Gross Points Lost", f"{losses['Net Pts'].sum():.2f} pts")
    m5.metric("Est. 1-Lot Net P&L", f"₹{net_pnl_total:,}", f"{net_pts_total:+.2f} pts")

    preferred_cols = [
        "CE/PE Cross", "Signal Time", "Index", "TradingView Symbol", "Setup Grade",
        "Entry (Close)", "SL", "Target 1 (1:1.2)", "Target 1 (1:1.5)", "Target 2 (1:2)",
        "Day High After", "Outcome", "Net Pts", "1-Lot P&L (₹)", "Trigger Vol", "Est. Bar Delta", "Surge"
    ]
    display_cols = [c for c in preferred_cols if c in df_view.columns]
    st.dataframe(df_view[display_cols], use_container_width=True, hide_index=True)

# ==========================================
# MAIN DASHBOARD UI
# ==========================================
st.title("⚡ Institutional Delta Surge & Opposite-Leg Trap Scanner")

mode_c1, mode_c2 = st.columns([1, 1])
with mode_c1:
    scan_mode = st.radio(
        "Session Mode",
        ["Live / Latest Session", "Historical Backtest Date"],
        horizontal=True
    )
with mode_c2:
    if scan_mode == "Historical Backtest Date":
        target_scan_date = st.date_input(
            "Select Backtest Trading Date (FYERS Prime Expired F&O Enabled)",
            value=date(2026, 12, 22),
            min_value=date(2023, 8, 7),
            max_value=datetime.now().date()
        )
    else:
        target_scan_date = datetime.now().date()

auto_exp = get_auto_expiry_details(target_scan_date)
e1, e2, e3 = st.columns(3)
with e1:
    nifty_code = st.text_input(f"NIFTY Weekly (Tue: {auto_exp['NIFTY']['date']})", value=auto_exp["NIFTY"]["code"])
with e2:
    sensex_code = st.text_input(f"SENSEX Weekly (Thu: {auto_exp['SENSEX']['date']})", value=auto_exp["SENSEX"]["code"])
with e3:
    bn_code = st.text_input(f"BANKNIFTY Monthly ({auto_exp['BANKNIFTY']['date']})", value=auto_exp["BANKNIFTY"]["code"])

top_c1, top_c2 = st.columns([1, 1])
with top_c1:
    same_day = st.checkbox("Same-Day Lookback (9:15 AM Onwards)", value=True)
with top_c2:
    include_forming = st.checkbox("Include forming bar", value=False)

run_scan = st.button("🔴 Scan Active Option Strikes", type="primary")

f1, f2, f3 = st.columns(3)
with f1:
    cluster_only = st.checkbox("🔥 Cluster Signals Only (3+ Strikes)", value=True)
with f2:
    best_strike_only = st.checkbox("⭐ Best Strikes Only (1 Top Pick/Cluster)", value=True)
with f3:
    crossed_only = st.checkbox("⚔️ CE/PE Crossed or Converging Only", value=False)

r1, r2, r3 = st.columns(3)
with r1:
    morning_only = st.checkbox("🌅 Morning Session Only (9:30–11:30 AM)", value=True)
with r2:
    regime_filter = st.checkbox("📈 Trend Regime Only (Straddle > VWAP)", value=True)
with r3:
    strict_opp_filter = st.checkbox("📉 Strict Opposite Breakdown (Below VWAP + Low)", value=True)

use_ema9_runner = st.toggle(
    "🚀 Exit Mode: 50% T1 + 50% Trailing 9-EMA Runner (OFF = Fixed T1/T2)",
    value=True
)

EXPIRY_MAP = {
    "NIFTY": nifty_code.strip(),
    "SENSEX": sensex_code.strip(),
    "BANKNIFTY": bn_code.strip(),
}

if run_scan:
    fyers = get_fyers_client()
    if not fyers:
        st.error("Please generate or paste your Active Access Token in the sidebar first.")
    else:
        all_signals = []
        indices_to_scan = ["NIFTY", "BANKNIFTY", "SENSEX"]
        progress = st.progress(0)

        scan_params = {
            "surge_mult": surge_mult,
            "vol_mult": vol_mult,
            "min_ltp": min_ltp,
            "min_opp_ltp": min_opp_ltp,
            "max_sl_pct": max_sl_pct,
            "only_aplus": only_aplus,
            "include_forming": include_forming,
            "crossed_only": crossed_only,
            "target_date": target_scan_date,
        }

        for idx_i, idx_name in enumerate(indices_to_scan):
            cfg = INDEX_CONFIG[idx_name]
            if scan_mode == "Historical Backtest Date":
                spot_df = fetch_5m_candles(fyers, cfg["spot"], target_scan_date, is_index_spot=True)
                spot_day = spot_df[spot_df["date"] == target_scan_date] if not spot_df.empty else pd.DataFrame()
                if spot_day.empty and not spot_df.empty:
                    spot_day = spot_df[spot_df["date"] == spot_df["date"].max()]
                if spot_day.empty:
                    st.warning(f"Could not fetch historical spot data for {idx_name} on {target_scan_date}")
                    continue
                spot_ltp = float(spot_day.iloc[0]["open"])
            else:
                quote = fyers.quotes(data={"symbols": cfg["spot"]})
                if quote.get("s") != "ok":
                    st.warning(f"Could not fetch spot quote for {idx_name}")
                    continue
                spot_ltp = quote["d"][0]["v"]["lp"]

            atm = round(spot_ltp / cfg["step"]) * cfg["step"]
            strikes = [atm + (s * cfg["step"]) for s in range(-strike_range, strike_range + 1)]
            exp_code = EXPIRY_MAP[idx_name]
            verified_map = {}
            if scan_mode == "Historical Backtest Date":
                # 1. Ask FYERS Prime for the exact valid expiry date on or after target_scan_date
                prime_exp_iso = get_prime_next_expiry_iso(fyers, cfg["spot"], target_scan_date)
                if not prime_exp_iso:
                    exp_date_str = auto_exp[idx_name]["date"].split(" ")[0]
                    prime_exp_iso = datetime.strptime(exp_date_str, "%d-%b-%Y").strftime("%Y-%m-%d")
                verified_map = get_verified_expired_options(fyers, cfg["spot"], prime_exp_iso)
                if not verified_map:
                    st.info(f"{idx_name}: Checked expiry {prime_exp_iso} — 0 contracts matched strikes {strikes[0]}–{strikes[-1]}")
            exp_date_str = auto_exp[idx_name]["date"].split(" ")[0]
            idx_exp_dt = datetime.strptime(exp_date_str, "%d-%b-%Y").date()
            strike_params = {**scan_params, "is_expiry_day": (target_scan_date == idx_exp_dt)}

            loaded_pairs = 0
            for strike in strikes:
                ce_sym = verified_map.get((strike, "CE")) or build_option_symbol(idx_name, exp_code, strike, "CE")
                pe_sym = verified_map.get((strike, "PE")) or build_option_symbol(idx_name, exp_code, strike, "PE")

                ce_df = fetch_5m_candles(fyers, ce_sym, target_scan_date)
                pe_df = fetch_5m_candles(fyers, pe_sym, target_scan_date)

                if not ce_df.empty and not pe_df.empty:
                    loaded_pairs += 1
                    rows = scan_full_day(
                        ce_df, pe_df, ce_sym, pe_sym,
                        strike, idx_name, strike_params
                    )
                    all_signals.extend(rows)

            if scan_mode == "Historical Backtest Date" and loaded_pairs == 0:
                st.warning(f"{idx_name}: 0 candle pairs loaded for {target_scan_date} (sample symbol: {ce_sym})")

            progress.progress((idx_i + 1) / len(indices_to_scan))

        st.session_state["delta_surge_results"] = pd.DataFrame(all_signals)

if "delta_surge_results" in st.session_state:
    df_all = st.session_state["delta_surge_results"]

    if df_all.empty:
        st.warning("No high-probability Delta Surge setups found. Try unchecking 'Cluster Signals Only' or lowering 'Min Opposite Leg LTP (₹)'.")
    else:
        df_filtered = df_all.copy()

        if use_ema9_runner and "EMA Net Pts" in df_filtered.columns:
            df_filtered["Outcome"] = df_filtered["EMA Outcome"]
            df_filtered["Net Pts"] = df_filtered["EMA Net Pts"]
            df_filtered["1-Lot P&L (₹)"] = df_filtered["EMA 1-Lot P&L (₹)"]

        if morning_only and "is_morning" in df_filtered.columns:
            df_filtered = df_filtered[df_filtered["is_morning"]]

        if regime_filter and "straddle_expanding" in df_filtered.columns:
            df_filtered = df_filtered[df_filtered["straddle_expanding"]]

        if strict_opp_filter and "strict_opp_break" in df_filtered.columns:
            df_filtered = df_filtered[df_filtered["strict_opp_break"]]

        if cluster_only and not df_filtered.empty:
            cluster_counts = df_filtered.groupby(["Signal Time", "Index", "Leg"])["Strike"].transform("nunique")
            df_filtered = df_filtered[cluster_counts >= 3]

        if best_strike_only and not df_filtered.empty:
            df_filtered = (
                df_filtered.sort_values(by=["Est. Bar Delta"], ascending=False)
                .drop_duplicates(subset=["Signal Time", "Index", "Leg"], keep="first")
            )

        df_filtered = df_filtered.sort_values(by=["Signal Time", "Index"], ascending=[False, True])

        n_all = len(df_filtered)
        n_nifty = len(df_filtered[df_filtered["Index"] == "NIFTY"])
        n_bn = len(df_filtered[df_filtered["Index"] == "BANKNIFTY"])
        n_sx = len(df_filtered[df_filtered["Index"] == "SENSEX"])

        tab_all, tab_nifty, tab_bn, tab_sx = st.tabs([
            f"All ({n_all})",
            f"NIFTY ({n_nifty})",
            f"BANKNIFTY ({n_bn})",
            f"SENSEX ({n_sx})"
        ])

        with tab_all:
            render_summary_and_table(df_filtered, "All Active Index Filters")
        with tab_nifty:
            render_summary_and_table(df_filtered[df_filtered["Index"] == "NIFTY"], "NIFTY Only")
        with tab_bn:
            render_summary_and_table(df_filtered[df_filtered["Index"] == "BANKNIFTY"], "BANKNIFTY Only")
        with tab_sx:
            render_summary_and_table(df_filtered[df_filtered["Index"] == "SENSEX"], "SENSEX Only")
