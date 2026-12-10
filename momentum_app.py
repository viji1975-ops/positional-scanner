import argparse, re
from datetime import datetime

import pandas as pd
import streamlit as st

import momentum_scanner as m

st.title("NSE/BSE Momentum Watchlist")
capital = st.number_input("Capital (Rs)", min_value=0, value=0, step=10000)
risk = st.number_input("Risk per trade (%)", 0.1, 5.0, 0.5)
files = st.file_uploader("Upload bhavcopy files (NSE, BSE, ind_close_all)",
                         type=["csv", "zip"], accept_multiple_files=True)


def read(file):
    n = file.name
    if hit := re.search(r"BhavCopy_(NSE|BSE)_CM_0_0_0_(\d{8})", n, re.I):
        kind, day = hit[1].lower(), datetime.strptime(hit[2], "%Y%m%d").date()
    elif hit := re.search(r"ind_close_all_(\d{8})", n, re.I):
        kind, day = "idx", datetime.strptime(hit[1], "%d%m%Y").date()
    else:
        st.warning(f"Skipped (keep the original file name): {n}")
        return None, None
    m.CACHE.mkdir(exist_ok=True)
    (m.CACHE / f"{kind}_{day:%Y%m%d}.bin").write_bytes(file.getvalue())
    return kind, m.fetch(kind, day)


if st.button("Run scan") and files:
    data = {}
    for file in files:
        kind, df = read(file)
        if df is not None:
            data.setdefault(kind, {})[df["date"].iloc[0]] = df

    for kind, days in data.items():
        st.subheader(f"{kind.upper()}: {len(days)} days, latest {max(days):%d-%b-%Y}")
        if len(days) < 30:
            st.error("Need at least 30 trading days.")
            continue
        f = m.features(pd.concat(days.values()))
        if f.empty:
            st.info("No results.")
            continue
        if kind == "idx":
            res = m.index_view(f[f["name"].str.upper().str.startswith("NIFTY")])
        else:
            a = argparse.Namespace(min_turnover=50 if kind == "nse" else 5,
                                   top=10, capital=capital, risk=risk)
            res = m.scan_stocks(f, a)
        res = res.round(2)
        st.dataframe(res, hide_index=True)
        st.download_button(f"Download {kind} CSV", res.to_csv(index=False), f"{kind}_watchlist.csv")
