import io
import zipfile
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go


def classify_activity(chg_pct: float, oi_chg: float) -> str:
    """Classifies institutional option activity into the 4 standard terms."""
    if chg_pct > 0 and oi_chg > 0:
        return "Option Buying"
    elif chg_pct <= 0 and oi_chg > 0:
        return "Option Writing"
    elif chg_pct > 0 and oi_chg <= 0:
        return "Short Covering"
    else:
        return "Long Unwinding"


def compute_max_pain(df_exp: pd.DataFrame) -> float:
    """Calculates the exact Max Pain strike safely even with duplicate rows."""
    strikes = sorted(df_exp["Strike"].dropna().unique())
    if not strikes:
        return 0.0

    ce_series = df_exp[df_exp["Option_Type"] == "CE"].groupby("Strike")["OI"].sum()
    pe_series = df_exp[df_exp["Option_Type"] == "PE"].groupby("Strike")["OI"].sum()

    min_pain = float("inf")
    max_pain_strike = strikes[len(strikes) // 2]

    for test_strike in strikes:
        ce_loss = sum(max(0.0, test_strike - k) * ce_series.get(k, 0.0) for k in strikes)
        pe_loss = sum(max(0.0, k - test_strike) * pe_series.get(k, 0.0) for k in strikes)
        total_pain = ce_loss + pe_loss
        if total_pain < min_pain:
            min_pain = total_pain
            max_pain_strike = test_strike

    return float(max_pain_strike)


def read_csv_or_zip(uploaded_file) -> list[pd.DataFrame]:
    """Reads a single .csv or .zip file (extracting all CSVs inside) into DataFrames."""
    dfs = []
    name = uploaded_file.name.lower()

    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(uploaded_file.read())) as zf:
            for inner_name in zf.namelist():
                if inner_name.lower().endswith(".csv") and not inner_name.startswith("__MACOSX"):
                    with zf.open(inner_name) as f:
                        dfs.append(pd.read_csv(f, low_memory=False))
    elif name.endswith(".csv"):
        dfs.append(pd.read_csv(uploaded_file, low_memory=False))

    return dfs


def parse_bhavcopy_files(uploaded_files) -> pd.DataFrame:
    """Parses NSE and BSE UDiFF F&O Bhavcopy (.csv or .zip) into unified format."""
    frames = []

    for up_file in uploaded_files:
        raw_list = read_csv_or_zip(up_file)
        for raw in raw_list:
            if "FinInstrmTp" not in raw.columns or "OptnTp" not in raw.columns:
                continue

            sub = raw[raw["FinInstrmTp"].astype(str).str.strip() == "IDO"].copy()
            if sub.empty:
                continue

            prev_close = pd.to_numeric(sub["PrvsClsgPric"], errors="coerce").replace(0, np.nan)
            close_price = pd.to_numeric(sub["ClsPric"], errors="coerce").fillna(0.0)
            chg_pct = ((close_price - prev_close) / prev_close * 100).fillna(0.0)
            vol = pd.to_numeric(sub["TtlTradgVol"], errors="coerce").fillna(0)

            if "TtlTrfVal" in sub.columns:
                trf_val = pd.to_numeric(sub["TtlTrfVal"], errors="coerce").fillna(0.0)
                cr_val = np.where(trf_val > 0, trf_val / 1e7, (close_price * vol) / 1e7)
            else:
                cr_val = (close_price * vol) / 1e7

            trade_dt = (
                sub["TradDt"].astype(str).str.strip()
                if "TradDt" in sub.columns
                else "Latest"
            )

            mapped = pd.DataFrame({
                "Trade_Date": trade_dt,
                "Index": sub["TckrSymb"].astype(str).str.strip(),
                "Expiry": sub["XpryDt"].astype(str).str.strip(),
                "Strike": pd.to_numeric(sub["StrkPric"], errors="coerce"),
                "Option_Type": sub["OptnTp"].astype(str).str.strip(),
                "Close": close_price,
                "Chg%": chg_pct.round(4),
                "Volume": vol,
                "OI": pd.to_numeric(sub["OpnIntrst"], errors="coerce").fillna(0),
                "OI_Chg": pd.to_numeric(sub["ChngInOpnIntrst"], errors="coerce").fillna(0),
                "Spot": pd.to_numeric(sub["UndrlygPric"], errors="coerce").fillna(0.0),
                "Cr": np.round(cr_val, 2),
            })

            mapped = mapped.dropna(subset=["Strike"])
            mapped["Activity"] = mapped.apply(
                lambda r: classify_activity(r["Chg%"], r["OI_Chg"]), axis=1
            )
            frames.append(mapped)

    if not frames:
        return pd.DataFrame()

    combined = pd.concat(frames, ignore_index=True)
    combined = combined.drop_duplicates(
        subset=["Trade_Date", "Index", "Expiry", "Strike", "Option_Type"]
    )
    return combined


