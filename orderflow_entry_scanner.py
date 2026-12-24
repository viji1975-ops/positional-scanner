import streamlit as st
import pandas as pd
import numpy as np
import threading
import calendar
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs
from fyers_apiv3 import fyersModel
from fyers_apiv3.FyersWebsocket import data_ws

st.set_page_config(page_title="Profitable Footprint & Spot-Aligned Scanner", layout="wide")

# ==========================================
# 0. THREAD-SAFE LIVE TICK STORE
# ==========================================
@st.cache_resource
def get_live_store():
    return {
        "ticks": [],
        "last_vol": {},
        "ws_running": False,
        "subscribed": []
    }

live_store = get_live_store()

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
# 2. CONSTANTS & EXPIRY HELPERS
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

MIN_DELTA_BY_INDEX = {
    "NIFTY": 60000,
    "BANKNIFTY": 25000,
    "SENSEX": 75000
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
# 3. LIVE WEBSOCKET + SPOT/OPTION HISTORICAL ENGINE
# ==========================================
def on_ws_message(message):
    if "ltp" in message and "vol_traded_today" in message and "symbol" in message:
        sym = message["symbol"]
        ltp = float(message["ltp"])
        vol_today = int(message["vol_traded_today"])
        bid_p = float(message.get("bid_price", ltp))
        ask_p = float(message.get("ask_price", ltp))

        prev_vol = live_store["last_vol"].get(sym, vol_today)
        vol_delta = max(0, vol_today - prev_vol)
        live_store["last_vol"][sym] = vol_today

        if vol_delta > 0:
            if ltp >= ask_p:
                side = "BUY"
            elif ltp <= bid_p:
                side = "SELL"
            else:
                side = "BUY" if (ltp - bid_p) >= (ask_p - ltp) else "SELL"

            live_store["ticks"].append({
                "dt": datetime.now(),
                "symbol": sym,
                "ltp": ltp,
                "vol": vol_delta,
                "side": side
            })

def start_live_ws(token, symbols):
    ws = data_ws.FyersDataSocket(
        access_token=f"{app_id}:{token}",
        log_path="",
        litemode=False,
        write_to_file=False,
        reconnect=True,
        on_message=on_ws_message
    )
    ws.connect()
    ws.subscribe(symbols=symbols, data_type="SymbolUpdate")
    ws.keep_running()

def fetch_spot_trend_bars(fyers, spot_sym, tf_min, same_day_only=True):
    """Fetches spot index bars and computes EMA-8 & Session Midpoint for trend confirmation."""
    end_dt = datetime.now().date()
    start_dt = end_dt - timedelta(days=4)
    res = fyers.history(data={
        "symbol": spot_sym,
        "resolution": str(tf_min),
        "date_format": "1",
        "range_from": start_dt.strftime("%Y-%m-%d"),
        "range_to": end_dt.strftime("%Y-%m-%d"),
        "cont_flag": "1"
    })
    if res.get("s") != "ok" or not res.get("candles"):
        return pd.DataFrame()

    df = pd.DataFrame(res["candles"], columns=["ts", "spot_open", "spot_high", "spot_low", "spot_close", "spot_vol"])
    df["dt"] = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    if same_day_only:
        latest_day = df["dt"].dt.date.max()
        df = df[df["dt"].dt.date == latest_day].copy()

    df = df.sort_values("dt").reset_index(drop=True)
    df["spot_ema8"] = df["spot_close"].ewm(span=8, adjust=False).mean()
    df["spot_bullish"] = (df["spot_close"] > df["spot_ema8"]) & (df["spot_close"] > df["spot_open"])
    df["spot_bearish"] = (df["spot_close"] < df["spot_ema8"]) & (df["spot_close"] < df["spot_open"])
    return df[["dt", "spot_close", "spot_ema8", "spot_bullish", "spot_bearish"]]

def get_symbol_subticks(fyers, sym, same_day_only=True):
    live_df = pd.DataFrame(live_store["ticks"])
    if not live_df.empty and sym in live_df["symbol"].values:
        sub = live_df[live_df["symbol"] == sym].copy()
        if same_day_only:
            sub = sub[sub["dt"].dt.date == datetime.now().date()]
        if len(sub) >= 15:
            return sub

    end_dt = datetime.now().date()
    start_dt = end_dt - timedelta(days=4)
    res = fyers.history(data={
        "symbol": sym,
        "resolution": "1",
        "date_format": "1",
        "range_from": start_dt.strftime("%Y-%m-%d"),
        "range_to": end_dt.strftime("%Y-%m-%d"),
        "cont_flag": "1"
    })
    if res.get("s") != "ok" or not res.get("candles"):
        return pd.DataFrame()

    df1 = pd.DataFrame(res["candles"], columns=["ts", "open", "high", "low", "close", "volume"])
    df1["dt"] = pd.to_datetime(df1["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    if same_day_only:
        latest_day = df1["dt"].dt.date.max()
        df1 = df1[df1["dt"].dt.date == latest_day].copy()

    rows = []
    for _, r in df1.iterrows():
        v = int(r["volume"])
        if v <= 0:
            continue
        rng = max(r["high"] - r["low"], 0.05)
        buy_ratio = np.clip((r["close"] - r["low"]) / rng, 0.05, 0.95)
        ask_v = int(v * buy_ratio)
        bid_v = v - ask_v
        if ask_v > 0:
            rows.append({"dt": r["dt"], "symbol": sym, "ltp": float(r["high"]), "vol": int(ask_v * 0.4), "side": "BUY"})
            rows.append({"dt": r["dt"], "symbol": sym, "ltp": float(r["close"]), "vol": ask_v - int(ask_v * 0.4), "side": "BUY"})
        if bid_v > 0:
            rows.append({"dt": r["dt"], "symbol": sym, "ltp": float(r["low"]), "vol": int(bid_v * 0.4), "side": "SELL"})
            rows.append({"dt": r["dt"], "symbol": sym, "ltp": float(r["open"]), "vol": bid_v - int(bid_v * 0.4), "side": "SELL"})
    return pd.DataFrame(rows)

# ==========================================
# 4. FOOTPRINT LADDER & CONFIRMED BREAKOUT ENGINE
# ==========================================
def build_footprint_bars(ticks_df, tf_minutes, include_forming=True):
    if ticks_df.empty:
        return pd.DataFrame()

    ticks_df = ticks_df.sort_values("dt").copy()
    ticks_df["bar_time"] = ticks_df["dt"].dt.floor(f"{tf_minutes}min")

    bars = []
    running_cvd = 0

    for bar_time, grp in ticks_df.groupby("bar_time"):
        open_p = grp["ltp"].iloc[0]
        high_p = grp["ltp"].max()
        low_p = grp["ltp"].min()
        close_p = grp["ltp"].iloc[-1]

        step_bucket = 0.5 if close_p < 150 else (1.0 if close_p < 400 else 2.0)
        grp = grp.copy()
        grp["price_level"] = (grp["ltp"] / step_bucket).round() * step_bucket

        ask_vol = grp[grp["side"] == "BUY"]["vol"].sum()
        bid_vol = grp[grp["side"] == "SELL"]["vol"].sum()
        bar_delta = ask_vol - bid_vol
        running_cvd += bar_delta
        total_vol = ask_vol + bid_vol

        ladder = grp.pivot_table(
            index="price_level", columns="side", values="vol", aggfunc="sum", fill_value=0
        ).sort_index()
        for col in ["BUY", "SELL"]:
            if col not in ladder.columns:
                ladder[col] = 0
        ladder["Total"] = ladder["BUY"] + ladder["SELL"]
        poc_price = float(ladder["Total"].idxmax()) if not ladder.empty else close_p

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

        bars.append({
            "dt": bar_time,
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": close_p,
            "bid_vol": int(bid_vol),
            "ask_vol": int(ask_vol),
            "volume": int(total_vol),
            "bar_delta": int(bar_delta),
            "cvd": int(running_cvd),
            "poc": round(poc_price, 2),
            "max_stacked": max_stacked
        })

    df_bars = pd.DataFrame(bars)
    if not include_forming and len(df_bars) > 1:
        now_ist = datetime.now()
        if df_bars["dt"].iloc[-1].date() == now_ist.date() and (now_ist - df_bars["dt"].iloc[-1]).total_seconds() < tf_minutes * 60:
            df_bars = df_bars.iloc[:-1].copy()

    if not df_bars.empty:
        df_bars["vol_ma"] = df_bars["volume"].rolling(5, min_periods=2).mean().shift(1)
        df_bars["surge"] = (df_bars["volume"] / df_bars["vol_ma"]).replace([np.inf, -np.inf], 0).fillna(0).round(1)
    return df_bars

def evaluate_trade_outcome(df_after, entry_price, sl_price, t1_price, t2_price):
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

def run_footprint_scanner(fyers, expiry_map, strike_width, tf_min, same_day_only, include_forming, min_surge, min_stacked_req, require_spot_trend=True):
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
    spot_dfs = {idx: fetch_spot_trend_bars(fyers, sym, tf_min, same_day_only) for idx, sym in spot_symbols.items()}

    all_symbols = []
    symbol_meta = []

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
            all_symbols.extend([ce_sym, pe_sym])
            symbol_meta.append((idx_name, k, ce_sym, pe_sym))

    if all_symbols and not live_store["ws_running"]:
        live_store["ws_running"] = True
        live_store["subscribed"] = all_symbols
        t = threading.Thread(target=start_live_ws, args=(st.session_state["fyers_token"], all_symbols), daemon=True)
        t.start()

    all_signals = []

    for idx_name, k, ce_sym, pe_sym in symbol_meta:
        min_delta_req = MIN_DELTA_BY_INDEX[idx_name]
        ticks_ce = get_symbol_subticks(fyers, ce_sym, same_day_only)
        ticks_pe = get_symbol_subticks(fyers, pe_sym, same_day_only)
        if ticks_ce.empty or ticks_pe.empty:
            continue

        bars_ce = build_footprint_bars(ticks_ce, tf_min, include_forming)
        bars_pe = build_footprint_bars(ticks_pe, tf_min, include_forming)
        if bars_ce.empty or bars_pe.empty:
            continue

        merged = pd.merge(bars_ce, bars_pe, on="dt", suffixes=("_ce", "_pe")).sort_values("dt")
        sp_df = spot_dfs.get(idx_name, pd.DataFrame())
        if not sp_df.empty:
            merged = pd.merge(merged, sp_df, on="dt", how="left")
        merged = merged.reset_index(drop=True)

        for i in range(2, len(merged)):
            row = merged.iloc[i]
            prev = merged.iloc[i - 1]

            # Skip 09:15 - 09:45 opening chop
            if row["dt"].hour == 9 and row["dt"].minute < 45:
                continue

            for act, opp, sym in [("ce", "pe", ce_sym), ("pe", "ce", pe_sym)]:
                # Spot Trend Alignment Filter
                if require_spot_trend and "spot_bullish" in merged.columns:
                    if act == "ce" and not bool(row.get("spot_bullish", False)):
                        continue
                    if act == "pe" and not bool(row.get("spot_bearish", False)):
                        continue

                o_p = row[f"open_{act}"]
                h_p = row[f"high_{act}"]
                l_p = row[f"low_{act}"]
                c_p = row[f"close_{act}"]
                rng = max(h_p - l_p, 0.05)
                body_pct = (c_p - o_p) / rng

                b_delta = row[f"bar_delta_{act}"]
                cvd_now = row[f"cvd_{act}"]
                cvd_prev = prev[f"cvd_{act}"]
                poc_now = row[f"poc_{act}"]
                poc_prev = prev[f"poc_{act}"]
                stacked = row[f"max_stacked_{act}"]
                surge = row[f"surge_{act}"]
                vol_now = row[f"volume_{act}"]
                opp_close = row[f"close_{opp}"]
                opp_delta = row[f"bar_delta_{opp}"]

                # Liquid sweet-spot options only (₹100 to ₹850) & Dominant/Converging leg
                if not (100 <= c_p <= 850):
                    continue
                if c_p < opp_close * 0.85:
                    continue

                # CONFIRMED 12:20-STYLE FOOTPRINT BREAKOUT (OR CONFIRMED POST-ABSORPTION REVERSAL)
                confirmed_breakout = (
                    c_p > o_p
                    and body_pct >= 0.60
                    and c_p > prev[f"high_{act}"]
                    and b_delta >= min_delta_req
                    and cvd_now > cvd_prev
                    and opp_delta < 0
                    and stacked >= min_stacked_req
                    and surge >= min_surge
                )

                # Post-Absorption Breakout: Prior bar absorbed sellers at POC, THIS bar breaks prior high with positive delta
                post_absorption_trigger = (
                    prev[f"bar_delta_{act}"] < 0
                    and prev[f"close_{act}"] >= prev[f"poc_{act}"]
                    and c_p > o_p
                    and body_pct >= 0.55
                    and c_p > prev[f"high_{act}"]
                    and b_delta >= min_delta_req
                    and surge >= (min_surge * 0.85)
                )

                if confirmed_breakout or post_absorption_trigger:
                    entry = round(c_p, 2)
                    poc_anchor = poc_now if confirmed_breakout else poc_prev
                    # True Swing Low SL (min of trigger bar low & prior bar low) so normal pullbacks hold
                    swing_low = min(l_p, prev[f"low_{act}"], poc_anchor)
                    raw_sl = round(swing_low * 0.98, 2)
                    risk = np.clip(entry - raw_sl, entry * 0.12, entry * 0.22)
                    sl = round(entry - risk, 2)
                    t1 = round(entry + risk * 1.1, 2)
                    t2 = round(entry + risk * 1.8, 2)

                    df_after = pd.DataFrame({
                        "high": merged.iloc[i + 1:][f"high_{act}"],
                        "low": merged.iloc[i + 1:][f"low_{act}"],
                        "close": merged.iloc[i + 1:][f"close_{act}"]
                    })
                    day_high, outcome, net_pts, is_closed = evaluate_trade_outcome(df_after, entry, sl, t1, t2)

                    cross_label = f"ACTIVE ({c_p:.1f} vs {opp_close:.1f})" if c_p >= opp_close else f"CONV ({c_p:.1f} vs {opp_close:.1f})"
                    grade = f"🚀 Confirmed Imbalance ({stacked}x)" if confirmed_breakout else "🛡️ Confirmed POC Reversal"
                    lot_pnl = int(round(net_pts * LOT_SIZES[idx_name]))

                    all_signals.append({
                        "CE/PE Cross": cross_label,
                        "Signal Time": row["dt"].strftime("%d-%b %H:%M"),
                        "dt_raw": row["dt"],
                        "Index": idx_name,
                        "TradingView Symbol": sym,
                        "Setup Grade": grade,
                        "Entry (Close)": entry,
                        "POC (SL Anchor)": poc_anchor,
                        "SL": sl,
                        "Target 1 (1:1.1)": t1,
                        "Target 2 (1:1.8)": t2,
                        "Day High After": day_high,
                        "Outcome": outcome,
                        "Net Pts": net_pts,
                        "1-Lot P&L (₹)": lot_pnl,
                        "Trigger Vol": int(vol_now),
                        "Bar Delta": int(b_delta),
                        "CVD": int(cvd_now),
                        "Surge": f"{surge:.1f}x",
                        "surge_num": surge,
                        "is_closed": is_closed
                    })

    return pd.DataFrame(all_signals)

# ==========================================
# 5. MAIN DASHBOARD UI
# ==========================================
st.title("🎯 Confirmed Footprint Breakout & Spot-Aligned Scanner")

(def_nifty, dt_nifty), (def_sensex, dt_sensex), (def_bn, dt_bn) = get_default_expiry_codes()

exp_col1, exp_col2, exp_col3 = st.columns(3)
nifty_exp = exp_col1.text_input(f"NIFTY Weekly ({dt_nifty.strftime('%a: %d-%b-%Y (%a)')})", value=def_nifty)
sensex_exp = exp_col2.text_input(f"SENSEX Weekly ({dt_sensex.strftime('%a: %d-%b-%Y (%a)')})", value=def_sensex)
bn_exp = exp_col3.text_input(f"BANKNIFTY Monthly ({dt_bn.strftime('%d-%b-%Y (Monthly)')})", value=def_bn)

c1, c2, c3, c4, c5, c6 = st.columns([1.1, 0.9, 0.8, 0.8, 0.8, 1.1])
same_day = c1.checkbox("Same Day Lookback (9:15 AM)", value=True)
include_forming = c2.checkbox("Include forming bar", value=True)
tf_min = c3.selectbox("Timeframe (Min)", [5, 15], index=1)
min_surge_mult = c4.number_input("Min Surge (x)", value=3.0, step=0.5)
min_stacked = c5.number_input("Min 3:1 Stack", min_value=1, max_value=5, value=2, step=1)
spot_align = c6.checkbox("Spot EMA-8 Trend Filter", value=True)

if "fyers_token" not in st.session_state:
    st.info("👈 Connect your Fyers account in the sidebar to run the Scanner.")
else:
    if st.button("🚨 Scan Confirmed Footprint Setups", type="primary"):
        fyers = fyersModel.FyersModel(client_id=app_id, token=st.session_state["fyers_token"], is_async=False)
        with st.spinner("Scanning confirmed Footprint Breakouts & POC Reversals aligned with Spot trend..."):
            res_df = run_footprint_scanner(
                fyers,
                {"NIFTY": nifty_exp, "BANKNIFTY": bn_exp, "SENSEX": sensex_exp},
                strike_width=5,
                tf_min=int(tf_min),
                same_day_only=same_day,
                include_forming=include_forming,
                min_surge=float(min_surge_mult),
                min_stacked_req=int(min_stacked),
                require_spot_trend=spot_align
            )
            st.session_state["fp_results"] = res_df

    if "fp_results" in st.session_state and not st.session_state["fp_results"].empty:
        df = st.session_state["fp_results"].copy()

        f1, f2 = st.columns(2)
        cluster_only = f1.checkbox("🎯 Cluster Signals Only (2+ Strikes)", value=True)
        best_only = f2.checkbox("⭐ Best Strike Only (1 Top Pick/Cluster)", value=True)

        if cluster_only:
            counts = df.groupby(["Index", "Signal Time"])["TradingView Symbol"].transform("count")
            df = df[counts >= 2]

        if best_only and not df.empty:
            df = df.sort_values("Bar Delta", ascending=False).groupby(["Index", "Signal Time"], as_index=False).first()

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
            "Entry (Close)", "POC (SL Anchor)", "SL", "Target 1 (1:1.1)", "Target 2 (1:1.8)",
            "Day High After", "Outcome", "Net Pts", "1-Lot P&L (₹)", "Trigger Vol",
            "Bar Delta", "CVD", "Surge"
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
                t2_cnt = len(closed_sub[closed_sub["Outcome"] == "Hit T2 (1:1.8)"])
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
                    sub_sorted = sub.sort_values(["dt_raw", "Bar Delta"], ascending=[True, False])
                    valid_cols = [c for c in display_cols if c in sub_sorted.columns]
                    st.dataframe(sub_sorted[valid_cols], width="stretch", hide_index=True)
                else:
                    st.info("No confirmed setups match the active filters for this index.")
    elif "fp_results" in st.session_state:
        st.warning("No confirmed setups found. Try switching Timeframe to 5m or lowering 'Min Surge (x)' to 2.5.")
