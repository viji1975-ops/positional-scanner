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

st.markdown("""
<style>
    .stApp { background-color: #0e1117; color: #fafafa; }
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
    surge_mult = st.slider("Delta Surge Multiplier (vs Prev Bar)", 2.0, 10.0, 3.5, 0.5)
    min_ltp = st.number_input("Min Option Entry (₹)", value=25.0, step=5.0)
    strike_range = st.slider("ATM ± Strikes to Scan", 2, 10, 5)
    only_aplus = st.checkbox("A+ Setups Only (Surge + Opposite Trap)", value=False)

# ==========================================
# AUTO EXPIRY CALCULATOR (NIFTY TUE, SENSEX THU, BANKNIFTY MONTHLY)
# ==========================================
FYERS_MONTH_CODES = {
    1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
    7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"
}

def get_next_weekday(ref_date: date, target_weekday: int) -> date:
    """target_weekday: Monday=0, Tuesday=1, Wednesday=2, Thursday=3"""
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
    if nifty_exp == nifty_last_tue:
        nifty_code = f"{yy_n}{nifty_exp.strftime('%b').upper()}"
    else:
        nifty_code = f"{yy_n}{FYERS_MONTH_CODES[nifty_exp.month]}{nifty_exp.strftime('%d')}"

    # 2. BSE SENSEX Weekly (Thursday = 3) -> Format: YYMMDD (e.g., 261224)
    sensex_exp = get_next_weekday(ref_date, 3)
    sensex_code = sensex_exp.strftime("%y%m%d")

    # 3. BANKNIFTY Monthly (Last Tuesday of Month = 1) -> Format: YYMMM (e.g., 26DEC)
    bn_exp = get_last_weekday_of_month(ref_date.year, ref_date.month, 1)
    if bn_exp < ref_date:
        next_m = ref_date.month + 1 if ref_date.month < 12 else 1
        next_y = ref_date.year if ref_date.month < 12 else ref_date.year + 1
        bn_exp = get_last_weekday_of_month(next_y, next_m, 1)
    bn_code = f"{str(bn_exp.year)[-2:]}{bn_exp.strftime('%b').upper()}"

    return {
        "NIFTY": {"date": nifty_exp.strftime("%d-%b-%Y (Tue)"), "code": nifty_code},
        "SENSEX": {"date": sensex_exp.strftime("%d-%b-%Y (Thu)"), "code": sensex_code},
        "BANKNIFTY": {"date": bn_exp.strftime("%d-%b-%Y (Monthly)"), "code": bn_code},
    }

LOT_SIZES = {"NIFTY": 75, "BANKNIFTY": 30, "SENSEX": 20}

INDEX_CONFIG = {
    "NIFTY": {"spot": "NSE:NIFTY50-INDEX", "prefix": "NSE:NIFTY", "step": 50, "bse_style": False},
    "BANKNIFTY": {"spot": "NSE:NIFTYBANK-INDEX", "prefix": "NSE:BANKNIFTY", "step": 100, "bse_style": False},
    "SENSEX": {"spot": "BSE:SENSEX-INDEX", "prefix": "BSE:BSX", "step": 100, "bse_style": True},
}

def build_option_symbol(index_name: str, expiry_code: str, strike: int, opt_type: str) -> str:
    cfg = INDEX_CONFIG[index_name]
    if cfg["bse_style"]:
        short_type = "C" if opt_type == "CE" else "P"
        return f"{cfg['prefix']}{expiry_code}{short_type}{strike}"
    return f"{cfg['prefix']}{expiry_code}{strike}{opt_type}"

def get_fyers_client():
    token = st.session_state.get("fyers_token", "")
    if not token or not app_id:
        return None
    return fyersModel.FyersModel(client_id=app_id, token=token, is_async=False, log_path="")

def fetch_5m_candles(fyers, symbol: str) -> pd.DataFrame:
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
    df["date"] = df["datetime"].dt.date

    # Intrabar Bar Delta Estimate
    bar_range = (df["high"] - df["low"]).replace(0, np.nan)
    buy_ratio = ((df["close"] - df["low"]) / bar_range).fillna(0.5)
    df["bar_delta"] = df["volume"] * (2 * buy_ratio - 1)

    # Intraday VWAP
    tp = (df["high"] + df["low"] + df["close"]) / 3
    df["vwap"] = (
        df.groupby("date")
        .apply(lambda g: (tp.loc[g.index] * g["volume"]).cumsum() / g["volume"].cumsum())
        .reset_index(level=0, drop=True)
    )

    # Upper Wick % for Opposite-Leg Trapped Buyers
    df["upper_wick_pct"] = (df["high"] - df[["open", "close"]].max(axis=1)) / bar_range.fillna(1)
    return df

# ==========================================
# FULL-DAY SESSION SCANNER (9:15 AM ONWARDS)
# ==========================================
def scan_full_day(ce_df, pe_df, ce_sym, pe_sym, index_name, multiplier, min_entry, aplus_only):
    today_date = datetime.now().date()
    ce_today = ce_df[ce_df["date"] == today_date].reset_index(drop=True)
    pe_today = pe_df[pe_df["date"] == today_date].reset_index(drop=True)

    if ce_today.empty or pe_today.empty:
        last_date = ce_df["date"].max()
        ce_today = ce_df[ce_df["date"] == last_date].reset_index(drop=True)
        pe_today = pe_df[pe_df["date"] == last_date].reset_index(drop=True)

    n = min(len(ce_today), len(pe_today))
    if n < 3:
        return []

    signals = []
    lot_size = LOT_SIZES[index_name]

    for i in range(1, n):
        c_curr, c_prev = ce_today.iloc[i], ce_today.iloc[i - 1]
        p_curr, p_prev = pe_today.iloc[i], pe_today.iloc[i - 1]

        # 1. Check CE Surge + PE Trap
        ce_surge = (
            c_curr["close"] >= min_entry and
            c_curr["close"] > c_prev["high"] and
            c_curr["bar_delta"] > 0 and
            c_curr["bar_delta"] >= abs(c_prev["bar_delta"]) * multiplier and
            c_curr["close"] > c_curr["vwap"]
        )
        pe_trapped = (
            p_curr["close"] < p_curr["open"] and
            (p_curr["upper_wick_pct"] > 0.30 or p_curr["bar_delta"] < 0)
        )

        if ce_surge and (not aplus_only or pe_trapped):
            signals.append(
                build_trade_row(
                    ce_today, i, ce_sym, index_name, lot_size,
                    "A+ Surge + Trap" if pe_trapped else "B Delta Surge",
                    c_prev, c_curr
                )
            )

        # 2. Check PE Surge + CE Trap
        pe_surge = (
            p_curr["close"] >= min_entry and
            p_curr["close"] > p_prev["high"] and
            p_curr["bar_delta"] > 0 and
            p_curr["bar_delta"] >= abs(p_prev["bar_delta"]) * multiplier and
            p_curr["close"] > p_curr["vwap"]
        )
        ce_trapped = (
            c_curr["close"] < c_curr["open"] and
            (c_curr["upper_wick_pct"] > 0.30 or c_curr["bar_delta"] < 0)
        )

        if pe_surge and (not aplus_only or ce_trapped):
            signals.append(
                build_trade_row(
                    pe_today, i, pe_sym, index_name, lot_size,
                    "A+ Surge + Trap" if ce_trapped else "B Delta Surge",
                    p_prev, p_curr
                )
            )

    return signals

def build_trade_row(df_day, idx, symbol, index_name, lot_size, grade, prev_bar, curr_bar):
    entry = round(float(curr_bar["close"]), 2)
    sl = round(float(prev_bar["low"]), 2)
    risk = max(entry - sl, 1.0)
    t1 = round(entry + (1.5 * risk), 2)
    t2 = round(entry + (2.0 * risk), 2)

    future_bars = df_day.iloc[idx + 1:]
    day_high_after = round(float(future_bars["high"].max()), 2) if not future_bars.empty else entry

    outcome = "Active / Open"
    net_pts = 0.0

    for _, fbar in future_bars.iterrows():
        if fbar["low"] <= sl:
            outcome = "Hit SL"
            net_pts = round(sl - entry, 2)
            break
        if fbar["high"] >= t2:
            outcome = "Hit T2 (1:2)"
            net_pts = round(t2 - entry, 2)
            break
        if fbar["high"] >= t1 and outcome == "Active / Open":
            outcome = "Hit T1 (1:1.5)"
            net_pts = round(t1 - entry, 2)

    return {
        "Signal Time": curr_bar["datetime"].strftime("%d-%b %H:%M"),
        "Index": index_name,
        "TradingView Symbol": symbol,
        "Setup Grade": grade,
        "Entry (Close)": entry,
        "SL": sl,
        "Target 1 (1:1.5)": t1,
        "Target 2 (1:2)": t2,
        "Day High After": day_high_after,
        "Outcome": outcome,
        "Net Pts": net_pts,
        "1-Lot P&L (₹)": int(round(net_pts * lot_size)),
        "Prev Delta": int(prev_bar["bar_delta"]),
        "Est. Bar Delta": int(curr_bar["bar_delta"]),
        "Surge": f"{round(curr_bar['bar_delta'] / max(abs(prev_bar['bar_delta']), 1), 1)}x"
    }

# ==========================================
# MAIN DASHBOARD UI
# ==========================================
st.title("⚡ Institutional Delta Surge & Opposite-Leg Trap Scanner")
st.caption("Auto-Expiry: NIFTY Weekly (Tue) • SENSEX Weekly (Thu) • BANKNIFTY Monthly | Full Session (9:15 AM Onwards)")

auto_exp = get_auto_expiry_details()

e1, e2, e3 = st.columns(3)
with e1:
    nifty_code = st.text_input(f"NIFTY Weekly (Tue: {auto_exp['NIFTY']['date']})", value=auto_exp["NIFTY"]["code"])
with e2:
    sensex_code = st.text_input(f"SENSEX Weekly (Thu: {auto_exp['SENSEX']['date']})", value=auto_exp["SENSEX"]["code"])
with e3:
    bn_code = st.text_input(f"BANKNIFTY Monthly ({auto_exp['BANKNIFTY']['date']})", value=auto_exp["BANKNIFTY"]["code"])

c1, c2 = st.columns([3, 1])
with c1:
    selected_indices = st.multiselect(
        "Active Indices to Scan",
        ["NIFTY", "SENSEX", "BANKNIFTY"],
        default=["NIFTY", "SENSEX", "BANKNIFTY"]
    )
with c2:
    st.write("")
    st.write("")
    run_scan = st.button("🔍 Scan From 9:15 AM", use_container_width=True)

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
        progress = st.progress(0)

        for idx_i, idx_name in enumerate(selected_indices):
            cfg = INDEX_CONFIG[idx_name]
            quote = fyers.quotes(data={"symbols": cfg["spot"]})
            if quote.get("s") != "ok":
                st.warning(f"Could not fetch spot quote for {idx_name}")
                continue

            spot_ltp = quote["d"][0]["v"]["lp"]
            atm = round(spot_ltp / cfg["step"]) * cfg["step"]
            strikes = [atm + (s * cfg["step"]) for s in range(-strike_range, strike_range + 1)]
            exp_code = EXPIRY_MAP[idx_name]

            for strike in strikes:
                ce_sym = build_option_symbol(idx_name, exp_code, strike, "CE")
                pe_sym = build_option_symbol(idx_name, exp_code, strike, "PE")

                ce_df = fetch_5m_candles(fyers, ce_sym)
                pe_df = fetch_5m_candles(fyers, pe_sym)

                if not ce_df.empty and not pe_df.empty:
                    rows = scan_full_day(
                        ce_df, pe_df, ce_sym, pe_sym,
                        idx_name, surge_mult, min_ltp, only_aplus
                    )
                    all_signals.extend(rows)

            progress.progress((idx_i + 1) / len(selected_indices))

        if all_signals:
            df_res = pd.DataFrame(all_signals).sort_values(by=["Signal Time", "Setup Grade"], ascending=[False, True])

            closed = df_res[df_res["Outcome"] != "Active / Open"]
            wins = closed[closed["Net Pts"] > 0]
            losses = closed[closed["Net Pts"] < 0]
            win_rate = (len(wins) / len(closed) * 100) if len(closed) > 0 else 0.0
            net_pts_total = df_res["Net Pts"].sum()
            net_pnl_total = df_res["1-Lot P&L (₹)"].sum()

            st.markdown("### 🔥 Live Net Points & 1-Lot P&L Summary (9:15 AM Onwards)")
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Closed Trades (W / L)", f"{len(closed)} ({len(wins)}W / {len(losses)}L)", f"{len(df_res) - len(closed)} Open")
            m2.metric("Win Rate (%)", f"{win_rate:.1f}%")
            m3.metric("Gross Points Won", f"+{wins['Net Pts'].sum():.2f} pts")
            m4.metric("Gross Points Lost", f"{losses['Net Pts'].sum():.2f} pts")
            m5.metric("Est. 1-Lot Net P&L", f"₹{net_pnl_total:,}", f"{net_pts_total:+.2f} pts")

            st.dataframe(df_res, use_container_width=True, hide_index=True)
        else:
            st.warning("No signals found for the selected thresholds. Try lowering Delta Surge Multiplier to 2.5 or 3.0.")
