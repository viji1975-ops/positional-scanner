import streamlit as st
import pandas as pd
import numpy as np
import calendar
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="Institutional Delta Surge & Opposite-Leg Trap Scanner", layout="wide")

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

st.sidebar.divider()
tf_min = st.sidebar.selectbox("Candle Timeframe (Min)", [3, 5, 15], index=1)
strike_width = st.sidebar.slider("Strikes Around ATM (±)", 3, 10, 6)
min_surge_mult = st.sidebar.number_input("Min Volume Surge (x)", value=2.5, step=0.5)

# ==========================================
# 2. DEFAULT EXPIRY CODE HELPERS
# ==========================================
MONTH_CODE_WEEKLY = {
    1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
    7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"
}

LOT_SIZES = {
    "NIFTY": 75,
    "BANKNIFTY": 30,
    "SENSEX": 20
}

def get_default_expiry_codes():
    today = datetime.now().date()

    def next_wd(wd):
        d = (wd - today.weekday() + 7) % 7
        return today + timedelta(days=d)

    def last_wd_month(wd):
        last_day = calendar.monthrange(today.year, today.month)[1]
        dt = datetime(today.year, today.month, last_day).date()
        while dt.weekday() != wd:
            dt -= timedelta(days=1)
        if dt < today:
            nxt_m = today.month % 12 + 1
            nxt_y = today.year + (1 if today.month == 12 else 0)
            last_day = calendar.monthrange(nxt_y, nxt_m)[1]
            dt = datetime(nxt_y, nxt_m, last_day).date()
            while dt.weekday() != wd:
                dt -= timedelta(days=1)
        return dt

    def format_code(dt, wd):
        last_day = calendar.monthrange(dt.year, dt.month)[1]
        chk = datetime(dt.year, dt.month, last_day).date()
        while chk.weekday() != wd:
            chk -= timedelta(days=1)
        yy = str(dt.year)[-2:]
        if dt == chk:
            return f"{yy}{dt.strftime('%b').upper()}", dt
        return f"{yy}{MONTH_CODE_WEEKLY[dt.month]}{dt.day:02d}", dt

    nifty_code, nifty_dt = format_code(next_wd(1), 1)
    sensex_code, sensex_dt = format_code(next_wd(3), 3)
    bn_dt = last_wd_month(1)
    bn_code = f"{str(bn_dt.year)[-2:]}{bn_dt.strftime('%b').upper()}"
    return (nifty_code, nifty_dt), (sensex_code, sensex_dt), (bn_code, bn_dt)

# ==========================================
# 3. HISTORICAL DATA & CE/PE TRAP ENGINE
# ==========================================
def fetch_session_bars(fyers, symbol, tf_minutes, same_day_only=True, include_forming=True):
    end_dt = datetime.now().date()
    start_dt = end_dt - timedelta(days=4)
    res = fyers.history(data={
        "symbol": symbol,
        "resolution": str(tf_minutes),
        "date_format": "1",
        "range_from": start_dt.strftime("%Y-%m-%d"),
        "range_to": end_dt.strftime("%Y-%m-%d"),
        "cont_flag": "1"
    })
    if res.get("s") != "ok" or not res.get("candles"):
        return pd.DataFrame()

    df = pd.DataFrame(res["candles"], columns=["ts", "open", "high", "low", "close", "volume"])
    df["dt"] = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)

    latest_day = df["dt"].dt.date.max()
    if same_day_only:
        df = df[df["dt"].dt.date == latest_day].copy()

    if not include_forming and len(df) > 1:
        now_ist = datetime.now()
        if df["dt"].iloc[-1].date() == now_ist.date() and (now_ist - df["dt"].iloc[-1]).total_seconds() < tf_minutes * 60:
            df = df.iloc[:-1].copy()

    if df.empty:
        return df

    rng = (df["high"] - df["low"]).replace(0, 0.05)
    buy_ratio = np.clip((df["close"] - df["low"]) / rng, 0.05, 0.95)
    df["ask_vol"] = (df["volume"] * buy_ratio).astype(int)
    df["bid_vol"] = df["volume"] - df["ask_vol"]
    df["bar_delta"] = df["ask_vol"] - df["bid_vol"]
    df["vol_ma"] = df["volume"].rolling(5, min_periods=1).mean().shift(1).fillna(df["volume"])
    df["surge"] = (df["volume"] / df["vol_ma"].replace(0, 1)).round(1)
    return df

