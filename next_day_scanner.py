import glob
import zipfile
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(page_title="NSE F&O Positional & Option Buying Scanner", layout="wide")
DATA_FOLDER = "data/daily_fo_bhavcopy/*.*"


def load_fo_bhavcopy(file_obj):
    filename = getattr(file_obj, "name", str(file_obj))
    if filename.lower().endswith(".zip"):
        with zipfile.ZipFile(file_obj) as z:
            csv_files = [f for f in z.namelist() if f.lower().endswith(".csv")]
            if not csv_files:
                return pd.DataFrame()
            with z.open(next(iter(csv_files))) as f:
                df = pd.read_csv(f, low_memory=False)
    else:
        df = pd.read_csv(file_obj, low_memory=False)

    df.columns = [c.strip() for c in df.columns]

    if "TckrSymb" in df.columns:
        df = df[df["FinInstrmTp"].isin(["STF", "STO"])].copy()
        out = pd.DataFrame()
        out["INSTRUMENT"] = df["FinInstrmTp"].map({"STF": "FUTSTK", "STO": "OPTSTK"})
        out["SYMBOL"] = df["TckrSymb"].astype(str).str.strip()
        out["DATE"] = pd.to_datetime(df["TradDt"], format="mixed", errors="coerce")
        out["EXPIRY"] = pd.to_datetime(df["XpryDt"], format="mixed", errors="coerce")
        out["STRIKE"] = pd.to_numeric(df["StrkPric"], errors="coerce").fillna(0)
        out["OPTION_TYP"] = df["OptnTp"].fillna("XX").astype(str).str.strip()
        out["CLOSE"] = pd.to_numeric(df["ClsPric"], errors="coerce")
        out["HIGH"] = pd.to_numeric(df["HghPric"] if "HghPric" in df.columns else df["ClsPric"], errors="coerce")
        out["LOW"] = pd.to_numeric(df["LwPric"] if "LwPric" in df.columns else df["ClsPric"], errors="coerce")
        out["OPEN_INT"] = pd.to_numeric(df["OpnIntrst"], errors="coerce").fillna(0)
        out["CHG_IN_OI"] = pd.to_numeric(df["ChngInOpnIntrst"], errors="coerce").fillna(0)
        out["VOLUME"] = pd.to_numeric(df["TtlTradgVol"], errors="coerce").fillna(0)
        return out.dropna(subset=["DATE", "EXPIRY", "CLOSE"])

    elif "INSTRUMENT" in df.columns:
        df = df[df["INSTRUMENT"].isin(["FUTSTK", "OPTSTK"])].copy()
        out = pd.DataFrame()
        out["INSTRUMENT"] = df["INSTRUMENT"].astype(str).str.strip()
        out["SYMBOL"] = df["SYMBOL"].astype(str).str.strip()
        out["DATE"] = pd.to_datetime(df["TIMESTAMP"], format="mixed", errors="coerce")
        out["EXPIRY"] = pd.to_datetime(df["EXPIRY_DT"], format="mixed", errors="coerce")
        out["STRIKE"] = pd.to_numeric(df["STRIKE_PR"], errors="coerce").fillna(0)
        out["OPTION_TYP"] = df["OPTION_TYP"].fillna("XX").astype(str).str.strip()
        out["CLOSE"] = pd.to_numeric(df["CLOSE"], errors="coerce")
        out["HIGH"] = pd.to_numeric(df["HIGH"] if "HIGH" in df.columns else df["CLOSE"], errors="coerce")
        out["LOW"] = pd.to_numeric(df["LOW"] if "LOW" in df.columns else df["CLOSE"], errors="coerce")
        out["OPEN_INT"] = pd.to_numeric(df["OPEN_INT"], errors="coerce").fillna(0)
        out["CHG_IN_OI"] = pd.to_numeric(df["CHG_IN_OI"], errors="coerce").fillna(0)
        out["VOLUME"] = pd.to_numeric(df["CONTRACTS"], errors="coerce").fillna(0)
        return out.dropna(subset=["DATE", "EXPIRY", "CLOSE"])

    st.error(f"Unrecognized columns in {filename}: {list(df.columns)}")
    return pd.DataFrame()


