from datetime import datetime, timedelta
import urllib.parse
from fyers_apiv3 import fyersModel
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Fyers Liquidity Sweep & Reversal Scanner",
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
    """Finds live spot price and returns nearest expiry ATM +/- N contracts with TV symbols."""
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

    ltp = quote_resp["d"][0]["v"]["lp"]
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
    sub = sub[
        (sub["expiry_dt"] == nearest_expiry)
        & (sub["strike"].isin(target_strikes))
    ]

    if opt_filter == "CE Only":
        sub = sub[sub["opt_type"] == "CE"]
    elif opt_filter == "PE Only":
        sub = sub[sub["opt_type"] == "PE"]

    return sub[["symbol", "tv_symbol", "underlying"]].drop_duplicates()
def scan_liquidity_sweeps(
    fyers,
    contracts_df: pd.DataFrame,
    lookback: int = 6,
    vol_mult: float = 1.2,
    min_volume: int = 10000,
    min_price: float = 20.0,
    scan_scope: str = "Today Full Day (09:15 AM onwards)",
    same_day_only: bool = True,
    use_forming_bar: bool = False,
) -> pd.DataFrame:
    """Scans 5-minute candles across Today & Yesterday with SL, Targets, Min Volume & Min Price."""
    results = []
    now_ist = pd.Timestamp.now(tz="Asia/Kolkata")
    today_str = now_ist.strftime("%Y-%m-%d")
    start_date = (now_ist - timedelta(days=5)).strftime("%Y-%m-%d")

    progress = st.progress(0)
    total = len(contracts_df)

    for idx, row in enumerate(contracts_df.itertuples(index=False)):
        progress.progress((idx + 1) / total)
        sym = row.symbol
        tv_sym = row.tv_symbol
        underlying = row.underlying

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
                rev_bar = df.iloc[i]
                bar_date = rev_bar["date_only"]

                if scan_scope == "Today Full Day (09:15 AM onwards)" and bar_date != today_date:
                    continue
                if scan_scope == "Yesterday + Today" and bar_date < yesterday_date:
                    continue

                if rev_bar["datetime"].hour > 15 or (
                    rev_bar["datetime"].hour == 15 and rev_bar["datetime"].minute >= 30
                ):
                    continue

                if rev_bar["close"] < min_price:
                    continue

                sweep_bar = df.iloc[i - 1]
                prior_window = df.iloc[i - 1 - lookback : i - 1]

                if same_day_only:
                    if sweep_bar["date_only"] != bar_date:
                        continue
                    if (prior_window["date_only"] != bar_date).any():
                        continue

                swing_low = prior_window["low"].min()

                max_bar_vol = max(sweep_bar["volume"], rev_bar["volume"])
                if max_bar_vol < min_volume:
                    continue

                swept_low = sweep_bar["low"] < swing_low
                sweep_vol_ok = sweep_bar["volume"] >= (sweep_bar["vol_sma"] * vol_mult)
                reclaimed = (
                    rev_bar["close"] > rev_bar["open"]
                    and rev_bar["close"] > swing_low
                )
                rev_vol_ok = rev_bar["volume"] >= (rev_bar["vol_sma"] * vol_mult)

                if swept_low and reclaimed and (sweep_vol_ok or rev_vol_ok):
                    entry = round(rev_bar["close"], 2)
                    sl = round(sweep_bar["low"], 2)
                    risk = max(entry - sl, 1.0)
                    t1 = round(entry + (risk * 1.5), 2)
                    t2 = round(entry + (risk * 2.0), 2)

                    future_bars = df.iloc[i + 1 :]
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

                    results.append(
                        {
                            "Day": "Today" if bar_date == today_date else "Yesterday",
                            "Reversal Time": rev_bar["datetime"].strftime("%d-%b %H:%M"),
                            "Index": underlying,
                            "TradingView Symbol": tv_sym,
                            "Fyers Symbol": sym,
                            "Entry (Close)": entry,
                            "SL (Sweep Low)": sl,
                            "Target 1 (1:1.5)": t1,
                            "Target 2 (1:2)": t2,
                            "Day High After": post_high,
                            "Outcome": outcome,
                            "Sweep Vol": int(sweep_bar["volume"]),
                            "Reversal Vol": int(rev_bar["volume"]),
                            "rev_ts": int(rev_bar["timestamp"]),
                        }
                    )
        except Exception:
            continue

    progress.empty()
    res_df = pd.DataFrame(results)
    if not res_df.empty:
        res_df = res_df.sort_values(by="Reversal Time", ascending=False).reset_index(drop=True)
    return res_df