def evaluate_trade_outcome(df_after, entry_price, sl_price, t1_price, t2_price):
    """Simulates forward price action after signal bar to compute Outcome & Net Pts."""
    if df_after.empty:
        return entry_price, "Open", 0.0, False

    day_high = df_after["high"].max()
    hit_t1 = False
    for _, r in df_after.iterrows():
        if not hit_t1 and r["low"] <= sl_price:
            return round(day_high, 2), "Hit SL", round(sl_price - entry_price, 2), True
        if r["high"] >= t2_price:
            return round(day_high, 2), "Hit T2 (1:2)", round(t2_price - entry_price, 2), True
        if r["high"] >= t1_price:
            hit_t1 = True
        if hit_t1 and r["low"] <= entry_price:
            return round(day_high, 2), "Hit T1 + Trail BE", round(t1_price - entry_price, 2), True

    last_close = df_after["close"].iloc[-1]
    if hit_t1:
        return round(day_high, 2), "Hit T1 + Trail BE", round(max(t1_price - entry_price, last_close - entry_price), 2), True
    return round(day_high, 2), "Open", round(last_close - entry_price, 2), False

def scan_all_indices(fyers, expiry_map, strike_width, tf_min, same_day_only, include_forming, min_surge):
    spot_symbols = {
        "NIFTY": "NSE:NIFTY50-INDEX",
        "BANKNIFTY": "NSE:NIFTYBANK-INDEX",
        "SENSEX": "BSE:SENSEX-INDEX"
    }
    step_map = {"NIFTY": 50, "BANKNIFTY": 100, "SENSEX": 100}
    exch_map = {"NIFTY": "NSE", "BANKNIFTY": "NSE", "SENSEX": "BSE"}

    q = fyers.quotes({"symbols": ",".join(spot_symbols.values())})
    if q.get("s") != "ok":
        st.error(f"Spot Quote Error: {q}")
        return pd.DataFrame()

    spots = {item["n"]: item["v"]["lp"] for item in q["d"]}
    all_signals = []

    for idx_name, exp_code in expiry_map.items():
        if not exp_code.strip():
            continue
        spot = spots.get(spot_symbols[idx_name])
        if not spot:
            continue

        step = step_map[idx_name]
        exch = exch_map[idx_name]
        atm = round(spot / step) * step
        strikes = [atm + i * step for i in range(-strike_width, strike_width + 1)]

        for k in strikes:
            ce_sym = f"{exch}:{idx_name}{exp_code.strip()}{int(k)}CE"
            pe_sym = f"{exch}:{idx_name}{exp_code.strip()}{int(k)}PE"

            df_ce = fetch_session_bars(fyers, ce_sym, tf_min, same_day_only, include_forming)
            df_pe = fetch_session_bars(fyers, pe_sym, tf_min, same_day_only, include_forming)
            if df_ce.empty or df_pe.empty:
                continue

            merged = pd.merge(df_ce, df_pe, on="dt", suffixes=("_ce", "_pe")).sort_values("dt").reset_index(drop=True)

            for i in range(1, len(merged)):
                row = merged.iloc[i]
                # Check both CE and PE legs for Institutional Delta Surge + Opposite-Leg Trap
                for active_leg, opp_leg, sym in [("ce", "pe", ce_sym), ("pe", "ce", pe_sym)]:
                    act_close = row[f"close_{active_leg}"]
                    act_open = row[f"open_{active_leg}"]
                    act_low = row[f"low_{active_leg}"]
                    act_delta = row[f"bar_delta_{active_leg}"]
                    act_vol = row[f"volume_{active_leg}"]
                    act_surge = row[f"surge_{active_leg}"]

                    opp_close = row[f"close_{opp_leg}"]
                    opp_open = row[f"open_{opp_leg}"]
                    opp_delta = row[f"bar_delta_{opp_leg}"]

                    # Surge + Opposite-Leg Trap condition
                    is_green = act_close > act_open
                    opp_trapped = (opp_close < opp_open) or (opp_delta < 0)
                    if is_green and opp_trapped and act_delta > 0 and act_surge >= min_surge and act_close >= 15:
                        entry = round(act_close, 2)
                        sl = round(min(act_low, act_open) * 0.98, 2)
                        risk = max(entry - sl, entry * 0.08)
                        sl = round(entry - risk, 2)
                        t1 = round(entry + risk * 1.2, 2)
                        t2 = round(entry + risk * 2.0, 2)

                        df_after = pd.DataFrame({
                            "high": merged.iloc[i + 1:][f"high_{active_leg}"],
                            "low": merged.iloc[i + 1:][f"low_{active_leg}"],
                            "close": merged.iloc[i + 1:][f"close_{active_leg}"]
                        })
                        day_high, outcome, net_pts, is_closed = evaluate_trade_outcome(df_after, entry, sl, t1, t2)

                        # Cross / Converging check
                        ratio = act_close / max(opp_close, 0.05)
                        is_crossed_or_conv = ratio >= 0.85
                        cross_label = f"ACTIVE ({act_close:.1f} vs {opp_close:.1f})" if act_close >= opp_close else f"UNDER ({act_close:.1f} vs {opp_close:.1f})"

                        grade = "A+ Surge + Trap" if (act_surge >= 4.0 and opp_delta < -act_delta * 0.25) else "A Surge + Trap"
                        lot_pnl = int(round(net_pts * LOT_SIZES[idx_name]))

                        all_signals.append({
                            "CE/PE Cross": cross_label,
                            "Signal Time": row["dt"].strftime("%d-%b %H:%M"),
                            "dt_raw": row["dt"],
                            "Index": idx_name,
                            "TradingView Symbol": sym,
                            "Setup Grade": grade,
                            "Entry (Close)": entry,
                            "SL": sl,
                            "Target 1 (1:1.2)": t1,
                            "Target 2 (1:2)": t2,
                            "Day High After": day_high,
                            "Outcome": outcome,
                            "Net Pts": net_pts,
                            "1-Lot P&L (₹)": lot_pnl,
                            "Trigger Vol": int(act_vol),
                            "Est. Bar Delta": int(act_delta),
                            "Surge": f"{act_surge:.1f}x",
                            "surge_num": act_surge,
                            "is_closed": is_closed,
                            "is_crossed_or_conv": is_crossed_or_conv
                        })

    return pd.DataFrame(all_signals)