def classify_oi_action(row):
    prev_oi = row["OPEN_INT"] - row["CHG_IN_OI"]
    if prev_oi <= 0:
        return "Massive Addition" if row["CHG_IN_OI"] > 0 else "Neutral"
    pct_oi_chg = (row["CHG_IN_OI"] / prev_oi) * 100
    if pct_oi_chg >= 20:
        return "Massive Addition"
    elif pct_oi_chg >= 5:
        return "Addition"
    elif pct_oi_chg <= -20:
        return "Massive Windup"
    elif pct_oi_chg <= -5:
        return "Windup"
    return "Neutral"


def compute_eod_sentiment(sym_opts, price_chg_1d):
    if sym_opts.empty or pd.isna(price_chg_1d):
        return 0, "NEUTRAL / SIDEWAYS", "None", "None"

    ce_opts = sym_opts[sym_opts["OPTION_TYP"] == "CE"].copy()
    pe_opts = sym_opts[sym_opts["OPTION_TYP"] == "PE"].copy()
    top_ce = ce_opts.reindex(ce_opts["CHG_IN_OI"].abs().sort_values(ascending=False).index).head(3)
    top_pe = pe_opts.reindex(pe_opts["CHG_IN_OI"].abs().sort_values(ascending=False).index).head(3)

    oi_score = 0
    for _, r in top_ce.iterrows():
        if r["OI_ACTION"] == "Massive Windup":
            oi_score += 2
        elif r["OI_ACTION"] == "Windup":
            oi_score += 1
        elif r["OI_ACTION"] == "Massive Addition":
            oi_score -= 2
        elif r["OI_ACTION"] == "Addition":
            oi_score -= 1

    for _, r in top_pe.iterrows():
        if r["OI_ACTION"] == "Massive Addition":
            oi_score += 2
        elif r["OI_ACTION"] == "Addition":
            oi_score += 1
        elif r["OI_ACTION"] == "Massive Windup":
            oi_score -= 2
        elif r["OI_ACTION"] == "Windup":
            oi_score -= 1

    ce_list = [f"{int(r['STRIKE'])}CE ({r['OI_ACTION']})" for _, r in top_ce.iterrows() if r["OI_ACTION"] != "Neutral"]
    pe_list = [f"{int(r['STRIKE'])}PE ({r['OI_ACTION']})" for _, r in top_pe.iterrows() if r["OI_ACTION"] != "Neutral"]
    ce_summary = ", ".join(ce_list) if ce_list else "Neutral"
    pe_summary = ", ".join(pe_list) if pe_list else "Neutral"

    if price_chg_1d > 0.5:
        if oi_score >= 3:
            sentiment = "STRONG BULLISH"
        elif oi_score >= 1:
            sentiment = "BULLISH"
        elif oi_score <= -2:
            sentiment = "REVERSAL WATCH"
        else:
            sentiment = "NEUTRAL / SIDEWAYS"
    elif price_chg_1d < -0.5:
        if oi_score <= -3:
            sentiment = "STRONG BEARISH"
        elif oi_score <= -1:
            sentiment = "BEARISH"
        elif oi_score >= 2:
            sentiment = "REVERSAL WATCH"
        else:
            sentiment = "NEUTRAL / SIDEWAYS"
    else:
        sentiment = "REVERSAL WATCH" if abs(oi_score) >= 3 else "NEUTRAL / SIDEWAYS"

    return oi_score, sentiment, ce_summary, pe_summary