def filter_strike_window(sub: pd.DataFrame, strike_window: str) -> tuple[pd.DataFrame, float, float]:
    """Filters dataframe to ±N strikes around ATM if requested."""
    spot = float(sub["Spot"].iloc[0]) if sub["Spot"].iloc[0] > 0 else float(sub["Strike"].median())
    strikes = sorted(sub["Strike"].unique())
    atm_strike = float(min(strikes, key=lambda x: abs(x - spot)))

    if strike_window == "All Strikes" or not strikes:
        return sub, spot, atm_strike

    n_strikes = int(strike_window.replace("±", "").split()[0])
    atm_idx = strikes.index(atm_strike)
    low_idx = max(0, atm_idx - n_strikes)
    high_idx = min(len(strikes) - 1, atm_idx + n_strikes)
    allowed_strikes = set(strikes[low_idx : high_idx + 1])

    filtered = sub[sub["Strike"].isin(allowed_strikes)].copy()
    return filtered, spot, atm_strike


def analyze_index_action_plan(
    df: pd.DataFrame, index_name: str, selected_expiry: str, strike_window: str
) -> dict:
    """Combines Activity, Top-10 Turnover, and OI Drill-Down for the selected index, expiry & strike window."""
    raw_sub = df[(df["Index"] == index_name) & (df["Expiry"] == selected_expiry)].copy()
    if raw_sub.empty:
        return {}

    sub, spot, atm_strike = filter_strike_window(raw_sub, strike_window)
    strikes = sorted(sub["Strike"].unique())
    strike_step = float(np.median(np.diff(strikes))) if len(strikes) > 1 else 50.0

    atm_ce_rows = sub[(sub["Strike"] == atm_strike) & (sub["Option_Type"] == "CE")]
    atm_pe_rows = sub[(sub["Strike"] == atm_strike) & (sub["Option_Type"] == "PE")]

    atm_ce_close = float(atm_ce_rows["Close"].iloc[0]) if not atm_ce_rows.empty else 0.0
    atm_pe_close = float(atm_pe_rows["Close"].iloc[0]) if not atm_pe_rows.empty else 0.0
    atm_ce_act = atm_ce_rows["Activity"].iloc[0] if not atm_ce_rows.empty else "N/A"
    atm_pe_act = atm_pe_rows["Activity"].iloc[0] if not atm_pe_rows.empty else "N/A"
    atm_ce_oi = float(atm_ce_rows["OI"].iloc[0]) if not atm_ce_rows.empty else 0.0
    atm_pe_oi = float(atm_pe_rows["OI"].iloc[0]) if not atm_pe_rows.empty else 0.0

    straddle_prem = atm_ce_close + atm_pe_close
    naked_ce_be = atm_strike + atm_ce_close
    naked_pe_be = atm_strike - atm_pe_close
    upper_straddle_trap = atm_strike + straddle_prem
    lower_straddle_trap = atm_strike - straddle_prem

    top10_turn = sub.sort_values(by="Cr", ascending=False).head(10)
    top_turn_row = top10_turn.iloc[0]
    top_turn_label = f"{int(top_turn_row['Strike'])} {top_turn_row['Option_Type']}"
    top_turn_cr = float(top_turn_row["Cr"])
    top_turn_close = float(top_turn_row["Close"])

    itm_ce_writing = top10_turn[
        (top10_turn["Option_Type"] == "CE")
        & (top10_turn["Strike"] <= spot - strike_step)
        & (top10_turn["Activity"] == "Option Writing")
    ]
    itm_pe_writing = top10_turn[
        (top10_turn["Option_Type"] == "PE")
        & (top10_turn["Strike"] >= spot + strike_step)
        & (top10_turn["Activity"] == "Option Writing")
    ]

    ce_all = sub[sub["Option_Type"] == "CE"]
    pe_all = sub[sub["Option_Type"] == "PE"]
    total_ce_oi = float(ce_all["OI"].sum())
    total_pe_oi = float(pe_all["OI"].sum())
    pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 0.0

    net_ce_oi_chg = float(ce_all["OI_Chg"].sum())
    net_pe_oi_chg = float(pe_all["OI_Chg"].sum())

    strongest_ce_row = ce_all.sort_values(by="OI", ascending=False).iloc[0] if not ce_all.empty else None
    strongest_pe_row = pe_all.sort_values(by="OI", ascending=False).iloc[0] if not pe_all.empty else None
    max_pain = compute_max_pain(sub)

    otm_ce_walls = ce_all[ce_all["Strike"] > naked_ce_be].sort_values(by="OI", ascending=False)
    ultimate_ce_wall = float(otm_ce_walls["Strike"].iloc[0]) if not otm_ce_walls.empty else upper_straddle_trap

    otm_pe_walls = pe_all[pe_all["Strike"] < naked_pe_be].sort_values(by="OI", ascending=False)
    ultimate_pe_wall = float(otm_pe_walls["Strike"].iloc[0]) if not otm_pe_walls.empty else lower_straddle_trap

    total_vol = float(sub["Volume"].sum())
    if total_vol < 500:
        regime = "ILLIQUID — DO NOT TRADE"
        primary_bias = "AVOID (Zero/Thin Liquidity & Wide Spreads)"
    elif atm_ce_act == "Option Writing" and atm_pe_act == "Option Writing":
        regime = "TRAP / RANGEBOUND (Double-Sided Writing — Avoid 9:15 AM Buy)"
        if not itm_ce_writing.empty and itm_pe_writing.empty:
            primary_bias = "PE Breakdown Favored (Institutions Writing ITM Calls)"
        elif not itm_pe_writing.empty and itm_ce_writing.empty:
            primary_bias = "CE Breakout Favored (Institutions Writing ITM Puts)"
        elif pcr < 0.85:
            primary_bias = "Slight Downside / Capped Upside (Low PCR + Call Wall)"
        elif pcr > 1.15:
            primary_bias = "Buy-on-Dips / Upside Squeeze Favored (Strong Put Floor)"
        else:
            primary_bias = "Neutral Straddle Pin — Trade Only Outside Breakevens"
    elif atm_ce_act in ["Option Buying", "Short Covering"] and atm_pe_act == "Option Writing":
        regime = "PERFECT UPSIDE SETUP (CE Momentum + PE Floor)"
        primary_bias = "STRONG CE BUY"
    elif atm_pe_act in ["Option Buying", "Short Covering"] and atm_ce_act == "Option Writing":
        regime = "PERFECT DOWNSIDE SETUP (PE Momentum + CE Ceiling)"
        primary_bias = "STRONG PE BUY"
    else:
        regime = "MIXED / TRANSITIONAL"
        primary_bias = "Wait for ATM Breakeven Confirmation"

    ce_wall_desc = (
        f"Ultimate Call Wall ({int(strongest_ce_row['Strike'])} CE: {strongest_ce_row['OI']/1e5:.2f}L OI)"
        if strongest_ce_row is not None
        else "Upper Resistance"
    )
    pe_wall_desc = (
        f"Major Outer Put Floor ({int(strongest_pe_row['Strike'])} PE: {strongest_pe_row['OI']/1e5:.2f}L OI)"
        if strongest_pe_row is not None
        else "Lower Support"
    )

    cheat_sheet = [
        {"Level": round(ultimate_ce_wall, 2), "Source Chart": "Chart 3 (OI Drill-Down)", "Role & Institutional Meaning": ce_wall_desc},
        {"Level": round(upper_straddle_trap, 2), "Source Chart": f"Chart 1 ({int(atm_strike)} Straddle)", "Role & Institutional Meaning": f"Upper Full Straddle Trap ({int(atm_strike)} + {straddle_prem:.2f})"},
        {"Level": round(naked_ce_be, 2), "Source Chart": f"Chart 1 & 2 ({int(atm_strike)} CE)", "Role & Institutional Meaning": f"CE Buy Breakout Level ({int(atm_strike)} CE Writer Breakeven)"},
        {"Level": round(max_pain, 2), "Source Chart": "Chart 1, 2 & 3", "Role & Institutional Meaning": f"Max Pain Anchor (Spot: {spot:.2f} | ATM: {int(atm_strike)})"},
        {"Level": round(float(top_turn_row["Strike"]), 2), "Source Chart": f"Chart 2 (₹{top_turn_cr:,.0f} Cr)", "Role & Institutional Meaning": f"Highest Turnover Strike ({top_turn_label} @ ₹{top_turn_close:.2f})"},
        {"Level": round(naked_pe_be, 2), "Source Chart": f"Chart 1 ({int(atm_strike)} PE Close)", "Role & Institutional Meaning": f"PE Buy Breakdown Level ({int(atm_strike)} PE Writer Breakeven)"},
        {"Level": round(lower_straddle_trap, 2), "Source Chart": f"Chart 1 ({int(atm_strike)} Straddle)", "Role & Institutional Meaning": f"Lower Full Straddle Trap ({int(atm_strike)} - {straddle_prem:.2f})"},
        {"Level": round(ultimate_pe_wall, 2), "Source Chart": "Chart 3 (OI Drill-Down)", "Role & Institutional Meaning": pe_wall_desc},
    ]

    cheat_sheet_df = (
        pd.DataFrame(cheat_sheet)
        .drop_duplicates(subset=["Level", "Role & Institutional Meaning"])
        .sort_values(by="Level", ascending=False)
        .reset_index(drop=True)
    )

    return {
        "index": index_name,
        "expiry": selected_expiry,
        "spot": spot,
        "atm_strike": atm_strike,
        "atm_ce_close": atm_ce_close,
        "atm_pe_close": atm_pe_close,
        "atm_ce_act": atm_ce_act,
        "atm_pe_act": atm_pe_act,
        "atm_ce_oi": atm_ce_oi,
        "atm_pe_oi": atm_pe_oi,
        "straddle_prem": straddle_prem,
        "naked_ce_be": naked_ce_be,
        "naked_pe_be": naked_pe_be,
        "upper_straddle_trap": upper_straddle_trap,
        "lower_straddle_trap": lower_straddle_trap,
        "max_pain": max_pain,
        "pcr": pcr,
        "net_ce_oi_chg": net_ce_oi_chg,
        "net_pe_oi_chg": net_pe_oi_chg,
        "top_turn_label": top_turn_label,
        "top_turn_cr": top_turn_cr,
        "itm_ce_strikes": sorted([int(s) for s in itm_ce_writing["Strike"].tolist()]),
        "itm_pe_strikes": sorted([int(s) for s in itm_pe_writing["Strike"].tolist()]),
        "regime": regime,
        "primary_bias": primary_bias,
        "cheat_sheet_df": cheat_sheet_df,
        "ultimate_ce_wall": ultimate_ce_wall,
        "ultimate_pe_wall": ultimate_pe_wall,
        "filtered_sub": sub,
    }


