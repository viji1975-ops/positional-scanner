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

SCHEMA_VERSION = "v6_prime_backtest"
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
    st.markdown("### Precision Surge & Liquidity Settings")
    surge_mult = st.slider("Delta Surge Multiplier (vs Prev Bar)", 2.0, 8.0, 3.0, 0.5)
    vol_mult = st.slider("Volume Spike Multiplier (vs 5-Bar Avg)", 1.2, 4.0, 1.5, 0.1)
    min_trig_vol = st.number_input("Min Trigger Candle Volume [Avoids Illiquid Strikes]", value=5000, step=1000)
    min_ltp = st.number_input("Min Active Leg Entry (₹) [Non-Expiry]", value=70.0, step=10.0)
    min_opp_ltp = st.number_input("Min Opposite Leg LTP (₹) [Avoids Deep-ITM]", value=40.0, step=5.0)
    auto_expiry_adj = st.checkbox("Auto-Lower Min Entry on Expiry Day (₹35+)", value=True)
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

    # 1. NIFTY Weekly (Tuesday = 1)
    nifty_exp = get_next_weekday(ref_date, 1)
    nifty_last_tue = get_last_weekday_of_month(nifty_exp.year, nifty_exp.month, 1)
    yy_n = str(nifty_exp.year)[-2:]
    nifty_code = (
        f"{yy_n}{nifty_exp.strftime('%b').upper()}"
        if nifty_exp == nifty_last_tue
        else f"{yy_n}{FYERS_MONTH_CODES[nifty_exp.month]}{nifty_exp.strftime('%d')}"
    )

    # 2. SENSEX Weekly (Thursday = 3)
    sensex_exp = get_next_weekday(ref_date, 3)
    sensex_last_thu = get_last_weekday_of_month(sensex_exp.year, sensex_exp.month, 3)
    yy_s = str(sensex_exp.year)[-2:]
    sensex_code = (
        f"{yy_s}{sensex_exp.strftime('%b').upper()}"
        if sensex_exp == sensex_last_thu
        else f"{yy_s}{FYERS_MONTH_CODES[sensex_exp.month]}{sensex_exp.strftime('%d')}"
    )

    # 3. BANKNIFTY Monthly (Last Tuesday = 1)
    bn_exp = get_last_weekday_of_month(ref_date.year, ref_date.month, 1)
    if bn_exp < ref_date:
        next_m = ref_date.month + 1 if ref_date.month < 12 else 1
        next_y = ref_date.year if ref_date.month < 12 else ref_date.year + 1
        bn_exp = get_last_weekday_of_month(next_y, next_m, 1)
    bn_code = f"{str(bn_exp.year)[-2:]}{bn_exp.strftime('%b').upper()}"

    return {
        "NIFTY": {"date": nifty_exp.strftime("%d-%b-%Y (Tue)"), "exp_date": nifty_exp, "code": nifty_code, "is_today": nifty_exp == ref_date},
        "SENSEX": {"date": sensex_exp.strftime("%d-%b-%Y (Thu)"), "exp_date": sensex_exp, "code": sensex_code, "is_today": sensex_exp == ref_date},
        "BANKNIFTY": {"date": bn_exp.strftime("%d-%b-%Y (Monthly)"), "exp_date": bn_exp, "code": bn_code, "is_today": bn_exp == ref_date},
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

def get_historical_spot_price(fyers, spot_symbol: str, target_date: date):
    range_from = (target_date - timedelta(days=5)).strftime("%Y-%m-%d")
    range_to = target_date.strftime("%Y-%m-%d")
    resp = fyers.history(data={
        "symbol": spot_symbol,
        "resolution": "1D",
        "date_format": "1",
        "range_from": range_from,
        "range_to": range_to,
        "cont_flag": "1"
    })
    if resp.get("s") != "ok" or not resp.get("candles"):
        return None
    df_spot = pd.DataFrame(resp["candles"], columns=["timestamp", "open", "high", "low", "close", "volume"])
    df_spot["date"] = pd.to_datetime(df_spot["timestamp"], unit="s").dt.tz_localize("UTC").dt.tz_convert("Asia/Kolkata").dt.date
    day_row = df_spot[df_spot["date"] == target_date]
    if day_row.empty:
        return float(df_spot.iloc[-1]["close"])
    return float(day_row.iloc[0]["open"])

def fetch_5m_candles(fyers, symbol: str, ref_date: date, use_expired_api: bool = False) -> pd.DataFrame:
    range_to = ref_date.strftime("%Y-%m-%d")
    range_from = (ref_date - timedelta(days=7)).strftime("%Y-%m-%d")

    if use_expired_api:
        data = {
            "symbol": symbol,
            "resolution": "5",
            "date_format": "1",
            "range_from": range_from,
            "range_to": range_to,
            "include_oi": "0",
            "include_greeks": "0"
        }
        resp = fyers.fno_historical_data(data=data)
    else:
        data = {
            "symbol": symbol,
            "resolution": "5",
            "date_format": "1",
            "range_from": range_from,
            "range_to": range_to,
            "cont_flag": "1"
        }
        resp = fyers.history(data=data)

    if resp.get("s") != "ok" or not resp.get("candles"):
        return pd.DataFrame()

    raw_candles = [c[:6] for c in resp["candles"]]
    df = pd.DataFrame(raw_candles, columns=["timestamp", "open", "high", "low", "close", "volume"])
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

    # Intraday VWAP (Safe vectorized calculation)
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
def scan_full_day(ce_df, pe_df, ce_sym, pe_sym, strike, index_name, params, is_expiry_day, target_date: date):
    ce_today = ce_df[ce_df["date"] == target_date].reset_index(drop=True)
    pe_today = pe_df[pe_df["date"] == target_date].reset_index(drop=True)

    if ce_today.empty or pe_today.empty:
        common_dates = set(ce_df["date"]).intersection(set(pe_df["date"]))
        if not common_dates:
            return []
        last_date = max(common_dates)
        ce_today = ce_df[ce_df["date"] == last_date].reset_index(drop=True)
        pe_today = pe_df[pe_df["date"] == last_date].reset_index(drop=True)

    n = min(len(ce_today), len(pe_today))
    end_idx = n if params["include_forming"] else n - 1
    if end_idx < 4:
        return []

    eff_min_ltp = min(params["min_ltp"], 35.0) if (is_expiry_day and params["auto_expiry_adj"]) else params["min_ltp"]
    eff_min_opp = min(params["min_opp_ltp"], 25.0) if (is_expiry_day and params["auto_expiry_adj"]) else params["min_opp_ltp"]

    signals = []
    lot_size = LOT_SIZES[index_name]

    for i in range(3, end_idx):
        c_curr, c_prev, c_prev2 = ce_today.iloc[i], ce_today.iloc[i - 1], ce_today.iloc[i - 2]
        p_curr, p_prev, p_prev2 = pe_today.iloc[i], pe_today.iloc[i - 1], pe_today.iloc[i - 2]

        if c_curr["close"] < eff_min_opp or p_curr["close"] < eff_min_opp:
            continue

        price_ratio = max(c_curr["close"], p_curr["close"]) / max(min(c_curr["close"], p_curr["close"]), 1.0)
        just_crossed = (c_prev["close"] <= p_prev["close"] and c_curr["close"] > p_curr["close"]) or (p_prev["close"] <= c_prev["close"] and p_curr["close"] > c_curr["close"])
        is_converging_or_crossed = just_crossed or (price_ratio <= 1.35)

        if params["crossed_only"] and not is_converging_or_crossed:
            continue

        ce_pe_label = f"{'CROSSED' if just_crossed else 'CONVERGING' if price_ratio <= 1.35 else 'ACTIVE'} ({round(c_curr['close'],1)} vs {round(p_curr['close'],1)})"

        # 1. CE DELTA SURGE + OPPOSITE PE TRAP
        ce_absorption = (c_prev["bar_delta"] <= 0 or c_prev2["bar_delta"] < 0 or c_prev["close"] <= c_prev["vwap"])
        ce_base_delta = max(abs(c_prev["bar_delta"]), c_curr["avg_vol_5"] * 0.12)

        ce_surge = (
            c_curr["close"] >= eff_min_ltp and
            c_curr["volume"] >= params["min_trig_vol"] and
            c_curr["close"] > c_prev["high"] and
            c_curr["body_pct"] >= 0.45 and
            c_curr["bar_delta"] > 0 and
            c_curr["bar_delta"] >= ce_base_delta * params["surge_mult"] and
            c_curr["volume"] >= c_curr["avg_vol_5"] * params["vol_mult"] and
            c_curr["close"] > c_curr["vwap"] and
            c_curr["close"] > c_curr["ema9"] and
            ce_absorption
        )

        pe_trapped = (
            p_curr["close"] < p_curr["open"] and
            (p_curr["close"] < p_prev["low"] or p_curr["close"] < p_curr["vwap"] or p_curr["upper_wick_pct"] > 0.35)
        )

        if ce_surge and (not params["only_aplus"] or pe_trapped):
            signals.append(
                build_trade_row(
                    ce_today, i, ce_sym, strike, "CE", index_name, lot_size,
                    "A+ Surge + Trap" if pe_trapped else "B Delta Surge",
                    ce_pe_label, c_prev, c_curr, params["max_sl_pct"]
                )
            )

        # 2. PE DELTA SURGE + OPPOSITE CE TRAP
        pe_absorption = (p_prev["bar_delta"] <= 0 or p_prev2["bar_delta"] < 0 or p_prev["close"] <= p_prev["vwap"])
        pe_base_delta = max(abs(p_prev["bar_delta"]), p_curr["avg_vol_5"] * 0.12)

        pe_surge = (
            p_curr["close"] >= eff_min_ltp and
            p_curr["volume"] >= params["min_trig_vol"] and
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

        if pe_surge and (not params["only_aplus"] or ce_trapped):
            signals.append(
                build_trade_row(
                    pe_today, i, pe_sym, strike, "PE", index_name, lot_size,
                    "A+ Surge + Trap" if ce_trapped else "B Delta Surge",
                    ce_pe_label, p_prev, p_curr, params["max_sl_pct"]
                )
            )

    return signals

def build_trade_row(df_day, idx, symbol, strike, leg, index_name, lot_size, grade, ce_pe_label, prev_bar, curr_bar, max_sl_pct):
    entry = round(float(curr_bar["close"]), 2)
    structural_sl = float(min(prev_bar["low"], curr_bar["low"]))
    max_allowed_sl = entry * (1.0 - max_sl_pct / 100.0)
    sl = round(max(structural_sl, max_allowed_sl), 2)

    risk = max(entry - sl, 3.0)
    t1 = round(entry + (1.2 * risk), 2)
    t2 = round(entry + (2.0 * risk), 2)

    future_bars = df_day.iloc[idx + 1:]
    day_high_after = round(float(future_bars["high"].max()), 2) if not future_bars.empty else entry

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
            active_sl = entry
            outcome = "Hit T1 (1:1.2)"
            net_pts = round(t1 - entry, 2)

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
        "1-Lot P&L (₹)": int(round(net_pts * lot_size)),
        "Trigger Vol": int(curr_bar["volume"]),
        "Est. Bar Delta": int(curr_bar["bar_delta"]),
        "Surge": f"{round(curr_bar['bar_delta'] / max(abs(prev_bar['bar_delta']), 1), 1)}x"
    }

def render_summary_and_table(df_view, title_label):
    st.markdown(f"### 🔥 Net Points & 1-Lot P&L Summary — *{title_label}*")
    if df_view.empty:
        st.info("No trades match the active filters for this index.")
        return

    closed = df_view[df_view["Outcome"] != "Active / Open"]
    wins = closed[closed["Net Pts"] > 0]
    losses = closed[closed["Net Pts"] < 0]
    t2_count = len(closed[closed["Outcome"] == "Hit T2 (1:2)"])
    t1_count = len(closed[closed["Outcome"].str.contains("Hit T1", na=False)])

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
        "Entry (Close)", "SL", "Target 1 (1:1.2)", "Target 2 (1:2)",
        "Day High After", "Outcome", "Net Pts", "1-Lot P&L (₹)", "Trigger Vol", "Est. Bar Delta", "Surge"
    ]
    display_cols = [c for c in preferred_cols if c in df_view.columns]
    st.dataframe(df_view[display_cols], use_container_width=True, hide_index=True)

