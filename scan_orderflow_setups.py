from datetime import datetime, timedelta
import urllib.parse
from fyers_apiv3 import fyersModel
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Fyers Order-Flow & Delta Surge Breakout Scanner (Indices + F&O Stocks)",
    layout="wide",
)

# --- Curated Liquid NSE F&O Stock Universe ---
DEFAULT_FO_STOCKS = [
    "RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK", "KOTAKBANK",
    "INFY", "TCS", "HCLTECH", "TECHM", "WIPRO", "KPITTECH", "PERSISTENT",
    "TATAMOTORS", "M&M", "MARUTI", "BAJAJ-AUTO", "EICHERMOT",
    "BAJFINANCE", "BAJAJFINSV", "SHRIRAMFIN", "CHOLAFIN",
    "LT", "NTPC", "POWERGRID", "ONGC", "COALINDIA", "TATASTEEL", "JSWSTEEL", "HINDALCO",
    "SUNPHARMA", "CIPLA", "DRREDDY", "DIVISLAB", "APOLLOHOSP",
    "BHARTIARTL", "ITC", "HINDUNILVR", "TITAN", "TRENT", "ADANIENT", "ADANIPORTS",
    "HAL", "BEL", "BHEL", "DLF", "INDIGO", "ZOMATO",
]

DEFAULT_INDEX_LOT_SIZES = {
    "NIFTY": 75,
    "BANKNIFTY": 30,
    "SENSEX": 20,
    "BANKEX": 30,
}

# --- Session State Initialization ---
for key, default in [
    ("fyers_app_id", ""),
    ("fyers_secret_id", ""),
    ("fyers_redirect_uri", "https://127.0.0.1"),
    ("fyers_access_token", ""),
    ("scan_hits_df", pd.DataFrame()),
    ("scan_indices", []),
    ("stock_hits_df", pd.DataFrame()),
    ("scanned_stocks", []),
    ("custom_hits_df", pd.DataFrame()),
    ("custom_stocks", []),
]:
    if key not in st.session_state:
        st.session_state[key] = default

# --- Sidebar: Fyers Live Connection ---
st.sidebar.header("2. Fyers Live Connection")

app_id = st.sidebar.text_input(
    "Fyers App ID",
    value=st.session_state["fyers_app_id"],
    placeholder="e.g. D2B1MP5NVR-100",
)
st.session_state["fyers_app_id"] = app_id.strip()

with st.sidebar.expander("Generate Fyers Token", expanded=True):
    secret_id = st.text_input(
        "Secret ID",
        value=st.session_state["fyers_secret_id"],
        type="password",
    )
    st.session_state["fyers_secret_id"] = secret_id.strip()

    redirect_uri = st.text_input(
        "Redirect URI",
        value=st.session_state["fyers_redirect_uri"],
    )
    st.session_state["fyers_redirect_uri"] = redirect_uri.strip()

    if st.session_state["fyers_app_id"] and st.session_state["fyers_redirect_uri"]:
        session = fyersModel.SessionModel(
            client_id=st.session_state["fyers_app_id"],
            secret_key=st.session_state["fyers_secret_id"],
            redirect_uri=st.session_state["fyers_redirect_uri"],
            response_type="code",
            grant_type="authorization_code",
        )
        auth_url = session.generate_authcode()
        st.markdown(f"**1. [Login to Fyers]({auth_url})**")
    else:
        st.caption("1. Enter App ID & Redirect URI to enable Login link.")

    redirected_url = st.text_input(
        "2. Paste Redirected URL:",
        placeholder="https://127.0.0...",
    )

    if st.button("Apply Token"):
        try:
            parsed = urllib.parse.urlparse(redirected_url.strip())
            params = urllib.parse.parse_qs(parsed.query)
            auth_code = params.get("auth_code", [None])[0]

            if not auth_code:
                st.error("Could not find 'auth_code' in the pasted URL.")
            else:
                session = fyersModel.SessionModel(
                    client_id=st.session_state["fyers_app_id"],
                    secret_key=st.session_state["fyers_secret_id"],
                    redirect_uri=st.session_state["fyers_redirect_uri"],
                    response_type="code",
                    grant_type="authorization_code",
                )
                session.set_token(auth_code)
                response = session.generate_token()

                if response.get("s") == "ok" and "access_token" in response:
                    st.session_state["fyers_access_token"] = response["access_token"]
                    st.success("Token generated & applied!")
                else:
                    st.error(f"Token generation failed: {response}")
        except Exception as e:
            st.error(f"Error parsing URL: {e}")

active_token = st.sidebar.text_input(
    "Active Access Token",
    value=st.session_state["fyers_access_token"],
    type="password",
)
st.session_state["fyers_access_token"] = active_token.strip()

# --- Sidebar: Delta Surge & Opposite-Leg Trap Parameters ---
st.sidebar.divider()
st.sidebar.header("3. Delta Surge Engine Settings")
delta_surge_mult = st.sidebar.slider(
    "Delta Surge Multiplier (vs Prev Bar)",
    min_value=2.0,
    max_value=8.0,
    value=3.0,
    step=0.5,
)
require_opp_trap = st.sidebar.checkbox(
    "Require Opposite-Leg Trap (A+ Only)",
    value=True,
    help="Confirms opposite CE/PE leg prints a red breakdown or upper-wick trap on the exact same bar.",
)
min_opp_price_ratio = st.sidebar.slider(
    "Max Active/Opposite Price Ratio (Avoids Deep-ITM)",
    min_value=2.0,
    max_value=15.0,
    value=10.0,
    step=0.5,
    help="Allows expiry-day parity spreads while blocking dead opposite legs.",
)
max_delta_sl_pct = st.sidebar.slider(
    "Max Delta Surge SL Cap (%)",
    min_value=6.0,
    max_value=20.0,
    value=12.0,
    step=1.0,
)

@st.cache_data(ttl=3600)
def load_fyers_option_masters() -> pd.DataFrame:
    """Fetches active NSE & BSE F&O masters (Indices + Stocks + Lot Sizes) from Fyers public symbol CSVs."""
    host = "".join(["https://", "public.", "fyers.", "in", "/sym_details/"])
    urls = [
        host + "NSE_FO.csv",
        host + "BSE_FO.csv",
    ]
    dfs = []
    headers = {"User-Agent": "Mozilla/5.0"}

    for url in urls:
        try:
            df = pd.read_csv(url, header=None, storage_options=headers)
            sub = df[[1, 3, 8, 9, 13, 15, 16]].copy()
            sub.columns = [
                "desc",
                "lot_size",
                "expiry_ts",
                "symbol",
                "underlying",
                "strike",
                "opt_type",
            ]
            sub = sub[sub["opt_type"].isin(["CE", "PE"])]
            dfs.append(sub)
        except Exception as e:
            st.warning(f"Failed loading {url}: {e}")

    if not dfs:
        return pd.DataFrame()

    master = pd.concat(dfs, ignore_index=True)
    master["strike"] = pd.to_numeric(master["strike"], errors="coerce")
    master["lot_size"] = pd.to_numeric(master["lot_size"], errors="coerce").fillna(1).astype(int)
    master["expiry_dt"] = pd.to_datetime(
        master["expiry_ts"], unit="s", utc=True
    ).dt.tz_convert("Asia/Kolkata")
    now_ist = pd.Timestamp.now(tz="Asia/Kolkata").normalize()
    master = master[master["expiry_dt"] >= now_ist].copy()

    def map_tv_prefix(u: str) -> str:
        if u == "SENSEX":
            return "BSE:BSX"
        if u == "BANKEX":
            return "BSE:BKX"
        return f"NSE:{u}"

    master["tv_prefix"] = master["underlying"].apply(map_tv_prefix)
    master["yymmdd"] = master["expiry_dt"].dt.strftime("%y%m%d")
    master["cp_code"] = master["opt_type"].str[0]

    def fmt_strike(val):
        if pd.isna(val):
            return "0"
        return str(int(val)) if float(val).is_integer() else str(val)

    master["strike_str"] = master["strike"].apply(fmt_strike)
    master["tv_symbol"] = (
        master["tv_prefix"] + master["yymmdd"] + master["cp_code"] + master["strike_str"]
    )
    return (
        master.sort_values(by="symbol")
        .drop_duplicates(subset=["tv_symbol"], keep="first")
        .reset_index(drop=True)
    )

def get_fyers_client():
    app_id = st.session_state["fyers_app_id"]
    token = st.session_state["fyers_access_token"]
    clean_token = token.split(":")[1] if ":" in token else token
    return fyersModel.FyersModel(
        client_id=app_id,
        token=clean_token,
        is_async=False,
        log_path="",
    )

SPOT_INDEX_SYMBOLS = {
    "NIFTY": "NSE:NIFTY50-INDEX",
    "BANKNIFTY": "NSE:NIFTYBANK-INDEX",
    "SENSEX": "BSE:SENSEX-INDEX",
    "BANKEX": "BSE:BANKEX-INDEX",
}

