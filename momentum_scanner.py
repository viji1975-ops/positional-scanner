"""NSE/BSE bhavcopy momentum scanner: builds NEXT-DAY intraday watchlists.

Install: pip install pandas requests
Run:     python momentum_scanner.py
         python momentum_scanner.py --capital 200000 --risk 0.5

BSE indices (optional): put CSV files in ./bse_index/ with columns
date,name,open,high,low,close   (date as YYYY-MM-DD)
"""
import argparse, io, time, zipfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

CACHE = Path("bhav_cache")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
URLS = {
    "nse": "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{:%Y%m%d}_F_0000.csv.zip",
    "bse": "https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{:%Y%m%d}_F_0000.CSV",
    "idx": "https://nsearchives.nseindia.com/content/indices/ind_close_all_{:%d%m%Y}.csv",
}
COLS = {"TckrSymb": "name", "OpnPric": "open", "HghPric": "high", "LwPric": "low",
        "ClsPric": "close", "TtlTrfVal": "value"}
IDX_COLS = {"Index Name": "name", "Open Index Value": "open", "High Index Value": "high",
            "Low Index Value": "low", "Closing Index Value": "close"}


def fetch(kind, day):
    path = CACHE / f"{kind}_{day:%Y%m%d}.bin"
    if path.exists():
        raw = path.read_bytes()
    else:
        try:
            r = requests.get(URLS[kind].format(day), headers=HEADERS, timeout=30)
        except requests.RequestException as e:
            print(f"  {kind} {day}: {e}")
            return None
        time.sleep(0.5)  # be polite to the exchange servers
        if r.status_code != 200 or r.content.lstrip().startswith(b"<"):
            return None  # holiday, not yet published, or blocked
        raw = r.content
        path.write_bytes(raw)
    if raw[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(raw))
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


def history(kind, sessions=60):
    frames, day = [], date.today()
    for _ in range(sessions * 2):
        df = fetch(kind, day)
        if df is not None and len(df):
            frames.append(df)
        if len(frames) >= sessions:
            break
        day -= timedelta(days=1)
    return pd.concat(frames) if frames else pd.DataFrame()


def features(df):
    out = []
    latest = df["date"].max()
    for name, g in df.groupby("name"):
        g = g.sort_values("date")
        if len(g) < 30 or g["date"].iloc[-1] != latest:
            continue
        c, prev = g["close"], g["close"].shift()
        if c.pct_change().tail(21).abs().max() > 0.25:
            continue  # likely split/bonus or abnormal move
        tr = pd.concat([g["high"] - g["low"], (g["high"] - prev).abs(),
                        (g["low"] - prev).abs()], axis=1).max(axis=1)
        last = g.iloc[-1]
        rng = last["high"] - last["low"]
        avg_val = g["value"].iloc[-21:-1].mean()
        out.append({
            "name": name, "date": latest.date(), "close": last["close"],
            "high": last["high"], "low": last["low"],
            "ret5": (c.iloc[-1] / c.iloc[-6] - 1) * 100,
            "ret20": (c.iloc[-1] / c.iloc[-21] - 1) * 100,
            "ema20": c.ewm(span=20, adjust=False).mean().iloc[-1],
            "atr": tr.tail(14).mean(),
            "avg_cr": avg_val / 1e7,
            "rvol": last["value"] / avg_val if avg_val else 0,  # turnover surge
            "clv": (last["close"] - last["low"]) / rng if rng else 0.5,
        })
    return pd.DataFrame(out)


def add_levels(f, side, capital, risk_pct):
    f = f.copy()
    sign = 1 if side == "LONG" else -1
    f["side"] = side
    f["entry"] = f["high"] * 1.001 if side == "LONG" else f["low"] * 0.999
    risk = 0.5 * f["atr"]
    f["stop"] = f["entry"] - sign * risk
    f["target"] = f["entry"] + sign * 1.5 * risk
    if capital:  # size by risk, capped at capital (no leverage)
        qty = pd.concat([capital * risk_pct / 100 / risk, capital / f["entry"]], axis=1)
        f["qty"] = qty.min(axis=1).astype(int)
    return f


def scan_stocks(f, a):
    f = f[(f["avg_cr"] >= a.min_turnover) & (f["close"] >= 50)]
    longs = f[(f["close"] > f["ema20"]) & (f["ret5"] > 0) & (f["rvol"] > 1.5) & (f["clv"] > 0.7)]
    shorts = f[(f["close"] < f["ema20"]) & (f["ret5"] < 0) & (f["rvol"] > 1.5) & (f["clv"] < 0.3)]
    picks = []
    for part, side, sign in ((longs, "LONG", 1), (shorts, "SHORT", -1)):
        part = part.assign(score=sign * (part["ret5"] + 0.5 * part["ret20"]) * part["rvol"])
        picks.append(add_levels(part.nlargest(a.top, "score"), side, a.capital, a.risk))
    return pd.concat(picks)


def index_view(f):
    f = f.copy()
    f["bias"] = "NEUTRAL"
    f.loc[(f["close"] > f["ema20"]) & (f["ret5"] > 0), "bias"] = "BULLISH"
    f.loc[(f["close"] < f["ema20"]) & (f["ret5"] < 0), "bias"] = "BEARISH"
    f["buy_above"], f["sell_below"] = f["high"], f["low"]
    return f[["name", "date", "close", "ret5", "ret20", "bias", "buy_above", "sell_below", "atr"]]


def show(title, df, filename):
    print(f"\n=== {title} ===")
    if df.empty:
        print("No results today.")
        return
    df = df.round(2)
    df.to_csv(filename, index=False)
    print(df.to_string(index=False))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--capital", type=float, default=0)
    p.add_argument("--risk", type=float, default=0.5, help="%% of capital risked per trade")
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--min-turnover", type=float, default=None, help="Rs crore per day")
    a = p.parse_args()
    CACHE.mkdir(exist_ok=True)
    user_min = a.min_turnover

    for ex, default_min in (("nse", 50), ("bse", 5)):
        a.min_turnover = default_min if user_min is None else user_min
        raw = history(ex)
        if raw.empty:
            print(f"\n{ex.upper()}: no data downloaded (check internet or blocking).")
            continue
        print(f"\n{ex.upper()} latest data: {raw['date'].max():%d-%b-%Y}")
        f = features(raw)
        res = scan_stocks(f, a) if len(f) else f
        if len(res):
            keep = ["name", "side", "close", "ret5", "ret20", "rvol", "entry", "stop", "target"]
            res = res[keep + (["qty"] if a.capital else [])]
        show(f"{ex.upper()} stock watchlist", res, f"{ex}_stocks.csv")

    idx = history("idx")
    f = features(idx) if len(idx) else idx
    if len(f):
        main_idx = ["NIFTY 50", "NIFTY BANK", "NIFTY FINANCIAL SERVICES", "NIFTY MIDCAP SELECT",
                    "NIFTY NEXT 50", "NIFTY IT", "NIFTY AUTO", "NIFTY PHARMA", "NIFTY METAL"]
        f = f[f["name"].str.upper().isin(main_idx)]
        show("NSE indices", index_view(f), "nse_indices.csv")

    files = list(Path("bse_index").glob("*.csv"))
    if files:
        b = pd.concat(pd.read_csv(x, parse_dates=["date"]) for x in files).assign(value=0)
        f = features(b.drop_duplicates(["name", "date"]))
        if len(f):
            show("BSE indices", index_view(f), "bse_indices.csv")


if __name__ == "__main__":
    main()
