import io
import requests
import time
import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="NSE/BSE Indices & All-F&O EOD Option Scanner", layout="wide")

# ==========================================
# 1. FYERS BROKER SETTINGS SIDEBAR
# ==========================================
with st.sidebar:
    st.markdown("### 🔌 Fyers Broker Settings")
    app_id = st.text_input("Fyers App ID (Client ID)", value="")

    with st.expander("🔑 Generate Today's Fyers Access Token", expanded=True):
        secret_id = st.text_input("Fyers Secret ID", type="password")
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
            st.markdown(f"**1.** [Click here to Login to Fyers]({auth_url})")
        else:
            st.markdown("**1.** Enter App ID & Redirect URI to generate login link")

        redirected_input = st.text_input("2. Paste full redirected URL here:")
        if st.button("Generate Access Token"):
            try:
                auth_code = redirected_input.split("auth_code=")[1].split("&")[0] if "auth_code=" in redirected_input else redirected_input.strip()
                session.set_token(auth_code)
                response = session.generate_token()
                if "access_token" in response:
                    st.session_state["fyers_access_token"] = response["access_token"]
                    st.success("Access Token Generated!")
                else:
                    st.error(f"Token Error: {response}")
            except Exception as e:
                st.error(f"Failed to parse auth code: {e}")

    direct_token = st.text_input("Or Paste Access Token Directly", type="password")
    access_token = direct_token if direct_token else st.session_state.get("fyers_access_token", "")

# ==========================================
# 2. UNIFIED INDEX & ALL-F&O MASTER LOADER WITH WEEKLY/MONTHLY AUTO-SHIFT
# ==========================================
INDEX_SPOT_MAP = {
    "NIFTY":      "NSE:NIFTY50-INDEX",
    "BANKNIFTY":  "NSE:NIFTYBANK-INDEX",
    "FINNIFTY":   "NSE:FINNIFTY-INDEX",
    "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX",
    "SENSEX":     "BSE:SENSEX-INDEX",
}

WEEKLY_EXPIRY_WEEKDAY = {
    "NIFTY":  1,  # Tuesday
    "SENSEX": 3,  # Thursday
}

MULTI_STRIKE_INDICES = {"NIFTY", "BANKNIFTY", "SENSEX"}

