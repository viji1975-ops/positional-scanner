import time
import datetime as dt
from urllib.parse import urlparse, parse_qs
import pandas as pd
import streamlit as st

try:
    from fyers_apiv3 import fyersModel
    FYERS_OK = True
except Exception:
    FYERS_OK = False

st.set_page_config(page_title="Live 5/15/30-Min ORB Scanner", layout="wide")
st.title("Live Multi-Timeframe ORB Scanner (5m / 15m / 30m)")

ALL_INDICES_CFG = [
    ("NSE", "NIFTY", 50),
    ("NSE", "BANKNIFTY", 100),
    ("NSE", "FINNIFTY", 50),
    ("NSE", "MIDCPNIFTY", 25),
    ("NSE", "NIFTYNXT50", 100),
    ("BSE", "SENSEX", 100),
    ("BSE", "BANKEX", 100),
]

def first_item(seq, default=""):
    return next(iter(seq), default) if seq is not None else default

def calc_fyers_expiry(seg_name, symbol_name, ref_date):
    if seg_name == "F&O Stocks" or symbol_name in ["BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "BANKEX"]:
        return ref_date.strftime("%y%b").upper()
    target_wd = 3 if symbol_name == "SENSEX" else 1
    exp_dt = ref_date + dt.timedelta(days=(target_wd - ref_date.weekday()) % 7)
    if (exp_dt + dt.timedelta(days=7)).month != exp_dt.month:
        return exp_dt.strftime("%y%b").upper()
    m_codes = {1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6", 7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"}
    return f"{exp_dt.strftime('%y')}{m_codes[exp_dt.month]}{exp_dt.strftime('%d')}"

def get_spot_ticker(exch, sym):
    s_map = {
        "NIFTY": "NSE:NIFTY50-INDEX",
        "BANKNIFTY": "NSE:NIFTYBANK-INDEX",
        "FINNIFTY": "NSE:FINNIFTY-INDEX",
        "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX",
        "NIFTYNXT50": "NSE:NIFTYNXT50-INDEX",
        "SENSEX": "BSE:SENSEX-INDEX",
        "BANKEX": "BSE:BANKEX-INDEX",
    }
    return s_map.get(sym, f"NSE:{sym}-EQ" if exch == "NSE" else f"BSE:{sym}-A")

@st.cache_data(ttl=3600, show_spinner=False)
def get_prev_day_close(cid, tok, exch, sym, scan_date):
    """Fetches the previous trading session's closing price before scan_date."""
    if not FYERS_OK or not cid or not tok:
        return None
    try:
        fyers = fyersModel.FyersModel(client_id=cid, token=tok, is_async=False, log_path="")
        d_to = (scan_date - dt.timedelta(days=1)).strftime("%Y-%m-%d")
        d_from = (scan_date - dt.timedelta(days=10)).strftime("%Y-%m-%d")
        r = fyers.history(data={
            "symbol": get_spot_ticker(exch, sym), "resolution": "D", "date_format": "1",
            "range_from": d_from, "range_to": d_to, "cont_flag": "1"
        })
        if r.get("s") == "ok" and r.get("candles"):
            ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
            last_c = r["candles"][-1]
            p_dt = dt.datetime.fromtimestamp(last_c[0], tz=ist).strftime("%d-%b-%y")
            return round(float(last_c[4]), 2), p_dt
    except Exception:
        return None
    return None

def analyze_orb_5m(fyers, ticker, scan_date):
    d_str = scan_date.strftime("%Y-%m-%d")
    r = fyers.history(data={
        "symbol": ticker, "resolution": "5", "date_format": "1",
        "range_from": d_str, "range_to": d_str, "cont_flag": "1"
    })
    if not isinstance(r, dict) or r.get("s") != "ok" or not r.get("candles"):
        return None

    prev_high, prev_low, prev_close = 0.0, 0.0, 0.0
    try:
        d_prev_to = (scan_date - dt.timedelta(days=1)).strftime("%Y-%m-%d")
        d_prev_from = (scan_date - dt.timedelta(days=10)).strftime("%Y-%m-%d")
        rd = fyers.history(data={
            "symbol": ticker, "resolution": "D", "date_format": "1",
            "range_from": d_prev_from, "range_to": d_prev_to, "cont_flag": "1"
        })
        if isinstance(rd, dict) and rd.get("s") == "ok" and rd.get("candles"):
            lc = rd["candles"][-1]
            prev_high = round(float(lc[2]), 2)
            prev_low = round(float(lc[3]), 2)
            prev_close = round(float(lc[4]), 2)
    except Exception:
        pass

    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    bars = []
    for row in r["candles"]:
        ts_val = int(row[0])
        hhmm = dt.datetime.fromtimestamp(ts_val, tz=ist).strftime("%H:%M")
        if "09:15" <= hhmm <= "15:30":
            vol_val = float(row[5]) if len(row) > 5 and row[5] is not None else 0.0
            bars.append({
                "time": hhmm,
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "vol": vol_val,
            })

    if not bars:
        for row in r["candles"]:
            ts_val = int(row[0])
            hhmm = dt.datetime.fromtimestamp(ts_val, tz=ist).strftime("%H:%M")
            vol_val = float(row[5]) if len(row) > 5 and row[5] is not None else 0.0
            bars.append({
                "time": hhmm,
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "vol": vol_val,
            })

    if not bars:
        return None

    b5 = bars[:1]
    b15 = bars[:3] if len(bars) >= 3 else []
    b30 = bars[:6] if len(bars) >= 6 else []

    orb5_h, orb5_l = max(x["high"] for x in b5), min(x["low"] for x in b5)
    orb15_h = max(x["high"] for x in b15) if b15 else None
    orb15_l = min(x["low"] for x in b15) if b15 else None
    orb30_h = max(x["high"] for x in b30) if b30 else None
    orb30_l = min(x["low"] for x in b30) if b30 else None

    last_bar = bars[-1]
    ltp = last_bar["close"]

    if len(bars) >= 2 and last_bar["vol"] > 0:
        prev_vols = [b["vol"] for b in bars[-6:-1] if b["vol"] > 0]
        avg_vol = (sum(prev_vols) / len(prev_vols)) if prev_vols else 0.0
        vol_ratio_num = round(last_bar["vol"] / avg_vol, 2) if avg_vol > 0 else 0.0
    else:
        vol_ratio_num = 0.0

    def check_status_and_cross(price, hi, lo, min_bars):
        if len(bars) <= min_bars or hi is None:
            return "FORMING", "-"
        first_up, first_dn = None, None
        for b in bars[min_bars:]:
            if first_up is None and (b["high"] > hi or b["close"] > hi):
                first_up = b["time"]
            if first_dn is None and (b["low"] < lo or b["close"] < lo):
                first_dn = b["time"]
        if price > hi:
            return "ABOVE", f"↑ {first_up}" if first_up else "-"
        if price < lo:
            return "BELOW", f"↓ {first_dn}" if first_dn else "-"
        if first_up or first_dn:
            return "INSIDE", f"Tested ({first_up or first_dn})"
        return "INSIDE", "-"

    s5, t5 = check_status_and_cross(ltp, orb5_h, orb5_l, 1)
    s15, t15 = check_status_and_cross(ltp, orb15_h, orb15_l, 3)
    s30, t30 = check_status_and_cross(ltp, orb30_h, orb30_l, 6)

    all_up = (s5 == "ABOVE" and s15 == "ABOVE" and s30 == "ABOVE")
    all_dn = (s5 == "BELOW" and s15 == "BELOW" and s30 == "BELOW")
    above_prev_h = (prev_high > 0 and ltp > prev_high)
    below_prev_l = (prev_low > 0 and ltp < prev_low)

    if all_up and above_prev_h:
        signal = "SUPER BREAKOUT (3-ORB + >Prev_H)"
    elif all_up:
        signal = "ALL 3 ORB UP"
    elif all_dn and below_prev_l:
        signal = "SUPER BREAKDOWN (3-ORB + <Prev_L)"
    elif all_dn:
        signal = "ALL 3 ORB DOWN"
    else:
        signal = "-"
    first_touch_idx = next((idx for idx, b in enumerate(bars[6:], start=6) if orb30_h and b["high"] > orb30_h), None)
    touched_30h = first_touch_idx is not None
    fail_time = (
        next((b["time"] for b in bars[first_touch_idx + 1:] if orb30_h and b["close"] < orb30_h), "-")
        if touched_30h else "-"
    )
    failed_30m_bull = touched_30h and (orb30_h is not None) and (ltp < orb30_h)

    return {
        "Prev_High": prev_high, "Prev_Low": prev_low, "Prev_Close": prev_close,
        "Time": last_bar["time"], "LTP": round(ltp, 2),
        "Vol_Ratio_Num": vol_ratio_num,
        "Vol_Ratio": f"{vol_ratio_num:.1f}x" if vol_ratio_num > 0 else "-",
        "Failed_30m_Bull": failed_30m_bull, "Fail_Time": fail_time,
        "Signal": signal,
        "5m_Status": s5, "5m_Cross": t5, "5m_H": round(orb5_h, 2), "5m_L": round(orb5_l, 2),
        "15m_Status": s15, "15m_Cross": t15, "15m_H": round(orb15_h, 2) if orb15_h else 0.0, "15m_L": round(orb15_l, 2) if orb15_l else 0.0,
        "30m_Status": s30, "30m_Cross": t30, "30m_H": round(orb30_h, 2) if orb30_h else 0.0, "30m_L": round(orb30_l, 2) if orb30_l else 0.0,
    }

def scan_single_instrument(fyers, exch, sym, exp_code, scan_date, base_strike, step, num_strikes):
    pfx = "BSE" if (exch == "BSE" or sym in ["SENSEX", "BANKEX"]) else "NSE"
    strikes = [base_strike + i * step for i in range(-num_strikes, num_strikes + 1)]
    rows = []
    sp_res = analyze_orb_5m(fyers, get_spot_ticker(exch, sym), scan_date)
    if sp_res:
        rows.append({"Symbol": sym, "Expiry": exp_code, "Instrument": f"{sym} SPOT", "Type": "SPOT", "Strike": base_strike, **sp_res})
    for st_val in strikes:
        for opt_t in ["CE", "PE"]:
            o_res = analyze_orb_5m(fyers, f"{pfx}:{sym}{exp_code}{int(st_val)}{opt_t}", scan_date)
            if o_res:
                rows.append({"Symbol": sym, "Expiry": exp_code, "Instrument": f"{int(st_val)} {opt_t}", "Type": opt_t, "Strike": int(st_val), **o_res})
    return rows

def apply_paired_option_signals_and_levels(rows, sl_col_choice, rr_mult, min_vol_mult):
    """Pairs each Strike's CE and PE, applies Volume filter, and computes Entry / SL / Target."""
    if not rows:
        return []
    ce_by_strike = {r["Strike"]: r for r in rows if r["Type"] == "CE"}
    pe_by_strike = {r["Strike"]: r for r in rows if r["Type"] == "PE"}

    any_pe_failed = any(r.get("Failed_30m_Bull") for r in rows if r["Type"] == "PE")
    any_ce_failed = any(r.get("Failed_30m_Bull") for r in rows if r["Type"] == "CE")
    failed_pe_list = [f"{r['Instrument']} @ {r.get('Fail_Time', '-')}" for r in rows if r["Type"] == "PE" and r.get("Failed_30m_Bull")]
    failed_ce_list = [f"{r['Instrument']} @ {r.get('Fail_Time', '-')}" for r in rows if r["Type"] == "CE" and r.get("Failed_30m_Bull")]
    failed_pe_str = ", ".join(failed_pe_list[:3]) + ("..." if len(failed_pe_list) > 3 else "") if failed_pe_list else "-"
    failed_ce_str = ", ".join(failed_ce_list[:3]) + ("..." if len(failed_ce_list) > 3 else "") if failed_ce_list else "-"

    for r in rows:
        k = r["Strike"]
        r["Reversal_Role"] = "-"

        # Deep-dip rebound condition: reclaimed 30m_L by +15% or crossed above Prev_Close
        rebound_ok = (
            r["5m_Status"] == "ABOVE"
            or r["15m_Status"] == "ABOVE"
            or (r["Prev_Close"] > 0 and r["LTP"] > r["Prev_Close"])
            or (r["30m_L"] > 0 and r["LTP"] > r["30m_L"] * 1.15)
        )

        if r["Type"] == "CE":
            ce_up = (r["5m_Status"] == "ABOVE" and r["15m_Status"] == "ABOVE" and r["30m_Status"] == "ABOVE")
            ce_gt_ph = (r["Prev_High"] > 0 and r["LTP"] > r["Prev_High"])
            pe_opp = pe_by_strike.get(k)
            pe_dn = bool(pe_opp and pe_opp["5m_Status"] == "BELOW" and pe_opp["15m_Status"] == "BELOW" and pe_opp["30m_Status"] == "BELOW")
            pe_lt_pl = bool(pe_opp and pe_opp["Prev_Low"] > 0 and pe_opp["LTP"] < pe_opp["Prev_Low"])

            if ce_up and ce_gt_ph and pe_dn and pe_lt_pl:
                r["Signal"] = "DOUBLE CONFIRM CE BUY (CE>ORB+PrevH & PE<ORB+PrevL)"
            elif ce_up and ce_gt_ph:
                r["Signal"] = "CE BUY (3-ORB + >Prev_H)"
            elif ce_up and pe_dn and pe_lt_pl:
                r["Signal"] = "CE BUY (3-ORB + PE<ORB+PrevL)"
            elif ce_up:
                r["Signal"] = "CE 3-ORB UP"
            elif r["5m_Status"] == "BELOW" and r["15m_Status"] == "BELOW" and r["30m_Status"] == "BELOW" and r["Prev_Low"] > 0 and r["LTP"] < r["Prev_Low"]:
                r["Signal"] = "CE BREAKDOWN (<3-ORB & <Prev_L)"

            if r.get("Failed_30m_Bull"):
                r["Failed_30m_Strike"] = f"{r['Instrument']} @ {r.get('Fail_Time', '-')}"
                r["Reversal_Role"] = f"TRAPPED CE (Failed 30m_H @ {r.get('Fail_Time', '-')})"
            elif any_pe_failed and rebound_ok and not r.get("Failed_30m_Bull"):
                r["Failed_30m_Strike"] = failed_pe_str
                r["Reversal_Role"] = "REVERSAL CE BUY (PE Failed 30m ORB)"

        
        elif r["Type"] == "PE":
            pe_up = (r["5m_Status"] == "ABOVE" and r["15m_Status"] == "ABOVE" and r["30m_Status"] == "ABOVE")
            pe_gt_ph = (r["Prev_High"] > 0 and r["LTP"] > r["Prev_High"])
            ce_opp = ce_by_strike.get(k)
            ce_dn = bool(ce_opp and ce_opp["5m_Status"] == "BELOW" and ce_opp["15m_Status"] == "BELOW" and ce_opp["30m_Status"] == "BELOW")
            ce_lt_pl = bool(ce_opp and ce_opp["Prev_Low"] > 0 and ce_opp["LTP"] < ce_opp["Prev_Low"])

            if pe_up and pe_gt_ph and ce_dn and ce_lt_pl:
                r["Signal"] = "DOUBLE CONFIRM PE BUY (PE>ORB+PrevH & CE<ORB+PrevL)"
            elif pe_up and pe_gt_ph:
                r["Signal"] = "PE BUY (3-ORB + >Prev_H)"
            elif pe_up and ce_dn and ce_lt_pl:
                r["Signal"] = "PE BUY (3-ORB + CE<ORB+PrevL)"
            elif pe_up:
                r["Signal"] = "PE 3-ORB UP"
            elif r["5m_Status"] == "BELOW" and r["15m_Status"] == "BELOW" and r["30m_Status"] == "BELOW" and r["Prev_Low"] > 0 and r["LTP"] < r["Prev_Low"]:
                r["Signal"] = "PE BREAKDOWN (<3-ORB & <Prev_L)"

            if r.get("Failed_30m_Bull"):
                r["Failed_30m_Strike"] = f"{r['Instrument']} @ {r.get('Fail_Time', '-')}"
                r["Reversal_Role"] = f"TRAPPED PE (Failed 30m_H @ {r.get('Fail_Time', '-')})"
            elif any_ce_failed and rebound_ok and not r.get("Failed_30m_Bull"):
                r["Failed_30m_Strike"] = failed_ce_str
                r["Reversal_Role"] = "REVERSAL PE BUY (CE Failed 30m ORB)"

        if r["Type"] in ["CE", "PE"] and min_vol_mult > 0 and r["Signal"] != "-":
            if r["Vol_Ratio_Num"] >= min_vol_mult:
                r["Signal"] = f"{r['Signal']} [VOL {r['Vol_Ratio']}]"

        is_bull_breakout = (r["30m_Status"] == "ABOVE" and r["30m_H"] > 0)
        is_rev_buy = ("REVERSAL" in r["Reversal_Role"] and r["30m_L"] > 0)

        if is_bull_breakout:
            entry_px = r["30m_H"]
            sl_px = r.get(sl_col_choice, 0.0)
            if sl_px <= 0 or sl_px >= entry_px:
                sl_px = r["15m_L"] if 0 < r["15m_L"] < entry_px else r["5m_L"]
            risk = max(entry_px - sl_px, 0.05)
            r["Entry"] = round(entry_px, 2)
            r["SL"] = round(sl_px, 2)
            r["Target"] = round(entry_px + (risk * rr_mult), 2)
        elif is_rev_buy:
            if r["15m_Status"] == "ABOVE" and r["15m_H"] > 0:
                entry_px = r["15m_H"]
                sl_px = r["15m_L"] if 0 < r["15m_L"] < entry_px else round(entry_px * 0.85, 2)
            elif r["Prev_Close"] > 0 and r["LTP"] > r["Prev_Close"]:
                entry_px = r["Prev_Close"]
                sl_px = round(entry_px * 0.85, 2)
            else:
                entry_px = round(r["30m_L"] * 1.15, 2)
                sl_px = round(r["30m_L"] * 0.90, 2)
            risk = max(entry_px - sl_px, 0.05)
            r["Entry"] = round(entry_px, 2)
            r["SL"] = round(sl_px, 2)
            r["Target"] = round(entry_px + (risk * rr_mult), 2)
        else:
            r["Entry"] = 0.0
            r["SL"] = 0.0
            r["Target"] = 0.0

    return rows

def fyers_exp_to_tv_yymmdd(exp_code, scan_date, is_bse=False):
    code = exp_code.upper().strip()
    yy = code[:2]
    m_rev = {"1": "01", "2": "02", "3": "03", "4": "04", "5": "05", "6": "06", "7": "07", "8": "08", "9": "09", "O": "10", "N": "11", "D": "12"}
    if len(code) == 5 and code[2] in m_rev and code[3:].isdigit():
        return f"{yy}{m_rev[code[2]]}{code[3:]}"
    try:
        target_wd = 3 if is_bse else 1
        m_num = dt.datetime.strptime(code[2:5], "%b").month
        yr_num = 2000 + int(yy)
        nxt_m = dt.date(yr_num + (1 if m_num == 12 else 0), 1 if m_num == 12 else m_num + 1, 1)
        last_day = nxt_m - dt.timedelta(days=1)
        while last_day.weekday() != target_wd:
            last_day -= dt.timedelta(days=1)
        return last_day.strftime("%y%m%d")
    except Exception:
        return scan_date.strftime("%y%m%d")

def build_tv_watchlist_and_pine(rows, scan_date):
    tv_spot_map = {
        "NIFTY": "NSE:NIFTY", "BANKNIFTY": "NSE:BANKNIFTY", "FINNIFTY": "NSE:FINNIFTY",
        "MIDCPNIFTY": "NSE:MIDCPNIFTY", "NIFTYNXT50": "NSE:NIFTYNXT50",
        "SENSEX": "BSE:SENSEX", "BANKEX": "BSE:BANKEX",
    }
    spot_tkrs, ce_tkrs, pe_tkrs, pine_entries = [], [], [], []

    for r in rows:
        sym = r["Symbol"]
        exch_pfx = "BSE" if sym in ["SENSEX", "BANKEX"] else "NSE"
        exp_fyers = r.get("Expiry", calc_fyers_expiry("Indices" if sym in tv_spot_map else "F&O Stocks", sym, scan_date))
        tv_dt = fyers_exp_to_tv_yymmdd(exp_fyers, scan_date, is_bse=(exch_pfx == "BSE"))
        st_int = int(r["Strike"])

        if r["Type"] == "SPOT":
            tv_sym = tv_spot_map.get(sym, f"{exch_pfx}:{sym}")
            if tv_sym not in spot_tkrs:
                spot_tkrs.append(tv_sym)
            key = f"{sym}_0_SPOT"
        elif r["Type"] == "CE":
            tv_opt_sym = {"SENSEX": "BSX", "BANKEX": "BKX"}.get(sym, sym)
            tv_sym = f"{exch_pfx}:{tv_opt_sym}{tv_dt}C{st_int}"
            if tv_sym not in ce_tkrs:
                ce_tkrs.append(tv_sym)
            key = f"{tv_opt_sym}_{st_int}_CE"
        elif r["Type"] == "PE":
            tv_opt_sym = {"SENSEX": "BSX", "BANKEX": "BKX"}.get(sym, sym)
            tv_sym = f"{exch_pfx}:{tv_opt_sym}{tv_dt}P{st_int}"
            if tv_sym not in pe_tkrs:
                pe_tkrs.append(tv_sym)
            key = f"{tv_opt_sym}_{st_int}_PE"

        sig_clean = r["Signal"].replace(":", "-").replace(",", ";")
        pine_entries.append(
            f"{key}:{r['Prev_Close']}:{r['5m_H']}:{r['5m_L']}:{r['15m_H']}:{r['15m_L']}:{r['30m_H']}:{r['30m_L']}:{sig_clean}"
        )

    wl_lines = []
    if spot_tkrs:
        wl_lines.extend(["###SPOT"] + spot_tkrs)
    if ce_tkrs:
        wl_lines.extend(["###CE_STRIKES"] + ce_tkrs)
    if pe_tkrs:
        wl_lines.extend(["###PE_STRIKES"] + pe_tkrs)

    return "\n".join(wl_lines), ",".join(pine_entries)
st.sidebar.header("1. Scan Mode & Instrument")
scan_date = st.sidebar.date_input("Trading Date", value=dt.date.today())
scan_mode = st.sidebar.radio(
    "Scan Scope",
    [
        "Single Index / Stock",
        "Custom Multi-Index (NIFTY + SENSEX + More)",
        "All 7 Indices (5 NSE + 2 BSE)",
    ],
)

cid_saved = st.session_state.get("orb_cid", "D2B1MP5NVR-100")
tok_saved = st.session_state.get("orb_tok", "")

if scan_mode == "Single Index / Stock":
    exch = st.sidebar.selectbox("Exchange", ["NSE", "BSE"])
    seg = st.sidebar.radio("Segment", ["Indices", "F&O Stocks"], horizontal=True)
    if seg == "Indices":
        idx_list = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"] if exch == "NSE" else ["SENSEX", "BANKEX"]
        sym = st.sidebar.selectbox("Select Index", idx_list)
    else:
        top_stocks = ["MARUTI", "DIXON", "ULTRACEMCO", "RELIANCE", "HDFCBANK", "Other (Type Manually)"]
        pick_s = st.sidebar.selectbox("Select F&O Stock", top_stocks)
        sym = st.sidebar.text_input("Stock Symbol", value="ICICIBANK").upper().strip() if pick_s == "Other (Type Manually)" else pick_s

    prev_info = get_prev_day_close(cid_saved, tok_saved, exch, sym, scan_date)
    if prev_info:
        st.sidebar.info(f"**{sym} Prev Close ({prev_info[1]}):** `{prev_info[0]:,.2f}`")

    default_cs = int(round(prev_info[0] / 100) * 100) if prev_info else 25700
    base_strike = int(st.sidebar.number_input("Center Strike", value=default_cs, step=5))
    step = int(st.sidebar.number_input("Strike Step", value=100, step=5))
    num_strikes = int(st.sidebar.slider("Strikes Each Side (±)", min_value=1, max_value=8, value=4))

elif scan_mode == "Custom Multi-Index (NIFTY + SENSEX + More)":
    all_idx_names = [cfg[1] for cfg in ALL_INDICES_CFG]
    selected_indices = st.sidebar.multiselect(
        "Select Indices to Scan Together",
        options=all_idx_names,
        default=["NIFTY", "SENSEX", "BANKNIFTY"],
    )
    custom_idx_params = {}
    for i_exch, i_sym, i_def_step in ALL_INDICES_CFG:
        if i_sym in selected_indices:
            with st.sidebar.expander(f"{i_sym} ({i_exch}) Settings", expanded=True):
                p_info = get_prev_day_close(cid_saved, tok_saved, i_exch, i_sym, scan_date)
                if p_info:
                    st.info(f"**{i_sym} Prev Close ({p_info[1]}):** `{p_info[0]:,.2f}`")
                    def_strike = int(round(p_info[0] / i_def_step) * i_def_step)
                else:
                    def_strike = 25900 if i_sym == "NIFTY" else (85000 if i_sym == "SENSEX" else 53000)

                c_strike = int(st.number_input("Center Strike", value=def_strike, step=5, key=f"cs_{i_sym}"))
                c_step = int(st.number_input("Strike Step", value=i_def_step, step=5, key=f"st_{i_sym}"))
                c_num = int(st.slider("Strikes Each Side (±)", min_value=1, max_value=8, value=4, key=f"ns_{i_sym}"))
                c_exp = st.text_input("Fyers Expiry Code", value=calc_fyers_expiry("Indices", i_sym, scan_date), key=f"ex_{i_sym}").upper().strip()
                custom_idx_params[i_sym] = {
                    "exch": i_exch,
                    "center_strike": c_strike,
                    "step": c_step,
                    "num_strikes": c_num,
                    "exp_code": c_exp,
                }
else:
    selected_indices = [cfg[1] for cfg in ALL_INDICES_CFG]
    num_strikes = int(st.sidebar.slider("ATM Strikes Each Side (±)", min_value=1, max_value=5, value=3))

st.sidebar.divider()
st.sidebar.header("2. Fyers Live Connection")
cid = st.sidebar.text_input("Fyers App ID", value=cid_saved)
st.session_state["orb_cid"] = cid

with st.sidebar.expander("Generate Fyers Token", expanded=not bool(tok_saved)):
    sec_key = st.text_input("Secret ID", type="password")
    redir_uri = st.text_input("Redirect URI", value="https://127.0.0.1")
    if FYERS_OK and cid and sec_key:
        sess = fyersModel.SessionModel(client_id=cid, secret_key=sec_key, redirect_uri=redir_uri, response_type="code", grant_type="authorization_code")
        st.markdown(f"1. [Login to Fyers]({sess.generate_authcode()})")
    redir_url = st.text_input("2. Paste Redirected URL:")
    if st.button("Apply Token"):
        ac = first_item(parse_qs(urlparse(redir_url.strip()).query).get("auth_code"), "")
        if ac:
            sess = fyersModel.SessionModel(client_id=cid, secret_key=sec_key, redirect_uri=redir_uri, response_type="code", grant_type="authorization_code")
            sess.set_token(ac)
            resp = sess.generate_token()
            if "access_token" in resp:
                st.session_state["orb_tok"] = resp["access_token"]
                st.rerun()
            else:
                st.error(str(resp))

tok = st.sidebar.text_input("Active Access Token", value=st.session_state.get("orb_tok", ""), type="password")
if tok:
    st.session_state["orb_tok"] = tok

if scan_mode == "Single Index / Stock":
    exp_code = st.sidebar.text_input("Fyers Expiry Code", value=calc_fyers_expiry(seg, sym, scan_date)).upper().strip()

st.sidebar.divider()
st.sidebar.header("3. Trade Levels & Volume Rules")
sl_level_opt = st.sidebar.selectbox(
    "Stop-Loss (SL) Reference Level",
    ["5m_L (Tight SL)", "15m_L (Balanced SL)", "30m_L (Wide SL)"],
    index=1,
)
sl_col_map = {"5m_L (Tight SL)": "5m_L", "15m_L (Balanced SL)": "15m_L", "30m_L (Wide SL)": "30m_L"}
sl_col_choice = sl_col_map[sl_level_opt]

rr_opt = st.sidebar.selectbox(
    "Target Risk:Reward Ratio",
    ["1 : 1.5", "1 : 2.0", "1 : 3.0"],
    index=1,
)
rr_map = {"1 : 1.5": 1.5, "1 : 2.0": 2.0, "1 : 3.0": 3.0}
rr_mult = rr_map[rr_opt]

vol_opt = st.sidebar.selectbox(
    "Minimum Volume Spike Filter",
    ["All Volume (No Filter)", "1.5x Avg Volume", "2.0x Avg Volume", "2.5x Avg Volume"],
    index=1,
)
vol_map = {"All Volume (No Filter)": 0.0, "1.5x Avg Volume": 1.5, "2.0x Avg Volume": 2.0, "2.5x Avg Volume": 2.5}
min_vol_mult = vol_map[vol_opt]

st.sidebar.divider()
st.sidebar.header("4. Filters, Alerts & Auto-Refresh")
buy_filter = st.sidebar.selectbox(
    "Summary Filter",
    [
        "All Breakouts (Spot + CE + PE)",
        "Option Buying Only (CE ABOVE & PE ABOVE)",
        "Directional Pair (CE ABOVE / PE BELOW)",
    ],
)
active_only = st.sidebar.toggle("Active Breakouts / Signals Only", value=False)
table_layout = st.sidebar.radio("Detailed Table Layout", ["Grouped: Spot → CE → PE (Strike-Wise)", "Single Combined Table"])
color_hl = st.sidebar.toggle("Highlight High/Target (Green) & Low/SL (Red)", value=True)
auto_ref = st.sidebar.toggle("Enable Live Auto-Refresh", value=False)
pause_closed = st.sidebar.toggle("Auto-Pause Refresh Outside 09:15–15:30 IST", value=True)
ref_sec = st.sidebar.selectbox("Refresh Interval (Seconds)", [30, 60, 120], index=1)

if scan_mode == "Single Index / Stock":
    btn_label = "Scan Live ORB Now"
elif scan_mode == "Custom Multi-Index (NIFTY + SENSEX + More)":
    btn_label = f"Scan {len(selected_indices)} Selected Indices Now"
else:
    btn_label = "Scan All 7 Indices Now"

if st.sidebar.button(btn_label, type="primary"):
    st.session_state["orb_active"] = True
def filter_summary_df(df):
    if buy_filter == "Option Buying Only (CE ABOVE & PE ABOVE)":
        return df[df["Type"].isin(["CE", "PE"])].copy()
    return df

def render_wrapped_orb_cards(df, title_label, strike_label):
    f_df = filter_summary_df(df)
    c5, c15, c30 = st.columns(3)
    for col_box, tf_name, st_col in [(c5, "5 min ORB", "5m_Status"), (c15, "15 min ORB", "15m_Status"), (c30, "30 min ORB", "30m_Status")]:
        with col_box:
            st.markdown(f"#### {tf_name}")
            st.caption(f"Index/Stock: **{title_label}** | Center Strike: **{strike_label}**")
            if buy_filter == "Option Buying Only (CE ABOVE & PE ABOVE)":
                ce_up = f_df[(f_df["Type"] == "CE") & (f_df[st_col] == "ABOVE")]["Instrument"].tolist()
                pe_up = f_df[(f_df["Type"] == "PE") & (f_df[st_col] == "ABOVE")]["Instrument"].tolist()
                st.success(f"**CE Buy (ABOVE):** {', '.join(ce_up) if ce_up else 'None'}")
                st.info(f"**PE Buy (ABOVE):** {', '.join(pe_up) if pe_up else 'None'}")
            elif buy_filter == "Directional Pair (CE ABOVE / PE BELOW)":
                bull_list = f_df[((f_df["Type"].isin(["SPOT", "CE"])) & (f_df[st_col] == "ABOVE"))]["Instrument"].tolist()
                bear_list = f_df[(f_df["Type"] == "PE") & (f_df[st_col] == "BELOW")]["Instrument"].tolist()
                st.success(f"**Bullish (Spot/CE ABOVE):** {', '.join(bull_list) if bull_list else 'None'}")
                st.error(f"**Bearish (PE BELOW):** {', '.join(bear_list) if bear_list else 'None'}")
            else:
                abv = f_df[f_df[st_col] == "ABOVE"]["Instrument"].tolist()
                blw = f_df[f_df[st_col] == "BELOW"]["Instrument"].tolist()
                st.success(f"**Broken ABOVE:** {', '.join(abv) if abv else 'None'}")
                st.error(f"**Broken BELOW:** {', '.join(blw) if blw else 'None'}")

def style_orb_table(sub_df, cols):
    view_df = sub_df[cols].copy()
    if not color_hl:
        return view_df
    num_cols = [c for c in ["Prev_High", "Prev_Low", "Prev_Close", "LTP", "Entry", "SL", "Target", "5m_H", "5m_L", "15m_H", "15m_L", "30m_H", "30m_L"] if c in view_df.columns]
    hi_cols = [c for c in ["Prev_High", "Target", "5m_H", "15m_H", "30m_H"] if c in view_df.columns]
    lo_cols = [c for c in ["Prev_Low", "SL", "5m_L", "15m_L", "30m_L"] if c in view_df.columns]
    styler = view_df.style.format({c: lambda v: "-" if v == 0 else f"{v:.2f}" for c in num_cols})
    if hi_cols:
        styler = styler.set_properties(subset=hi_cols, **{"color": "#2ecc71", "font-weight": "bold"})
    if lo_cols:
        styler = styler.set_properties(subset=lo_cols, **{"color": "#ff4b4b", "font-weight": "bold"})
    return styler

def render_detailed_tables(df, cols_show):
    work_df = df.copy()
    if active_only:
        work_df = work_df[
            (work_df["Signal"] != "-")
            | (work_df["5m_Status"] == "ABOVE")
            | (work_df["15m_Status"] == "ABOVE")
            | (work_df["30m_Status"] == "ABOVE")
        ]
    if work_df.empty:
        st.info("No active breakouts yet (toggle off **Active Breakouts / Signals Only** in the sidebar to see all strikes).")
        return

    if table_layout == "Grouped: Spot → CE → PE (Strike-Wise)":
        sp_df = work_df[work_df["Type"] == "SPOT"]
        ce_df = work_df[work_df["Type"] == "CE"].sort_values(["Symbol", "Strike"])
        pe_df = work_df[work_df["Type"] == "PE"].sort_values(["Symbol", "Strike"])
        if not sp_df.empty:
            st.markdown("#### 1. Spot ORB Levels")
            st.dataframe(style_orb_table(sp_df, cols_show), use_container_width=True, hide_index=True)
        if not ce_df.empty:
            st.markdown("#### 2. Call (CE) Strikes — Strike-Wise ORB Levels")
            st.dataframe(style_orb_table(ce_df, cols_show), use_container_width=True, hide_index=True)
        if not pe_df.empty:
            st.markdown("#### 3. Put (PE) Strikes — Strike-Wise ORB Levels")
            st.dataframe(style_orb_table(pe_df, cols_show), use_container_width=True, hide_index=True)
    else:
        st.dataframe(style_orb_table(work_df, cols_show), use_container_width=True, hide_index=True)

cols_detail = [
    "Instrument", "Prev_High", "Prev_Low", "Prev_Close", "Time", "LTP",
    "Vol_Ratio", "Signal", "Entry", "SL", "Target",
    "5m_Status", "5m_Cross", "5m_H", "5m_L",
    "15m_Status", "15m_Cross", "15m_H", "15m_L",
    "30m_Status", "30m_Cross", "30m_H", "30m_L",
]

if st.session_state.get("orb_active") or auto_ref:
    if not FYERS_OK or not cid or not tok:
        st.error("Please apply your Fyers Access Token first.")
    else:
        fyers = fyersModel.FyersModel(client_id=cid, token=tok, is_async=False, log_path="")
        ist_dt = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
        ist_now = ist_dt.strftime("%H:%M:%S IST")
        is_market_open = (ist_dt.weekday() < 5) and (dt.time(9, 15) <= ist_dt.time() <= dt.time(15, 30))

        if auto_ref and pause_closed and not is_market_open:
            st.info(f"Market Closed ({ist_now}) — Auto-Refresh Paused automatically (09:15–15:30 IST). Showing latest session levels.")

        if scan_mode == "Single Index / Stock":
            with st.spinner(f"Scanning {sym} Spot + Options ({ist_now})..."):
                raw_rows = scan_single_instrument(fyers, exch, sym, exp_code, scan_date, base_strike, step, num_strikes)
                rows = apply_paired_option_signals_and_levels(raw_rows, sl_col_choice, rr_mult, min_vol_mult)
            if not rows:
                try:
                    test_out = analyze_orb_5m(fyers, get_spot_ticker(exch, sym), scan_date)
                    st.warning(f"analyze_orb_5m returned: `{test_out}` | raw_rows len: `{len(raw_rows)}`")
                except Exception as err:
                    st.error(f"Exact Error: `{type(err).__name__}: {err}`")
            else:
                res_df = pd.DataFrame(rows)
                st.caption(f"Last Updated: **{ist_now}** | Latest Candle: **{res_df['Time'].iloc[0]}** | SL: **{sl_col_choice}** | R:R: **{rr_opt}** | Vol Filter: **{vol_opt}**")
                st.subheader(f"ORB Breakout Summary — {sym} (Center Strike: {base_strike})")
                render_wrapped_orb_cards(res_df, sym, base_strike)

                all3_df = res_df[res_df["Signal"] != "-"].copy()
                if not all3_df.empty:
                    all3_df["LogEntry"] = all3_df.apply(
                        lambda r: f"[{str(r['30m_Cross']).replace('↑ ', '').replace('↓ ', '')} IST] {r['Instrument']} → {r['Signal']} | Entry:{r['Entry']} SL:{r['SL']} Tgt:{r['Target']}",
                        axis=1,
                    )
                    curr_set = set(all3_df["LogEntry"].tolist())
                else:
                    curr_set = set()
                prev_set = st.session_state.get("prev_all3", set())
                new_hits = curr_set - prev_set

                if "alert_log" not in st.session_state:
                    st.session_state["alert_log"] = []

                if new_hits:
                    st.toast(f"NEW BREAKOUT: {', '.join(sorted(new_hits))}", icon="🚨")
                    for entry in sorted(new_hits):
                        if entry not in st.session_state["alert_log"]:
                            st.session_state["alert_log"].insert(0, entry)

                st.session_state["prev_all3"] = curr_set

                if not all3_df.empty:
                    st.warning(f"**ACTIVE 3-ORB SIGNALS:** {len(curr_set)} instruments triggered (see timestamped log below)")

                if st.session_state["alert_log"]:
                    with st.expander(f"Live Breakout Alert Log ({len(st.session_state['alert_log'])} alerts recorded)", expanded=True):
                        if st.button("Clear Alert Log"):
                            st.session_state["alert_log"] = []
                            st.session_state["prev_all3"] = set()
                            st.rerun()
                        st.code("\n".join(st.session_state["alert_log"][:25]), language="text")

                st.divider()
                st.subheader("Detailed Spot & Option ORB Levels")
                render_detailed_tables(res_df, cols_detail)
                st.divider()
                st.subheader(f"TradingView Watchlist & ORB Pine Export ({scan_date})")
                wl_txt, orb_pine = build_tv_watchlist_and_pine(rows, scan_date)
                st.caption("Copy this string into the 'ORB Live Levels & Signals' Pine Script indicator on TradingView:")
                st.code(orb_pine, language="text")
                st.download_button(
                    f"Download TV_Options_Watchlist_{scan_date}.txt",
                    data=wl_txt,
                    file_name=f"TV_Options_Watchlist_{scan_date}.txt",
                    mime="text/plain",
                    type="primary",
                )
        else:
            target_cfgs = [cfg for cfg in ALL_INDICES_CFG if cfg[1] in selected_indices]
            if not target_cfgs:
                st.warning("Please select at least one index in the sidebar.")
            else:
                all_rows, matrix_rows = [], []
                with st.spinner(f"Scanning {', '.join(selected_indices)} at {ist_now}..."):
                    for i_exch, i_sym, i_def_step in target_cfgs:
                        sp_chk = analyze_orb_5m(fyers, get_spot_ticker(i_exch, i_sym), scan_date)
                        if not sp_chk:
                            continue

                        if scan_mode == "Custom Multi-Index (NIFTY + SENSEX + More)":
                            p = custom_idx_params[i_sym]
                            atm_k = p["center_strike"]
                            i_step = p["step"]
                            i_num = p["num_strikes"]
                            i_exp = p["exp_code"]
                        else:
                            i_step = i_def_step
                            atm_k = int(round(sp_chk["LTP"] / i_step) * i_step)
                            i_num = num_strikes
                            i_exp = calc_fyers_expiry("Indices", i_sym, scan_date)

                        raw_i_rows = scan_single_instrument(fyers, i_exch, i_sym, i_exp, scan_date, atm_k, i_step, i_num)
                        i_rows = apply_paired_option_signals_and_levels(raw_i_rows, sl_col_choice, rr_mult, min_vol_mult)
                        if not i_rows:
                            continue
                        all_rows.extend(i_rows)
                        idf = filter_summary_df(pd.DataFrame(i_rows))
                        matrix_rows.append({
                            "Exchange": i_exch,
                            "Index": i_sym,
                            "Center Strike": atm_k,
                            "Spot LTP": sp_chk["LTP"],
                            "5m ABOVE": ", ".join(idf[idf["5m_Status"] == "ABOVE"]["Instrument"].tolist()) or "-",
                            "15m ABOVE": ", ".join(idf[idf["15m_Status"] == "ABOVE"]["Instrument"].tolist()) or "-",
                            "30m ABOVE": ", ".join(idf[idf["30m_Status"] == "ABOVE"]["Instrument"].tolist()) or "-",
                            "All 3 ORB Signal": ", ".join(idf[idf["Signal"] != "-"]["Instrument"].tolist()) or "-",
                        })

                if not matrix_rows:
                    test_resp = fyers.history(data={
                        "symbol": "NSE:NIFTY50-INDEX", "resolution": "5", "date_format": "1",
                        "range_from": scan_date.strftime("%Y-%m-%d"), "range_to": scan_date.strftime("%Y-%m-%d"), "cont_flag": "1"
                    })
                    st.warning(f"No intraday 5-min index data available yet. Fyers API status: `{test_resp.get('message', test_resp)}` | Date: `{scan_date}`")
                else:
                    st.caption(f"Multi-Index Live Scan Updated: **{ist_now}** | SL: **{sl_col_choice}** | R:R: **{rr_opt}** | Vol Filter: **{vol_opt}**")
                    full_df = pd.DataFrame(all_rows)

                    all3_multi = full_df[full_df["Signal"] != "-"].copy()
                    if not all3_multi.empty:
                        all3_multi["LogEntry"] = all3_multi.apply(
                            lambda r: f"[{str(r['30m_Cross']).replace('↑ ', '').replace('↓ ', '')} IST] {r['Symbol']} {r['Instrument']} → {r['Signal']} | Entry:{r['Entry']} SL:{r['SL']} Tgt:{r['Target']}",
                            axis=1,
                        )
                        curr_set_m = set(all3_multi["LogEntry"].tolist())
                    else:
                        curr_set_m = set()

                    prev_set_m = st.session_state.get("prev_all3_multi", set())
                    new_hits_m = curr_set_m - prev_set_m

                    if "alert_log_multi" not in st.session_state:
                        st.session_state["alert_log_multi"] = []

                    if new_hits_m:
                        st.toast(f"NEW INDEX BREAKOUT: {', '.join(sorted(new_hits_m))}", icon="🚨")
                        for entry in sorted(new_hits_m):
                            if entry not in st.session_state["alert_log_multi"]:
                                st.session_state["alert_log_multi"].insert(0, entry)

                    st.session_state["prev_all3_multi"] = curr_set_m

                    ordered_m_rows = sorted(
                        matrix_rows,
                        key=lambda x: selected_indices.index(x["Index"]) if x["Index"] in selected_indices else 99,
                    )

                    tab_labels = (
                        [f"{r['Index']} ({r['Exchange']})" for r in ordered_m_rows]
                        + ["All Indices (Master View)", "Failed ORB Reversals"]
                    )
                    tabs = st.tabs(tab_labels)

                    for tab_obj, m_row in zip(tabs[:-1], ordered_m_rows):
                        with tab_obj:
                            idx_name = m_row["Index"]
                            idx_df = full_df[full_df["Symbol"] == idx_name].copy()
                            idx_rows = [r for r in all_rows if r["Symbol"] == idx_name]

                            st.subheader(
                                f"{idx_name} ({m_row['Exchange']}) — Spot: {m_row['Spot LTP']:,.2f} | Center Strike: {m_row['Center Strike']}"
                            )
                            render_wrapped_orb_cards(idx_df, idx_name, m_row["Center Strike"])

                            idx_all3 = idx_df[idx_df["Signal"] != "-"]
                            if not idx_all3.empty:
                                st.warning(f"**ACTIVE 3-ORB SIGNALS ({idx_name}):** {len(idx_all3)} instruments triggered (see timestamped log below)")

                            idx_logs = [entry for entry in st.session_state["alert_log_multi"] if f"] {idx_name} " in entry]
                            if idx_logs:
                                with st.expander(f"Live {idx_name} Breakout Alert Log ({len(idx_logs)} alerts recorded)", expanded=True):
                                    if st.button(f"Clear {idx_name} Alert Log", key=f"clr_log_{idx_name}"):
                                        st.session_state["alert_log_multi"] = [
                                            e for e in st.session_state["alert_log_multi"] if f"] {idx_name} " not in e
                                        ]
                                        st.session_state["prev_all3_multi"] = {
                                            e for e in st.session_state["prev_all3_multi"] if f"] {idx_name} " not in e
                                        }
                                        st.rerun()
                                    st.code("\n".join(idx_logs[:25]), language="text")

                            st.divider()
                            st.subheader(f"Detailed {idx_name} Spot & Option ORB Levels")
                            render_detailed_tables(idx_df, cols_detail)

                            st.divider()
                            wl_idx, pine_idx = build_tv_watchlist_and_pine(idx_rows, scan_date)
                            st.caption(f"TradingView Pine String ({idx_name}):")
                            st.code(pine_idx, language="text")
                            st.download_button(
                                f"Download TV_{idx_name}_Watchlist_{scan_date}.txt",
                                data=wl_idx,
                                file_name=f"TV_{idx_name}_Watchlist_{scan_date}.txt",
                                mime="text/plain",
                                key=f"dl_tv_{idx_name}",
                            )

                    with tabs[-2]:
                        st.subheader(f"Master ORB Breakout Matrix ({' + '.join([r['Index'] for r in ordered_m_rows])})")
                        st.dataframe(pd.DataFrame(ordered_m_rows), use_container_width=True, hide_index=True)

                        if st.session_state["alert_log_multi"]:
                            with st.expander(f"Live Multi-Index Breakout Alert Log ({len(st.session_state['alert_log_multi'])} alerts recorded)", expanded=True):
                                if st.button("Clear All Multi-Index Alert Logs", key="clr_log_all_multi"):
                                    st.session_state["alert_log_multi"] = []
                                    st.session_state["prev_all3_multi"] = set()
                                    st.rerun()
                                st.code("\n".join(st.session_state["alert_log_multi"][:30]), language="text")

                        st.divider()
                        st.subheader("All Selected Indices — Combined Strike-Wise Levels")
                        render_detailed_tables(full_df, ["Symbol"] + cols_detail)

                        st.divider()
                        wl_txt_all, orb_pine_all = build_tv_watchlist_and_pine(all_rows, scan_date)
                        st.caption("Combined TradingView Pine String (All Selected Indices):")
                        st.code(orb_pine_all, language="text")
                        st.download_button(
                            f"Download TV_MultiIndex_Watchlist_{scan_date}.txt",
                            data=wl_txt_all,
                            file_name=f"TV_MultiIndex_Watchlist_{scan_date}.txt",
                            mime="text/plain",
                            type="primary",
                            key="dl_tv_all_multi",
                        )
                    with tabs[-1]:
                        st.subheader("Failed 30m ORB Traps & Opposite-Side Squeeze Reversals")
                        st.caption("Tracks strikes that broke above 30m_H and failed back below it, paired with opposite-side strikes bouncing above 5m/15m ORB.")

                        rev_cols = ["Symbol", "Instrument",  "Failed_30m_Strike", "Reversal_Role", "LTP", "Vol_Ratio", "Entry", "SL", "Target", "5m_Status", "15m_Status", "30m_H", "30m_L"]
                        trapped_df = full_df[full_df["Reversal_Role"].str.startswith("TRAPPED")].copy()
                        squeeze_df = full_df[full_df["Reversal_Role"].str.startswith("REVERSAL")].copy()

                        st.markdown("#### 1. Opposite-Side Squeeze Reversal Candidates (Buy Side)")
                        if squeeze_df.empty:
                            st.info("No opposite-side bounce setups triggered right now.")
                        else:
                            st.dataframe(style_orb_table(squeeze_df, rev_cols), use_container_width=True, hide_index=True)

                        st.divider()
                        st.markdown("#### 2. Trapped Strikes (Broke Above 30m_H Then Failed Below)")
                        if trapped_df.empty:
                            st.info("No failed 30m ORB bull traps detected right now.")
                        else:
                            st.dataframe(style_orb_table(trapped_df, rev_cols), use_container_width=True, hide_index=True)

        if auto_ref and (is_market_open or not pause_closed):
            time.sleep(ref_sec)
            st.rerun()
else:
    st.info("Choose **Single Index / Stock**, **Custom Multi-Index (NIFTY + SENSEX + More)**, or **All 7 Indices** in the sidebar, apply your Fyers Token, and click **Scan**.")