def apply_filter_combo(df_raw: pd.DataFrame, use_cluster: bool, use_best: bool, use_crossed: bool) -> pd.DataFrame:
    if df_raw.empty:
        return df_raw
    df_sub = df_raw.copy()

    if use_crossed:
        df_sub = df_sub[df_sub["CE/PE Cross"].str.startswith(("CROSSED", "CONVERGING"))]

    if use_cluster and not df_sub.empty:
        cluster_counts = df_sub.groupby(["Signal Time", "Index", "Leg"])["Strike"].transform("nunique")
        df_sub = df_sub[cluster_counts >= 3]

    if use_best and not df_sub.empty:
        df_sub = (
            df_sub.sort_values(by=["Est. Bar Delta"], ascending=False)
            .drop_duplicates(subset=["Signal Time", "Index", "Leg"], keep="first")
        )
    return df_sub


def render_filter_matrix(df_raw: pd.DataFrame, index_label: str):
    combos = [
        ("1. All Unchecked (Raw Signals)", False, False, False),
        ("2. 🔥 Cluster Only (3+ Strikes)", True, False, False),
        ("3. ⭐ Best Strikes Only", False, True, False),
        ("4. ⚔️ CE/PE Crossed/Converging Only", False, False, True),
        ("5. 🔥 Cluster + ⭐ Best Strikes", True, True, False),
        ("6. 🔥 Cluster + ⚔️ CE/PE Crossed", True, False, True),
        ("7. ⭐ Best Strikes + ⚔️ CE/PE Crossed", False, True, True),
        ("8. 🔥 Cluster + ⭐ Best + ⚔️ Crossed (All 3)", True, True, True),
    ]

    rows = []
    for label, c_flag, b_flag, x_flag in combos:
        sub = apply_filter_combo(df_raw, c_flag, b_flag, x_flag)
        closed = sub[sub["Outcome"] != "Active / Open"] if not sub.empty else pd.DataFrame()
        wins = closed[closed["Net Pts"] > 0] if not closed.empty else pd.DataFrame()
        losses = closed[closed["Net Pts"] < 0] if not closed.empty else pd.DataFrame()
        t2_cnt = len(closed[closed["Outcome"] == "Hit T2 (1:2)"]) if not closed.empty else 0
        t1_cnt = len(closed[closed["Outcome"].str.contains("Hit T1", na=False)]) if not closed.empty else 0
        win_rate = round((len(wins) / len(closed) * 100), 1) if len(closed) > 0 else 0.0
        net_pts = round(sub["Net Pts"].sum(), 2) if not sub.empty else 0.0
        net_pnl = int(sub["1-Lot P&L (₹)"].sum()) if not sub.empty else 0

        rows.append({
            "Filter Combination": label,
            "Total Setups": len(sub),
            "Closed (W/L)": f"{len(closed)} ({len(wins)}W/{len(losses)}L)",
            "Win Rate %": f"{win_rate}%",
            "T2 / T1": f"{t2_cnt} / {t1_cnt}",
            "Gross Won": f"+{round(wins['Net Pts'].sum(), 2) if not wins.empty else 0.0}",
            "Gross Lost": f"{round(losses['Net Pts'].sum(), 2) if not losses.empty else 0.0}",
            "Net Pts": f"{net_pts:+.2f}",
            "1-Lot Net P&L (₹)": f"₹{net_pnl:,}",
        })

    st.markdown(f"#### 📊 8-Combination Filter Comparison Matrix — *{index_label}*")
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

