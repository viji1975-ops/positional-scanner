"""NSE/BSE bhavcopy momentum scanner: builds NEXT-DAY intraday watchlists (Streamlit UI)."""
import io
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="NSE/BSE Momentum Scanner", layout="wide")

CACHE = Path("bhav_cache")
CACHE.mkdir(exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

URLS = {
    "nse": "https://nseindia.com_{:%Y%m%d}_F_0000.csv.zip",
    "bse": "https://bseindia.com_{:%Y%m%d}_F_0000.CSV",
    "idx": "https://nseindia.com_{:%d%m%Y}.csv",
}

COLS = {
    "TckrSymb": "name",
    "OpnPric": "open",
    "HghPric": "high",
    "LwPric": "low",
    "ClsPric": "close",
    "TtlTrfVal": "value",
}

IDX_COLS = {
    "Index Name": "name",
    "Open Index Value": "open",
    "High Index Value": "high",
    "Low Index Value": "low",
    "Closing Index Value": "close",
}


@st.cache_resource
def get_session():
    s = requests.Session()
    s.headers.update(HEADERS)
    try:
        s.get("https://nseindia.com", timeout=8)
    except requests.RequestException:
        pass
    return s


@st.cache_data(ttl=86400, show_spinner=False)
def fetch_single_day(kind: str, day_iso: str):
    day = date.fromisoformat(day_iso)
    path = CACHE / f"{kind}_{day:%Y%m%d}.bin"
    if path.exists():
        raw = path.read_bytes()
    else:
        session = get_session()
        try:
            r = session.get(URLS[kind].format(day), timeout=10)
        except requests.RequestException:
            return None
        time.sleep(0.25)
        if r.status_code != 200 or r.content.lstrip().startswith(b"<"):
            return None
        raw = r.content
        path.write_bytes(raw)

    try:
        if raw[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                raw = z.read(z.namelist()[0])
        df = pd.read_csv(io.BytesIO(raw))
        df.columns = df.columns.str.strip()
        if kind == "idx":
            df = df.rename(columns=IDX_COLS)
            df["value"] = 0
        else:
            series = ["EQ"] if kind == "nse" else ["A", "B"]
            df = df[df["SctySrs"].astype(str).str.strip().isin(series)].rename(columns=COLS)
        df = df[["name", "open", "high", "low", "close", "value"]].copy()
        for c in df.columns[1:]:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df["date"] = pd.Timestamp(day)
        return df.dropna()
    except Exception:
        return None


def load_history(kind: str, sessions: int, label: str):
    frames = []
    day = date.today()
    max_attempts = sessions * 2
    progress_bar = st.progress(0, text=f"Fetching {label} ({0}/{sessions} sessions)...")

    for attempt in range(max_attempts):
        # Skip weekends immediately to save network calls
        if day.weekday() < 5:
            df = fetch_single_day(kind, day.isoformat())
            if df is not None and len(df):
                frames.append(df)
                pct = min(len(frames) / sessions, 1.0)
                progress_bar.progress(
                    pct,
                    text=f"Fetching {label}: {len(frames)}/{sessions} sessions (latest: {day:%d-%b-%Y})",
                )
        if len(frames) >= sessions:
            break
        day -= timedelta(days=1)

    progress_bar.empty()
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def compute_features(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    latest = df["date"].max()
    for name, g in df.groupby("name"):
        g = g.sort_values("date")
        if len(g) < 25 or g["date"].iloc[-1] != latest:
            continue
        c, prev = g["close"], g["close"].shift()
        if c.pct_change().tail(21).abs().max() > 0.25:
            continue
        tr = pd.concat(
            [g["high"] - g["low"], (g["high"] - prev).abs(), (g["low"] - prev).abs()],
            axis=1,
        ).max(axis=1)
        last = g.iloc[-1]
        rng = last["high"] - last["low"]
        avg_val = g["value"].iloc[-21:-1].mean()
        out.append(
            {
                "name": name,
                "date": latest.date(),
                "close": last["close"],
                "high": last["high"],
                "low": last["low"],
                "ret5": (c.iloc[-1] / c.iloc[-6] - 1) * 100,
                "ret20": (c.iloc[-1] / c.iloc[-21] - 1) * 100,
                "ema20": c.ewm(span=20, adjust=False).mean().iloc[-1],
                "atr": tr.tail(14).mean(),
                "avg_cr": avg_val / 1e7,
                "rvol": last["value"] / avg_val if avg_val else 0,
                "clv": (last["close"] - last["low"]) / rng if rng else 0.5,
            }
        )
    return pd.DataFrame(out)


def add_levels(f: pd.DataFrame, side: str, capital: float, risk_pct: float) -> pd.DataFrame:
    f = f.copy()
    sign = 1 if side == "LONG" else -1
    f["side"] = side
    f["entry"] = f["high"] * 1.001 if side == "LONG" else f["low"] * 0.999
    risk = 0.5 * f["atr"]
    f["stop"] = f["entry"] - sign * risk
    f["target"] = f["entry"] + sign * 1.5 * risk
    if capital > 0:
        qty = pd.concat([capital * risk_pct / 100 / risk, capital / f["entry"]], axis=1)
        f["qty"] = qty.min(axis=1).astype(int)
    return f


def scan_stocks(f: pd.DataFrame, min_turnover: float, top_n: int, capital: float, risk_pct: float, min_price: float) -> pd.DataFrame:
    f = f[(f["avg_cr"] >= min_turnover) & (f["close"] >= min_price)]
    longs = f[(f["close"] > f["ema20"]) & (f["ret5"] > 0) & (f["rvol"] > 1.5) & (f["clv"] > 0.7)]
    shorts = f[(f["close"] < f["ema20"]) & (f["ret5"] < 0) & (f["rvol"] > 1.5) & (f["clv"] < 0.3)]
    picks = []
    for part, side, sign in ((longs, "LONG", 1), (shorts, "SHORT", -1)):
        if part.empty:
            continue
        part = part.assign(score=sign * (part["ret5"] + 0.5 * part["ret20"]) * part["rvol"])
        picks.append(add_levels(part.nlargest(top_n, "score"), side, capital, risk_pct))
    return pd.concat(picks, ignore_index=True) if picks else pd.DataFrame()


def index_view(f: pd.DataFrame) -> pd.DataFrame:
    f = f.copy()
    f["bias"] = "NEUTRAL"
    f.loc[(f["close"] > f["ema20"]) & (f["ret5"] > 0), "bias"] = "BULLISH"
    f.loc[(f["close"] < f["ema20"]) & (f["ret5"] < 0), "bias"] = "BEARISH"
    f["buy_above"], f["sell_below"] = f["high"], f["low"]
    return f[["name", "date", "close", "ret5", "ret20", "bias", "buy_above", "sell_below", "atr"]]


def render_section(title: str, df: pd.DataFrame, filename: str, key_prefix: str):
    st.subheader(title)
    if df.empty:
        st.info("No setups matched the current filter criteria.")
        return
    df = df.round(2)
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.download_button(
        label=f"Download {filename}",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name=filename,
        mime="text/csv",
        key=f"dl_{key_prefix}",
    )


# --- SIDEBAR CONTROLS ---
st.title("NSE / BSE Next-Day Intraday Momentum Scanner")
st.caption("Scans EOD Bhavcopy data for high-RVOL momentum setups with ATR-based entry, stop, and target levels.")

with st.sidebar:
    st.header("Scanner Parameters")
    sessions = st.slider("Lookback Sessions", min_value=30, max_value=60, value=40, step=5)
    top_n = st.number_input("Top Picks per Side (Long/Short)", min_value=3, max_value=30, value=10)
    min_price = st.number_input("Minimum Stock Price (₹)", min_value=10.0, max_value=500.0, value=50.0, step=10.0)
    nse_turnover = st.number_input("NSE Min Avg Turnover (₹ Cr)", min_value=5.0, max_value=500.0, value=50.0, step=5.0)
    bse_turnover = st.number_input("BSE Min Avg Turnover (₹ Cr)", min_value=1.0, max_value=100.0, value=5.0, step=1.0)

    st.divider()
    st.header("Position Sizing")
    capital = st.number_input("Trading Capital (₹, 0 to hide Qty)", min_value=0.0, value=200000.0, step=25000.0)
    risk_pct = st.number_input("Risk per Trade (%)", min_value=0.1, max_value=5.0, value=0.5, step=0.1)

    st.divider()
    run_nse = st.checkbox("Scan NSE Stocks", value=True)
    run_bse = st.checkbox("Scan BSE Stocks", value=True)
    run_idx = st.checkbox("Scan NSE Indices", value=True)

    if st.button("Refresh / Clear Cache"):
        st.cache_data.clear()
        st.rerun()

# --- MAIN EXECUTION ---
tab_nse, tab_bse, tab_idx = st.tabs(["NSE Stocks", "BSE Stocks", "Indices"])

with tab_nse:
    if run_nse:
        raw_nse = load_history("nse", sessions, "NSE Bhavcopy")
        if raw_nse.empty:
            st.warning("NSE Bhavcopy could not be downloaded (NSE servers may be blocking cloud IP requests or no recent sessions found).")
        else:
            st.success(f"Latest NSE Bhavcopy Date: **{raw_nse['date'].max():%d-%b-%Y}**")
            feat_nse = compute_features(raw_nse)
            res_nse = scan_stocks(feat_nse, nse_turnover, top_n, capital, risk_pct, min_price) if not feat_nse.empty else pd.DataFrame()
            if not res_nse.empty:
                keep = ["name", "side", "close", "ret5", "ret20", "rvol", "clv", "entry", "stop", "target"]
                res_nse = res_nse[keep + (["qty"] if capital > 0 else [])]
            render_section("NSE Stock Watchlist", res_nse, "nse_stocks.csv", "nse")

with tab_bse:
    if run_bse:
        raw_bse = load_history("bse", sessions, "BSE Bhavcopy")
        if raw_bse.empty:
            st.warning("BSE Bhavcopy could not be downloaded.")
        else:
            st.success(f"Latest BSE Bhavcopy Date: **{raw_bse['date'].max():%d-%b-%Y}**")
            feat_bse = compute_features(raw_bse)