def evaluate_next_day_setup(fut_row, sym_opts):
    price_chg = fut_row["1D_CHG_%"]
    fut_oi_chg = fut_row["FUT_OI_CHG_%"]
    spot = fut_row["CLOSE"]

    if sym_opts.empty or pd.isna(price_chg):
        return "NO SETUP", "-", 0.0, 0, "Upload 2+ days for Next-Day signal"

    near_opts = sym_opts[
        (sym_opts["STRIKE"] >= spot * 0.94)
        & (sym_opts["STRIKE"] <= spot * 1.06)
        & (sym_opts["VOLUME"] > 0)
    ].copy()
    if near_opts.empty:
        return "NO SETUP", "-", 0.0, 0, "Illiquid Strikes"

    ce_near = near_opts[near_opts["OPTION_TYP"] == "CE"].copy()
    pe_near = near_opts[near_opts["OPTION_TYP"] == "PE"].copy()

    ce_windup = ce_near[ce_near["CHG_IN_OI"] < 0]["CHG_IN_OI"].sum()
    pe_add = pe_near[pe_near["CHG_IN_OI"] > 0]["CHG_IN_OI"].sum()
    pe_windup = pe_near[pe_near["CHG_IN_OI"] < 0]["CHG_IN_OI"].sum()
    ce_add = ce_near[ce_near["CHG_IN_OI"] > 0]["CHG_IN_OI"].sum()

    score = 0
    reasons = list()

    if 0.4 <= price_chg <= 5.5:
        score += 2
        if pd.notna(fut_oi_chg) and fut_oi_chg > 2.0:
            score += 2
            reasons.append(f"Fut Long Buildup (OI +{fut_oi_chg:.1f}%)")
        else:
            reasons.append(f"Bullish Momentum (+{price_chg:.1f}%)")
    elif -5.5 <= price_chg <= -0.4:
        score -= 2
        if pd.notna(fut_oi_chg) and fut_oi_chg > 2.0:
            score -= 2
            reasons.append(f"Fut Short Buildup (OI +{fut_oi_chg:.1f}%)")
        else:
            reasons.append(f"Bearish Momentum ({price_chg:.1f}%)")
    elif abs(price_chg) > 5.5:
        return "EXHAUSTED (SKIP)", "-", 0.0, 0, f"Already moved {price_chg:.1f}% today"

    if abs(ce_windup) > abs(ce_add) and abs(ce_windup) > 0:
        score += 2
        reasons.append("CE Writers Unwinding")
    if pe_add > abs(pe_windup) and pe_add > 0:
        score += 2
        reasons.append("PE Support Added")

    if abs(pe_windup) > abs(pe_add) and abs(pe_windup) > 0:
        score -= 2
        reasons.append("PE Writers Unwinding")
    if ce_add > abs(ce_windup) and ce_add > 0:
        score -= 2
        reasons.append("CE Resistance Added")

    if score >= 4 and not ce_near.empty:
        trapped_ce = ce_near[ce_near["CHG_IN_OI"] < 0].sort_values("CHG_IN_OI")
        if not trapped_ce.empty:
            best_row = trapped_ce.head(1).squeeze()
            strike_note = f"Trapped CE ({best_row['OI_CHG_%']:.0f}% OI)"
        else:
            ce_near["DIST"] = (ce_near["STRIKE"] - spot).abs()
            best_row = ce_near.sort_values("DIST").head(1).squeeze()
            strike_note = "ATM CE"
        strike_str = f"{best_row['STRIKE']:g} CE"
        full_reason = " + ".join(reasons) + f" | {strike_note}"
        return "🟢 BUY CALL (CE)", strike_str, float(best_row["CLOSE"]), score, full_reason

    elif score <= -4 and not pe_near.empty:
        trapped_pe = pe_near[pe_near["CHG_IN_OI"] < 0].sort_values("CHG_IN_OI")
        if not trapped_pe.empty:
            best_row = trapped_pe.head(1).squeeze()
            strike_note = f"Trapped PE ({best_row['OI_CHG_%']:.0f}% OI)"
        else:
            pe_near["DIST"] = (pe_near["STRIKE"] - spot).abs()
            best_row = pe_near.sort_values("DIST").head(1).squeeze()
            strike_note = "ATM PE"
        strike_str = f"{best_row['STRIKE']:g} PE"
        full_reason = " + ".join(reasons) + f" | {strike_note}"
        return "🔴 BUY PUT (PE)", strike_str, float(best_row["CLOSE"]), score, full_reason

    return "NEUTRAL / WAIT", "-", 0.0, score, "No clear next-day edge"