# ==========================================
# 4. MAIN DASHBOARD UI (EXACT IMAGE 1 LAYOUT)
# ==========================================
st.title("⚡ Institutional Delta Surge & Opposite-Leg Trap Scanner")

(def_nifty, dt_nifty), (def_sensex, dt_sensex), (def_bn, dt_bn) = get_default_expiry_codes()

exp_col1, exp_col2, exp_col3 = st.columns(3)
nifty_exp = exp_col1.text_input(f"NIFTY Weekly ({dt_nifty.strftime('%a: %d-%b-%Y (%a)')})", value=def_nifty)
sensex_exp = exp_col2.text_input(f"SENSEX Weekly ({dt_sensex.strftime('%a: %d-%b-%Y (%a)')})", value=def_sensex)
bn_exp = exp_col3.text_input(f"BANKNIFTY Monthly ({dt_bn.strftime('%d-%b-%Y (Monthly)')})", value=def_bn)

opt_col1, opt_col2 = st.columns([1, 1])
same_day = opt_col1.checkbox("Same Day Lookback (9:15 AM Onwards)", value=True)
include_forming = opt_col2.checkbox("Include forming bar", value=True)

if "fyers_token" not in st.session_state:
    st.info("👈 Connect your Fyers account in the sidebar to run the scan.")