# ==========================================
# MAIN DASHBOARD UI
# ==========================================
st.title("⚡ Institutional Delta Surge & Opposite-Leg Trap Scanner")

mode_col1, mode_col2 = st.columns([1.2, 1])
with mode_col1:
    scan_mode = st.radio(
        "Scan Mode",
        ["Live / Active Contracts", "Backtest (Expired Contracts - FYERS Prime)"],
        horizontal=True
    )
with mode_col2:
    if "Backtest" in scan_mode:
        target_scan_date = st.date_input(
            "Select Historical Trading Date to Backtest",
            value=datetime.now().date() - timedelta(days=3),
            max_value=datetime.now().date() - timedelta(days=1)
        )
    else:
        target_scan_date = datetime.now().date()

auto_exp = get_auto_expiry_details(ref_date=target_scan_date)
e1, e2, e3 = st.columns(3)
with e1:
    nifty_code = st.text_input(f"NIFTY Weekly (Tue: {auto_exp['NIFTY']['date']})", value=auto_exp["NIFTY"]["code"], key=f"n_{target_scan_date}")
with e2:
    sensex_code = st.text_input(f"SENSEX Weekly (Thu: {auto_exp['SENSEX']['date']})", value=auto_exp["SENSEX"]["code"], key=f"s_{target_scan_date}")
