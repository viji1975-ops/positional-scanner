import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="All-F&O EOD Super Move Option Scanner", layout="wide")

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
# 2. LOAD ALL ACTIVE NSE F&O STOCKS WITH AUTO-ROLLOVER
# ==========================================
INDEX_SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}

@st.cache_data(ttl=3600)
def load_fyers_fo_master(rollover_days: int = 3):
    """
    Downloads Fyers NSE_FO master CSV and maps every F&O stock to its active option chain.
    Automatically rolls over to next month's expiry during the final `rollover_days` before expiry.
    """
    url = "https://public.fyers.in/sym_details/NSE_FO.csv"
    df = pd.read_csv(url, header=None)

    # Column 8 = Expiry Unix Timestamp, Column 9 = Fyers Ticker,
    # Column 13 = Underlying Symbol, Column 15 = Strike Price, Column 16 = Option Type
    opt_df = df[df[16].isin(["CE", "PE"])].copy()
    opt_df = opt_df[~opt_df[13].isin(INDEX_SYMBOLS)].copy()
    opt_df[8] = pd.to_numeric(opt_df[8], errors="coerce")
    opt_df[15] = pd.to_numeric(opt_df[15], errors="coerce")
    opt_df = opt_df.dropna(subset=[8, 15])

    # Convert Unix expiry timestamp to IST calendar date and calculate remaining days
    ist_now = datetime.utcnow() + timedelta(hours=5, minutes=30)
    today_date = ist_now.date()

    opt_df["expiry_date"] = pd.to_datetime(opt_df[8], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.date
    opt_df["dte"] = (opt_df["expiry_date"] - today_date).apply(lambda d: d.days)

    # Filter out expired contracts and contracts inside the final `rollover_days` window
    valid_df = opt_df[opt_df["dte"] > rollover_days].copy()
    if valid_df.empty:
        valid_df = opt_df[opt_df["dte"] >= 0].copy()

    # Pick the nearest eligible expiry per underlying stock
    target_exp = valid_df.groupby(13)["expiry_date"].min().reset_index()
    rolled_df = valid_df.merge(target_exp, on=[13, "expiry_date"], how="inner")

    fo_stocks = sorted(rolled_df[13].unique().tolist())
    return fo_stocks, rolled_df

# ==========================================
# 3. DATA FETCHER & SYNCHRONIZED EVALUATOR
# ==========================================
def get_nearest_atm_contracts(opt_df: pd.DataFrame, underlying: str, reference_price: float):
    """Finds the exact nearest ATM CE and PE Fyers tickers for any F&O stock."""
    sub = opt_df[opt_df[13] == underlying]
    if sub.empty:
        return None, None, None

    strikes = sub[15].unique()
    atm_strike = strikes[np.argmin(np.abs(strikes - reference_price))]

    ce_rows = sub[(sub[15] == atm_strike) & (sub[16] == "CE")]
    pe_rows = sub[(sub[15] == atm_strike) & (sub[16] == "PE")]

    if ce_rows.empty or pe_rows.empty:
        return None, None, None

    ce_sym = ce_rows.iloc[0][9]
    pe_sym = pe_rows.iloc[0][9]
    display_strike = int(atm_strike) if atm_strike == int(atm_strike) else atm_strike
    return display_strike, ce_sym, pe_sym

import time

def fetch_prev_and_today_ohlc(fyers, fyers_symbol: str, retries: int = 3):
    """Fetches last 10 calendar days with automatic retry on Fyers rate limits."""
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
                prev_dt = datetime.fromtimestamp(prev_day[0]).strftime("%Y-%m-%d")
                curr_dt = datetime.fromtimestamp(curr_day[0]).strftime("%Y-%m-%d")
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
            # Back off briefly if Fyers throttles requests
            time.sleep(0.25 * (attempt + 1))
        except Exception:
            time.sleep(0.25 * (attempt + 1))
    return None

def evaluate_option_buying_setup(
    symbol: str,
    atm_strike,
    spot: dict,
    ce_sym: str,
    ce: dict,
    pe_sym: str,
    pe: dict,
    min_spot_dist_pct: float,
    min_opt_range_pts: float,
    min_opp_decay_pts: float
):
    # Price Distances (Points & Percentage)
    spot_bull_pts = round(spot["pdh"] - spot["pdc"], 2)
    spot_bull_pct = round((spot_bull_pts / spot["pdc"]) * 100, 2)

    spot_bear_pts = round(spot["pdc"] - spot["pdl"], 2)
    spot_bear_pct = round((spot_bear_pts / spot["pdc"]) * 100, 2)

    ce_range_pts  = round(ce["pdh"] - ce["pdl"], 2)
    pe_range_pts  = round(pe["pdh"] - pe["pdl"], 2)

    ce_decay_pts  = round(ce["pdc"] - ce["pdl"], 2)
    pe_decay_pts  = round(pe["pdc"] - pe["pdl"], 2)

    # --- 1. BULLISH TREND SETUP -> BUY CE (Like DIXON) ---
    # Opens above PDL & PDC, avoids extreme exhaustion gap (>1.5% above PDH), and HOLDS LTP > PDH
    spot_bull_open  = (spot["open"] > spot["pdl"]) and (spot["open"] >= spot["pdc"]) and (spot["open"] <= spot["pdh"] * 1.015)
    spot_bull_hold  = spot["ltp"] > spot["pdh"]

    ce_bull_open    = (ce["open"] > ce["pdl"]) and (ce["open"] >= ce["pdc"])
    ce_bull_hold    = ce["ltp"] > ce["pdh"]

    pe_bull_open    = (pe["open"] < pe["pdh"]) and (pe["open"] <= pe["pdc"])
    pe_bull_hold    = pe["ltp"] < pe["pdl"]

    bull_dist_ok = (
        spot_bull_pct >= min_spot_dist_pct and
        ce_range_pts >= min_opt_range_pts and
        pe_decay_pts >= min_opp_decay_pts
    )

    signal_row = None
    if spot_bull_open and spot_bull_hold and ce_bull_open and ce_bull_hold and pe_bull_open and pe_bull_hold and bull_dist_ok:
        opt_break_pct = round(((ce["ltp"] - ce["pdh"]) / ce["pdh"]) * 100, 1)
        signal_row = {
            "Stock": symbol,
            "ATM": atm_strike,
            "Action": "BUY CE (SUPER BULL)",
            "Option Contract": ce_sym,
            "Option LTP": ce["ltp"],
            "Opt Above PDH %": opt_break_pct,
            "Spot LTP": spot["ltp"],
            "Spot Range (Pts / %)": f"{spot_bull_pts} ({spot_bull_pct}%)",
            "Active Opt PDL->PDH (Pts)": ce_range_pts,
            "Opposite Opt PDC->PDL (Pts)": pe_decay_pts,
        }

    # --- 2. BEARISH TREND SETUP -> BUY PE (Like LTM) ---
    # Opens below PDH & PDC, avoids extreme exhaustion gap (>1.5% below PDL), and HOLDS LTP < PDL
    spot_bear_open  = (spot["open"] < spot["pdh"]) and (spot["open"] <= spot["pdc"]) and (spot["open"] >= spot["pdl"] * 0.985)
    spot_bear_hold  = spot["ltp"] < spot["pdl"]

    pe_bear_open    = (pe["open"] > pe["pdl"]) and (pe["open"] >= pe["pdc"])
    pe_bear_hold    = pe["ltp"] > pe["pdh"]

    ce_bear_open    = (ce["open"] < ce["pdh"]) and (ce["open"] <= ce["pdc"])
    ce_bear_hold    = ce["ltp"] < ce["pdl"]

    bear_dist_ok = (
        spot_bear_pct >= min_spot_dist_pct and
        pe_range_pts >= min_opt_range_pts and
        ce_decay_pts >= min_opp_decay_pts
    )

    if spot_bear_open and spot_bear_hold and pe_bear_open and pe_bear_hold and ce_bear_open and ce_bear_hold and bear_dist_ok:
        opt_break_pct = round(((pe["ltp"] - pe["pdh"]) / pe["pdh"]) * 100, 1)
        signal_row = {
            "Stock": symbol,
            "ATM": atm_strike,
            "Action": "BUY PE (SUPER BEAR)",
            "Option Contract": pe_sym,
            "Option LTP": pe["ltp"],
            "Opt Above PDH %": opt_break_pct,
            "Spot LTP": spot["ltp"],
            "Spot Range (Pts / %)": f"{spot_bear_pts} ({spot_bear_pct}%)",
            "Active Opt PDL->PDH (Pts)": pe_range_pts,
            "Opposite Opt PDC->PDL (Pts)": ce_decay_pts,
        }

    diag_row = {
        "Stock": symbol,
        "ATM": atm_strike,
        "Spot PDC->PDH %": spot_bull_pct,
        "Spot PDC->PDL %": spot_bear_pct,
        "CE PDL->PDH Pts": ce_range_pts,
        "PE PDL->PDH Pts": pe_range_pts,
        "Spot Status": "HOLDING > PDH" if spot_bull_hold else ("HOLDING < PDL" if spot_bear_hold else "IN RANGE")
    }
    return signal_row, diag_row

# ==========================================
# 4. ALL-F&O PARALLEL SCANNER & DASHBOARD UI
# ==========================================
st.title("🎯 All-F&O EOD Synchronized Option Buying Scanner (Spot + CE + PE)")

rollover_days = st.sidebar.number_input(
    "Auto-Rollover Buffer (Days Before Expiry)",
    min_value=0,
    max_value=7,
    value=3,
    help="Switches to next month's contracts when current expiry is within this many calendar days."
)

try:
    all_fo_stocks, opt_master_df = load_fyers_fo_master(rollover_days=rollover_days)
    active_expiries = sorted(opt_master_df["expiry_date"].unique())
    exp_label = ", ".join(str(d) for d in active_expiries[:2])
    st.caption(f"✅ Loaded {len(all_fo_stocks)} active NSE F&O stocks | Active Expiry: **{exp_label}** (Rollover ≤ {rollover_days}d)")
except Exception as e:
    st.error(f"Could not load Fyers NSE_FO master: {e}")
    all_fo_stocks, opt_master_df = ["TATAELXSI"], pd.DataFrame()

col1, col2, col3, col4 = st.columns(4)
with col1:
    scan_scope = st.selectbox("Scan Universe", ["All F&O Stocks (~200+)", "Custom Watchlist"])
with col2:
    min_spot_pct = st.number_input("Min Spot Range (PDC to PDH/PDL %)", min_value=0.1, value=1.0, step=0.1)
with col3:
    min_opt_pts = st.number_input("Min Active Option Range (PDL to PDH Pts)", min_value=1.0, value=10.0, step=1.0)
with col4:
    min_opp_pts = st.number_input("Min Opposite Decay Gap (PDC to PDL Pts)", min_value=1.0, value=5.0, step=1.0)

if scan_scope == "Custom Watchlist":
    custom_txt = st.text_area("Enter NSE F&O Symbols (comma-separated)", value="TATAELXSI, RELIANCE, INFY, TCS, HDFCBANK, TITAN")
    target_symbols = [s.strip().upper() for s in custom_txt.split(",") if s.strip()]
else:
    target_symbols = all_fo_stocks

def scan_single_stock(fyers, sym: str):
    time.sleep(0.08)  # Prevents Fyers 10-req/sec rate limit drops
    spot_data = fetch_prev_and_today_ohlc(fyers, f"NSE:{sym}-EQ")
    if not spot_data:
        return None, {"Stock": sym, "Status": "API Fetch Failed / Throttled"}

    bull_pct = ((spot_data["pdh"] - spot_data["pdc"]) / spot_data["pdc"]) * 100
    bear_pct = ((spot_data["pdc"] - spot_data["pdl"]) / spot_data["pdc"]) * 100
    if max(bull_pct, bear_pct) < min_spot_pct:
        return None, None

    atm_strike, ce_sym, pe_sym = get_nearest_atm_contracts(opt_master_df, sym, spot_data["pdc"])
    if not ce_sym or not pe_sym:
        return None, {"Stock": sym, "Status": "No ATM CE/PE Found"}

    ce_data = fetch_prev_and_today_ohlc(fyers, ce_sym)
    pe_data = fetch_prev_and_today_ohlc(fyers, pe_sym)
    if not ce_data or not pe_data:
        return None, {"Stock": sym, "ATM": atm_strike, "Status": "CE/PE History Failed"}

    return evaluate_option_buying_setup(
        sym, atm_strike, spot_data, ce_sym, ce_data, pe_sym, pe_data,
        min_spot_pct, min_opt_pts, min_opp_pts
    )

if st.button("🚀 Scan All F&O Stocks for CE / PE Buying Setups", type="primary"):
    if not app_id or not access_token:
        st.warning("Please enter your Fyers App ID and Access Token in the left sidebar first.")
    elif opt_master_df.empty:
        st.error("F&O Master data is empty. Please refresh the page.")
    else:
        fyers = fyersModel.FyersModel(client_id=app_id, is_async=False, token=access_token, log_path="")
        signals = []
        diagnostics = []
        progress_bar = st.progress(0)
        status_text = st.empty()

        # Max 5 workers keeps Fyers history API well within per-second rate limits
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = {executor.submit(scan_single_stock, fyers, sym): sym for sym in target_symbols}
            for i, future in enumerate(as_completed(futures)):
                sig, diag = future.result()
                if sig:
                    signals.append(sig)
                if diag:
                    diagnostics.append(diag)
                progress_bar.progress((i + 1) / len(target_symbols))
                status_text.text(f"Scanned {i + 1} / {len(target_symbols)} F&O stocks...")

        status_text.empty()
        if signals:
            st.success(f"🔥 Found {len(signals)} Synchronized Option Buying Setup(s)!")
            st.dataframe(pd.DataFrame(signals), use_container_width=True)
        else:
            st.info("No F&O stocks currently satisfy all 3 Spot + CE + PE breakout & price-distance rules.")

        with st.expander(f"📊 View All {len(diagnostics)} Stocks Passing Spot Distance Filter"):
            if diagnostics:
                st.dataframe(pd.DataFrame(diagnostics), use_container_width=True)