def render_oi_charts(sub_df: pd.DataFrame, atm_strike: float, index_name: str, strike_window: str):
    """Renders side-by-side Total OI and Change-in-OI bar charts around ATM."""
    st.markdown(f"#### 📊 Visual OI & Intraday OI Shift ({index_name} — {strike_window})")

    chart_df = sub_df.copy()
    if strike_window == "All Strikes":
        strikes = sorted(chart_df["Strike"].unique())
        if atm_strike in strikes:
            idx = strikes.index(atm_strike)
            allowed = set(strikes[max(0, idx - 10) : min(len(strikes), idx + 11)])
            chart_df = chart_df[chart_df["Strike"].isin(allowed)]

    piv_oi = chart_df.pivot_table(index="Strike", columns="Option_Type", values="OI", aggfunc="sum").fillna(0) / 1e5
    piv_chg = chart_df.pivot_table(index="Strike", columns="Option_Type", values="OI_Chg", aggfunc="sum").fillna(0) / 1e5

    col_c1, col_c2 = st.columns(2)

    with col_c1:
        fig_oi = go.Figure()
        if "CE" in piv_oi.columns:
            fig_oi.add_trace(go.Bar(x=piv_oi.index.astype(int).astype(str), y=piv_oi["CE"], name="Call OI (L)", marker_color="#ef5350"))
        if "PE" in piv_oi.columns:
            fig_oi.add_trace(go.Bar(x=piv_oi.index.astype(int).astype(str), y=piv_oi["PE"], name="Put OI (L)", marker_color="#26a69a"))
        fig_oi.update_layout(
            title="Total Open Interest (in Lakhs)",
            barmode="group",
            height=340,
            margin=dict(l=20, r=20, t=40, b=20),
            legend=dict(orientation="h", y=1.12),
        )
        st.plotly_chart(fig_oi, use_container_width=True)

    with col_c2:
        fig_chg = go.Figure()
        if "CE" in piv_chg.columns:
            fig_chg.add_trace(go.Bar(x=piv_chg.index.astype(int).astype(str), y=piv_chg["CE"], name="Call OI Chg (L)", marker_color="#ff7043"))
        if "PE" in piv_chg.columns:
            fig_chg.add_trace(go.Bar(x=piv_chg.index.astype(int).astype(str), y=piv_chg["PE"], name="Put OI Chg (L)", marker_color="#66bb6a"))
        fig_chg.update_layout(
            title="Intraday OI Change (in Lakhs)",
            barmode="group",
            height=340,
            margin=dict(l=20, r=20, t=40, b=20),
            legend=dict(orientation="h", y=1.12),
        )
        st.plotly_chart(fig_chg, use_container_width=True)


