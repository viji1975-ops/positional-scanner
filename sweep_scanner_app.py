from datetime import datetime, timedelta
import urllib.parse
from fyers_apiv3 import fyersModel
import pandas as pd
import requests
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
    urls = [
        "https://public.fyers.in/sym_details/NSE_FO.csv",
        "https://public.fyers.in/sym_details/BSE_FO.csv",
    ]
    dfs = []
    # Fyers CSV columns: 1=Desc, 8=Expiry Timestamp, 9=Symbol Ticker, 13=Underlying, 15=Strike, 16=OptionType
    for url in urls:
        try:
            df = pd.read_csv(url, header=None)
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


def get_active_atm_strikes(fyers, index_name: str, strike_range: int = 4) -> list[str]:
    """Finds live spot price and selects nearest expiry ATM +/- N CE & PE strikes."""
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
        return []

    ltp = quote_resp["d"][0]["v"]["lp"]
    atm_strike = round(ltp / step) * step
    target_strikes = [
        float(atm_strike + (i * step)) for i in range(-strike_range, strike_range + 1)
    ]

    master = load_fyers_option_masters()
    if master.empty:
        return []

    sub = master[master["underlying"] == index_name].copy()
    if sub.empty:
        return []

    nearest_expiry = sub["expiry_dt"].min()
    sub = sub[
        (sub["expiry_dt"] == nearest_expiry)
        & (sub["strike"].isin(target_strikes))
    ]
    return sub["symbol"].tolist()


def scan_liquidity_sweeps(
    fyers,
    symbols: list[str],
    lookback: int = 6,
    vol_mult: float = 1.2,
    use_forming_bar: bool = False,
) -> pd.DataFrame:
    """Scans 5-minute candles for Liquidity Sweep + Reversal pattern."""
    results = []
    today = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=4)).strftime("%Y-%m-%d")

    progress = st.progress(0)
    total = len(symbols)

    for idx, sym in enumerate(symbols):
        progress.progress((idx + 1) / total)
        payload = {
            "symbol": sym,
            "resolution": "5",
            "date_format": "1",
            "range_from": start_date,
            "range_to": today,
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

            if len(df) < lookback + 4:
                continue

            df["vol_sma"] = df["volume"].rolling(window=10).mean()

            rev_idx = -1 if use_forming_bar else -2
            sweep_idx = rev_idx - 1

            sweep_bar = df.iloc[sweep_idx]
            rev_bar = df.iloc[rev_idx]
            prior_window = df.iloc[sweep_idx - lookback : sweep_idx]

            swing_low = prior_window["low"].min()

            swept_low = sweep_bar["low"] < swing_low
            sweep_vol_ok = sweep_bar["volume"] >= (sweep_bar["vol_sma"] * vol_mult)
            reclaimed = (
                rev_bar["close"] > rev_bar["open"]
                and rev_bar["close"] > swing_low
            )
            rev_vol_ok = rev_bar["volume"] >= (rev_bar["vol_sma"] * vol_mult)

            if swept_low and reclaimed and (sweep_vol_ok or rev_vol_ok):
                results.append(
                    {
                        "Fyers Symbol": sym,
                        "Reversal Time": rev_bar["datetime"].strftime("%Y-%m-%d %H:%M"),
                        "Swept Low (SL)": round(sweep_bar["low"], 2),
                        "Swing Support": round(swing_low, 2),
                        "Trigger Close": round(rev_bar["close"], 2),
                        "Sweep Vol": int(sweep_bar["volume"]),
                        "Reversal Vol": int(rev_bar["volume"]),
                        "Status": "CONFIRMED BUY",
                    }
                )
        except Exception:
            continue

    progress.empty()
    return pd.DataFrame(results)

def format_for_tradingview(fyers_sym: str) -> str:
    """Converts Fyers symbol format to TradingView format (e.g., SENSEX -> BSX)."""
    sym = fyers_sym.replace("NSE:", "").replace("BSE:", "")
    if sym.startswith("SENSEX"):
        return "BSE:" + sym.replace("SENSEX", "BSX", 1)
    if sym.startswith("BANKEX"):
        return "BSE:" + sym.replace("BANKEX", "BKX", 1)
    return "NSE:" + sym


# --- Main App UI ---
st.title("⚡ Intraday Liquidity Sweep & Reversal Scanner (5m)")
st.caption(
    "Detects institutional stop-loss sweeps below swing support followed by immediate high-volume bullish reclaim."
)

col1, col2, col3, col4 = st.columns(4)
with col1:
    selected_indices = st.multiselect(
        "Select Indices",
        ["NIFTY", "BANKNIFTY", "SENSEX", "BANKEX"],
        default=["NIFTY", "SENSEX"],
    )
with col2:
    strike_spread = st.slider("ATM +/- Strikes", min_value=2, max_value=8, value=4)
with col3:
    lookback_bars = st.number_input("Swing Lookback (5m bars)", min_value=3, max_value=20, value=6)
with col4:
    vol_multiplier = st.number_input("Volume Spike Multiplier", min_value=0.8, max_value=3.0, value=1.2, step=0.1)

use_live_bar = st.checkbox(
    "Include currently forming 5m candle (early trigger)",
    value=False,
)

if st.button("🔍 Scan Active Option Strikes", type="primary"):
    if not st.session_state["fyers_app_id"] or not st.session_state["fyers_access_token"]:
        st.warning("Please enter your Fyers App ID and Active Access Token in the sidebar first.")
    elif not selected_indices:
        st.warning("Please select at least one index.")
    else:
        fyers = get_fyers_client()
        all_symbols = []

        with st.spinner("Fetching live spot prices & building ATM option strikes..."):
            for idx_name in selected_indices:
                strikes = get_active_atm_strikes(fyers, idx_name, strike_spread)
                all_symbols.extend(strikes)

        if not all_symbols:
            st.error("No active option symbols found. Verify your Fyers token is active.")
        else:
            st.info(f"Scanning {len(all_symbols)} active CE/PE contracts...")
            hits_df = scan_liquidity_sweeps(
                fyers,
                all_symbols,
                lookback=lookback_bars,
                vol_mult=vol_multiplier,
                use_forming_bar=use_live_bar,
            )

            if hits_df.empty:
                st.warning("No Liquidity Sweep + Reversal setups detected on the latest candle.")
            else:
                st.success(f"Found {len(hits_df)} Sweep + Reversal Setup(s)!")
                hits_df["TradingView Symbol"] = hits_df["Fyers Symbol"].apply(format_for_tradingview)
                st.dataframe(hits_df, use_container_width=True)

                # One-click Watchlist Export
                tv_export = "\n".join(hits_df["TradingView Symbol"].tolist())
                st.download_button(
                    label="📥 Export TradingView Watchlist (.txt)",
                    data=tv_export,
                    file_name=f"sweep_watchlist_{datetime.now().strftime('%H%M')}.txt",
                    mime="text/plain",
                )