else:
    if st.button("🚨 Scan Active Option Strikes", type="primary"):
        fyers = fyersModel.FyersModel(client_id=app_id, token=st.session_state["fyers_token"], is_async=False)
        with st.spinner("Scanning CE & PE order flow across NIFTY, BANKNIFTY & SENSEX..."):
            res_df = scan_all_indices(
                fyers,
                {"NIFTY": nifty_exp, "BANKNIFTY": bn_exp, "SENSEX": sensex_exp},
                strike_width,
                tf_min,
                same_day,
                include_forming,
                min_surge_mult
            )
            st.session_state["scan_results"] = res_df

    if "scan_results" in st.session_state and not st.session_state["scan_results"].empty:
        df = st.session_state["scan_results"].copy()

        # Filter checkboxes matching Image 1
        f1, f2, f3 = st.columns(3)
        cluster_only = f1.checkbox("🎯 Cluster Signals Only (3+ Strikes)", value=True)
        best_only = f2.checkbox("⭐ Best Strikes Only (1 Top Pick/Cluster)", value=False)
        crossed_only = f3.checkbox("⚔️ CE/PE Crossed or Converging Only", value=False)

        if cluster_only:
            counts = df.groupby(["Index", "Signal Time"])["TradingView Symbol"].transform("count")
            df = df[counts >= 3]

        if best_only and not df.empty:
            df = df.sort_values("surge_num", ascending=False).groupby(["Index", "Signal Time"], as_index=False).first()

        if crossed_only and not df.empty:
            df = df[df["is_crossed_or_conv"]]

        # Index Tabs with live counts
        all_cnt = len(df)
        nifty_cnt = len(df[df["Index"] == "NIFTY"])
        bn_cnt = len(df[df["Index"] == "BANKNIFTY"])
        sensex_cnt = len(df[df["Index"] == "SENSEX"])

        tabs = st.tabs([
            f"All ({all_cnt})",
            f"NIFTY ({nifty_cnt})",
            f"BANKNIFTY ({bn_cnt})",
            f"SENSEX ({sensex_cnt})"
        ])

        tab_filters = [None, "NIFTY", "BANKNIFTY", "SENSEX"]
        display_cols = [
            "CE/PE Cross", "Signal Time", "Index", "TradingView Symbol", "Setup Grade",
            "Entry (Close)", "SL", "Target 1 (1:1.2)", "Target 2 (1:2)", "Day High After",
            "Outcome", "Net Pts", "1-Lot P&L (₹)", "Trigger Vol", "Est. Bar Delta", "Surge"
        ]

        for tab, idx_filter in zip(tabs, tab_filters):
            with tab:
                sub = df if idx_filter is None else df[df["Index"] == idx_filter]
                label = "All Indices" if idx_filter is None else f"{idx_filter} Only"

                st.subheader(f"🔥 Live Net Points & 1-Lot P&L Summary — {label}")

                closed_sub = sub[sub["is_closed"]]
                open_cnt = len(sub) - len(closed_sub)
                wins = closed_sub[closed_sub["Net Pts"] > 0]
                losses = closed_sub[closed_sub["Net Pts"] <= 0]

                w_cnt, l_cnt = len(wins), len(losses)
                win_rate = (w_cnt / len(closed_sub) * 100) if len(closed_sub) > 0 else 0.0
                t2_cnt = len(closed_sub[closed_sub["Outcome"] == "Hit T2 (1:2)"])
                t1_cnt = len(closed_sub[closed_sub["Outcome"] == "Hit T1 + Trail BE"])

                gross_won = wins["Net Pts"].sum()
                gross_lost = abs(losses["Net Pts"].sum())
                net_pts_total = closed_sub["Net Pts"].sum()
                net_pnl_inr = closed_sub["1-Lot P&L (₹)"].sum()

                m1, m2, m3, m4, m5 = st.columns(5)
                m1.metric("Closed Trades (W / L)", f"{len(closed_sub)} ({w_cnt}W / {l_cnt}L)", f"{open_cnt} Open", delta_color="off")
                m2.metric("Win Rate (%)", f"{win_rate:.1f}%", f"T2: {t2_cnt} | T1: {t1_cnt}")
                m3.metric("Gross Points Won", f"+{gross_won:.2f} pts")
                m4.metric("Gross Points Lost", f"{gross_lost:.2f} pts")
                m5.metric("Est. 1-Lot Net P&L", f"₹{net_pnl_inr:,}", f"{net_pts_total:+.2f} pts")

                if not sub.empty:
                    sub_sorted = sub.sort_values(["dt_raw", "surge_num"], ascending=[True, False])
                    st.dataframe(sub_sorted[display_cols], use_container_width=True, hide_index=True)
                else:
                    st.info("No signals match the active filter checkboxes for this index.")
    elif "scan_results" in st.session_state:
        st.warning("No surge + trap signals found for the selected expiry codes. Verify the expiry strings at the top.")