with e3:
    bn_code = st.text_input(f"BANKNIFTY Monthly ({auto_exp['BANKNIFTY']['date']})", value=auto_exp["BANKNIFTY"]["code"], key=f"b_{target_scan_date}")

top_c1, top_c2 = st.columns([1, 1])
with top_c1:
    same_day = st.checkbox("Same-Day Lookback (9:15 AM Onwards)", value=True)
with top_c2:
    include_forming = st.checkbox("Include forming bar", value=("Backtest" in scan_mode))

btn_label = "⏪ Run Expired Contract Backtest" if "Backtest" in scan_mode else "🔴 Scan Active Option Strikes"
run_scan = st.button(btn_label, type="primary")

f1, f2, f3 = st.columns(3)
with f1:
    cluster_only = st.checkbox("🔥 Cluster Signals Only (3+ Strikes)", value=True)
with f2:
    best_strike_only = st.checkbox("⭐ Best Strikes Only (1 Top Pick/Cluster)", value=True)
with f3:
    crossed_only = st.checkbox("⚔️ CE/PE Crossed or Converging Only", value=False)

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
        is_backtest = "Backtest" in scan_mode
        today_real = datetime.now().date()

        scan_params = {
            "surge_mult": surge_mult,
            "vol_mult": vol_mult,
            "min_trig_vol": min_trig_vol,
            "min_ltp": min_ltp,
            "min_opp_ltp": min_opp_ltp,
            "auto_expiry_adj": auto_expiry_adj,
            "max_sl_pct": max_sl_pct,
            "only_aplus": only_aplus,
            "include_forming": include_forming,
            "crossed_only": False,  # Always store full results; filter dynamically below
        }

        for idx_i, idx_name in enumerate(indices_to_scan):
            cfg = INDEX_CONFIG[idx_name]

            if is_backtest:
                spot_ltp = get_historical_spot_price(fyers, cfg["spot"], target_scan_date)
                if spot_ltp is None:
                    st.warning(f"No spot history found for {idx_name} on {target_scan_date} (may be a weekend/holiday).")
                    continue
            else:
                quote = fyers.quotes(data={"symbols": cfg["spot"]})
                if quote.get("s") != "ok":
                    st.warning(f"Could not fetch live spot quote for {idx_name}")
                    continue
                spot_ltp = quote["d"][0]["v"]["lp"]

            atm = round(spot_ltp / cfg["step"]) * cfg["step"]
            strikes = [atm + (s * cfg["step"]) for s in range(-strike_range, strike_range + 1)]
            exp_code = EXPIRY_MAP[idx_name]
            contract_exp_date = auto_exp[idx_name]["exp_date"]
            is_exp_day = (contract_exp_date == target_scan_date)

            # Automatically use Expired F&O endpoint if contract expiry date is in the past
            contract_is_expired = contract_exp_date < today_real

            for strike in strikes:
                ce_sym = build_option_symbol(idx_name, exp_code, strike, "CE")
                pe_sym = build_option_symbol(idx_name, exp_code, strike, "PE")

                ce_df = fetch_5m_candles(fyers, ce_sym, target_scan_date, use_expired_api=contract_is_expired)
                pe_df = fetch_5m_candles(fyers, pe_sym, target_scan_date, use_expired_api=contract_is_expired)

                if not ce_df.empty and not pe_df.empty:
                    rows = scan_full_day(
                        ce_df, pe_df, ce_sym, pe_sym,
                        strike, idx_name, scan_params, is_exp_day, target_scan_date
                    )
                    all_signals.extend(rows)

            progress.progress((idx_i + 1) / len(indices_to_scan))

        st.session_state["delta_surge_results"] = pd.DataFrame(all_signals)

if "delta_surge_results" in st.session_state:
    df_all = st.session_state["delta_surge_results"]

    if df_all.empty:
        st.warning("No high-liquidity Delta Surge setups found for this date/filter combination.")
    else:
        df_filtered = df_all.copy()

        if cluster_only:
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
             render_filter_matrix(df_all, "All Indices Combined")
             render_summary_and_table(df_filtered, "All Active Index Filters")
         with tab_nifty:
             render_filter_matrix(df_all[df_all["Index"] == "NIFTY"], "NIFTY Only")
             render_summary_and_table(df_filtered[df_filtered["Index"] == "NIFTY"], "NIFTY Only")
         with tab_bn:
             render_filter_matrix(df_all[df_all["Index"] == "BANKNIFTY"], "BANKNIFTY Only")
             render_summary_and_table(df_filtered[df_filtered["Index"] == "BANKNIFTY"], "BANKNIFTY Only")
         with tab_sx:
             render_filter_matrix(df_all[df_all["Index"] == "SENSEX"], "SENSEX Only")
             render_summary_and_table(df_filtered[df_filtered["Index"] == "SENSEX"], "SENSEX Only")