def fetch_spot_trend_map(fyers, underlyings: list[str], start_date: str, today_str: str) -> dict[str, dict[int, bool]]:
    """Returns {underlying: {timestamp: is_bullish}} using Spot EMA9/EMA21 (and VWAP when volume exists)."""
    trend_map: dict[str, dict[int, bool]] = {}
    for u in set(underlyings):
        spot_sym = SPOT_INDEX_SYMBOLS.get(u, f"NSE:{u}-EQ")
        try:
            resp = fyers.history(data={
                "symbol": spot_sym,
                "resolution": "5",
                "date_format": "1",
                "range_from": start_date,
                "range_to": today_str,
                "cont_flag": "1",
            })
            if resp.get("s") != "ok" or not resp.get("candles"):
                continue
            sdf = pd.DataFrame(resp["candles"], columns=["timestamp", "open", "high", "low", "close", "volume"])
            sdf = sdf.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
            sdf["dt"] = pd.to_datetime(sdf["timestamp"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
            sdf["d_only"] = sdf["dt"].dt.date
            sdf["ema9"] = sdf.groupby("d_only")["close"].transform(lambda s: s.ewm(span=9, adjust=False).mean())
            sdf["ema21"] = sdf.groupby("d_only")["close"].transform(lambda s: s.ewm(span=21, adjust=False).mean())

            tp = (sdf["high"] + sdf["low"] + sdf["close"]) / 3.0
            if sdf["volume"].sum() > 0:
                vwap = (
                    sdf.groupby("d_only")
                    .apply(lambda g: (tp.loc[g.index] * g["volume"]).cumsum() / g["volume"].cumsum())
                    .reset_index(level=0, drop=True)
                )
                sdf["bullish"] = (sdf["close"] > vwap) & (sdf["close"] > sdf["ema9"])
            else:
                sdf["bullish"] = (sdf["close"] > sdf["ema9"]) & (sdf["ema9"] >= sdf["ema21"])

            trend_map[u] = dict(zip(sdf["timestamp"].astype(int), sdf["bullish"].astype(bool)))
        except Exception:
            continue
    return trend_map

def get_active_atm_strikes(
    fyers,
    index_name: str,
    strike_range: int = 5,
    opt_filter: str = "All (CE & PE)",
) -> pd.DataFrame:
    """Finds live spot price and returns nearest expiry ATM +/- N index contracts deduplicated by tv_symbol."""
    index_map = {
        "NIFTY": ("NSE:NIFTY50-INDEX", 50),
        "BANKNIFTY": ("NSE:NIFTYBANK-INDEX", 100),
        "SENSEX": ("BSE:SENSEX-INDEX", 100),
        "BANKEX": ("BSE:BANKEX-INDEX", 100),
    }
    spot_sym, step = index_map[index_name]
    quote_resp = fyers.quotes(data={"symbols": spot_sym})

    if quote_resp.get("s") != "ok" or not quote_resp.get("d"):
        st.error(f"Fyers Quote Error for {spot_sym}: {quote_resp}")
        return pd.DataFrame()

    ltp = float(quote_resp["d"][0]["v"]["lp"])
    atm_strike = round(ltp / step) * step
    target_strikes = [
        float(atm_strike + (i * step)) for i in range(-strike_range, strike_range + 1)
    ]

    master = load_fyers_option_masters()
    if master.empty:
        return pd.DataFrame()

    sub = master[master["underlying"] == index_name].copy()
    if sub.empty:
        return pd.DataFrame()

    sub["expiry_date"] = sub["expiry_dt"].dt.date
    nearest_expiry_date = sub["expiry_date"].min()
    today_ist = pd.Timestamp.now(tz="Asia/Kolkata").date()
    is_expiry = nearest_expiry_date == today_ist

    both_legs = (
        sub[
            (sub["expiry_date"] == nearest_expiry_date)
            & (sub["strike"].isin(target_strikes))
        ]
        .sort_values(by="symbol")
        .drop_duplicates(subset=["tv_symbol"], keep="first")
        .copy()
    )

    ce_map = both_legs[both_legs["opt_type"] == "CE"].set_index("strike")["symbol"].to_dict()
    pe_map = both_legs[both_legs["opt_type"] == "PE"].set_index("strike")["symbol"].to_dict()

    both_legs["twin_symbol"] = both_legs.apply(
        lambda r: pe_map.get(r["strike"], "") if r["opt_type"] == "CE" else ce_map.get(r["strike"], ""),
        axis=1,
    )

    if opt_filter == "CE Only":
        filtered_legs = both_legs[both_legs["opt_type"] == "CE"].copy()
    elif opt_filter == "PE Only":
        filtered_legs = both_legs[both_legs["opt_type"] == "PE"].copy()
    else:
        filtered_legs = both_legs.copy()

    filtered_legs["spot_ltp"] = ltp
    filtered_legs["step"] = float(step)
    filtered_legs["is_expiry_day"] = is_expiry
    default_lot = DEFAULT_INDEX_LOT_SIZES.get(index_name, 30)
    filtered_legs["lot_size"] = filtered_legs["lot_size"].apply(lambda x: x if x > 1 else default_lot)

    return (
        filtered_legs[
            [
                "symbol",
                "twin_symbol",
                "tv_symbol",
                "underlying",
                "opt_type",
                "strike",
                "spot_ltp",
                "step",
                "is_expiry_day",
                "lot_size",
            ]
        ]
        .drop_duplicates(subset=["tv_symbol"])
        .reset_index(drop=True)
    )

def get_active_fo_stock_strikes(
    fyers,
    stock_list: list[str],
    strike_range: int = 2,
    opt_filter: str = "All (CE & PE)",
    min_spot_move_pct: float = 0.75,
    max_stocks_to_scan: int = 15,
) -> tuple[pd.DataFrame, list[str]]:
    """Batch-quotes NSE F&O stocks, filters by intraday % spot move, and returns monthly ATM +/- N contracts."""
    master = load_fyers_option_masters()
    if master.empty or not stock_list:
        return pd.DataFrame(), []

    eq_symbols = [f"NSE:{s}-EQ" for s in stock_list]
    spot_records = []

    for chunk_start in range(0, len(eq_symbols), 50):
        chunk = eq_symbols[chunk_start : chunk_start + 50]
        resp = fyers.quotes(data={"symbols": ",".join(chunk)})
        if resp.get("s") == "ok" and resp.get("d"):
            for item in resp["d"]:
                v = item.get("v", {})
                sym_name = item.get("n", "")
                if not sym_name or "lp" not in v:
                    continue
                stock_code = sym_name.replace("NSE:", "").replace("-EQ", "")
                ltp = float(v.get("lp", 0.0))
                prev_close = float(v.get("prev_close_price", ltp) or ltp)
                chg_pct = abs((ltp - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0
                spot_records.append(
                    {
                        "underlying": stock_code,
                        "spot_ltp": ltp,
                        "abs_move_pct": chg_pct,
                    }
                )

    if not spot_records:
        return pd.DataFrame(), []

    spot_df = pd.DataFrame(spot_records)
    spot_df = spot_df[spot_df["abs_move_pct"] >= min_spot_move_pct]
    spot_df = spot_df.sort_values(by="abs_move_pct", ascending=False).head(max_stocks_to_scan)

    if spot_df.empty:
        return pd.DataFrame(), []

    selected_stocks = spot_df["underlying"].tolist()
    today_ist = pd.Timestamp.now(tz="Asia/Kolkata").date()
    contract_frames = []

    for row in spot_df.itertuples(index=False):
        stk = row.underlying
        ltp = row.spot_ltp

        sub = master[master["underlying"] == stk].copy()
        if sub.empty:
            continue

        sub["expiry_date"] = sub["expiry_dt"].dt.date
        nearest_expiry_date = sub["expiry_date"].min()
        is_expiry = nearest_expiry_date == today_ist

        exp_sub = sub[sub["expiry_date"] == nearest_expiry_date].copy()
        unique_strikes = np.sort(exp_sub["strike"].dropna().unique())
        if len(unique_strikes) < 2:
            continue

        diffs = np.diff(unique_strikes)
        step = float(np.median(diffs[diffs > 0])) if np.any(diffs > 0) else 10.0

        atm_idx = int(np.argmin(np.abs(unique_strikes - ltp)))
        low_i = max(0, atm_idx - strike_range)
        high_i = min(len(unique_strikes), atm_idx + strike_range + 1)
        target_strikes = unique_strikes[low_i:high_i]

        both_legs = (
            exp_sub[exp_sub["strike"].isin(target_strikes)]
            .sort_values(by="symbol")
            .drop_duplicates(subset=["tv_symbol"], keep="first")
            .copy()
        )

        ce_map = both_legs[both_legs["opt_type"] == "CE"].set_index("strike")["symbol"].to_dict()
        pe_map = both_legs[both_legs["opt_type"] == "PE"].set_index("strike")["symbol"].to_dict()

        both_legs["twin_symbol"] = both_legs.apply(
            lambda r: pe_map.get(r["strike"], "") if r["opt_type"] == "CE" else ce_map.get(r["strike"], ""),
            axis=1,
        )

        if opt_filter == "CE Only":
            filtered_legs = both_legs[both_legs["opt_type"] == "CE"].copy()
        elif opt_filter == "PE Only":
            filtered_legs = both_legs[both_legs["opt_type"] == "PE"].copy()
        else:
            filtered_legs = both_legs.copy()

        filtered_legs["spot_ltp"] = ltp
        filtered_legs["step"] = step
        filtered_legs["is_expiry_day"] = is_expiry

        contract_frames.append(
            filtered_legs[
                [
                    "symbol",
                    "twin_symbol",
                    "tv_symbol",
                    "underlying",
                    "opt_type",
                    "strike",
                    "spot_ltp",
                    "step",
                    "is_expiry_day",
                    "lot_size",
                ]
            ]
        )

    if not contract_frames:
        return pd.DataFrame(), []

    all_stock_contracts = (
        pd.concat(contract_frames, ignore_index=True)
        .drop_duplicates(subset=["tv_symbol"])
        .reset_index(drop=True)
    )
    return all_stock_contracts, selected_stocks

def evaluate_post_outcome(df: pd.DataFrame, bar_idx: int, bar_date, entry: float, sl: float, t1: float, t2: float):
    """Walks forward bar-by-bar with Breakeven Trailing SL once T1 is achieved."""
    future_bars = df.iloc[bar_idx + 1 :]
    same_day_future = future_bars[future_bars["date_only"] == bar_date]

    if same_day_future.empty:
        return entry, "⏳ Active / Open"

    post_high = round(float(same_day_future["high"].max()), 2)
    hit_t1 = False
    active_sl = sl

    for _, fbar in same_day_future.iterrows():
        bar_low = float(fbar["low"])
        bar_high = float(fbar["high"])

        if bar_low <= active_sl:
            if hit_t1:
                return post_high, "✅ Hit T1 (1:1.5)"
            return post_high, "❌ Hit SL"

        if bar_high >= t2:
            return post_high, "✅ Hit T2 (1:2)"
        if bar_high >= t1 and not hit_t1:
            hit_t1 = True
            active_sl = entry  # Trail SL to breakeven cost once T1 is reached

    if hit_t1:
        return post_high, "✅ Hit T1 (1:1.5)"
    return post_high, "⏳ Active / Open"

def evaluate_ce_pe_crossover(
    own_df: pd.DataFrame,
    twin_df: pd.DataFrame | None,
    bar_idx: int,
    lookback: int,
) -> tuple[str, float, float]:
    """Compares active leg (CE or PE) against its opposite strike twin around bar_idx."""
    if twin_df is None or twin_df.empty:
        return "—", 0.0, 1.0

    curr_ts = int(own_df.iloc[bar_idx]["timestamp"])
    own_curr = float(own_df.iloc[bar_idx]["close"])

    twin_match = twin_df[twin_df["timestamp"] == curr_ts]
    if twin_match.empty:
        return "—", 0.0, 1.0

    twin_curr = float(twin_match.iloc[0]["close"])
    own_twin_ratio = own_curr / max(twin_curr, 0.5)

    prior_slice = own_df.iloc[max(0, bar_idx - lookback) : bar_idx]
    was_below_prior = False
    if not prior_slice.empty:
        merged_prior = pd.merge(
            prior_slice[["timestamp", "close"]],
            twin_df[["timestamp", "close"]],
            on="timestamp",
            suffixes=("_own", "_twin"),
        )
        if not merged_prior.empty:
            was_below_prior = bool((merged_prior["close_own"] <= merged_prior["close_twin"]).any())

    crossed_next_bar = False
    if bar_idx + 1 < len(own_df):
        next_ts = int(own_df.iloc[bar_idx + 1]["timestamp"])
        own_next = float(own_df.iloc[bar_idx + 1]["close"])
        twin_next_match = twin_df[twin_df["timestamp"] == next_ts]
        if not twin_next_match.empty:
            twin_next = float(twin_next_match.iloc[0]["close"])
            if own_curr <= twin_curr and own_next > twin_next:
                crossed_next_bar = True

    spread_pct = abs(own_curr - twin_curr) / max(twin_curr, 1.0)

    if own_curr > twin_curr and was_below_prior:
        return f"⚔️ CROSSED ({own_curr:.1f} > {twin_curr:.1f})", 1.0, own_twin_ratio
    if crossed_next_bar:
        return f"⚔️ CROSS +1 Bar ({own_curr:.1f} vs {twin_curr:.1f})", 0.95, own_twin_ratio
    if own_curr <= twin_curr and spread_pct <= 0.30:
        return f"🔥 CONVERGING ({own_curr:.1f} vs {twin_curr:.1f})", 0.75, own_twin_ratio
    if own_curr > twin_curr:
        return f"✅ ITM Lead ({own_curr:.1f} > {twin_curr:.1f})", 0.35, own_twin_ratio
    return f"⏳ OTM ({own_curr:.1f} < {twin_curr:.1f})", 0.10, own_twin_ratio

def compute_trade_points_and_pnl(df: pd.DataFrame) -> pd.DataFrame:
    """Calculates realized option points and 1-lot rupee P&L for every row."""
    out = df.copy()
    if "lot_size" not in out.columns:
        out["lot_size"] = out["Index"].map(DEFAULT_INDEX_LOT_SIZES).fillna(1).astype(int)

    def calc_pts(r):
        outcome = str(r["Outcome"])
        entry = float(r["Entry (Close)"])
        sl = float(r["SL"])
        t1 = float(r["Target 1 (1:1.5)"])
        t2 = float(r["Target 2 (1:2)"])

        if "Hit T2" in outcome:
            return round(t2 - entry, 2)
        if "Hit T1" in outcome:
            return round(t1 - entry, 2)
        if "Hit SL" in outcome:
            return round(sl - entry, 2)
        return 0.0

    out["Net Pts"] = out.apply(calc_pts, axis=1)
    out["1-Lot P&L (₹)"] = (out["Net Pts"] * out["lot_size"]).round(0).astype(int)
    return out

def apply_cluster_and_best_strike(
    df: pd.DataFrame,
    best_rule: str = "Sweet-Spot Premium (₹) + Liquidity",
    ideal_premium: float = 350.0,
    min_cluster_size: int = 3,
) -> pd.DataFrame:
    """Computes strike cluster counts, tags 1 BEST STRIKE per cluster, and computes Net Pts & P&L."""
    if df.empty:
        return df

    out = compute_trade_points_and_pnl(df)
    for col, default in [
        ("strike", np.nan),
        ("spot_ltp", np.nan),
        ("step", 100.0),
        ("is_expiry_day", False),
        ("CE/PE Cross", "—"),
        ("cross_score", 0.0),
        ("risk_pct", 10.0),
        ("own_twin_ratio", 1.0),
    ]:
        if col not in out.columns:
            out[col] = default

    group_cols = ["Index", "Opt", "Setup", "Signal Time"]
    out["cluster_count"] = out.groupby(group_cols)["TradingView Symbol"].transform("nunique")
    out["Cluster"] = out["cluster_count"].apply(
        lambda c: f"🔥 CLUSTER ({c}x)" if c >= min_cluster_size else f"Single ({c}x)"
    )

    out["is_best_strike"] = False
    out["Pick"] = ""

    cluster_mask = out["cluster_count"] >= min_cluster_size
    if cluster_mask.any():
        sub = out[cluster_mask].copy()

        max_grp_vol = sub.groupby(group_cols)["Trigger Vol"].transform("max").replace(0, 1)
        vol_norm = sub["Trigger Vol"] / max_grp_vol

        prem_diff_ratio = (sub["Entry (Close)"] - ideal_premium).abs() / max(ideal_premium, 5.0)
        base_premium = 1.0 / (1.0 + prem_diff_ratio)

        if sub["strike"].notna().all() and sub["spot_ltp"].notna().all():
            atm_steps_away = (sub["strike"] - sub["spot_ltp"]).abs() / sub["step"].replace(0, 10.0)
            base_atm = 1.0 / (1.0 + atm_steps_away)
        else:
            base_atm = base_premium

        if best_rule == "Closest to ATM Spot + Liquidity":
            rule_base = base_atm
        elif best_rule == "Hybrid (ATM on Expiry / Sweet-Spot Otherwise)":
            rule_base = np.where(sub["is_expiry_day"], base_atm, base_premium)
        else:
            rule_base = base_premium

        sub["_score"] = (rule_base * 0.50) + (vol_norm * 0.30) + (sub["cross_score"] * 0.20)

        best_indices = sub.groupby(group_cols)["_score"].idxmax()
        out.loc[best_indices, "is_best_strike"] = True
        out.loc[best_indices, "Pick"] = "⭐ BEST STRIKE"

    ordered_cols = [
        "Day",
        "Setup",
        "Confluence",
        "Cluster",
        "Pick",
        "CE/PE Cross",
        "Signal Time",
        "Index",
        "Opt",
        "TradingView Symbol",
        "Fyers Symbol",
        "Entry (Close)",
        "SL",
        "Target 1 (1:1.5)",
        "Target 2 (1:2)",
        "Day High After",
        "Outcome",
        "Net Pts",
        "1-Lot P&L (₹)",
        "Trigger Vol",
        "Est. Bar Delta",
        "rev_ts",
        "setup_code",
        "cluster_count",
        "is_best_strike",
        "cross_score",
        "risk_pct",
        "own_twin_ratio",
        "strike",
        "spot_ltp",
        "step",
        "is_expiry_day",
        "lot_size",
    ]
    existing_ordered = [c for c in ordered_cols if c in out.columns]
    out = out[existing_ordered].sort_values(
        by=["Signal Time", "cluster_count", "is_best_strike", "TradingView Symbol"],
        ascending=[False, False, False, True],
    ).reset_index(drop=True)

    return out

def scan_orderflow_setups(
    fyers,
    contracts_df: pd.DataFrame,
    setup_mode: str = "All Setups (Sweep + Absorption + Delta Surge)",
    lookback: int = 6,
    vol_mult: float = 1.2,
    max_box_pct: float = 15.0,
    min_volume: int = 10000,
    min_price: float = 20.0,
    sl_buffer_pct: float = 1.0,
    scan_scope: str = "Today Full Day (09:15 AM onwards)",
    same_day_only: bool = True,
    use_forming_bar: bool = False,
    surge_mult: float = 3.0,
    opp_trap_only: bool = True,
    max_opp_ratio: float = 10.0,
    delta_sl_cap_pct: float = 12.0,
) -> pd.DataFrame:
    """Scans 5m candles with Underlying Spot Trend Alignment for Sweep, Absorption & Delta Surge + Trap."""
    results = []
    now_ist = pd.Timestamp.now(tz="Asia/Kolkata")
    today_str = now_ist.strftime("%Y-%m-%d")
    start_date = (now_ist - timedelta(days=5)).strftime("%Y-%m-%d")

    clean_contracts = contracts_df.drop_duplicates(subset=["tv_symbol"]).reset_index(drop=True)

    symbols_to_fetch = set(clean_contracts["symbol"].dropna().tolist())
    if "twin_symbol" in clean_contracts.columns:
        symbols_to_fetch.update([s for s in clean_contracts["twin_symbol"].dropna().tolist() if s])

    history_cache: dict[str, pd.DataFrame] = {}
    fetch_list = sorted(symbols_to_fetch)

    progress = st.progress(0, text="Fetching 5m option & spot trend histories...")
    for idx, sym in enumerate(fetch_list):
        progress.progress((idx + 1) / max(len(fetch_list), 1))
        payload = {
            "symbol": sym,
            "resolution": "5",
            "date_format": "1",
            "range_from": start_date,
            "range_to": today_str,
            "cont_flag": "1",
        }
        try:
            resp = fyers.history(data=payload)
            if resp.get("s") != "ok" or not resp.get("candles"):
                continue

            df = pd.DataFrame(
                resp["candles"],
                columns=["timestamp", "open", "high", "low", "close", "volume"],
            )
            df = df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
            df["datetime"] = pd.to_datetime(
                df["timestamp"], unit="s", utc=True
            ).dt.tz_convert("Asia/Kolkata")
            df["date_only"] = df["datetime"].dt.date
            df["vol_sma"] = df["volume"].rolling(window=10).mean()
            df["avg_vol_5"] = df["volume"].rolling(window=5, min_periods=1).mean().shift(1).fillna(df["volume"])

            bar_range = (df["high"] - df["low"]).replace(0, np.nan)
            buy_vol = df["volume"] * ((df["close"] - df["low"]) / bar_range).fillna(0.5)
            sell_vol = df["volume"] * ((df["high"] - df["close"]) / bar_range).fillna(0.5)
            df["bar_delta"] = buy_vol - sell_vol
            df["body_pct"] = (df["close"] - df["open"]).abs() / bar_range.fillna(1.0)
            df["upper_wick_pct"] = (df["high"] - df[["open", "close"]].max(axis=1)) / bar_range.fillna(1.0)

            df["ema9"] = df.groupby("date_only")["close"].transform(lambda s: s.ewm(span=9, adjust=False).mean())
            df["tp"] = (df["high"] + df["low"] + df["close"]) / 3.0
            df["tp_vol"] = df["tp"] * df["volume"]
            df["cum_tp_vol"] = df.groupby("date_only")["tp_vol"].cumsum()
            df["cum_vol"] = df.groupby("date_only")["volume"].cumsum()
            df["vwap"] = df["cum_tp_vol"] / df["cum_vol"].replace(0, np.nan)

            history_cache[sym] = df
        except Exception:
            continue

    spot_trend_map = fetch_spot_trend_map(
        fyers,
        clean_contracts["underlying"].dropna().unique().tolist(),
        start_date,
        today_str,
    )
    progress.empty()

    check_sweep = "Sweep" in setup_mode
    check_absorb = "Absorption" in setup_mode
    check_delta_surge = "Delta Surge" in setup_mode

    for row in clean_contracts.itertuples(index=False):
        sym = row.symbol
        twin_sym = getattr(row, "twin_symbol", "")
        tv_sym = row.tv_symbol
        underlying = row.underlying
        opt_type = row.opt_type
        strike_val = row.strike
        spot_val = row.spot_ltp
        step_val = row.step
        expiry_flag = row.is_expiry_day
        lot_val = int(getattr(row, "lot_size", DEFAULT_INDEX_LOT_SIZES.get(underlying, 1)))

        df = history_cache.get(sym)
        if df is None or len(df) < lookback + 4:
            continue

        u_trend = spot_trend_map.get(underlying, {})
        twin_df = history_cache.get(twin_sym) if twin_sym else None
        twin_ts_map = twin_df.set_index("timestamp").to_dict("index") if (twin_df is not None and not twin_df.empty) else {}

        unique_dates = sorted(df["date_only"].unique())
        today_date = unique_dates[-1]
        yesterday_date = unique_dates[-2] if len(unique_dates) >= 2 else today_date

        end_idx = len(df) if use_forming_bar else len(df) - 1
        if scan_scope == "Latest Candle Only":
            start_idx = max(lookback + 1, end_idx - 1)
        else:
            start_idx = lookback + 1

        for i in range(start_idx, end_idx):
            curr_bar = df.iloc[i]
            bar_date = curr_bar["date_only"]

            if scan_scope == "Today Full Day (09:15 AM onwards)" and bar_date != today_date:
                continue
            if scan_scope == "Yesterday + Today" and bar_date < yesterday_date:
                continue

            if curr_bar["datetime"].hour > 15 or (
                curr_bar["datetime"].hour == 15 and curr_bar["datetime"].minute >= 30
            ):
                continue

            if curr_bar["close"] < min_price:
                continue

            # Underlying Spot Trend Alignment (CE requires Bullish Spot, PE requires Bearish Spot)
            curr_ts = int(curr_bar["timestamp"])
            if curr_ts in u_trend:
                spot_is_bullish = u_trend[curr_ts]
                if opt_type == "CE" and not spot_is_bullish:
                    continue
                if opt_type == "PE" and spot_is_bullish:
                    continue

            prev_bar = df.iloc[i - 1]
            prev2_bar = df.iloc[i - 2]
            prior_window = df.iloc[i - 1 - lookback : i - 1]

            # 1. LIQUIDITY SWEEP + BULLISH RECLAIM
            if check_sweep:
                sweep_same_day_ok = True
                if same_day_only:
                    if prev_bar["date_only"] != bar_date or (prior_window["date_only"] != bar_date).any():
                        sweep_same_day_ok = False

                if sweep_same_day_ok:
                    swing_low = prior_window["low"].min()
                    max_bar_vol = max(prev_bar["volume"], curr_bar["volume"])

                    if max_bar_vol >= min_volume:
                        swept_low = prev_bar["low"] < swing_low
                        sweep_vol_ok = prev_bar["volume"] >= (prev_bar["vol_sma"] * vol_mult)
                        reclaimed = (
                            curr_bar["close"] > curr_bar["open"]
                            and curr_bar["close"] > swing_low
                        )
                        rev_vol_ok = curr_bar["volume"] >= (curr_bar["vol_sma"] * vol_mult)

                        if swept_low and reclaimed and (sweep_vol_ok or rev_vol_ok):
                            entry = round(curr_bar["close"], 2)
                            raw_sl = float(prev_bar["low"])
                            sl = round(raw_sl * (1.0 - (sl_buffer_pct / 100.0)), 2)
                            risk = max(entry - sl, 0.5)
                            risk_pct = (risk / max(entry, 1.0)) * 100.0
                            t1 = round(entry + (risk * 1.5), 2)
                            t2 = round(entry + (risk * 2.0), 2)
                            post_high, outcome = evaluate_post_outcome(df, i, bar_date, entry, sl, t1, t2)
                            cross_label, cross_score, own_twin_ratio = evaluate_ce_pe_crossover(df, twin_df, i, lookback)

                            results.append(
                                {
                                    "Day": "Today" if bar_date == today_date else "Yesterday",
                                    "Setup": "💧 Liquidity Sweep",
                                    "CE/PE Cross": cross_label,
                                    "Signal Time": curr_bar["datetime"].strftime("%d-%b %H:%M"),
                                    "Index": underlying,
                                    "Opt": opt_type,
                                    "TradingView Symbol": tv_sym,
                                    "Fyers Symbol": sym,
                                    "Entry (Close)": entry,
                                    "SL": sl,
                                    "Target 1 (1:1.5)": t1,
                                    "Target 2 (1:2)": t2,
                                    "Day High After": post_high,
                                    "Outcome": outcome,
                                    "Trigger Vol": int(curr_bar["volume"]),
                                    "Est. Bar Delta": int(curr_bar["bar_delta"]),
                                    "rev_ts": curr_ts,
                                    "setup_code": "SWEEP",
                                    "cross_score": cross_score,
                                    "risk_pct": risk_pct,
                                    "own_twin_ratio": own_twin_ratio,
                                    "strike": strike_val,
                                    "spot_ltp": spot_val,
                                    "step": step_val,
                                    "is_expiry_day": expiry_flag,
                                    "lot_size": lot_val,
                                }
                            )

            # 2. PASSIVE ABSORPTION + POSITIVE DELTA BREAKOUT
            if check_absorb:
                absorb_window = df.iloc[i - lookback : i]
                absorb_same_day_ok = True
                if same_day_only and (absorb_window["date_only"] != bar_date).any():
                    absorb_same_day_ok = False

                if absorb_same_day_ok and curr_bar["volume"] >= min_volume:
                    box_high = absorb_window["high"].max()
                    box_low = absorb_window["low"].min()
                    box_range_pct = ((box_high - box_low) / max(box_low, 0.5)) * 100.0

                    prior_cum_delta = absorb_window["bar_delta"].sum()
                    max_neg_delta = abs(absorb_window["bar_delta"].min())

                    cond_absorbed = (prior_cum_delta < 0) and (box_range_pct <= max_box_pct)
                    cond_delta_flip = (curr_bar["bar_delta"] > 0) and (
                        curr_bar["bar_delta"] >= max_neg_delta * 0.25
                    )
                    cond_vol_surge = curr_bar["volume"] >= (curr_bar["vol_sma"] * vol_mult)
                    cond_breakout = (curr_bar["close"] > box_high) and (curr_bar["close"] > curr_bar["open"])
                    cond_vwap = pd.isna(curr_bar["vwap"]) or (curr_bar["close"] > curr_bar["vwap"])

                    if cond_absorbed and cond_delta_flip and cond_vol_surge and cond_breakout and cond_vwap:
                        entry = round(curr_bar["close"], 2)
                        raw_sl = float(max(box_low, curr_bar["low"] - (entry - curr_bar["low"]) * 0.25))
                        sl = round(raw_sl * (1.0 - (sl_buffer_pct / 100.0)), 2)
                        risk = max(entry - sl, 0.5)
                        risk_pct = (risk / max(entry, 1.0)) * 100.0
                        t1 = round(entry + (risk * 1.5), 2)
                        t2 = round(entry + (risk * 2.0), 2)
                        post_high, outcome = evaluate_post_outcome(df, i, bar_date, entry, sl, t1, t2)
                        cross_label, cross_score, own_twin_ratio = evaluate_ce_pe_crossover(df, twin_df, i, lookback)

                        results.append(
                            {
                                "Day": "Today" if bar_date == today_date else "Yesterday",
                                "Setup": "🧲 Absorption Breakout",
                                "CE/PE Cross": cross_label,
                                "Signal Time": curr_bar["datetime"].strftime("%d-%b %H:%M"),
                                "Index": underlying,
                                "Opt": opt_type,
                                "TradingView Symbol": tv_sym,
                                "Fyers Symbol": sym,
                                "Entry (Close)": entry,
                                "SL": sl,
                                "Target 1 (1:1.5)": t1,
                                "Target 2 (1:2)": t2,
                                "Day High After": post_high,
                                "Outcome": outcome,
                                "Trigger Vol": int(curr_bar["volume"]),
                                "Est. Bar Delta": int(curr_bar["bar_delta"]),
                                "rev_ts": curr_ts,
                                "setup_code": "ABSORB",
                                "cross_score": cross_score,
                                "risk_pct": risk_pct,
                                "own_twin_ratio": own_twin_ratio,
                                "strike": strike_val,
                                "spot_ltp": spot_val,
                                "step": step_val,
                                "is_expiry_day": expiry_flag,
                                "lot_size": lot_val,
                            }
                        )

            # 3. DELTA SURGE + OPPOSITE-LEG TRAP
            if check_delta_surge and curr_bar["volume"] >= min_volume:
                same_day_surge_ok = (not same_day_only) or (prev_bar["date_only"] == bar_date)
                prev_ts = int(prev_bar["timestamp"])

                twin_curr = twin_ts_map.get(curr_ts)
                twin_prev = twin_ts_map.get(prev_ts)

                if same_day_surge_ok and twin_curr is not None and twin_prev is not None:
                    twin_close = float(twin_curr["close"])
                    price_parity_ok = (curr_bar["close"] / max(twin_close, 1.0)) <= max_opp_ratio

                    absorption_ok = (
                        prev_bar["bar_delta"] <= 0
                        or prev2_bar["bar_delta"] < 0
                        or (pd.notna(prev_bar["vwap"]) and prev_bar["close"] <= prev_bar["vwap"])
                    )
                    base_delta = max(abs(float(prev_bar["bar_delta"])), float(curr_bar["avg_vol_5"]) * 0.12)

                    cond_surge = (
                        price_parity_ok
                        and absorption_ok
                        and curr_bar["close"] > prev_bar["high"]
                        and curr_bar["body_pct"] >= 0.45
                        and curr_bar["bar_delta"] > 0
                        and curr_bar["bar_delta"] >= (base_delta * surge_mult)
                        and curr_bar["volume"] >= (curr_bar["avg_vol_5"] * vol_mult)
                        and (pd.isna(curr_bar["vwap"]) or curr_bar["close"] > curr_bar["vwap"])
                        and curr_bar["close"] > curr_bar["ema9"]
                    )

                    opp_trapped = (
                        float(twin_curr["close"]) < float(twin_curr["open"])
                        and (
                            float(twin_curr["close"]) < float(twin_prev["low"])
                            or (pd.notna(twin_curr.get("vwap")) and float(twin_curr["close"]) < float(twin_curr["vwap"]))
                            or float(twin_curr.get("upper_wick_pct", 0.0)) > 0.35
                        )
                    )

                    if cond_surge and (not opp_trap_only or opp_trapped):
                        entry = round(float(curr_bar["close"]), 2)
                        raw_sl = float(min(prev_bar["low"], curr_bar["low"])) * (1.0 - (sl_buffer_pct / 100.0))
                        capped_sl = entry * (1.0 - (delta_sl_cap_pct / 100.0))
                        sl = round(max(raw_sl, capped_sl), 2)
                        risk = max(entry - sl, 1.5)
                        risk_pct = (risk / max(entry, 1.0)) * 100.0
                        t1 = round(entry + (risk * 1.5), 2)
                        t2 = round(entry + (risk * 2.0), 2)
                        post_high, outcome = evaluate_post_outcome(df, i, bar_date, entry, sl, t1, t2)
                        cross_label, cross_score, own_twin_ratio = evaluate_ce_pe_crossover(df, twin_df, i, lookback)

                        results.append(
                            {
                                "Day": "Today" if bar_date == today_date else "Yesterday",
                                "Setup": "⚡ Delta Surge + Trap" if opp_trapped else "⚡ Delta Surge",
                                "CE/PE Cross": cross_label,
                                "Signal Time": curr_bar["datetime"].strftime("%d-%b %H:%M"),
                                "Index": underlying,
                                "Opt": opt_type,
                                "TradingView Symbol": tv_sym,
                                "Fyers Symbol": sym,
                                "Entry (Close)": entry,
                                "SL": sl,
                                "Target 1 (1:1.5)": t1,
                                "Target 2 (1:2)": t2,
                                "Day High After": post_high,
                                "Outcome": outcome,
                                "Trigger Vol": int(curr_bar["volume"]),
                                "Est. Bar Delta": int(curr_bar["bar_delta"]),
                                "rev_ts": curr_ts,
                                "setup_code": "DELTA_SURGE",
                                "cross_score": cross_score,
                                "risk_pct": risk_pct,
                                "own_twin_ratio": own_twin_ratio,
                                "strike": strike_val,
                                "spot_ltp": spot_val,
                                "step": step_val,
                                "is_expiry_day": expiry_flag,
                                "lot_size": lot_val,
                            }
                        )

    res_df = pd.DataFrame(results)
    if not res_df.empty:
        res_df = (
            res_df.sort_values(by=["Day High After"], ascending=True)
            .drop_duplicates(subset=["TradingView Symbol", "Setup", "rev_ts"], keep="first")
            .reset_index(drop=True)
        )
    return res_df

def build_pine_payload(df: pd.DataFrame, keep_mode: str = "first") -> str:
    """Builds pipe-separated string: SYMBOL,ENTRY,SL,T1,T2,UNIX_MS,TIME_STR,SETUP_CODE,BEST_FLAG"""
    sorted_df = df.sort_values(by=["is_best_strike"], ascending=False) if "is_best_strike" in df.columns else df
    dedup_df = sorted_df.drop_duplicates(subset=["TradingView Symbol"], keep=keep_mode)
    entries = []
    for _, r in dedup_df.iterrows():
        clean_tv = str(r["TradingView Symbol"]).split(":")[-1]
        ts_ms = int(r["rev_ts"]) * 1000
        time_only = str(r["Signal Time"]).split(" ")[-1]
        s_code = str(r.get("setup_code", "SWEEP"))
        best_flag = "BEST" if bool(r.get("is_best_strike", False)) else "REG"
        entries.append(
            f"{clean_tv},{r['Entry (Close)']},{r['SL']},{r['Target 1 (1:1.5)']},{r['Target 2 (1:2)']},{ts_ms},{time_only},{s_code},{best_flag}"
        )
    return "|".join(entries)

def render_pnl_summary_card(df: pd.DataFrame, scope_label: str = "Filtered Setups"):
    """Renders a live KPI summary card showing Win Rate, Gross Won/Lost Points, Net Points, and 1-Lot Net P&L."""
    if df.empty:
        return

    t2_cnt = int((df["Outcome"] == "✅ Hit T2 (1:2)").sum())
    t1_cnt = int((df["Outcome"] == "✅ Hit T1 (1:1.5)").sum())
    sl_cnt = int((df["Outcome"] == "❌ Hit SL").sum())
    open_cnt = int((df["Outcome"] == "⏳ Active / Open").sum())

    closed_cnt = t2_cnt + t1_cnt + sl_cnt
    win_rate = ((t2_cnt + t1_cnt) / closed_cnt * 100.0) if closed_cnt > 0 else 0.0

    gross_won_pts = float(df[df["Net Pts"] > 0]["Net Pts"].sum())
    gross_lost_pts = float(df[df["Net Pts"] < 0]["Net Pts"].sum())
    net_pts = float(df["Net Pts"].sum())
    net_pnl_rs = int(df["1-Lot P&L (₹)"].sum())

    with st.container(border=True):
        st.markdown(f"#### 💰 Live Net Points & 1-Lot P&L Summary — *{scope_label}*")
        m1, m2, m3, m4, m5, m6 = st.columns(6)
        m1.metric(
            label="Closed Trades (W / L)",
            value=f"{closed_cnt} ({t2_cnt + t1_cnt}W / {sl_cnt}L)",
            delta=f"{open_cnt} Open" if open_cnt > 0 else "All Closed",
            delta_color="off",
        )
        m2.metric(
            label="Win Rate (%)",
            value=f"{win_rate:.1f}%",
            delta=f"T2: {t2_cnt} | T1: {t1_cnt}",
        )
        m3.metric(
            label="Gross Points Won",
            value=f"+{gross_won_pts:,.2f} pts",
        )
        m4.metric(
            label="Gross Points Lost",
            value=f"{gross_lost_pts:,.2f} pts",
        )
        m5.metric(
            label="Net Points Captured",
            value=f"{net_pts:+,.2f} pts",
            delta="Profit" if net_pts >= 0 else "Loss",
            delta_color="normal" if net_pts >= 0 else "inverse",
        )
        m6.metric(
            label="Est. 1-Lot Net P&L",
            value=f"₹{net_pnl_rs:+,}",
            delta="Before Brokerage",
            delta_color="normal" if net_pnl_rs >= 0 else "inverse",
        )

def render_results_section(
    raw_df: pd.DataFrame,
    group_labels: list[str],
    best_rule: str,
    ideal_prem: float,
    min_cluster_size: int,
    prefix_key: str,
    entity_col_label: str = "Index",
    min_anti_hunt_risk_pct: float = 6.0,
    enable_strict_toggles: bool = False,
    strict_min_price: float = 15.0,
    strict_min_vol: int = 5000,
):
    """Shared results table, Anti-SL-Hunt filter, Live P&L Card, cluster/best/cross filters, and TradingView exports."""
    if raw_df.empty or not group_labels:
        return

    working_df = raw_df.copy()

    if "risk_pct" not in working_df.columns:
        working_df["risk_pct"] = (
            (working_df["Entry (Close)"] - working_df["SL"])
            / working_df["Entry (Close)"].replace(0, 1.0)
        ) * 100.0
    if "own_twin_ratio" not in working_df.columns:
        working_df["own_twin_ratio"] = 1.0

    if enable_strict_toggles:
        tcol1, tcol2, tcol3 = st.columns(3)
        with tcol1:
            anti_sl_hunt = st.checkbox(
                f"🛡️ Anti-SL-Hunt Filter (Risk ≥ {min_anti_hunt_risk_pct:.0f}%, Delta > 0, No Deep-ITM Chase)",
                value=True,
                key=f"{prefix_key}_antihunt",
            )
        with tcol2:
            enforce_price = st.checkbox(
                f"💰 Enforce Min Option Price ≥ ₹{strict_min_price:.0f}",
                value=False,
                key=f"{prefix_key}_enf_p",
            )
        with tcol3:
            enforce_vol = st.checkbox(
                f"📊 Enforce Min Trigger Volume ≥ {strict_min_vol:,}",
                value=False,
                key=f"{prefix_key}_enf_v",
            )
        if enforce_price:
            working_df = working_df[working_df["Entry (Close)"] >= strict_min_price]
        if enforce_vol:
            working_df = working_df[working_df["Trigger Vol"] >= strict_min_vol]
    else:
        anti_sl_hunt = st.checkbox(
            f"🛡️ Anti-SL-Hunt Filter (Risk ≥ {min_anti_hunt_risk_pct:.0f}%, Delta > 0, No Deep-ITM Chase)",
            value=False,
            key=f"{prefix_key}_antihunt",
        )

    if anti_sl_hunt:
        working_df = working_df[
            (working_df["risk_pct"] >= min_anti_hunt_risk_pct)
            & (working_df["Est. Bar Delta"] > 0)
            & (working_df["own_twin_ratio"] <= 2.5)
        ]

    if working_df.empty:
        st.warning("No setups remain after applying the active filter toggles.")
        return

    hits_df = apply_cluster_and_best_strike(
        working_df,
        best_rule=best_rule,
        ideal_premium=ideal_prem,
        min_cluster_size=min_cluster_size,
    )

    fcol1, fcol2, fcol3 = st.columns(3)
    with fcol1:
        cluster_only = st.checkbox(
            f"🔥 Cluster Signals Only ({min_cluster_size}+ Strikes)",
            value=False,
            key=f"{prefix_key}_clust",
        )
    with fcol2:
        best_only = st.checkbox(
            "⭐ Best Strikes Only (1 Top Pick/Cluster)",
            value=False,
            key=f"{prefix_key}_best",
        )
    with fcol3:
        cross_only = st.checkbox(
            "⚔️ CE/PE Crossed or Converging Only",
            value=False,
            key=f"{prefix_key}_cross",
        )

    filtered_df = hits_df.copy()
    if cluster_only:
        filtered_df = filtered_df[filtered_df["cluster_count"] >= min_cluster_size]
    if best_only:
        filtered_df = filtered_df[filtered_df["is_best_strike"]]
    if cross_only:
        filtered_df = filtered_df[filtered_df["cross_score"] >= 0.75]
    filtered_df = filtered_df.reset_index(drop=True)

    render_pnl_summary_card(filtered_df, scope_label=f"All Active {entity_col_label} Filters")

    hide_cols = [
        "rev_ts",
        "setup_code",
        "cluster_count",
        "is_best_strike",
        "cross_score",
        "risk_pct",
        "own_twin_ratio",
        "Opt",
        "strike",
        "spot_ltp",
        "step",
        "is_expiry_day",
        "lot_size",
    ]

    active_tabs = [
        lbl for lbl in group_labels
        if prefix_key == "idx" or len(filtered_df[filtered_df["Index"] == lbl]) > 0
    ]

    tab_names = [f"All ({len(filtered_df)})"] + [
        f"{lbl} ({len(filtered_df[filtered_df['Index'] == lbl])})"
        for lbl in active_tabs
    ]
    tabs = st.tabs(tab_names)

    with tabs[0]:
        if filtered_df.empty:
            st.info("No setups match the current filter selection.")
        else:
            display_all = filtered_df.drop(columns=hide_cols, errors="ignore").rename(
                columns={"Index": entity_col_label}
            )
            st.dataframe(display_all, use_container_width=True)
            all_tv_syms = filtered_df["TradingView Symbol"].drop_duplicates().tolist()
            st.download_button(
                label="📥 Export All TradingView Watchlist (.txt)",
                data="\n".join(all_tv_syms),
                file_name=f"{prefix_key}_all_orderflow_{datetime.now().strftime('%H%M')}.txt",
                mime="text/plain",
                key=f"{prefix_key}_dl_all",
            )
            with st.expander("📋 Copy Levels for TradingView Indicator (Entry, SL, T1, T2)"):
                mode_all = st.radio(
                    "Signal Priority per Strike:",
                    ["Latest Setup of Day", "First Morning Setup"],
                    horizontal=True,
                    key=f"{prefix_key}_mode_all",
                )
                keep_all = "first" if mode_all == "Latest Setup of Day" else "last"
                st.code(build_pine_payload(filtered_df, keep_all), language="text")

    for tab_idx, lbl in enumerate(active_tabs, start=1):
        with tabs[tab_idx]:
            sub_df = filtered_df[filtered_df["Index"] == lbl].reset_index(drop=True)
            if sub_df.empty:
                st.info(f"No {lbl} setups matched your current filters.")
            else:
                render_pnl_summary_card(sub_df, scope_label=f"{lbl} Only")
                display_sub = sub_df.drop(columns=hide_cols, errors="ignore").rename(
                    columns={"Index": entity_col_label}
                )
                st.dataframe(display_sub, use_container_width=True)
                lbl_tv_syms = sub_df["TradingView Symbol"].drop_duplicates().tolist()
                st.download_button(
                    label=f"📥 Export {lbl} TradingView Watchlist (.txt)",
                    data="\n".join(lbl_tv_syms),
                    file_name=f"{lbl.lower()}_orderflow_{datetime.now().strftime('%H%M')}.txt",
                    mime="text/plain",
                    key=f"{prefix_key}_dl_{lbl}",
                )
                with st.expander(f"📋 Copy {lbl} Levels for TradingView Indicator"):
                    mode_lbl = st.radio(
                        "Signal Priority per Strike:",
                        ["Latest Setup of Day", "First Morning Setup"],
                        horizontal=True,
                        key=f"{prefix_key}_mode_{lbl}",
                    )
                    keep_lbl = "first" if mode_lbl == "Latest Setup of Day" else "last"
                    st.code(build_pine_payload(sub_df, keep_lbl), language="text")
st.title("Unified Liquidity Sweep, Absorption & Delta Surge Scanner (5m)")
st.caption(
    "Scans 09:15 AM onwards & yesterday's sessions for stop-loss sweeps, passive absorption breakouts, 3x-10x Delta Surges + Opposite-Leg Traps, multi-strike clusters, and CE/PE crossovers."
)

main_tab_index, main_tab_stocks, main_tab_custom = st.tabs(
    [
        "📊 Index Options (NIFTY / BANKNIFTY / SENSEX)",
        "📈 F&O Stocks Momentum Scanner",
        "🎯 Custom Stock Watchlist (1–10 Stocks)",
    ]
)

# --- TAB 1: INDEX OPTIONS SCANNER ---
with main_tab_index:
    col1, col2, col3, col4, col5 = st.columns(5)
    with col1:
        selected_indices = st.multiselect(
            "Select Indices",
            ["NIFTY", "BANKNIFTY", "SENSEX", "BANKEX"],
            default=["NIFTY", "SENSEX"],
            key="idx_select",
        )
    with col2:
        setup_mode_filter = st.selectbox(
            "Order Flow Setup",
            [
                "All Setups (Sweep + Absorption + Delta Surge)",
                "Delta Surge + Trap Only",
                "Sweep + Absorption Only",
                "Liquidity Sweep Only",
                "Absorption Breakout Only",
            ],
            index=0,
            key="idx_setup",
        )
    with col3:
        opt_type_filter = st.selectbox(
            "Option Type",
            ["All (CE & PE)", "CE Only", "PE Only"],
            index=0,
            key="idx_opt",
        )
    with col4:
        scan_scope = st.selectbox(
            "Scan Window",
            [
                "Today Full Day (09:15 AM onwards)",
                "Yesterday + Today",
                "Latest Candle Only",
            ],
            index=0,
            key="idx_scope",
        )
    with col5:
        strike_spread = st.slider("ATM +/- Strikes", min_value=2, max_value=8, value=5, key="idx_spread")

    col6, col7, col8, col9, col10, col11, col12 = st.columns(7)
    with col6:
        min_price_filter = st.number_input("Min Price (₹)", min_value=0.0, max_value=500.0, value=20.0, step=5.0, key="idx_min_p")
    with col7:
        best_strike_rule = st.selectbox(
            "Best Strike Rule",
            [
                "Sweet-Spot Premium (₹) + Liquidity",
                "Closest to ATM Spot + Liquidity",
                "Hybrid (ATM on Expiry / Sweet-Spot Otherwise)",
            ],
            index=0,
            key="idx_best_rule",
        )
    with col8:
        ideal_prem_target = st.number_input("Ideal Premium (₹)", min_value=50.0, max_value=1500.0, value=350.0, step=50.0, key="idx_ideal_p")
    with col9:
        min_vol_filter = st.number_input("Min Volume", min_value=0, max_value=500000, value=25000, step=2500, key="idx_min_v")
    with col10:
        lookback_bars = st.number_input("Lookback (5m)", min_value=3, max_value=20, value=6, key="idx_lb")
    with col11:
        vol_multiplier = st.number_input("Vol Mult", min_value=0.8, max_value=3.0, value=1.2, step=0.1, key="idx_vm")
    with col12:
        max_box_range_pct = st.number_input("Max Box (%)", min_value=3.0, max_value=40.0, value=15.0, step=1.0, key="idx_box")

    chk1, chk2, chk3 = st.columns([1, 1, 2])
    with chk1:
        sl_buf_idx = st.number_input(
            "SL Buffer (%)",
            min_value=0.0,
            max_value=10.0,
            value=1.0,
            step=0.5,
            key="idx_sl_buf",
            help="Pads SL slightly below raw candle low to prevent exact double-bottom wick stop-outs.",
        )
    with chk2:
        st.write("")
        same_day_only = st.checkbox("Same-Day Lookback", value=True, key="idx_sameday")
    with chk3:
        st.write("")
        use_live_bar = st.checkbox("Include forming bar", value=False, key="idx_forming")

    if st.button("Scan Active Option Strikes", type="primary", key="idx_scan_btn"):
        if not st.session_state["fyers_app_id"] or not st.session_state["fyers_access_token"]:
            st.warning("Please enter your Fyers App ID and Active Access Token in the sidebar first.")
        elif not selected_indices:
            st.warning("Please select at least one index.")
        else:
            fyers = get_fyers_client()
            contract_frames = []

            with st.spinner("Fetching live spot prices & building ATM option strikes..."):
                for idx_name in selected_indices:
                    df_strikes = get_active_atm_strikes(fyers, idx_name, strike_spread, opt_type_filter)
                    if not df_strikes.empty:
                        contract_frames.append(df_strikes)

            if not contract_frames:
                st.error("No active option symbols found. Verify your Fyers token is active.")
            else:
                all_contracts = pd.concat(contract_frames, ignore_index=True).drop_duplicates(subset=["tv_symbol"])
                st.info(f"Scanning {len(all_contracts)} unique active contracts | {setup_mode_filter} | Price ≥ ₹{min_price_filter}...")
                st.session_state["scan_hits_df"] = scan_orderflow_setups(
                    fyers,
                    all_contracts,
                    setup_mode=setup_mode_filter,
                    lookback=lookback_bars,
                    vol_mult=vol_multiplier,
                    max_box_pct=max_box_range_pct,
                    min_volume=min_vol_filter,
                    min_price=min_price_filter,
                    sl_buffer_pct=sl_buf_idx,
                    scan_scope=scan_scope,
                    same_day_only=same_day_only,
                    use_forming_bar=use_live_bar,
                    surge_mult=delta_surge_mult,
                    opp_trap_only=require_opp_trap,
                    max_opp_ratio=min_opp_price_ratio,
                    delta_sl_cap_pct=max_delta_sl_pct,
                )
                st.session_state["scan_indices"] = selected_indices
                if st.session_state["scan_hits_df"].empty:
                    st.warning("No setups matched your current filters.")

    render_results_section(
        raw_df=st.session_state["scan_hits_df"],
        group_labels=st.session_state["scan_indices"],
        best_rule=best_strike_rule,
        ideal_prem=ideal_prem_target,
        min_cluster_size=3,
        prefix_key="idx",
        entity_col_label="Index",
        min_anti_hunt_risk_pct=6.0,
        enable_strict_toggles=False,
    )

# --- TAB 2: F&O STOCKS OPTIONS SCANNER ---
with main_tab_stocks:
    st.caption(
        "Pre-filters F&O stocks by intraday spot momentum, derives exact strike steps automatically from NSE_FO, and scans monthly ATM ± N strikes."
    )

    master_preview = load_fyers_option_masters()
    if not master_preview.empty:
        available_stocks = sorted(
            [
                u for u in master_preview["underlying"].dropna().unique()
                if u not in ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "SENSEX", "BANKEX"]
            ]
        )
    else:
        available_stocks = DEFAULT_FO_STOCKS

    default_selection = [s for s in DEFAULT_FO_STOCKS if s in available_stocks]

    scan_all_fo = st.checkbox(
        f"Scan All {len(available_stocks)} Active NSE F&O Stocks (1-Click Full Universe — ranks all & scans Top N movers)",
        value=False,
        key="stk_all_universe",
    )

    scol1, scol2, scol3, scol4 = st.columns([2, 1, 1, 1])
    with scol1:
        if scan_all_fo:
            selected_stocks = available_stocks
            st.info(f"Full NSE F&O Universe Active ({len(selected_stocks)} stocks queued for momentum ranking).")
        else:
            selected_stocks = st.multiselect("F&O Stock Basket", options=available_stocks, default=default_selection, key="stk_select")
    with scol2:
        stk_setup_mode = st.selectbox(
            "Order Flow Setup",
            [
                "All Setups (Sweep + Absorption + Delta Surge)",
                "Delta Surge + Trap Only",
                "Sweep + Absorption Only",
                "Liquidity Sweep Only",
                "Absorption Breakout Only",
            ],
            index=0,
            key="stk_setup",
        )
    with scol3:
        stk_opt_filter = st.selectbox("Option Type", ["All (CE & PE)", "CE Only", "PE Only"], index=0, key="stk_opt")
    with scol4:
        stk_scan_scope = st.selectbox(
            "Scan Window",
            [
                "Today Full Day (09:15 AM onwards)",
                "Yesterday + Today",
                "Latest Candle Only",
            ],
            index=0,
            key="stk_scope",
        )

    scol5, scol6, scol7, scol8, scol9, scol10, scol11 = st.columns(7)
    with scol5:
        stk_min_move = st.number_input("Min Spot Move (%)", min_value=0.0, max_value=10.0, value=0.75, step=0.25, key="stk_move")
    with scol6:
        stk_max_stocks = st.number_input("Max Top Stocks", min_value=3, max_value=40, value=15, step=1, key="stk_max")
    with scol7:
        stk_strike_spread = st.slider("ATM +/- Strikes", min_value=1, max_value=4, value=2, key="stk_spread")
    with scol8:
        stk_min_price = st.number_input("Min Price (₹)", min_value=1.0, max_value=300.0, value=15.0, step=1.0, key="stk_min_p")
    with scol9:
        stk_ideal_prem = st.number_input("Ideal Premium (₹)", min_value=5.0, max_value=500.0, value=35.0, step=5.0, key="stk_ideal_p")
    with scol10:
        stk_min_vol = st.number_input("Min Volume", min_value=0, max_value=200000, value=5000, step=1000, key="stk_min_v")
    with scol11:
        stk_best_rule = st.selectbox(
            "Best Strike Rule",
            [
                "Closest to ATM Spot + Liquidity",
                "Sweet-Spot Premium (₹) + Liquidity",
                "Hybrid (ATM on Expiry / Sweet-Spot Otherwise)",
            ],
            index=0,
            key="stk_best_rule",
        )

    scol12, scol13, scol14, scol15, scol16, scol17 = st.columns(6)
    with scol12:
        stk_lookback = st.number_input("Lookback (5m)", min_value=3, max_value=20, value=6, key="stk_lb")
    with scol13:
        stk_vol_mult = st.number_input("Vol Mult", min_value=0.8, max_value=3.0, value=1.2, step=0.1, key="stk_vm")
    with scol14:
        stk_max_box = st.number_input("Max Box (%)", min_value=3.0, max_value=40.0, value=15.0, step=1.0, key="stk_box")
    with scol15:
        stk_sl_buf = st.number_input(
            "SL Buffer (%)",
            min_value=0.0,
            max_value=15.0,
            value=1.5,
            step=0.5,
            key="stk_sl_buf",
            help="Pads SL slightly below raw candle low to prevent stock option wick stop-outs.",
        )
    with scol16:
        st.write("")
        stk_same_day = st.checkbox("Same-Day Lookback", value=True, key="stk_sameday")
    with scol17:
        st.write("")
        stk_forming = st.checkbox("Include forming bar", value=False, key="stk_forming")

    if st.button("Scan Active F&O Stock Options", type="primary", key="stk_scan_btn"):
        if not st.session_state["fyers_app_id"] or not st.session_state["fyers_access_token"]:
            st.warning("Please enter your Fyers App ID and Active Access Token in the sidebar first.")
        elif not selected_stocks:
            st.warning("Please select at least one F&O stock.")
        else:
            fyers = get_fyers_client()
            with st.spinner(f"Ranking {len(selected_stocks)} F&O stocks by live spot momentum & deriving exact strike steps..."):
                stock_contracts, active_movers = get_active_fo_stock_strikes(
                    fyers,
                    stock_list=selected_stocks,
                    strike_range=stk_strike_spread,
                    opt_filter=stk_opt_filter,
                    min_spot_move_pct=stk_min_move,
                    max_stocks_to_scan=stk_max_stocks,
                )

            if stock_contracts.empty:
                st.warning(
                    f"No F&O stocks moved ≥ {stk_min_move}% today (or market data unavailable). Lower 'Min Spot Move (%)' to scan more stocks."
                )
            else:
                st.info(f"Top Movers ({len(active_movers)} stocks): {', '.join(active_movers)} | Scanning {len(stock_contracts)} option contracts...")
                st.session_state["stock_hits_df"] = scan_orderflow_setups(
                    fyers,
                    stock_contracts,
                    setup_mode=stk_setup_mode,
                    lookback=stk_lookback,
                    vol_mult=stk_vol_mult,
                    max_box_pct=stk_max_box,
                    min_volume=stk_min_vol,
                    min_price=stk_min_price,
                    sl_buffer_pct=stk_sl_buf,
                    scan_scope=stk_scan_scope,
                    same_day_only=stk_same_day,
                    use_forming_bar=stk_forming,
                    surge_mult=delta_surge_mult,
                    opp_trap_only=require_opp_trap,
                    max_opp_ratio=min_opp_price_ratio,
                    delta_sl_cap_pct=max_delta_sl_pct,
                )
                st.session_state["scanned_stocks"] = active_movers
                if st.session_state["stock_hits_df"].empty:
                    st.warning("No stock option setups matched your current filters.")

    render_results_section(
        raw_df=st.session_state["stock_hits_df"],
        group_labels=st.session_state["scanned_stocks"],
        best_rule=stk_best_rule,
        ideal_prem=stk_ideal_prem,
        min_cluster_size=2,
        prefix_key="stk",
        entity_col_label="Stock",
        min_anti_hunt_risk_pct=8.0,
        enable_strict_toggles=True,
        strict_min_price=stk_min_price,
        strict_min_vol=stk_min_vol,
    )
# --- TAB 3: CUSTOM STOCK WATCHLIST (1 TO 10 SPECIFIC STOCKS) ---
with main_tab_custom:
    st.caption(
        "Enter or select 1 to 10 specific NSE F&O stocks to scan directly (bypasses the % spot move pre-filter)."
    )

    c_col1, c_col2 = st.columns([2, 1])
    with c_col1:
        custom_multi = st.multiselect(
            "Select Specific Stocks (Max 10)",
            options=available_stocks,
            default=[s for s in ["PERSISTENT", "HINDUNILVR", "BHARTIARTL", "INFY"] if s in available_stocks],
            max_selections=10,
            key="cust_multi",
        )
    with c_col2:
        custom_text = st.text_input(
            "Or Type Comma-Separated Symbols (e.g. RELIANCE, TCS, HAL)",
            value="",
            key="cust_text",
        )

    # Combine multiselect + typed symbols, capped at 10 unique valid F&O stocks
    typed_list = [s.strip().upper() for s in custom_text.split(",") if s.strip()]
    combined_custom = []
    for s in custom_multi + typed_list:
        if s in available_stocks and s not in combined_custom:
            combined_custom.append(s)
    combined_custom = combined_custom[:10]

    if typed_list:
        invalid_syms = [s for s in typed_list if s not in available_stocks]
        if invalid_syms:
            st.warning(f"Skipped non-F&O or unrecognized symbols: {', '.join(invalid_syms)}")

    cc1, cc2, cc3, cc4 = st.columns(4)
    with cc1:
        cust_setup_mode = st.selectbox(
            "Order Flow Setup",
            [
                "All Setups (Sweep + Absorption + Delta Surge)",
                "Delta Surge + Trap Only",
                "Sweep + Absorption Only",
                "Liquidity Sweep Only",
                "Absorption Breakout Only",
            ],
            index=0,
            key="cust_setup",
        )
    with cc2:
        cust_opt_filter = st.selectbox(
            "Option Type",
            ["All (CE & PE)", "CE Only", "PE Only"],
            index=0,
            key="cust_opt",
        )
    with cc3:
        cust_scan_scope = st.selectbox(
            "Scan Window",
            [
                "Today Full Day (09:15 AM onwards)",
                "Yesterday + Today",
                "Latest Candle Only",
            ],
            index=0,
            key="cust_scope",
        )
    with cc4:
        cust_spread = st.slider("ATM +/- Strikes", min_value=1, max_value=5, value=3, key="cust_spread")

    cc5, cc6, cc7, cc8, cc9, cc10 = st.columns(6)
    with cc5:
        cust_min_price = st.number_input("Min Price (₹)", min_value=1.0, max_value=300.0, value=15.0, step=1.0, key="cust_min_p")
    with cc6:
        cust_ideal_prem = st.number_input("Ideal Premium (₹)", min_value=5.0, max_value=500.0, value=40.0, step=5.0, key="cust_ideal_p")
    with cc7:
        cust_min_vol = st.number_input("Min Volume", min_value=0, max_value=200000, value=3000, step=1000, key="cust_min_v")
    with cc8:
        cust_sl_buf = st.number_input("SL Buffer (%)", min_value=0.0, max_value=15.0, value=1.5, step=0.5, key="cust_sl_buf")
    with cc9:
        st.write("")
        cust_same_day = st.checkbox("Same-Day Lookback", value=True, key="cust_sameday")
    with cc10:
        st.write("")
        cust_forming = st.checkbox("Include forming bar", value=False, key="cust_forming")

    if st.button(f"🎯 Scan Selected Stocks ({len(combined_custom)}/10)", type="primary", key="cust_scan_btn"):
        if not st.session_state["fyers_app_id"] or not st.session_state["fyers_access_token"]:
            st.warning("Please enter your Fyers App ID and Active Access Token in the sidebar first.")
        elif not combined_custom:
            st.warning("Please select or type 1 to 10 valid F&O stock symbols above.")
        else:
            fyers = get_fyers_client()
            with st.spinner(f"Fetching strikes for {', '.join(combined_custom)}..."):
                cust_contracts, active_cust = get_active_fo_stock_strikes(
                    fyers,
                    stock_list=combined_custom,
                    strike_range=cust_spread,
                    opt_filter=cust_opt_filter,
                    min_spot_move_pct=0.0,  # 0.0 ensures all 1-10 chosen stocks are scanned regardless of % move
                    max_stocks_to_scan=10,
                )

            if cust_contracts.empty:
                st.warning("No active option contracts found for the chosen stocks.")
            else:
                st.info(f"Scanning {len(active_cust)} custom stocks ({', '.join(active_cust)}) across {len(cust_contracts)} contracts...")
                st.session_state["custom_hits_df"] = scan_orderflow_setups(
                    fyers,
                    cust_contracts,
                    setup_mode=cust_setup_mode,
                    lookback=6,
                    vol_mult=1.2,
                    max_box_pct=15.0,
                    min_volume=cust_min_vol,
                    min_price=cust_min_price,
                    sl_buffer_pct=cust_sl_buf,
                    scan_scope=cust_scan_scope,
                    same_day_only=cust_same_day,
                    use_forming_bar=cust_forming,
                    surge_mult=delta_surge_mult,
                    opp_trap_only=require_opp_trap,
                    max_opp_ratio=min_opp_price_ratio,
                    delta_sl_cap_pct=max_delta_sl_pct,
                )
                st.session_state["custom_stocks"] = active_cust
                if st.session_state["custom_hits_df"].empty:
                    st.warning("No setups matched your current filters for these stocks.")

    render_results_section(
        raw_df=st.session_state["custom_hits_df"],
        group_labels=st.session_state["custom_stocks"],
        best_rule="Closest to ATM Spot + Liquidity",
        ideal_prem=cust_ideal_prem,
        min_cluster_size=2,
        prefix_key="cust",
        entity_col_label="Stock",
        min_anti_hunt_risk_pct=8.0,
        enable_strict_toggles=True,
        strict_min_price=cust_min_price,
        strict_min_vol=cust_min_vol,
    )
