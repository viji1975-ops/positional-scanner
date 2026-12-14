def main():
    st.title("📈 NSE F&O Positional Scanner & Next-Day Option Predictor")
    st.caption(
        "Analyzes multi-day Futures buildup, Option OI unwinding, and EOD sentiment "
        "to generate next-day CE/PE option buying setups."
    )

    uploaded_files = st.file_uploader(
        "Upload Daily NSE F&O Bhavcopy ZIP or CSV files (2 to 25+ days)",
        type=["csv", "zip"],
        accept_multiple_files=True,
    )
    repo_files = [f for f in glob.glob(DATA_FOLDER) if f.lower().endswith((".csv", ".zip"))]
    dfs = []

    if uploaded_files:
        for f in uploaded_files:
            parsed = load_fo_bhavcopy(f)
            if not parsed.empty:
                dfs.append(parsed)
    elif repo_files:
        for f in repo_files:
            parsed = load_fo_bhavcopy(f)
            if not parsed.empty:
                dfs.append(parsed)

    if not dfs:
        st.info("👆 Upload at least 1–2 daily NSE F&O Bhavcopy files (CSV or ZIP) to start scanning.")
        return

    raw = pd.concat(dfs, ignore_index=True)
    raw = raw.drop_duplicates(subset=["INSTRUMENT", "SYMBOL", "DATE", "EXPIRY", "STRIKE", "OPTION_TYP"])

    dates = sorted(raw["DATE"].unique())
    latest_date = dates[-1]
    st.success(f"Loaded **{len(dates)} trading day(s)** | Latest Bhavcopy Date: **{pd.Timestamp(latest_date):%d-%b-%Y}**")

    # Sidebar filters
    with st.sidebar:
        st.header("Scanner Filters")
        min_fut_vol = st.number_input("Min Futures Volume (Contracts)", min_value=0, value=500, step=100)
        only_actionable = st.checkbox("Show Only Actionable Next-Day Setups", value=False)
        expiry_choice = st.radio("Option Expiry Scope", ["Nearest Active Expiry", "All Expiries"], index=0)

    # Separate Futures and Options
    futs = raw[raw["INSTRUMENT"] == "FUTSTK"].copy()
    opts = raw[raw["INSTRUMENT"] == "OPTSTK"].copy()

    # Keep nearest active expiry per symbol & date for clean Futures & Option chain alignment
    futs = futs.sort_values(["SYMBOL", "DATE", "EXPIRY"])
    near_futs = futs[futs["EXPIRY"] >= futs["DATE"]].groupby(["SYMBOL", "DATE"], as_index=False).first()

    # Compute day-over-day Futures price % and OI % changes
    near_futs = near_futs.sort_values(["SYMBOL", "DATE"])
    near_futs["PREV_CLOSE"] = near_futs.groupby("SYMBOL")["CLOSE"].shift(1)
    near_futs["PREV_OI"] = near_futs.groupby("SYMBOL")["OPEN_INT"].shift(1)
    near_futs["1D_CHG_%"] = ((near_futs["CLOSE"] - near_futs["PREV_CLOSE"]) / near_futs["PREV_CLOSE"]) * 100
    near_futs["FUT_OI_CHG_%"] = ((near_futs["OPEN_INT"] - near_futs["PREV_OI"]) / near_futs["PREV_OI"]) * 100

    # Filter latest day futures
    latest_futs = near_futs[near_futs["DATE"] == latest_date].copy()
    latest_futs = latest_futs[latest_futs["VOLUME"] >= min_fut_vol]

    # Prepare latest day options
    latest_opts = opts[(opts["DATE"] == latest_date) & (opts["EXPIRY"] >= latest_date)].copy()
    if expiry_choice == "Nearest Active Expiry" and not latest_opts.empty:
        nearest_exp = latest_opts.groupby("SYMBOL")["EXPIRY"].transform("min")
        latest_opts = latest_opts[latest_opts["EXPIRY"] == nearest_exp].copy()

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

        results.append(
            {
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
            }
        )

    res_df = pd.DataFrame(results)
    if res_df.empty:
        st.warning("No F&O symbols matched your volume filter on the latest date.")
        return

    res_df = res_df.sort_values(by=["SETUP_SCORE", "OI_SCORE"], key=lambda s: s.abs(), ascending=False)

    # Summary KPI metrics
    calls_df = res_df[res_df["NEXT_DAY_SIGNAL"].str.contains("BUY CALL")]
    puts_df = res_df[res_df["NEXT_DAY_SIGNAL"].str.contains("BUY PUT")]

    c1, c2, c3 = st.columns(3)
    c1.metric("Total F&O Stocks Scanned", len(res_df))
    c2.metric("🟢 Next-Day Call (CE) Setups", len(calls_df))
    c3.metric("🔴 Next-Day Put (PE) Setups", len(puts_df))

    tab1, tab2, tab3 = st.tabs(["🎯 Next-Day Option Picks", "📊 Full EOD Sentiment & OI Board", "🔍 Single Stock Option Chain"])

    with tab1:
        actionable_df = res_df[res_df["NEXT_DAY_SIGNAL"].str.contains("BUY")]
        if actionable_df.empty:
            st.info("No high-conviction BUY CALL or BUY PUT setups triggered today (ensure at least 2 days of Bhavcopy are uploaded).")
        else:
            st.dataframe(actionable_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download Next-Day Option Picks (CSV)",
                data=actionable_df.to_csv(index=False).encode("utf-8"),
                file_name=f"next_day_option_picks_{pd.Timestamp(latest_date):%Y%m%d}.csv",
                mime="text/csv",
            )

    with tab2:
        display_df = actionable_df if only_actionable else res_df
        st.dataframe(display_df, use_container_width=True, hide_index=True)
        st.download_button(
            "Download Full Scanner Output (CSV)",
            data=display_df.to_csv(index=False).encode("utf-8"),
            file_name=f"fo_positional_scanner_{pd.Timestamp(latest_date):%Y%m%d}.csv",
            mime="text/csv",
        )

    with tab3:
        selected_sym = st.selectbox("Select Stock Symbol", sorted(res_df["SYMBOL"].unique()))
        sym_chain = latest_opts[latest_opts["SYMBOL"] == selected_sym].sort_values(["EXPIRY", "STRIKE", "OPTION_TYP"])
        if sym_chain.empty:
            st.info("No option chain data available for this symbol.")
        else:
            st.dataframe(
                sym_chain[["EXPIRY", "STRIKE", "OPTION_TYP", "CLOSE", "VOLUME", "OPEN_INT", "CHG_IN_OI", "OI_CHG_%", "OI_ACTION"]],
                use_container_width=True,
                hide_index=True,
            )


if __name__ == "__main__":
    main()