def render_multiday_comparison(
    df: pd.DataFrame, index_name: str, selected_expiry: str, curr_date: str, prev_date: str, strike_window: str
):
    """Renders strike-by-strike EOD OI & Price shift between two selected trade dates."""
    curr_raw = df[(df["Trade_Date"] == curr_date) & (df["Index"] == index_name) & (df["Expiry"] == selected_expiry)].copy()
    prev_raw = df[(df["Trade_Date"] == prev_date) & (df["Index"] == index_name) & (df["Expiry"] == selected_expiry)].copy()

    if curr_raw.empty or prev_raw.empty:
        st.info(f"Contract expiry `{selected_expiry}` is not present on both `{prev_date}` and `{curr_date}`.")
        return

    curr_sub, curr_spot, atm_strike = filter_strike_window(curr_raw, strike_window)
    prev_sub = prev_raw[prev_raw["Strike"].isin(curr_sub["Strike"].unique())].copy()

    prev_spot = float(prev_raw["Spot"].iloc[0]) if prev_raw["Spot"].iloc[0] > 0 else curr_spot
    spot_diff = curr_spot - prev_spot

    st.markdown(
        f"**Spot Shift (`{prev_date}` → `{curr_date}`):** `{prev_spot:,.2f}` → **`{curr_spot:,.2f}`** (`{spot_diff:+,.2f} pts`)"
    )

    merged = pd.merge(
        prev_sub[["Strike", "Option_Type", "Close", "OI"]],
        curr_sub[["Strike", "Option_Type", "Close", "OI", "Activity"]],
        on=["Strike", "Option_Type"],
        suffixes=("_Prev", "_Curr"),
    )

    if merged.empty:
        st.info("No overlapping strikes found between the two dates.")
        return

    merged["Price_Diff"] = (merged["Close_Curr"] - merged["Close_Prev"]).round(2)
    merged["OI_Shift_Lakh"] = ((merged["OI_Curr"] - merged["OI_Prev"]) / 1e5).round(2)
    merged["Prev_OI_Lakh"] = (merged["OI_Prev"] / 1e5).round(2)
    merged["Curr_OI_Lakh"] = (merged["OI_Curr"] / 1e5).round(2)

    merged["Abs_Shift"] = merged["OI_Shift_Lakh"].abs()
    top_shifts = (
        merged.sort_values(by="Abs_Shift", ascending=False)
        .head(12)
        .sort_values(by=["Strike", "Option_Type"], ascending=[False, True])
    )

    display_df = top_shifts[[
        "Strike", "Option_Type", "Close_Prev", "Close_Curr", "Price_Diff",
        "Prev_OI_Lakh", "Curr_OI_Lakh", "OI_Shift_Lakh", "Activity"
    ]].rename(columns={
        "Option_Type": "Type",
        "Close_Prev": f"Close ({prev_date})",
        "Close_Curr": f"Close ({curr_date})",
        "Price_Diff": "Prem Chg",
        "Prev_OI_Lakh": f"OI ({prev_date}) L",
        "Curr_OI_Lakh": f"OI ({curr_date}) L",
        "OI_Shift_Lakh": "Multi-Day OI Shift (L)",
    })

    st.dataframe(display_df, use_container_width=True, hide_index=True)