def main():
    st.title("📈 NSE F&O Positional Scanner & Next-Day Option Predictor")
    uploaded_files = st.file_uploader("Upload Daily NSE F&O Bhavcopy ZIP or CSV files (2 to 25+ days)", type=["csv", "zip"], accept_multiple_files=True)
    repo_files = [f for f in glob.glob(DATA_FOLDER) if f.lower().endswith((".csv", ".zip"))]
    dfs = [load_fo_bhavcopy(f) for f in (uploaded_files or repo_files)]
    dfs = [d for d in dfs if not d.empty]

    if not dfs:
        st.info("👆 Upload at least 1–2 daily NSE F&O Bhavcopy files (CSV or ZIP) to start scanning.")
        return

    raw = pd.concat(dfs, ignore_index=True).drop_duplicates(subset=["INSTRUMENT", "SYMBOL", "DATE", "EXPIRY", "STRIKE", "OPTION_TYP"])
    dates = sorted(raw["DATE"].unique())
    latest_date = dates[-1]
    st.success(f"Loaded **{len(dates)} trading day(s)** | Latest Bhavcopy Date: **{pd.Timestamp(latest_date):%d-%b-%Y}**")

    with st.sidebar:
        st.header("Scanner Filters")
        min_fut_vol = st.number_input("Min Futures Volume (Contracts)", min_value=0, value=500, step=100)
        only_actionable = st.checkbox("Show Only Actionable Next-Day Setups", value=False)
        expiry_choice = st.radio("Option Expiry Scope", ["Nearest Active Expiry", "All Expiries"], index=0)

    futs = raw[raw["INSTRUMENT"] == "FUTSTK"].sort_values(["SYMBOL", "DATE", "EXPIRY"])
    opts = raw[raw["INSTRUMENT"] == "OPTSTK"].copy()

    near_futs = futs[futs["EXPIRY"] >= futs["DATE"]].groupby(["SYMBOL", "DATE"], as_index=False).first().sort_values(["SYMBOL", "DATE"])
    near_futs["PREV_CLOSE"] = near_futs.groupby("SYMBOL")["CLOSE"].shift(1)
    near_futs["PREV_OI"] = near_futs.groupby("SYMBOL")["OPEN_INT"].shift(1)
    near_futs["1D_CHG_%"] = ((near_futs["CLOSE"] - near_futs["PREV_CLOSE"]) / near_futs["PREV_CLOSE"]) * 100
    near_futs["FUT_OI_CHG_%"] = ((near_futs["OPEN_INT"] - near_futs["PREV_OI"]) / near_futs["PREV_OI"]) * 100

    latest_futs = near_futs[(near_futs["DATE"] == latest_date) & (near_futs["VOLUME"] >= min_fut_vol)].copy()
    latest_opts = opts[(opts["DATE"] == latest_date) & (opts["EXPIRY"] >= latest_date)].copy()

    if expiry_choice == "Nearest Active Expiry" and not latest_opts.empty:
        latest_opts = latest_opts[latest_opts["EXPIRY"] == latest_opts.groupby("SYMBOL")["EXPIRY"].transform("min")].copy()

    if not latest_opts.empty:
        prev_opt_oi = latest_opts["OPEN_INT"] - latest_opts["CHG_IN_OI"]
        latest_opts["OI_CHG_%"] = np.where(prev_opt_oi > 0, (latest_opts["CHG_IN_OI"] / prev_opt_oi) * 100, 0.0)
        latest_opts["OI_ACTION"] = latest_opts.apply(classify_oi_action, axis=1)

    results = []
    for _, fut_row in latest_futs.iterrows():
        sym = fut_row["SYMBOL"]
        sym_opts = latest_opts[latest_opts["SYMBOL"] == sym] if not latest_opts.empty else pd.DataFrame()
        oi_score, sentiment, ce_summary, pe_summary = compute_eod_sentiment(sym_opts, fut_row["1D_CHG_%"])
        signal, strike, opt_ltp, setup_score, reason = evaluate_next_day_setup(fut_row, sym_opts)
        results.append({
            "SYMBOL": sym,
            "FUT_CLOSE": round(fut_row["CLOSE"], 2),
            "1D_CHG_%": round(fut_row["1D_CHG_%"], 2) if pd.notna(fut_row["1D_CHG_%"]) else 0.0,
            "FUT_OI_CHG_%": round(fut_row["FUT_OI_CHG_%"], 2) if pd.notna(fut_row["FUT_OI_CHG_%"]) else 0.0,
            "EOD_SENTIMENT": sentiment,
            "OI_SCORE": oi_score,
            "NEXT_DAY_SIGNAL": signal,
            "PICK_STRIKE": strike,
            "OPT_CLOSE": round(opt_ltp, 2),
            "SETUP_SCORE": setup_score,
            "REASON": reason,
            "TOP_CE_ACTIVITY": ce_summary,
            "TOP_PE_ACTIVITY": pe_summary,
        })

    res_df = pd.DataFrame(results)
    if res_df.empty:
        st.warning("No F&O symbols matched your volume filter on the latest date.")
        return

    res_df = res_df.sort_values(by=["SETUP_SCORE", "OI_SCORE"], key=lambda s: s.abs(), ascending=False)
    calls_df = res_df[res_df["NEXT_DAY_SIGNAL"].str.contains("BUY CALL")]
    puts_df = res_df[res_df["NEXT_DAY_SIGNAL"].str.contains("BUY PUT")]
    actionable_df = res_df[res_df["NEXT_DAY_SIGNAL"].str.contains("BUY")]

    c1, c2, c3 = st.columns(3)
    c1.metric("Total F&O Stocks Scanned", len(res_df))
    c2.metric("🟢 Next-Day Call (CE) Setups", len(calls_df))
    c3.metric("🔴 Next-Day Put (PE) Setups", len(puts_df))

    tab1, tab2, tab3 = st.tabs(["🎯 Next-Day Option Picks", "📊 Full EOD Sentiment & OI Board", "🔍 Single Stock Option Chain"])
    with tab1:
        if actionable_df.empty:
            st.info("No high-conviction BUY CALL or BUY PUT setups triggered today (ensure at least 2 days of Bhavcopy are uploaded).")
        else:
            st.dataframe(actionable_df, use_container_width=True, hide_index=True)
            st.download_button("Download Next-Day Option Picks (CSV)", data=actionable_df.to_csv(index=False).encode("utf-8"), file_name=f"next_day_option_picks_{pd.Timestamp(latest_date):%Y%m%d}.csv", mime="text/csv")

    with tab2:
        display_df = actionable_df if only_actionable else res_df
        st.dataframe(display_df, use_container_width=True, hide_index=True)
        st.download_button("Download Full Scanner Output (CSV)", data=display_df.to_csv(index=False).encode("utf-8"), file_name=f"fo_positional_scanner_{pd.Timestamp(latest_date):%Y%m%d}.csv", mime="text/csv")

    with tab3:
        selected_sym = st.selectbox("Select Stock Symbol", sorted(res_df["SYMBOL"].unique()))
        sym_chain = latest_opts[latest_opts["SYMBOL"] == selected_sym].sort_values(["EXPIRY", "STRIKE", "OPTION_TYP"])
        if sym_chain.empty:
            st.info("No option chain data available for this symbol.")
        else:
            st.dataframe(sym_chain[["EXPIRY", "STRIKE", "OPTION_TYP", "CLOSE", "VOLUME", "OPEN_INT", "CHG_IN_OI", "OI_CHG_%", "OI_ACTION"]], use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()