@st.cache_data(ttl=1800)
def load_unified_masters(stock_rollover_days: int = 3):
    """
    Loads NSE_FO.csv and BSE_FO.csv from Fyers.
    - NIFTY: Weekly Tuesday expiry (auto-shifts to next Tuesday after 15:30 IST on expiry day)
    - SENSEX: Weekly Thursday expiry (auto-shifts to next Thursday after 15:30 IST on expiry day)
    - Monthly Indices (BANKNIFTY, FINNIFTY, MIDCPNIFTY) & F&O Stocks: Auto-rollover in final `stock_rollover_days`
    """
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    base_cdn = "".join(["https://", "public.", "fyers.in", "/sym_details/"])
    nse_url = base_cdn + "NSE_FO.csv"
    bse_url = base_cdn + "BSE_FO.csv"

    nse_res = requests.get(nse_url, headers=headers, timeout=15)
    bse_res = requests.get(bse_url, headers=headers, timeout=15)
    nse_res.raise_for_status()
    bse_res.raise_for_status()

    if "<html" in nse_res.text[:200].lower() or "<html" in bse_res.text[:200].lower():
        raise ValueError("Received HTML instead of CSV—verify public.fyers.in URLs.")

    nse_df = pd.read_csv(io.StringIO(nse_res.text), header=None)
    bse_df = pd.read_csv(io.StringIO(bse_res.text), header=None)
    raw_df = pd.concat([nse_df, bse_df], ignore_index=True)

    opt_df = raw_df[raw_df[16].isin(["CE", "PE"])].copy()
    opt_df[8] = pd.to_numeric(opt_df[8], errors="coerce")
    opt_df[15] = pd.to_numeric(opt_df[15], errors="coerce")
    opt_df = opt_df.dropna(subset=[8, 15])

    ist_now = datetime.utcnow() + timedelta(hours=5, minutes=30)
    today_date = ist_now.date()
    after_market_close = (ist_now.hour > 15) or (ist_now.hour == 15 and ist_now.minute >= 30)

    opt_df["expiry_date"] = pd.to_datetime(opt_df[8], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.date
    opt_df["dte"] = (opt_df["expiry_date"] - today_date).apply(lambda d: d.days)

    min_dte = 1 if after_market_close else 0
    opt_df = opt_df[opt_df["dte"] >= min_dte].copy()

    idx_raw = opt_df[opt_df[13].isin(INDEX_SPOT_MAP.keys())].copy()
    stk_raw = opt_df[~opt_df[13].isin(INDEX_SPOT_MAP.keys())].copy()

    idx_frames = []
    for idx_sym, grp in idx_raw.groupby(13):
        if idx_sym in WEEKLY_EXPIRY_WEEKDAY:
            target_wd = WEEKLY_EXPIRY_WEEKDAY[idx_sym]
            wd_matches = grp[grp["expiry_date"].apply(lambda d: d.weekday() == target_wd)]
            chosen_pool = wd_matches if not wd_matches.empty else grp
            nearest_exp = chosen_pool["expiry_date"].min()
            idx_frames.append(chosen_pool[chosen_pool["expiry_date"] == nearest_exp])
        else:
            valid_m = grp[grp["dte"] > stock_rollover_days]
            pool_m = valid_m if not valid_m.empty else grp
            nearest_exp = pool_m["expiry_date"].min()
            idx_frames.append(pool_m[pool_m["expiry_date"] == nearest_exp])

    index_master = pd.concat(idx_frames, ignore_index=True) if idx_frames else pd.DataFrame()

    valid_stk = stk_raw[stk_raw["dte"] > stock_rollover_days].copy()
    if valid_stk.empty:
        valid_stk = stk_raw.copy()
    stk_target = valid_stk.groupby(13)["expiry_date"].min().reset_index()
    stock_master = valid_stk.merge(stk_target, on=[13, "expiry_date"], how="inner")

    active_indices = sorted(index_master[13].unique().tolist()) if not index_master.empty else []
    active_stocks = sorted(stock_master[13].unique().tolist()) if not stock_master.empty else []

    return active_indices, index_master, active_stocks, stock_master

# ==========================================
# 3. MULTI-STRIKE MATCHER, RETRY FETCHER & TREND EVALUATOR
# ==========================================
def get_strike_bundles(master_df: pd.DataFrame, underlying: str, reference_price: float, strike_span: int = 0):
    sub = master_df[master_df[13] == underlying]
    if sub.empty:
        return []

    strikes = np.sort(sub[15].unique())
    atm_idx = int(np.argmin(np.abs(strikes - reference_price)))

    bundles = []
    for offset in range(-strike_span, strike_span + 1):
        idx = atm_idx + offset
        if 0 <= idx < len(strikes):
            k = strikes[idx]
            ce_rows = sub[(sub[15] == k) & (sub[16] == "CE")]
            pe_rows = sub[(sub[15] == k) & (sub[16] == "PE")]
            if not ce_rows.empty and not pe_rows.empty:
                disp_k = int(k) if k == int(k) else k
                label = "ATM" if offset == 0 else (f"ATM+{offset}" if offset > 0 else f"ATM{offset}")
                bundles.append((label, disp_k, ce_rows.iloc[0][9], pe_rows.iloc[0][9]))
    return bundles

def fetch_prev_and_today_ohlc(fyers, fyers_symbol: str, retries: int = 3):
    """Fetches daily OHLC candles with automatic retry on Fyers rate limits."""
    today = datetime.now()
    range_from = (today - timedelta(days=10)).strftime("%Y-%m-%d")
    range_to = (today + timedelta(days=1)).strftime("%Y-%m-%d")

    payload = {
        "symbol": fyers_symbol,
        "resolution": "D",
        "date_format": "1",
        "range_from": range_from,
        "range_to": range_to,
        "cont_flag": "1"
    }
    for attempt in range(retries):
        try:
            res = fyers.history(data=payload)
            if res.get("s") == "ok" and len(res.get("candles", [])) >= 2:
                candles = res["candles"]
                prev_day = candles[-2]
                curr_day = candles[-1]
                prev_dt = datetime.fromtimestamp(prev_day[0]).strftime("%d-%b-%Y")
                curr_dt = datetime.fromtimestamp(curr_day[0]).strftime("%d-%b-%Y")
                return {
                    "prev_date": prev_dt,
                    "curr_date": curr_dt,
                    "pdh": float(prev_day[2]),
                    "pdl": float(prev_day[3]),
                    "pdc": float(prev_day[4]),
                    "open": float(curr_day[1]),
                    "high": float(curr_day[2]),
                    "low": float(curr_day[3]),
                    "ltp": float(curr_day[4]),
                }
            time.sleep(0.25 * (attempt + 1))
        except Exception:
            time.sleep(0.25 * (attempt + 1))
    return None

def evaluate_option_buying_setup(
    symbol: str,
    strike_tier: str,
    strike_val,
    spot: dict,
    ce_sym: str,
    ce: dict,
    pe_sym: str,
    pe: dict,
    min_spot_dist_pct: float,
    min_opt_range_pts: float,
    min_opp_decay_pts: float,
    min_opt_ltp: float = 20.0
):
    spot_bull_pts = round(spot["pdh"] - spot["pdc"], 2)
    spot_bull_pct = round((spot_bull_pts / spot["pdc"]) * 100, 2)

    spot_bear_pts = round(spot["pdc"] - spot["pdl"], 2)
    spot_bear_pct = round((spot_bear_pts / spot["pdc"]) * 100, 2)

    ce_range_pts  = round(ce["pdh"] - ce["pdl"], 2)
    pe_range_pts  = round(pe["pdh"] - pe["pdl"], 2)

    ce_decay_pts  = round(ce["pdc"] - ce["pdl"], 2)
    pe_decay_pts  = round(pe["pdc"] - pe["pdl"], 2)

    # --- 1. BULLISH TREND SETUP -> BUY CE ---
    spot_bull_open = (spot["open"] > spot["pdl"]) and (spot["open"] >= spot["pdc"]) and (spot["open"] <= spot["pdh"] * 1.015)
    spot_bull_hold = spot["ltp"] > spot["pdh"]

    ce_bull_open   = (ce["open"] > ce["pdl"]) and (ce["open"] >= ce["pdc"])
    ce_bull_hold   = (ce["ltp"] > ce["pdh"]) and (ce["ltp"] >= min_opt_ltp)

    pe_bull_open   = (pe["open"] < pe["pdh"]) and (pe["open"] <= pe["pdc"])
    pe_bull_hold   = pe["ltp"] < pe["pdl"]

    bull_dist_ok = (
        spot_bull_pct >= min_spot_dist_pct and
        ce_range_pts >= min_opt_range_pts and
        pe_decay_pts >= min_opp_decay_pts
    )

    signal_row = None
    if spot_bull_open and spot_bull_hold and ce_bull_open and ce_bull_hold and pe_bull_open and pe_bull_hold and bull_dist_ok:
        opt_break_pct = round(((ce["ltp"] - ce["pdh"]) / ce["pdh"]) * 100, 1)
        signal_row = {
            "Symbol": symbol,
            "Tier": strike_tier,
            "Strike": strike_val,
            "Action": "BUY CE (SUPER BULL)",
            "Option Contract": ce_sym,
            "Option LTP": ce["ltp"],
            "Opt Above PDH %": opt_break_pct,
            "Spot LTP": spot["ltp"],
            "Spot Range (Pts / %)": f"{spot_bull_pts} ({spot_bull_pct}%)",
            "Active Opt PDL->PDH": ce_range_pts,
            "Opp Opt PDC->PDL": pe_decay_pts,
        }

    # --- 2. BEARISH TREND SETUP -> BUY PE ---
    spot_bear_open = (spot["open"] < spot["pdh"]) and (spot["open"] <= spot["pdc"]) and (spot["open"] >= spot["pdl"] * 0.985)
    spot_bear_hold = spot["ltp"] < spot["pdl"]

    pe_bear_open   = (pe["open"] > pe["pdl"]) and (pe["open"] >= pe["pdc"])
    pe_bear_hold   = (pe["ltp"] > pe["pdh"]) and (pe["ltp"] >= min_opt_ltp)

    ce_bear_open   = (ce["open"] < ce["pdh"]) and (ce["open"] <= ce["pdc"])
    ce_bear_hold   = ce["ltp"] < ce["pdl"]

    bear_dist_ok = (
        spot_bear_pct >= min_spot_dist_pct and
        pe_range_pts >= min_opt_range_pts and
        ce_decay_pts >= min_opp_decay_pts
    )

    if spot_bear_open and spot_bear_hold and pe_bear_open and pe_bear_hold and ce_bear_open and ce_bear_hold and bear_dist_ok:
        opt_break_pct = round(((pe["ltp"] - pe["pdh"]) / pe["pdh"]) * 100, 1)
        signal_row = {
            "Symbol": symbol,
            "Tier": strike_tier,
            "Strike": strike_val,
            "Action": "BUY PE (SUPER BEAR)",
            "Option Contract": pe_sym,
            "Option LTP": pe["ltp"],
            "Opt Above PDH %": opt_break_pct,
            "Spot LTP": spot["ltp"],
            "Spot Range (Pts / %)": f"{spot_bear_pts} ({spot_bear_pct}%)",
            "Active Opt PDL->PDH": pe_range_pts,
            "Opp Opt PDC->PDL": ce_decay_pts,
        }

    diag_row = {
        "Symbol": symbol,
        "Tier": strike_tier,
        "Strike": strike_val,
        "CE LTP": ce["ltp"],
        "PE LTP": pe["ltp"],
        "Spot PDC->PDH %": spot_bull_pct,
        "Spot PDC->PDL %": spot_bear_pct,
        "CE PDL->PDH Pts": ce_range_pts,
        "PE PDL->PDH Pts": pe_range_pts,
        "Spot Status": "HOLDING > PDH" if spot_bull_hold else ("HOLDING < PDL" if spot_bear_hold else "IN RANGE")
    }
    return signal_row, diag_row

# ==========================================
# 4. PRE-MARKET EOD SHORTLIST EVALUATOR (BEFORE 09:15 AM)
# ==========================================
def evaluate_premarket_readiness(fyers, sym: str, min_spot_pct: float, min_opt_pts: float, min_opp_pts: float, min_opt_ltp: float):
    """
    Checks purely using the latest completed EOD candle which symbols already satisfy
    EOD range & option premium thresholds, and returns ranking metrics for Top-N sorting.
    """
    time.sleep(0.06)
    is_index = sym in INDEX_SPOT_MAP
    spot_ticker = INDEX_SPOT_MAP.get(sym, f"NSE:{sym}-EQ")
    active_master = index_master_df if is_index else stock_master_df

    spot_data = fetch_prev_and_today_ohlc(fyers, spot_ticker)
    if not spot_data:
        return None

    ist_now = datetime.utcnow() + timedelta(hours=5, minutes=30)
    today_str = ist_now.strftime("%d-%b-%Y")
    use_curr = (spot_data["curr_date"] != today_str) or (ist_now.hour < 9) or (ist_now.hour == 9 and ist_now.minute < 15)

    eod_high  = spot_data["high"] if use_curr else spot_data["pdh"]
    eod_low   = spot_data["low"]  if use_curr else spot_data["pdl"]
    eod_close = spot_data["ltp"]  if use_curr else spot_data["pdc"]
    eod_date  = spot_data["curr_date"] if use_curr else spot_data["prev_date"]

    bull_pct = round(((eod_high - eod_close) / eod_close) * 100, 2)
    bear_pct = round(((eod_close - eod_low) / eod_close) * 100, 2)

    if not is_index and max(bull_pct, bear_pct) < min_spot_pct:
        return None

    bundles = get_strike_bundles(active_master, sym, eod_close, strike_span=0)
    if not bundles:
        return None

    _, k_val, ce_sym, pe_sym = bundles[0]
    ce_data = fetch_prev_and_today_ohlc(fyers, ce_sym)
    pe_data = fetch_prev_and_today_ohlc(fyers, pe_sym)
    if not ce_data or not pe_data:
        return None

    ce_h = ce_data["high"] if use_curr else ce_data["pdh"]
    ce_l = ce_data["low"]  if use_curr else ce_data["pdl"]
    ce_c = ce_data["ltp"]  if use_curr else ce_data["pdc"]

    pe_h = pe_data["high"] if use_curr else pe_data["pdh"]
    pe_l = pe_data["low"]  if use_curr else pe_data["pdl"]
    pe_c = pe_data["ltp"]  if use_curr else pe_data["pdc"]

    ce_range = round(ce_h - ce_l, 2)
    pe_range = round(pe_h - pe_l, 2)
    ce_decay = round(ce_c - ce_l, 2)
    pe_decay = round(pe_c - pe_l, 2)

    bull_ready = (bull_pct >= min_spot_pct) and (ce_range >= min_opt_pts) and (pe_decay >= min_opp_pts) and (ce_c >= min_opt_ltp)
    bear_ready = (bear_pct >= min_spot_pct) and (pe_range >= min_opt_pts) and (ce_decay >= min_opp_pts) and (pe_c >= min_opt_ltp)

    if not (bull_ready or bear_ready):
        return None

    qualified_pcts = []
    if bull_ready:
        qualified_pcts.append(bull_pct)
    if bear_ready:
        qualified_pcts.append(bear_pct)
    max_spot_range_pct = max(qualified_pcts)

    bias = "BOTH (BULL & BEAR)" if (bull_ready and bear_ready) else ("BULLISH WATCH (CE)" if bull_ready else "BEARISH WATCH (PE)")
    return {
        "Symbol": sym,
        "EOD Date": eod_date,
        "Primed Bias": bias,
        "Max Spot Range %": max_spot_range_pct,
        "ATM Strike": k_val,
        "Spot EOD Close": eod_close,
        "Bull Trigger (> PDH)": eod_high if bull_ready else None,
        "Bear Trigger (< PDL)": eod_low if bear_ready else None,
        "CE Contract": ce_sym,
        "CE EOD Close": ce_c,
        "CE Trigger (> PDH)": ce_h if bull_ready else None,
        "PE Contract": pe_sym,
        "PE EOD Close": pe_c,
        "PE Trigger (> PDH)": pe_h if bear_ready else None,
    }

# ==========================================
# 5. UNIFIED INDICES + ALL-F&O PARALLEL SCANNER UI
# ==========================================
st.title("🎯 NSE/BSE Indices & All-F&O Synchronized Option Buying Scanner")

stock_rollover_days = st.sidebar.number_input(
    "Monthly Rollover Buffer (Stocks & Monthly Indices)",
    min_value=0,
    max_value=7,
    value=3,
    help="NIFTY (Tue) & SENSEX (Thu) auto-shift weekly after 15:30 IST on expiry day. Stocks/Monthly indices roll over within this many days."
)

try:
    all_indices, index_master_df, all_fo_stocks, stock_master_df = load_unified_masters(stock_rollover_days=stock_rollover_days)
    nifty_exp = index_master_df[index_master_df[13] == "NIFTY"]["expiry_date"].min() if not index_master_df.empty else "N/A"
    sensex_exp = index_master_df[index_master_df[13] == "SENSEX"]["expiry_date"].min() if not index_master_df.empty else "N/A"
    stk_exp = stock_master_df["expiry_date"].min() if not stock_master_df.empty else "N/A"
    st.caption(
        f"✅ Loaded **{len(all_indices)} Indices** & **{len(all_fo_stocks)} F&O Stocks** | "
        f"NIFTY (Tue): **{nifty_exp}** · SENSEX (Thu): **{sensex_exp}** · Monthly F&O: **{stk_exp}**"
    )
except Exception as e:
    st.error(f"Could not load Fyers NSE/BSE masters: {e}")
    all_indices, index_master_df, all_fo_stocks, stock_master_df = [], pd.DataFrame(), [], pd.DataFrame()

col1, col2, col3, col4, col5, col6 = st.columns(6)
with col1:
    scan_scope = st.selectbox(
        "Scan Universe",
        ["NSE & BSE Indices Only", "Indices + All F&O Stocks", "All F&O Stocks (~200+)", "Custom Watchlist"]
    )
with col2:
    default_span = 10 if "Indices" in scan_scope else 0
    strike_span = st.number_input(
        "Index Strike Range (ATM ± N)",
        min_value=0,
        max_value=15,
        value=default_span,
        step=1,
        help="Scans ATM-N to ATM+N strikes for NSE/BSE Indices."
    )
with col3:
    default_spot_pct = 0.35 if scan_scope == "NSE & BSE Indices Only" else 1.00
    min_spot_pct = st.number_input("Min Spot Range (%)", min_value=0.05, value=default_spot_pct, step=0.05)
with col4:
    min_opt_pts = st.number_input("Min Active Opt Range (Pts)", min_value=1.0, value=10.0, step=1.0)
with col5:
    min_opp_pts = st.number_input("Min Opp Decay Gap (Pts)", min_value=1.0, value=5.0, step=1.0)
with col6:
    min_opt_ltp = st.number_input(
        "Min Option LTP (₹)",
        min_value=1.0,
        value=20.0,
        step=5.0,
        help="Skips cheap deep OTM options trading below this price."
    )

if scan_scope == "NSE & BSE Indices Only":
    target_symbols = all_indices
elif scan_scope == "Indices + All F&O Stocks":
    target_symbols = all_indices + all_fo_stocks
elif scan_scope == "All F&O Stocks (~200+)":
    target_symbols = all_fo_stocks
else:
    custom_txt = st.text_area("Enter Symbols (comma-separated)", value="NIFTY, BANKNIFTY, SENSEX, TATAELXSI, DIXON, LTM, APARINDS")
    target_symbols = [s.strip().upper() for s in custom_txt.split(",") if s.strip()]

def scan_single_symbol(fyers, sym: str):
    time.sleep(0.08)
    is_index = sym in INDEX_SPOT_MAP
    spot_ticker = INDEX_SPOT_MAP.get(sym, f"NSE:{sym}-EQ")
    active_master = index_master_df if is_index else stock_master_df

    spot_data = fetch_prev_and_today_ohlc(fyers, spot_ticker)
    if not spot_data:
        return [], []

    bull_pct = ((spot_data["pdh"] - spot_data["pdc"]) / spot_data["pdc"]) * 100
    bear_pct = ((spot_data["pdc"] - spot_data["pdl"]) / spot_data["pdc"]) * 100
    if not is_index and max(bull_pct, bear_pct) < min_spot_pct:
        return [], []

    span_to_use = int(strike_span) if is_index else 0
    bundles = get_strike_bundles(active_master, sym, spot_data["pdc"], strike_span=span_to_use)
    if not bundles:
        return [], []

    found_signals = []
    found_diags = []
    for tier_label, k_val, ce_sym, pe_sym in bundles:
        ce_data = fetch_prev_and_today_ohlc(fyers, ce_sym)
        pe_data = fetch_prev_and_today_ohlc(fyers, pe_sym)
        if not ce_data or not pe_data:
            continue

        sig, diag = evaluate_option_buying_setup(
            sym, tier_label, k_val, spot_data, ce_sym, ce_data, pe_sym, pe_data,
            min_spot_pct, min_opt_pts, min_opp_pts, min_opt_ltp
        )
        if sig:
            found_signals.append(sig)
        if diag:
            found_diags.append(diag)

    return found_signals, found_diags

# ==========================================
# TABS: EXISTING SCANNER UNCHANGED + NEW PRE-MARKET & AUTO-REFRESH MONITOR
# ==========================================
tab1, tab2 = st.tabs([
    "🚀 Live / EOD Synchronized Scanner",
    "🌅 Pre-Market EOD Shortlist & Auto-Refresh Monitor"
])

with tab1:
    if st.button("🚀 Run Synchronized Option Buying Scan", type="primary"):
        if not app_id or not access_token:
            st.warning("Please enter your Fyers App ID and Access Token in the left sidebar first.")
        elif index_master_df.empty and stock_master_df.empty:
            st.error("Fyers master data is empty. Please refresh the page.")
        else:
            fyers = fyersModel.FyersModel(client_id=app_id, is_async=False, token=access_token, log_path="")
            all_signals = []
            all_diagnostics = []
            progress_bar = st.progress(0)
            status_text = st.empty()

            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = {executor.submit(scan_single_symbol, fyers, sym): sym for sym in target_symbols}
                for i, future in enumerate(as_completed(futures)):
                    sigs, diags = future.result()
                    all_signals.extend(sigs)
                    all_diagnostics.extend(diags)
                    progress_bar.progress((i + 1) / max(len(target_symbols), 1))
                    status_text.text(f"Scanned {i + 1} / {len(target_symbols)} symbols...")

            status_text.empty()
            if all_signals:
                res_df = pd.DataFrame(all_signals).sort_values("Opt Above PDH %", ascending=False).reset_index(drop=True)
                st.success(f"🔥 Found {len(res_df)} Synchronized Option Buying Setup(s)!")
                st.dataframe(res_df, use_container_width=True)
            else:
                st.info("No indices or stocks currently satisfy all 3 Spot + CE + PE trend-hold & price-distance rules.")

            with st.expander(f"📊 View Diagnostics Across {len(all_diagnostics)} Evaluated Strike Pairs"):
                if all_diagnostics:
                    st.dataframe(pd.DataFrame(all_diagnostics), use_container_width=True)

with tab2:
    st.markdown(
        "#### Step 1: Pre-Market EOD Shortlist (Run Before 09:15 AM)\n"
        "Ranks primed symbols by **highest EOD Spot Range %** and narrows your watchlist to the top candidates for fast morning monitoring."
    )

    pm_col1, pm_col2 = st.columns([1, 2])
    with pm_col1:
        top_n_shortlist = st.number_input(
            "Top N Shortlist Limit",
            min_value=5,
            max_value=100,
            value=20,
            step=5,
            help="Keeps only the top N setups ranked by highest EOD Spot Range %."
        )

    if st.button("📋 Build Pre-Market EOD Shortlist"):
        if not app_id or not access_token:
            st.warning("Please enter your Fyers App ID and Access Token in the left sidebar first.")
        else:
            fyers = fyersModel.FyersModel(client_id=app_id, is_async=False, token=access_token, log_path="")
            shortlist_rows = []
            p_bar = st.progress(0)
            p_txt = st.empty()

            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = {
                    executor.submit(
                        evaluate_premarket_readiness,
                        fyers, sym, min_spot_pct, min_opt_pts, min_opp_pts, min_opt_ltp
                    ): sym for sym in target_symbols
                }
                for i, future in enumerate(as_completed(futures)):
                    res_row = future.result()
                    if res_row:
                        shortlist_rows.append(res_row)
                    p_bar.progress((i + 1) / max(len(target_symbols), 1))
                    p_txt.text(f"Checking EOD readiness: {i + 1} / {len(target_symbols)}...")

            p_txt.empty()
            st.session_state["premarket_shortlist"] = shortlist_rows

    shortlist_data = st.session_state.get("premarket_shortlist", [])
    if shortlist_data:
        raw_shortlist_df = pd.DataFrame(shortlist_data)
        if "Max Spot Range %" not in raw_shortlist_df.columns:
            st.session_state.pop("premarket_shortlist", None)
            st.info("Session cache cleared after update. Click **📋 Build Pre-Market EOD Shortlist** to generate the ranked list.")
            st.stop()

        full_shortlist_df = (
            raw_shortlist_df
            .sort_values("Max Spot Range %", ascending=False)
            .reset_index(drop=True)
        )
        
        shortlist_df = full_shortlist_df.head(int(top_n_shortlist)).reset_index(drop=True)

        st.success(
            f"✅ Showing Top **{len(shortlist_df)}** of **{len(full_shortlist_df)}** Primed Symbol(s) "
            f"(Ranked Highest → Lowest by EOD Spot Range %)"
        )
        st.dataframe(shortlist_df, use_container_width=True)

        st.divider()
        st.markdown(
            "#### Step 2: Fast Morning Auto-Refresh Monitor (09:15 AM – 10:30 AM)\n"
            f"Scans **only these Top {len(shortlist_df)} shortlisted symbols** in ~3 seconds per cycle to catch live breakouts/breakdowns as soon as they trigger."
        )
        m_col1, m_col2 = st.columns([1, 2])
        with m_col1:
            refresh_sec = st.selectbox("Refresh Interval (Seconds)", [30, 60, 120], index=1)
        with m_col2:
            auto_live = st.toggle("⚡ Enable Auto-Refresh Live Morning Alerts", value=False)

        if auto_live:
            if not app_id or not access_token:
                st.warning("Please enter your Fyers App ID and Access Token in the left sidebar.")
            else:
                fyers = fyersModel.FyersModel(client_id=app_id, is_async=False, token=access_token, log_path="")
                shortlisted_syms = shortlist_df["Symbol"].tolist()
                live_signals = []

                with ThreadPoolExecutor(max_workers=2) as executor:
                    futures = {executor.submit(scan_single_symbol, fyers, sym): sym for sym in shortlisted_syms}
                    for future in as_completed(futures):
                        sigs, _ = future.result()
                        live_signals.extend(sigs)

                ist_stamp = (datetime.utcnow() + timedelta(hours=5, minutes=30)).strftime("%H:%M:%S IST")
                st.caption(f"⏱️ Last scanned Top {len(shortlisted_syms)} primed symbols at **{ist_stamp}** (auto-refreshing every {refresh_sec}s)")

                if live_signals:
                    live_df = pd.DataFrame(live_signals).sort_values("Opt Above PDH %", ascending=False).reset_index(drop=True)
                    st.success(f"🚨 LIVE MORNING TRIGGER: {len(live_df)} Active Setup(s)!")
                    st.dataframe(live_df, use_container_width=True)
                else:
                    st.info("Monitoring Top-N primed shortlist... No symbol has crossed all 3 Spot + CE + PE triggers yet.")

                time.sleep(refresh_sec)
                st.rerun()
