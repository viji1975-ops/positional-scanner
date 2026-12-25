import streamlit as st
import pandas as pd
import numpy as np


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
    """Calculates the exact Max Pain strike for a given index expiry dataframe."""
    strikes = sorted(df_exp["Strike"].unique())
    ce_df = df_exp[df_exp["Option_Type"] == "CE"].set_index("Strike")["OI"]
    pe_df = df_exp[df_exp["Option_Type"] == "PE"].set_index("Strike")["OI"]

    min_pain = float("inf")
    max_pain_strike = strikes[len(strikes) // 2] if strikes else 0.0

    for test_strike in strikes:
        ce_loss = sum(
            max(0.0, test_strike - k) * ce_df.get(k, 0.0) for k in strikes
        )
        pe_loss = sum(
            max(0.0, k - test_strike) * pe_df.get(k, 0.0) for k in strikes
        )
        total_pain = ce_loss + pe_loss
        if total_pain < min_pain:
            min_pain = total_pain
            max_pain_strike = test_strike

    return float(max_pain_strike)


def analyze_index_action_plan(df: pd.DataFrame, index_name: str) -> dict:
    """
    Combines all 3 views (Activity, Top-10 Turnover, Strike-Level OI Drill-Down)
    into a unified CE/PE Action Plan for the selected index.
    """
    sub = df[df["Index"] == index_name].copy()
    if sub.empty:
        return {}

    # Select nearest active expiry
    nearest_exp = sorted(sub["Expiry"].unique())[0]
    sub = sub[sub["Expiry"] == nearest_exp].copy()

    # Ensure required columns exist
    if "Activity" not in sub.columns:
        sub["Activity"] = sub.apply(
            lambda r: classify_activity(r["Chg%"], r["OI_Chg"]), axis=1
        )
    if "Cr" not in sub.columns:
        sub["Cr"] = (sub["Close"] * sub["Volume"]) / 1e7

    spot = float(sub["Spot"].iloc[0]) if "Spot" in sub.columns else float(sub["Strike"].median())
    strikes = sorted(sub["Strike"].unique())
    atm_strike = float(min(strikes, key=lambda x: abs(x - spot)))

    # ATM CE & PE rows
    atm_ce_rows = sub[(sub["Strike"] == atm_strike) & (sub["Option_Type"] == "CE")]
    atm_pe_rows = sub[(sub["Strike"] == atm_strike) & (sub["Option_Type"] == "PE")]

    atm_ce_close = float(atm_ce_rows["Close"].iloc[0]) if not atm_ce_rows.empty else 0.0
    atm_pe_close = float(atm_pe_rows["Close"].iloc[0]) if not atm_pe_rows.empty else 0.0
    atm_ce_act = atm_ce_rows["Activity"].iloc[0] if not atm_ce_rows.empty else "N/A"
    atm_pe_act = atm_pe_rows["Activity"].iloc[0] if not atm_pe_rows.empty else "N/A"
    atm_ce_oi = float(atm_ce_rows["OI"].iloc[0]) if not atm_ce_rows.empty else 0.0
    atm_pe_oi = float(atm_pe_rows["OI"].iloc[0]) if not atm_pe_rows.empty else 0.0
    atm_ce_oi_chg = float(atm_ce_rows["OI_Chg"].iloc[0]) if not atm_ce_rows.empty else 0.0
    atm_pe_oi_chg = float(atm_pe_rows["OI_Chg"].iloc[0]) if not atm_pe_rows.empty else 0.0

    # Straddle & Breakeven Levels (Chart 1)
    straddle_prem = atm_ce_close + atm_pe_close
    naked_ce_be = atm_strike + atm_ce_close
    naked_pe_be = atm_strike - atm_pe_close
    upper_straddle_trap = atm_strike + straddle_prem
    lower_straddle_trap = atm_strike - straddle_prem

    # Top-10 Turnover Analysis & Hidden ITM Writing Clues (Chart 2)
    top10_turn = sub.sort_values(by="Cr", ascending=False).head(10)
    top_turn_row = top10_turn.iloc[0]
    top_turn_label = f"{int(top_turn_row['Strike'])} {top_turn_row['Option_Type']}"
    top_turn_cr = float(top_turn_row["Cr"])
    top_turn_close = float(top_turn_row["Close"])

    # Detect ITM Call Writing (Strike < Spot) & ITM Put Writing (Strike > Spot)
    itm_ce_writing = top10_turn[
        (top10_turn["Option_Type"] == "CE")
        & (top10_turn["Strike"] < spot)
        & (top10_turn["Activity"] == "Option Writing")
    ]
    itm_pe_writing = top10_turn[
        (top10_turn["Option_Type"] == "PE")
        & (top10_turn["Strike"] > spot)
        & (top10_turn["Activity"] == "Option Writing")
    ]

    # Strike-Level OI Walls, Max Pain & PCR (Chart 3)
    ce_all = sub[sub["Option_Type"] == "CE"]
    pe_all = sub[sub["Option_Type"] == "PE"]
    total_ce_oi = float(ce_all["OI"].sum())
    total_pe_oi = float(pe_all["OI"].sum())
    pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 0.0

    net_ce_oi_chg = float(ce_all["OI_Chg"].sum())
    net_pe_oi_chg = float(pe_all["OI_Chg"].sum())

    strongest_ce_row = ce_all.sort_values(by="OI", ascending=False).iloc[0]
    strongest_pe_row = pe_all.sort_values(by="OI", ascending=False).iloc[0]
    max_pain = compute_max_pain(sub)

    # Next OTM walls for Target 2
    otm_ce_walls = ce_all[ce_all["Strike"] > naked_ce_be].sort_values(by="OI", ascending=False)
    ultimate_ce_wall = float(otm_ce_walls["Strike"].iloc[0]) if not otm_ce_walls.empty else upper_straddle_trap

    otm_pe_walls = pe_all[pe_all["Strike"] < naked_pe_be].sort_values(by="OI", ascending=False)
    ultimate_pe_wall = float(otm_pe_walls["Strike"].iloc[0]) if not otm_pe_walls.empty else lower_straddle_trap

    # Determine Regime & Directional Edge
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

    # Build Master Cheat-Sheet Table
    cheat_sheet = [
        {
            "Level": round(ultimate_ce_wall, 2),
            "Source Chart": "Chart 3 (OI Drill-Down)",
            "Role & Institutional Meaning": f"Ultimate Call Wall ({int(strongest_ce_row['Strike'])} CE: {strongest_ce_row['OI']/1e5:.2f}L OI)",
        },
        {
            "Level": round(upper_straddle_trap, 2),
            "Source Chart": f"Chart 1 ({int(atm_strike)} Straddle)",
            "Role & Institutional Meaning": f"Upper Full Straddle Trap ({int(atm_strike)} + {straddle_prem:.2f})",
        },
        {
            "Level": round(naked_ce_be, 2),
            "Source Chart": f"Chart 1 & 2 ({int(atm_strike)} CE)",
            "Role & Institutional Meaning": f"CE Buy Breakout Level ({int(atm_strike)} CE Writer Breakeven)",
        },
        {
            "Level": round(max_pain, 2),
            "Source Chart": "Chart 1, 2 & 3",
            "Role & Institutional Meaning": f"Max Pain Anchor (Spot: {spot:.2f} | ATM: {int(atm_strike)})",
        },
        {
            "Level": round(float(top_turn_row["Strike"]), 2),
            "Source Chart": f"Chart 2 (₹{top_turn_cr:,.0f} Cr)",
            "Role & Institutional Meaning": f"Highest Turnover Strike ({top_turn_label} @ ₹{top_turn_close:.2f})",
        },
        {
            "Level": round(naked_pe_be, 2),
            "Source Chart": f"Chart 1 ({int(atm_strike)} PE Close)",
            "Role & Institutional Meaning": f"PE Buy Breakdown Level ({int(atm_strike)} PE Writer Breakeven)",
        },
        {
            "Level": round(lower_straddle_trap, 2),
            "Source Chart": f"Chart 1 ({int(atm_strike)} Straddle)",
            "Role & Institutional Meaning": f"Lower Full Straddle Trap ({int(atm_strike)} - {straddle_prem:.2f})",
        },
        {
            "Level": round(ultimate_pe_wall, 2),
            "Source Chart": "Chart 3 (OI Drill-Down)",
            "Role & Institutional Meaning": f"Major Outer Put Floor ({int(strongest_pe_row['Strike'])} PE: {strongest_pe_row['OI']/1e5:.2f}L OI)",
        },
    ]

    # Sort levels descending from highest resistance to lowest support
    cheat_sheet_df = (
        pd.DataFrame(cheat_sheet)
        .drop_duplicates(subset=["Level", "Role & Institutional Meaning"])
        .sort_values(by="Level", ascending=False)
        .reset_index(drop=True)
    )

    return {
        "index": index_name,
        "expiry": nearest_exp,
        "spot": spot,
        "atm_strike": atm_strike,
        "atm_ce_close": atm_ce_close,
        "atm_pe_close": atm_pe_close,
        "atm_ce_act": atm_ce_act,
        "atm_pe_act": atm_pe_act,
        "atm_ce_oi": atm_ce_oi,
        "atm_pe_oi": atm_pe_oi,
        "atm_ce_oi_chg": atm_ce_oi_chg,
        "atm_pe_oi_chg": atm_pe_oi_chg,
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
        "itm_ce_strikes": itm_ce_writing["Strike"].tolist(),
        "itm_pe_strikes": itm_pe_writing["Strike"].tolist(),
        "regime": regime,
        "primary_bias": primary_bias,
        "cheat_sheet_df": cheat_sheet_df,
        "ultimate_ce_wall": ultimate_ce_wall,
        "ultimate_pe_wall": ultimate_pe_wall,
    }


def render_combined_action_plan(df: pd.DataFrame):
    """
    Renders the Toggleable Complete Option Buying Action Plan in Streamlit
    for NIFTY, BANKNIFTY, SENSEX, and all other available indices.
    """
    st.markdown("---")
    # Main Toggle Button to Show/Hide the Complete Action Plan
    show_plan = st.toggle(
        "🎯 Toggle Complete Option Buying Action Plan (CE/PE Levels, Traps & Unified Rules)",
        value=False,
        key="toggle_master_action_plan",
    )

    if not show_plan:
        return

    st.subheader("🧭 Unified Institutional Action Plan (Activity + Turnover + OI Walls)")

    # Prioritize NIFTY, BANKNIFTY, SENSEX first, followed by all other indices in data
    priority_indices = ["NIFTY", "BANKNIFTY", "SENSEX"]
    available_indices = list(df["Index"].unique())
    ordered_indices = [i for i in priority_indices if i in available_indices] + [
        i for i in sorted(available_indices) if i not in priority_indices
    ]

    if not ordered_indices:
        st.warning("No index options data loaded.")
        return

    # Index Selector (Radio buttons styled horizontally for one-click toggling)
    selected_idx = st.radio(
        "Select Index to View Complete Action Plan:",
        options=ordered_indices,
        horizontal=True,
        key="action_plan_index_selector",
    )

    plan = analyze_index_action_plan(df, selected_idx)
    if not plan:
        st.info(f"No option chain rows available for {selected_idx}.")
        return

    # 1. Top-Line Dashboard Summary Cards
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        label=f"{plan['index']} Spot (Exp: {plan['expiry']})",
        value=f"{plan['spot']:,.2f}",
        delta=f"Max Pain: {int(plan['max_pain'])}",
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

    # Regime Banner
    if "ILLIQUID" in plan["regime"]:
        st.error(f"**Regime:** {plan['regime']} — **{plan['primary_bias']}**")
        return
    elif "TRAP" in plan["regime"]:
        st.warning(f"**Regime:** {plan['regime']} | **Edge:** {plan['primary_bias']}")
    else:
        st.success(f"**Regime:** {plan['regime']} | **Edge:** {plan['primary_bias']}")

    # 2. Three-Bucket Execution Playbook (No-Trade Zone, Buy CE, Buy PE)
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

    # 3. Hidden Institutional Clues (From Chart 2 & Chart 3)
    with st.expander("🔍 View Hidden Institutional Clues (Turnover & Net OI Flow)", expanded=True):
        clue_lines = [
            f"- **Highest Rupee Turnover Strike:** `{plan['top_turn_label']}` with **₹{plan['top_turn_cr']:,.2f} Cr** turnover.",
            f"- **Net Intraday OI Shift:** Net PE OI Change = **`{plan['net_pe_oi_chg']:+,.0f}`** vs. Net CE OI Change = **`{plan['net_ce_oi_chg']:+,.0f}`**.",
        ]
        if plan["itm_ce_strikes"]:
            clue_lines.append(
                f"- ⚠️ **Deep ITM Call Writing Detected** at `{[int(s) for s in plan['itm_ce_strikes']]}`: "
                "Institutions sold Calls in-the-money, signaling upside is heavily capped and favoring PE breakdowns."
            )
        if plan["itm_pe_strikes"]:
            clue_lines.append(
                f"- 🚀 **Deep ITM Put Writing Detected** at `{[int(s) for s in plan['itm_pe_strikes']]}`: "
                "Institutions sold Puts in-the-money, signaling aggressive downside defense and favoring CE breakouts."
            )
        if not plan["itm_ce_strikes"] and not plan["itm_pe_strikes"]:
            clue_lines.append(
                "- **Balanced OTM/ATM Writing:** No aggressive ITM option writing detected in Top-10 turnover strikes."
            )
        st.markdown("\n".join(clue_lines))

    # 4. Master Cheat-Sheet of Important Levels
    st.markdown(f"#### 📋 Master Cheat-Sheet of Important {plan['index']} Levels")
    st.dataframe(
        plan["cheat_sheet_df"],
        use_container_width=True,
        hide_index=True,
    )
# =====================================================================
# STANDALONE RUNNER (Allows running `streamlit run action_plan_engine.py` separately)
# =====================================================================
def parse_udiff_bhavcopy(uploaded_files) -> pd.DataFrame:
    """Parses standard NSE and BSE UDiFF F&O Bhavcopy CSV files into unified format."""
    frames = []
    for file in uploaded_files:
        raw = pd.read_csv(file)
        # Filter strictly for Index Options (IDO)
        if "FinInstrmTp" in raw.columns:
            raw = raw[raw["FinInstrmTp"] == "IDO"].copy()

        if raw.empty:
            continue

        prev_close = raw["PrvsClsgPric"].replace(0, np.nan)
        chg_pct = ((raw["ClsPric"] - prev_close) / prev_close * 100).fillna(0.0)

        mapped = pd.DataFrame({
            "Index": raw["TckrSymb"].astype(str).str.strip(),
            "Expiry": raw["XpryDt"].astype(str).str.strip(),
            "Strike": pd.to_numeric(raw["StrkPric"], errors="coerce"),
            "Option_Type": raw["OptnTp"].astype(str).str.strip(),
            "Close": pd.to_numeric(raw["ClsPric"], errors="coerce").fillna(0.0),
            "Chg%": chg_pct.round(4),
            "Volume": pd.to_numeric(raw["TtlTradgVol"], errors="coerce").fillna(0),
            "OI": pd.to_numeric(raw["OpnIntrst"], errors="coerce").fillna(0),
            "OI_Chg": pd.to_numeric(raw["ChngInOpnIntrst"], errors="coerce").fillna(0),
            "Spot": pd.to_numeric(raw["UndrlygPric"], errors="coerce").fillna(0.0),
        })
        mapped["Cr"] = (mapped["Close"] * mapped["Volume"]) / 1e7
        mapped["Activity"] = mapped.apply(
            lambda r: classify_activity(r["Chg%"], r["OI_Chg"]), axis=1
        )
        frames.append(mapped)

    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


if __name__ == "__main__":
    st.set_page_config(page_title="Standalone Option Action Plan", layout="wide")
    st.title("📊 Standalone Institutional Option Buying Action Plan")
    st.caption("Upload NSE and/or BSE EOD F&O Bhavcopy CSV files to generate CE/PE levels.")

    uploaded = st.file_uploader(
        "Upload NSE / BSE F&O Bhavcopy CSV(s)",
        type=["csv"],
        accept_multiple_files=True,
    )

    if uploaded:
        df_combined = parse_udiff_bhavcopy(uploaded)
        if df_combined.empty:
            st.error("No Index Options (IDO) rows found in the uploaded CSV file(s).")
        else:
            st.success(f"Loaded {len(df_combined):,} index option contracts across {df_combined['Index'].nunique()} indices.")
            render_combined_action_plan(df_combined)
    else:
        st.info("👆 Upload your daily NSE & BSE Bhavcopy CSV files above to start.")