def build_pine_payload(df: pd.DataFrame, keep_mode: str = "first") -> str:
    """Builds pipe-separated string with exact timestamp: SYMBOL,ENTRY,SL,T1,T2,UNIX_MS,TIME_STR"""
    dedup_df = df.drop_duplicates(subset=["TradingView Symbol"], keep=keep_mode)
    entries = []
    for _, r in dedup_df.iterrows():
        clean_tv = str(r["TradingView Symbol"]).split(":")[-1]
        ts_ms = int(r["rev_ts"]) * 1000
        time_only = str(r["Reversal Time"]).split(" ")[-1]
        entries.append(
            f"{clean_tv},{r['Entry (Close)']},{r['SL (Sweep Low)']},{r['Target 1 (1:1.5)']},{r['Target 2 (1:2)']},{ts_ms},{time_only}"
        )
    return "|".join(entries)
# --- Main App UI ---
st.title("⚡ Intraday Liquidity Sweep & Reversal Scanner (5m)")
st.caption(
    "Scans 09:15 AM onwards & yesterday's sessions for institutional stop-loss sweeps followed by high-volume bullish reclaims."
)

col1, col2, col3, col4 = st.columns(4)
with col1:
    selected_indices = st.multiselect(
        "Select Indices",
        ["NIFTY", "BANKNIFTY", "SENSEX", "BANKEX"],
        default=["NIFTY", "BANKNIFTY", "SENSEX"],
    )
with col2:
    opt_type_filter = st.selectbox(
        "Option Type",
        ["All (CE & PE)", "CE Only", "PE Only"],
        index=0,
    )
with col3:
    scan_scope = st.selectbox(
        "Scan Window",
        [
            "Today Full Day (09:15 AM onwards)",
            "Yesterday + Today",
            "Latest Candle Only",
        ],
        index=0,
    )
with col4:
    strike_spread = st.slider("ATM +/- Strikes", min_value=2, max_value=8, value=5)

col5, col6, col7, col8, col9 = st.columns(5)
with col5:
    min_price_filter = st.number_input(
        "Min Option Price (₹)",
        min_value=0.0,
        max_value=500.0,
        value=20.0,
        step=5.0,
        help="Filters out cheap options below ₹20. Set to 0 to include all strikes.",
    )
with col6:
    min_vol_filter = st.number_input(
        "Min Candle Volume",
        min_value=0,
        max_value=500000,
        value=10000,
        step=2500,
    )
with col7:
    lookback_bars = st.number_input("Swing Lookback (5m)", min_value=3, max_value=20, value=6)
with col8:
    vol_multiplier = st.number_input("Volume Multiplier", min_value=0.8, max_value=3.0, value=1.2, step=0.1)
with col9:
    st.write("")
    same_day_only = st.checkbox("Same-Day Lookback", value=True)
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
                f"Scanning {len(all_contracts)} active contracts (Price ≥ ₹{min_price_filter} | {scan_scope})..."
            )
            st.session_state["scan_hits_df"] = scan_liquidity_sweeps(
                fyers,
                all_contracts,
                lookback=lookback_bars,
                vol_mult=vol_multiplier,
                min_volume=min_vol_filter,
                min_price=min_price_filter,
                scan_scope=scan_scope,
                same_day_only=same_day_only,
                use_forming_bar=use_live_bar,
            )
            st.session_state["scan_indices"] = selected_indices
            if st.session_state["scan_hits_df"].empty:
                st.warning("No Liquidity Sweep + Reversal setups matched your filters.")

hits_df = st.session_state["scan_hits_df"]
active_indices = st.session_state["scan_indices"]

if not hits_df.empty and active_indices:
    st.success(f"Found {len(hits_df)} Total Sweep + Reversal Setup(s)!")

    tab_names = [f"All ({len(hits_df)})"] + [
        f"{idx} ({len(hits_df[hits_df['Index'] == idx])})"
        for idx in active_indices
    ]
    tabs = st.tabs(tab_names)

    # Tab 0: Combined View
    with tabs[0]:
        display_all = hits_df.drop(columns=["rev_ts"], errors="ignore")
        st.dataframe(display_all, use_container_width=True)
        all_tv_syms = hits_df["TradingView Symbol"].drop_duplicates().tolist()
        st.download_button(
            label="📥 Export All TradingView Watchlist (.txt)",
            data="\n".join(all_tv_syms),
            file_name=f"all_sweeps_{datetime.now().strftime('%H%M')}.txt",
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
            st.code(build_pine_payload(hits_df, keep_all), language="text")

    # Tabs 1..N: Individual Index Views
    for tab_idx, idx_name in enumerate(active_indices, start=1):
        with tabs[tab_idx]:
            sub_df = hits_df[hits_df["Index"] == idx_name].reset_index(drop=True)
            if sub_df.empty:
                st.info(f"No {idx_name} setups matched your current filters.")
            else:
                display_sub = sub_df.drop(columns=["rev_ts"], errors="ignore")
                st.dataframe(display_sub, use_container_width=True)
                idx_tv_syms = sub_df["TradingView Symbol"].drop_duplicates().tolist()
                st.download_button(
                    label=f"📥 Export {idx_name} TradingView Watchlist (.txt)",
                    data="\n".join(idx_tv_syms),
                    file_name=f"{idx_name.lower()}_sweeps_{datetime.now().strftime('%H%M')}.txt",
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
