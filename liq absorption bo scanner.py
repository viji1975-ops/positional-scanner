from datetime import datetime, timedelta
import urllib.parse
from fyers_apiv3 import fyersModel
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Fyers Liquidity Sweep & Absorption Breakout Scanner",
    layout="wide",
)

# --- Session State Initialization ---
if "fyers_app_id" not in st.session_state:
    st.session_state["fyers_app_id"] = ""
if "fyers_secret_id" not in st.session_state:
    st.session_state["fyers_secret_id"] = ""
if "fyers_redirect_uri" not in st.session_state:
    st.session_state["fyers_redirect_uri"] = "https://127.0.0.1"
if "fyers_access_token" not in st.session_state:
    st.session_state["fyers_access_token"] = ""
if "scan_hits_df" not in st.session_state:
    st.session_state["scan_hits_df"] = pd.DataFrame()
if "scan_indices" not in st.session_state:
    st.session_state["scan_indices"] = []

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


@st.cache_data(ttl=3600)
def load_fyers_option_masters() -> pd.DataFrame:
    """Fetches active NSE & BSE F&O masters from Fyers public symbol CSVs."""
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
            sub = df[[1, 8, 9, 13, 15, 16]].copy()
            sub.columns = [
                "desc",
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
    master["expiry_dt"] = pd.to_datetime(
        master["expiry_ts"], unit="s", utc=True
    ).dt.tz_convert("Asia/Kolkata")
    now_ist = pd.Timestamp.now(tz="Asia/Kolkata").normalize()
    master = master[master["expiry_dt"] >= now_ist]

    tv_prefix_map = {
        "SENSEX": "BSE:BSX",
        "BANKEX": "BSE:BKX",
        "NIFTY": "NSE:NIFTY",
        "BANKNIFTY": "NSE:BANKNIFTY",
    }
    master["tv_prefix"] = master["underlying"].map(tv_prefix_map)
    master["yymmdd"] = master["expiry_dt"].dt.strftime("%y%m%d")
    master["cp_code"] = master["opt_type"].str[0]
    master["strike_int"] = master["strike"].fillna(0).astype(int).astype(str)
    master["tv_symbol"] = (
        master["tv_prefix"] + master["yymmdd"] + master["cp_code"] + master["strike_int"]
    )
    return master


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


def get_active_atm_strikes(
    fyers,
    index_name: str,
    strike_range: int = 5,
    opt_filter: str = "All (CE & PE)",
) -> pd.DataFrame:
    """Finds live spot price and returns nearest expiry ATM +/- N contracts with spot & strike metadata."""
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

    nearest_expiry = sub["expiry_dt"].min()
    today_ist = pd.Timestamp.now(tz="Asia/Kolkata").date()
    is_expiry = nearest_expiry.date() == today_ist

    sub = sub[
        (sub["expiry_dt"] == nearest_expiry)
        & (sub["strike"].isin(target_strikes))
    ].copy()

    if opt_filter == "CE Only":
        sub = sub[sub["opt_type"] == "CE"]
    elif opt_filter == "PE Only":
        sub = sub[sub["opt_type"] == "PE"]

    sub["spot_ltp"] = ltp
    sub["step"] = float(step)
    sub["is_expiry_day"] = is_expiry

    return sub[
        ["symbol", "tv_symbol", "underlying", "opt_type", "strike", "spot_ltp", "step", "is_expiry_day"]
    ].drop_duplicates()


def evaluate_post_outcome(df: pd.DataFrame, bar_idx: int, bar_date, entry: float, t1: float, t2: float):
    """Checks subsequent candles on the same day to determine if T1 or T2 was hit."""
    future_bars = df.iloc[bar_idx + 1 :]
    same_day_future = future_bars[future_bars["date_only"] == bar_date]
    post_high = (
        round(same_day_future["high"].max(), 2)
        if not same_day_future.empty
        else entry
    )
    if post_high >= t2:
        outcome = "✅ Hit T2 (1:2)"
    elif post_high >= t1:
        outcome = "✅ Hit T1 (1:1.5)"
    else:
        outcome = "⏳ Active / Open"
    return post_high, outcome


def apply_cluster_and_best_strike(
    df: pd.DataFrame,
    best_rule: str = "Sweet-Spot Premium (₹) + Liquidity",
    ideal_premium: float = 350.0,
) -> pd.DataFrame:
    """
    Computes 3+ strike cluster counts and tags 1 ⭐ BEST STRIKE per cluster using either:
      1) Sweet-Spot Premium (₹) + Liquidity
      2) Closest to ATM Spot + Liquidity
      3) Hybrid (Closest to ATM on Expiry Day, Sweet-Spot Premium Otherwise)
    """
    if df.empty:
        return df

    out = df.copy()
    # Ensure metadata columns exist even if older session_state is loaded
    for col, default in [
        ("strike", np.nan),
        ("spot_ltp", np.nan),
        ("step", 100.0),
        ("is_expiry_day", False),
    ]:
        if col not in out.columns:
            out[col] = default

    group_cols = ["Index", "Opt", "Setup", "Signal Time"]
    out["cluster_count"] = out.groupby(group_cols)["TradingView Symbol"].transform("nunique")
    out["Cluster"] = out["cluster_count"].apply(
        lambda c: f"🔥 CLUSTER ({c}x)" if c >= 3 else f"Single ({c}x)"
    )

    out["is_best_strike"] = False
    out["Pick"] = ""

    cluster_mask = out["cluster_count"] >= 3
    if cluster_mask.any():
        sub = out[cluster_mask].copy()

        # Normalized volume inside each cluster (0.0 to 1.0)
        max_grp_vol = sub.groupby(group_cols)["Trigger Vol"].transform("max").replace(0, 1)
        vol_norm = sub["Trigger Vol"] / max_grp_vol

        # Score A: Sweet-Spot Premium Proximity
        prem_diff_ratio = (sub["Entry (Close)"] - ideal_premium).abs() / max(ideal_premium, 50.0)
        score_premium = (1.0 / (1.0 + prem_diff_ratio)) * 0.65 + (vol_norm * 0.35)

        # Score B: Closest to ATM Spot Proximity (normalized by index strike step)
        if sub["strike"].notna().all() and sub["spot_ltp"].notna().all():
            atm_steps_away = (sub["strike"] - sub["spot_ltp"]).abs() / sub["step"].replace(0, 100.0)
            score_atm = (1.0 / (1.0 + atm_steps_away)) * 0.65 + (vol_norm * 0.35)
        else:
            score_atm = score_premium

        if best_rule == "Closest to ATM Spot + Liquidity":
            sub["_score"] = score_atm
        elif best_rule == "Hybrid (ATM on Expiry / Sweet-Spot Otherwise)":
            sub["_score"] = np.where(sub["is_expiry_day"], score_atm, score_premium)
        else:
            sub["_score"] = score_premium

        best_indices = sub.groupby(group_cols)["_score"].idxmax()
        out.loc[best_indices, "is_best_strike"] = True
        out.loc[best_indices, "Pick"] = "⭐ BEST STRIKE"

    ordered_cols = [
        "Day",
        "Setup",
        "Cluster",
        "Pick",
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
        "Trigger Vol",
        "Est. Bar Delta",
        "rev_ts",
        "setup_code",
        "cluster_count",
        "is_best_strike",
        "strike",
        "spot_ltp",
        "step",
        "is_expiry_day",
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
    setup_mode: str = "All Setups (Sweep + Absorption)",
    lookback: int = 6,
    vol_mult: float = 1.2,
    max_box_pct: float = 15.0,
    min_volume: int = 10000,
    min_price: float = 20.0,
    scan_scope: str = "Today Full Day (09:15 AM onwards)",
    same_day_only: bool = True,
    use_forming_bar: bool = False,
) -> pd.DataFrame:
    """Scans 5m candles for Liquidity Sweep Reversals & Passive Absorption Delta Breakouts."""
    results = []
    now_ist = pd.Timestamp.now(tz="Asia/Kolkata")
    today_str = now_ist.strftime("%Y-%m-%d")
    start_date = (now_ist - timedelta(days=5)).strftime("%Y-%m-%d")

    progress = st.progress(0)
    total = len(contracts_df)

    check_sweep = setup_mode in ["All Setups (Sweep + Absorption)", "Liquidity Sweep Only"]
    check_absorb = setup_mode in ["All Setups (Sweep + Absorption)", "Absorption Breakout Only"]

    for idx, row in enumerate(contracts_df.itertuples(index=False)):
        progress.progress((idx + 1) / total)
        sym = row.symbol
        tv_sym = row.tv_symbol
        underlying = row.underlying
        opt_type = row.opt_type
        strike_val = row.strike
        spot_val = row.spot_ltp
        step_val = row.step
        expiry_flag = row.is_expiry_day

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
            df["datetime"] = pd.to_datetime(
                df["timestamp"], unit="s", utc=True
            ).dt.tz_convert("Asia/Kolkata")
            df["date_only"] = df["datetime"].dt.date
            df["vol_sma"] = df["volume"].rolling(window=10).mean()

            # --- Order Flow Approximations: Bar Delta & Intraday Session VWAP ---
            bar_range = (df["high"] - df["low"]).replace(0, np.nan)
            buy_vol = df["volume"] * ((df["close"] - df["low"]) / bar_range).fillna(0.5)
            sell_vol = df["volume"] * ((df["high"] - df["close"]) / bar_range).fillna(0.5)
            df["bar_delta"] = buy_vol - sell_vol

            df["tp"] = (df["high"] + df["low"] + df["close"]) / 3.0
            df["tp_vol"] = df["tp"] * df["volume"]
            df["cum_tp_vol"] = df.groupby("date_only")["tp_vol"].cumsum()
            df["cum_vol"] = df.groupby("date_only")["volume"].cumsum()
            df["vwap"] = df["cum_tp_vol"] / df["cum_vol"].replace(0, np.nan)

            if len(df) < lookback + 4:
                continue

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

                prev_bar = df.iloc[i - 1]
                prior_window = df.iloc[i - 1 - lookback : i - 1]

                # ---------------------------------------------------------
                # SETUP 1: LIQUIDITY SWEEP + BULLISH RECLAIM
                # ---------------------------------------------------------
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
                                sl = round(prev_bar["low"], 2)
                                risk = max(entry - sl, 1.0)
                                t1 = round(entry + (risk * 1.5), 2)
                                t2 = round(entry + (risk * 2.0), 2)
                                post_high, outcome = evaluate_post_outcome(df, i, bar_date, entry, t1, t2)

                                results.append(
                                    {
                                        "Day": "Today" if bar_date == today_date else "Yesterday",
                                        "Setup": "💧 Liquidity Sweep",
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
                                        "rev_ts": int(curr_bar["timestamp"]),
                                        "setup_code": "SWEEP",
                                        "strike": strike_val,
                                        "spot_ltp": spot_val,
                                        "step": step_val,
                                        "is_expiry_day": expiry_flag,
                                    }
                                )

                # ---------------------------------------------------------
                # SETUP 2: PASSIVE ABSORPTION + POSITIVE DELTA BREAKOUT
                # ---------------------------------------------------------
                if check_absorb:
                    absorb_window = df.iloc[i - lookback : i]
                    absorb_same_day_ok = True
                    if same_day_only and (absorb_window["date_only"] != bar_date).any():
                        absorb_same_day_ok = False

                    if absorb_same_day_ok and curr_bar["volume"] >= min_volume:
                        box_high = absorb_window["high"].max()
                        box_low = absorb_window["low"].min()
                        box_range_pct = ((box_high - box_low) / max(box_low, 1.0)) * 100.0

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
                            sl = round(max(box_low, curr_bar["low"] - (entry - curr_bar["low"]) * 0.25), 2)
                            risk = max(entry - sl, 1.0)
                            t1 = round(entry + (risk * 1.5), 2)
                            t2 = round(entry + (risk * 2.0), 2)
                            post_high, outcome = evaluate_post_outcome(df, i, bar_date, entry, t1, t2)

                            results.append(
                                {
                                    "Day": "Today" if bar_date == today_date else "Yesterday",
                                    "Setup": "🧲 Absorption Breakout",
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
                                    "rev_ts": int(curr_bar["timestamp"]),
                                    "setup_code": "ABSORB",
                                    "strike": strike_val,
                                    "spot_ltp": spot_val,
                                    "step": step_val,
                                    "is_expiry_day": expiry_flag,
                                }
                            )

        except Exception:
            continue

    progress.empty()
    return pd.DataFrame(results)

def build_pine_payload(df: pd.DataFrame, keep_mode: str = "first") -> str:
    """Builds pipe-separated string: SYMBOL,ENTRY,SL,T1,T2,UNIX_MS,TIME_STR,SETUP_CODE,BEST_FLAG"""
    # Prioritize keeping a ⭐ BEST STRIKE row if deduplicating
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

# --- Main App UI ---
st.title("⚡ Intraday Liquidity Sweep & Absorption Breakout Scanner (5m)")
st.caption(
    "Scans 09:15 AM onwards & yesterday's sessions for institutional stop-loss sweeps, passive absorption breakouts, and multi-strike clusters."
)

col1, col2, col3, col4, col5 = st.columns(5)
with col1:
    selected_indices = st.multiselect(
        "Select Indices",
        ["NIFTY", "BANKNIFTY", "SENSEX", "BANKEX"],
        default=["NIFTY", "BANKNIFTY", "SENSEX"],
    )
with col2:
    setup_mode_filter = st.selectbox(
        "Order Flow Setup",
        [
            "All Setups (Sweep + Absorption)",
            "Liquidity Sweep Only",
            "Absorption Breakout Only",
        ],
        index=0,
    )
with col3:
    opt_type_filter = st.selectbox(
        "Option Type",
        ["All (CE & PE)", "CE Only", "PE Only"],
        index=0,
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
    )
with col5:
    strike_spread = st.slider("ATM +/- Strikes", min_value=2, max_value=8, value=5)

col6, col7, col8, col9, col10, col11, col12 = st.columns(7)
with col6:
    min_price_filter = st.number_input(
        "Min Price (₹)",
        min_value=0.0,
        max_value=500.0,
        value=20.0,
        step=5.0,
        help="Filters out cheap options below ₹20.",
    )
with col7:
    best_strike_rule = st.selectbox(
        "Best Strike Rule",
        [
            "Sweet-Spot Premium (₹) + Liquidity",
            "Closest to ATM Spot + Liquidity",
            "Hybrid (ATM on Expiry / Sweet-Spot Otherwise)",
        ],
        index=0,
        help="How ⭐ BEST STRIKE is picked inside each 3+ strike cluster.",
    )
with col8:
    ideal_prem_target = st.number_input(
        "Ideal Premium (₹)",
        min_value=50.0,
        max_value=1500.0,
        value=350.0,
        step=50.0,
        help="Target sweet-spot premium (e.g., ₹300–₹500) used when Sweet-Spot or Hybrid mode is active.",
    )
with col9:
    min_vol_filter = st.number_input(
        "Min Volume",
        min_value=0,
        max_value=500000,
        value=10000,
        step=2500,
    )
with col10:
    lookback_bars = st.number_input("Lookback (5m)", min_value=3, max_value=20, value=6)
with col11:
    vol_multiplier = st.number_input("Vol Mult", min_value=0.8, max_value=3.0, value=1.2, step=0.1)
with col12:
    max_box_range_pct = st.number_input(
        "Max Box (%)",
        min_value=3.0,
        max_value=40.0,
        value=15.0,
        step=1.0,
        help="Max consolidation height (%) for Absorption Breakout base.",
    )

chk1, chk2 = st.columns(2)
with chk1:
    same_day_only = st.checkbox("Same-Day Lookback", value=True)
with chk2:
    use_live_bar = st.checkbox("Include forming bar", value=False)

if st.button("🔍 Scan Active Option Strikes", type="primary"):
    if not st.session_state["fyers_app_id"] or not st.session_state["fyers_access_token"]:
        st.warning("Please enter your Fyers App ID and Active Access Token in the sidebar first.")
    elif not selected_indices:
        st.warning("Please select at least one index.")
    else:
        fyers = get_fyers_client()
        contract_frames = []

        with st.spinner("Fetching live spot prices & building ATM option strikes..."):
            for idx_name in selected_indices:
                df_strikes = get_active_atm_strikes(
                    fyers, idx_name, strike_spread, opt_type_filter
                )
                if not df_strikes.empty:
                    contract_frames.append(df_strikes)

        if not contract_frames:
            st.error("No active option symbols found. Verify your Fyers token is active.")
        else:
            all_contracts = pd.concat(contract_frames, ignore_index=True)
            st.info(
                f"Scanning {len(all_contracts)} active contracts | {setup_mode_filter} | Price ≥ ₹{min_price_filter}..."
            )
            st.session_state["scan_hits_df"] = scan_orderflow_setups(
                fyers,
                all_contracts,
                setup_mode=setup_mode_filter,
                lookback=lookback_bars,
                vol_mult=vol_multiplier,
                max_box_pct=max_box_range_pct,
                min_volume=min_vol_filter,
                min_price=min_price_filter,
                scan_scope=scan_scope,
                same_day_only=same_day_only,
                use_forming_bar=use_live_bar,
            )
            st.session_state["scan_indices"] = selected_indices
            if st.session_state["scan_hits_df"].empty:
                st.warning("No setups matched your current filters.")

raw_hits_df = st.session_state["scan_hits_df"]
active_indices = st.session_state["scan_indices"]

if not raw_hits_df.empty and active_indices:
    # Dynamically score & tag clusters + Best Strike whenever rule or ideal premium changes
    hits_df = apply_cluster_and_best_strike(
        raw_hits_df,
        best_rule=best_strike_rule,
        ideal_premium=ideal_prem_target,
    )

    fcol1, fcol2 = st.columns(2)
    with fcol1:
        cluster_only = st.checkbox(
            "🔥 Show Cluster Signals Only (3+ Strikes firing simultaneously)",
            value=False,
        )
    with fcol2:
        best_only = st.checkbox(
            "⭐ Show Best Strikes Only (1 Top Pick per Cluster)",
            value=False,
        )

    filtered_df = hits_df.copy()
    if cluster_only:
        filtered_df = filtered_df[filtered_df["cluster_count"] >= 3]
    if best_only:
        filtered_df = filtered_df[filtered_df["is_best_strike"]]
    filtered_df = filtered_df.reset_index(drop=True)

    sweep_cnt = len(filtered_df[filtered_df["Setup"] == "💧 Liquidity Sweep"])
    absorb_cnt = len(filtered_df[filtered_df["Setup"] == "🧲 Absorption Breakout"])
    best_cnt = int(filtered_df["is_best_strike"].sum())

    st.success(
        f"Showing {len(filtered_df)} Setups ({sweep_cnt} Liquidity Sweeps | {absorb_cnt} Absorption Breakouts | {best_cnt} ⭐ Best Picks)"
    )

    hide_cols = [
        "rev_ts",
        "setup_code",
        "cluster_count",
        "is_best_strike",
        "Opt",
        "strike",
        "spot_ltp",
        "step",
        "is_expiry_day",
    ]

    tab_names = [f"All ({len(filtered_df)})"] + [
        f"{idx} ({len(filtered_df[filtered_df['Index'] == idx])})"
        for idx in active_indices
    ]
    tabs = st.tabs(tab_names)

    # Tab 0: Combined View
    with tabs[0]:
        if filtered_df.empty:
            st.info("No setups match the current filter selection.")
        else:
            display_all = filtered_df.drop(columns=hide_cols, errors="ignore")
            st.dataframe(display_all, use_container_width=True)
            all_tv_syms = filtered_df["TradingView Symbol"].drop_duplicates().tolist()
            st.download_button(
                label="📥 Export All TradingView Watchlist (.txt)",
                data="\n".join(all_tv_syms),
                file_name=f"all_orderflow_setups_{datetime.now().strftime('%H%M')}.txt",
                mime="text/plain",
                key="dl_all",
            )
            with st.expander("📋 Copy Levels for TradingView Indicator (Entry, SL, T1, T2)"):
                mode_all = st.radio(
                    "Signal Priority per Strike:",
                    ["Latest Setup of Day", "First Morning Setup"],
                    horizontal=True,
                    key="mode_all",
                )
                keep_all = "first" if mode_all == "Latest Setup of Day" else "last"
                st.code(build_pine_payload(filtered_df, keep_all), language="text")

    # Tabs 1..N: Individual Index Views
    for tab_idx, idx_name in enumerate(active_indices, start=1):
        with tabs[tab_idx]:
            sub_df = filtered_df[filtered_df["Index"] == idx_name].reset_index(drop=True)
            if sub_df.empty:
                st.info(f"No {idx_name} setups matched your current filters.")
            else:
                display_sub = sub_df.drop(columns=hide_cols, errors="ignore")
                st.dataframe(display_sub, use_container_width=True)
                idx_tv_syms = sub_df["TradingView Symbol"].drop_duplicates().tolist()
                st.download_button(
                    label=f"📥 Export {idx_name} TradingView Watchlist (.txt)",
                    data="\n".join(idx_tv_syms),
                    file_name=f"{idx_name.lower()}_orderflow_setups_{datetime.now().strftime('%H%M')}.txt",
                    mime="text/plain",
                    key=f"dl_{idx_name}",
                )
                with st.expander(f"📋 Copy {idx_name} Levels for TradingView Indicator"):
                    mode_idx = st.radio(
                        "Signal Priority per Strike:",
                        ["Latest Setup of Day", "First Morning Setup"],
                        horizontal=True,
                        key=f"mode_{idx_name}",
                    )
                    keep_idx = "first" if mode_idx == "Latest Setup of Day" else "last"
                    st.code(build_pine_payload(sub_df, keep_idx), language="text")