def render_combined_action_plan(df: pd.DataFrame):
    """Renders the Toggleable Complete Option Buying Action Plan in Streamlit."""
    st.markdown("---")
    show_plan = st.toggle(
        "🎯 Toggle Complete Option Buying Action Plan (CE/PE Levels, Traps & Unified Rules)",
        value=True,
        key="toggle_master_action_plan",
    )

    if not show_plan:
        return

    st.subheader("🧭 Unified Institutional Action Plan (Activity + Turnover + OI Walls)")

    trade_dates = sorted(df["Trade_Date"].unique(), reverse=True)
    col_dt, col_exp, col_win = st.columns(3)
    with col_dt:
        selected_date = st.selectbox("Select EOD Trade Date:", options=trade_dates, index=0)

    df_date = df[df["Trade_Date"] == selected_date].copy()

    priority_indices = ["NIFTY", "BANKNIFTY", "SENSEX"]
    available_indices = list(df_date["Index"].unique())
    ordered_indices = [i for i in priority_indices if i in available_indices] + [
        i for i in sorted(available_indices) if i not in priority_indices
    ]

    selected_idx = st.radio(
        "Select Index to View Complete Action Plan:",
        options=ordered_indices,
        horizontal=True,
        key="action_plan_index_selector",
    )

    expiries = sorted(df_date[df_date["Index"] == selected_idx]["Expiry"].unique())
    with col_exp:
        selected_expiry = st.selectbox("Select Expiry Date:", options=expiries, index=0)

    with col_win:
        # Default index=2 selects "±10 Strikes" automatically
        strike_window = st.selectbox(
            "Strike Range Filter (Around ATM):",
            options=["All Strikes", "±5 Strikes", "±10 Strikes", "±15 Strikes"],
            index=2,
        )

    plan = analyze_index_action_plan(df_date, selected_idx, selected_expiry, strike_window)
    if not plan:
        st.info(f"No option chain rows available for {selected_idx}.")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        label=f"{plan['index']} Spot (Exp: {plan['expiry']})",
        value=f"{plan['spot']:,.2f}",
        delta=f"Max Pain: {int(plan['max_pain'])} ({strike_window})",
    )
    c2.metric(
        label=f"ATM {int(plan['atm_strike'])} Straddle",
        value=f"{plan['straddle_prem']:.2f} pts",
        delta=f"PCR: {plan['pcr']}",
    )
    c3.metric(
        label="CE Breakout Trigger",
        value=f"> {plan['naked_ce_be']:,.2f}",
        delta=f"ATM CE: {plan['atm_ce_act']}",
    )
    c4.metric(
        label="PE Breakdown Trigger",
        value=f"< {plan['naked_pe_be']:,.2f}",
        delta=f"ATM PE: {plan['atm_pe_act']}",
    )

    if "ILLIQUID" in plan["regime"]:
        st.error(f"**Regime:** {plan['regime']} — **{plan['primary_bias']}**")
        return
    elif "TRAP" in plan["regime"]:
        st.warning(f"**Regime:** {plan['regime']} | **Edge:** {plan['primary_bias']}")
    else:
        st.success(f"**Regime:** {plan['regime']} | **Edge:** {plan['primary_bias']}")

    col_chop, col_ce, col_pe = st.columns(3)

    with col_chop:
        st.markdown("#### ⛔ 1. No-Trade Chop Zone")
        st.info(
            f"**Zone:** `{plan['naked_pe_be']:,.2f}` to `{plan['naked_ce_be']:,.2f}`\n\n"
            f"- Spot is pinned near **Max Pain (`{int(plan['max_pain'])}`)**.\n"
            f"- ATM `{int(plan['atm_strike'])} CE` (`{plan['atm_ce_close']:.2f}`) & "
            f"`PE` (`{plan['atm_pe_close']:.2f}`) decay rapidly inside this band.\n"
            f"- **Rule:** Do NOT buy options at 09:15 AM inside this corridor."
        )

    with col_ce:
        st.markdown("#### 🟢 2. When to Buy CE (Upside)")
        st.success(
            f"**Entry Trigger:** Spot sustains above **`{plan['naked_ce_be']:,.2f}`**\n\n"
            f"- **Confirmation:** `{int(plan['atm_strike'])} CE` breaks above **`{plan['atm_ce_close']:.2f}`** "
            f"and OI (`{plan['atm_ce_oi']/1e5:.2f}L`) drops (**Short Covering**).\n"
            f"- **Target 1:** `{plan['upper_straddle_trap']:,.2f}` (Full Straddle Trap)\n"
            f"- **Target 2:** `{plan['ultimate_ce_wall']:,.2f}` (Major Call Wall)"
        )

    with col_pe:
        st.markdown("#### 🔴 3. When to Buy PE (Downside)")
        st.error(
            f"**Entry Trigger:** Spot breaks below **`{plan['naked_pe_be']:,.2f}`**\n\n"
            f"- **Confirmation:** `{int(plan['atm_strike'])} PE` breaks above **`{plan['atm_pe_close']:.2f}`** "
            f"and OI (`{plan['atm_pe_oi']/1e5:.2f}L`) unwinds.\n"
            f"- **Target 1:** `{plan['lower_straddle_trap']:,.2f}` (Full Straddle Trap)\n"
            f"- **Target 2:** `{plan['ultimate_pe_wall']:,.2f}` (Major Put Floor)"
        )

    with st.expander("🔍 View Hidden Institutional Clues (Turnover & Net OI Flow)", expanded=True):
        clue_lines = [
            f"- **Highest Rupee Turnover Strike:** `{plan['top_turn_label']}` with **₹{plan['top_turn_cr']:,.2f} Cr** turnover.",
            f"- **Net Intraday OI Shift ({strike_window}):** Net PE OI Change = **`{plan['net_pe_oi_chg']:+,.0f}`** vs. Net CE OI Change = **`{plan['net_ce_oi_chg']:+,.0f}`**.",
        ]
        if plan["itm_ce_strikes"]:
            clue_lines.append(
                f"- ⚠️ **Deep ITM Call Writing Detected** at `{plan['itm_ce_strikes']}`: "
                "Institutions sold Calls in-the-money, signaling upside is heavily capped and favoring PE breakdowns."
            )
        if plan["itm_pe_strikes"]:
            clue_lines.append(
                f"- 🚀 **Deep ITM Put Writing Detected** at `{plan['itm_pe_strikes']}`: "
                "Institutions sold Puts in-the-money, signaling aggressive downside defense and favoring CE breakouts."
            )
        if not plan["itm_ce_strikes"] and not plan["itm_pe_strikes"]:
            clue_lines.append(
                "- **Balanced OTM/ATM Writing:** No aggressive deep ITM option writing detected in Top-10 turnover strikes."
            )
        st.markdown("\n".join(clue_lines))

    # Visual OI & Intraday OI Shift Bar Charts
    render_oi_charts(plan["filtered_sub"], plan["atm_strike"], plan["index"], strike_window)

    # Multi-Day EOD Comparison Expander
    other_dates = [d for d in trade_dates if d != selected_date]
    if other_dates:
        with st.expander("📊 Multi-Day EOD OI & Premium Shift Comparison", expanded=True):
            prev_date = st.selectbox(
                f"Compare `{selected_date}` Against Baseline EOD Date:",
                options=other_dates,
                index=0,
                key="multiday_baseline_date",
            )
            render_multiday_comparison(
                df, selected_idx, selected_expiry, selected_date, prev_date, strike_window
            )

    # Master Cheat-Sheet + One-Click CSV Download
    col_tbl_hdr, col_tbl_dl = st.columns([3, 1])
    with col_tbl_hdr:
        st.markdown(f"#### 📋 Master Cheat-Sheet of Important {plan['index']} Levels ({strike_window})")
    with col_tbl_dl:
        csv_data = plan["cheat_sheet_df"].to_csv(index=False).encode("utf-8")
        st.download_button(
            label="📥 Download Cheat-Sheet CSV",
            data=csv_data,
            file_name=f"{plan['index']}_Action_Plan_{selected_date}.csv",
            mime="text/csv",
        )

    st.dataframe(
        plan["cheat_sheet_df"],
        use_container_width=True,
        hide_index=True,
    )


if __name__ == "__main__":
    st.set_page_config(page_title="Institutional Option Action Plan", layout="wide")
    st.title("📊 Institutional Option Buying Action Plan")

    col_bse, col_nse = st.columns(2)
    with col_bse:
        bse_files = st.file_uploader(
            "1. Upload BSE Bhavcopy (.csv/.zip)",
            type=["csv", "zip"],
            accept_multiple_files=True,
            key="bse_uploader",
        )
    with col_nse:
        nse_files = st.file_uploader(
            "2. Upload NSE Bhavcopy Equity & F&O (.csv/.zip)",
            type=["csv", "zip"],
            accept_multiple_files=True,
            key="nse_uploader",
        )

    all_files = (bse_files or []) + (nse_files or [])

    if all_files:
        df_combined = parse_bhavcopy_files(all_files)
        if df_combined.empty:
            st.error("No Index Options (IDO) rows found. Please ensure F&O Bhavcopy files are included.")
        else:
            st.success(
                f"Loaded {len(df_combined):,} index option contracts across "
                f"{df_combined['Index'].nunique()} indices ({df_combined['Trade_Date'].nunique()} trade date(s))."
            )
            render_combined_action_plan(df_combined)
    else:
        st.info("👆 Upload your BSE and/or NSE Bhavcopy (.csv or .zip) files above to generate the Action Plan.")
