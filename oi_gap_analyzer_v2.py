import datetime
import glob
import io
import os
import urllib.parse
import numpy as np
import pandas as pd
import pytz
import streamlit as st
from bhavcopy_analytics_v2 import (
    compute_eod_surge_df,
    get_active_expiries,
    parse_bhav_master,
    render_bhavcopy_section,
    render_confluence_tab_v2,
    render_eod_vs_live_blocks,
    render_live_institutional,
    render_multi_index_radar,
    render_smart_checklist,
)

st.set_page_config(page_title="NSE/BSE OI & Gap Scanner", layout="wide")
st.title("📊 NSE & BSE 3-Mode OI & Institutional Scanner (Live • EOD • Combined)")

INDEX_CONFIG = {
    "NIFTY": {"syms": ["NIFTY"], "step": 50, "lot": 65, "fyers": "NSE:NIFTY50-INDEX", "spot": 25720.0},
    "BANKNIFTY": {"syms": ["BANKNIFTY"], "step": 100, "lot": 30, "fyers": "NSE:NIFTYBANK-INDEX", "spot": 63350.0},
    "FINNIFTY": {"syms": ["FINNIFTY"], "step": 50, "lot": 65, "fyers": "NSE:FINNIFTY-INDEX", "spot": 24500.0},
    "MIDCPNIFTY": {"syms": ["MIDCPNIFTY"], "step": 25, "lot": 120, "fyers": "NSE:MIDCPNIFTY-INDEX", "spot": 12800.0},
    "NIFTYNXT50": {"syms": ["NIFTYNXT50"], "step": 100, "lot": 25, "fyers": "NSE:NIFTYNXT50-INDEX", "spot": 71000.0},
    "SENSEX": {"syms": ["SENSEX", "BSX"], "step": 100, "lot": 20, "fyers": "BSE:SENSEX-INDEX", "spot": 84350.0},
    "BANKEX": {"syms": ["BANKEX", "BKX"], "step": 100, "lot": 30, "fyers": "BSE:BANKEX-INDEX", "spot": 72000.0},
}

if "fyers_token" not in st.session_state:
    st.session_state["fyers_token"] = ""
if "bhav_store" not in st.session_state:
    st.session_state["bhav_store"] = {}

st.sidebar.header("1. Index & Broker Settings")
idx = st.sidebar.selectbox("Select Index", list(INDEX_CONFIG.keys()))
cfg = INDEX_CONFIG[idx]
step, lot_size = cfg["step"], cfg["lot"]

use_fyers = st.sidebar.checkbox("Fetch Live Spot & Option Chain (Fyers)", value=True)
client_id = st.sidebar.text_input("Fyers App ID (Client ID)", placeholder="e.g. XC4XXXXM-100")

with st.sidebar.expander("🔑 Generate Today's Fyers Access Token"):
    secret_id = st.text_input("Fyers Secret ID", type="password")
    redir_uri = st.text_input("Redirect URI", value="https://127.0.0.1")
    if client_id and secret_id:
        from fyers_apiv3 import fyersModel
        sess = fyersModel.SessionModel(
            client_id=client_id.strip(),
            secret_key=secret_id.strip(),
            redirect_uri=redir_uri.strip(),
            response_type="code",
            grant_type="authorization_code",
        )
        st.markdown(f"1. [Click here to Login to Fyers]({sess.generate_authcode()})")
        redir_url = st.text_input("2. Paste full redirected URL here:")
        if st.button("Generate Access Token") and redir_url:
            try:
                parsed = urllib.parse.urlparse(redir_url.strip())
                q = urllib.parse.parse_qs(parsed.query)
                code = next(iter(q["auth_code"])) if "auth_code" in q else redir_url.strip()
                sess.set_token(code.strip())
                resp = sess.generate_token()
                if "access_token" in resp:
                    st.session_state["fyers_token"] = resp["access_token"]
                    st.success("Token applied!")
                else:
                    st.error(f"Error: {resp}")
            except Exception as e:
                st.error(f"Failed: {e}")

token = st.sidebar.text_input("Fyers Access Token (Daily JWT)", value=st.session_state["fyers_token"], type="password")
manual_spot = st.sidebar.number_input("Simulated / Fallback Spot Price", value=cfg["spot"], step=float(step))
skip_expired = st.sidebar.checkbox("Auto-Skip Expired Contracts (Bhavcopy)", value=True)


def get_fyers_live_chain(cid, tok, sym):
    from fyers_apiv3 import fyersModel
    fyers = fyersModel.FyersModel(client_id=cid.strip(), token=tok.strip(), is_async=False)
    q_res = fyers.quotes(data={"symbols": sym})
    spot = next(iter(q_res["d"]))["v"]["lp"] if q_res.get("s") == "ok" and q_res.get("d") else None
    oc_res = fyers.optionchain(data={"symbol": sym, "strikecount": 12, "timestamp": ""})
    chain_rows = oc_res.get("data", {}).get("optionsChain", []) if oc_res.get("s") == "ok" else []
    return spot, chain_rows


live_price, live_chain = manual_spot, []
if use_fyers and client_id and token:
    try:
        f_spot, live_chain = get_fyers_live_chain(client_id, token, cfg["fyers"])
        if f_spot:
            live_price = f_spot
            st.sidebar.success(f"Live {idx}: {live_price}")
    except Exception as e:
        st.sidebar.error(f"Fyers Live Error: {e}")

if use_fyers and client_id and token:
    with st.expander("📡 Multi-Index Squeeze & Institutional Radar (With Time-Slot Snapshots)", expanded=True):
        render_multi_index_radar(INDEX_CONFIG, client_id, token)

with st.expander("📁 EOD Data Loader (NSE + BSE Bhavcopy Files + Optional Participant OI CSV)", expanded=True):
    col_a, col_b = st.columns([2, 1])
    with col_a:
        mode = st.radio("Bhavcopy Source", ["Upload Files Manually", "Auto-Load from GitHub Folder (./bhavcopy_data)"], horizontal=True)
        if mode == "Upload Files Manually":
            u_col1, u_col2 = st.columns(2)
            with u_col1:
                nse_uploaded = st.file_uploader(
                    "1. Upload NSE Bhavcopies (.zip / .csv)",
                    type=["zip", "csv"],
                    accept_multiple_files=True,
                    key="nse_uploader",
                )
            with u_col2:
                bse_uploaded = st.file_uploader(
                    "2. Upload BSE Bhavcopies (.csv / .zip)",
                    type=["zip", "csv"],
                    accept_multiple_files=True,
                    key="bse_uploader",
                )

            for f in (nse_uploaded or []) + (bse_uploaded or []):
                f.seek(0)
                st.session_state["bhav_store"][f.name] = f.read()

            if st.session_state["bhav_store"]:
                c_stat, c_clr = st.columns([3, 1])
                c_stat.success(f"📦 **{len(st.session_state['bhav_store'])}** total NSE/BSE file(s) loaded in session memory.")
                if c_clr.button("🗑️ Clear Stored Files", use_container_width=True):
                    st.session_state["bhav_store"] = {}
                    st.rerun()

            files = []
            for fname, raw_bytes in st.session_state["bhav_store"].items():
                buf = io.BytesIO(raw_bytes)
                buf.name = fname
                files.append(buf)
        else:
            files = []
            paths = sorted(glob.glob("bhavcopy_data/*.zip") + glob.glob("bhavcopy_data/*.csv"))
            if paths:
                st.success(f"Loaded {len(paths)} file(s) from ./bhavcopy_data/")
                for p in paths:
                    with open(p, "rb") as fp:
                        buf = io.BytesIO(fp.read())
                        buf.name = os.path.basename(p)
                        files.append(buf)
    with col_b:
        part_csv = st.file_uploader("Optional: NSE Participant OI CSV (fao_participant_oi_*.csv)", type=["csv"])

eod_master = parse_bhav_master(files, cfg["syms"]) if files else None

tab_live, tab_eod, tab_both = st.tabs([
    "⚡ 1. Live Market & Institutional Footprint",
    "📁 2. EOD Bhavcopy & FII Positioning",
    "🎯 3. Combined (EOD + Live Confluence)",
])

ce_live, pe_live = pd.DataFrame(), pd.DataFrame()
call_sq, put_sq = False, False
atm = round(live_price / step) * step

render_smart_checklist(
    eod_master,
    ce_live,
    pe_live,
    idx,
    live_price,
    step,
    skip_expired,
    part_file=part_csv,
)
with tab_live:
    if live_chain:
        lc_df = pd.DataFrame(live_chain)
        lc_df = lc_df[lc_df["option_type"].isin(["CE", "PE"])].copy()
        lc_df["prev_eod_oi"] = lc_df["oi"] - lc_df["oich"]

        ce_live = lc_df[lc_df["option_type"] == "CE"].set_index("strike_price")
        pe_live = lc_df[lc_df["option_type"] == "PE"].set_index("strike_price")

        live_pcr = round(pe_live["oi"].sum() / ce_live["oi"].sum(), 2) if ce_live["oi"].sum() > 0 else 0
        res_wall, sup_wall = ce_live["oi"].idxmax(), pe_live["oi"].idxmax()

        trapped_ce = ce_live[(ce_live["prev_eod_oi"] > ce_live["prev_eod_oi"].median()) & (ce_live.index < live_price) & (ce_live["oich"] < 0)].sort_values(by="oich")
        trapped_pe = pe_live[(pe_live["prev_eod_oi"] > pe_live["prev_eod_oi"].median()) & (pe_live.index > live_price) & (pe_live["oich"] < 0)].sort_values(by="oich")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric(f"Live {idx} Spot", live_price)
        m2.metric("Live Intraday PCR", live_pcr)
        m3.metric("Live Call Wall", f"{int(res_wall)} CE")
        m4.metric("Live Put Wall", f"{int(sup_wall)} PE")

        if not trapped_ce.empty and live_pcr > 0.90:
            call_sq = True
            st.success(f"🚀 LIVE CALL SQUEEZE ({idx}): Unwinding confirmed at {trapped_ce.index.tolist()[:4]}. Best Strike: **{int(atm - step)} CE**")
        if not trapped_pe.empty and live_pcr < 0.85:
            put_sq = True
            st.error(f"🔻 LIVE PUT SQUEEZE ({idx}): Unwinding confirmed at {trapped_pe.index.tolist()[:4]}. Best Strike: **{int(atm + step)} PE**")
        if not call_sq and not put_sq:
            st.info(f"No confirmed live squeeze. Resistance: **{int(res_wall)} CE** | Support: **{int(sup_wall)} PE**")

        # ==============================================================================
        # ⏰ 9:30 AM OPENING SNAPSHOT RECORDER & HISTORICAL EOD REPLAY BACKTESTER
        # ==============================================================================
        ist_now = datetime.datetime.now(pytz.timezone("Asia/Kolkata"))
        snap_key = f"snap_0930_{idx}_{ist_now.strftime('%Y%m%d')}"

        if ist_now.hour == 9 and 29 <= ist_now.minute <= 32 and snap_key not in st.session_state:
            st.session_state[snap_key] = {
                "time": ist_now.strftime("%H:%M:%S IST"),
                "spot": live_price,
                "atm": atm,
                "ce": ce_live.copy(),
                "pe": pe_live.copy(),
            }

        with st.expander("⏰ 9:30 AM Opening Snapshot Recorder & Historical Day Backtester", expanded=False):
            tab_sim_live, tab_backtest_eod = st.tabs(["🧪 Live 9:30 AM Recorder & Spot Simulator", "⏪ Backtest Previous EOD Days"])

            with tab_sim_live:
                sim_c1, sim_c2 = st.columns(2)
                with sim_c1:
                    use_sim = st.checkbox("🧪 Override Live Spot to Simulate 9:30 AM", value=False, key=f"sim_930_{idx}")
                    sim_spot = st.number_input(
                        "Simulated 9:30 AM Spot Price:",
                        value=float(round(live_price + 150, 1)),
                        step=float(step),
                        key=f"sim_spot_{idx}",
                    )
                with sim_c2:
                    if snap_key in st.session_state:
                        s930 = st.session_state[snap_key]
                        st.success(f"✅ **Real 9:30 AM Snapshot Saved** at `{s930['time']}` | Spot: **{s930['spot']}** | ATM: **{int(s930['atm'])}**")
                        if st.checkbox("Show Saved 9:30 AM ATM Chain", key=f"view_930_{idx}"):
                            st.dataframe(
                                s930["ce"][["ltp", "oich"]].join(s930["pe"][["ltp", "oich"]], lsuffix="_CE", rsuffix="_PE").loc[
                                    [s for s in s930["ce"].index if abs(s - s930["atm"]) <= 2 * step]
                                ]
                            )
                    else:
                        st.info("ℹ️ **Auto-Recorder Armed:** Keep the app open at **9:30 AM IST** during market hours to freeze and save the exact 9:30 AM option chain.")

                if use_sim:
                    live_price = sim_spot
                    atm = round(live_price / step) * step
                    st.warning(f"🧪 **SIMULATION ACTIVE:** Engines below are now evaluating as if 9:30 AM Spot was **{live_price}** (ATM: **{int(atm)}**).")

            with tab_backtest_eod:
                if eod_master is not None:
                    bt_df = eod_master.copy()
                    avail_dates = sorted(bt_df["TradDt"].dropna().unique())

                    if len(avail_dates) >= 2:
                        date_labels = [pd.Timestamp(d).strftime("%d %b %Y") for d in avail_dates[:-1]]
                        sel_label = st.selectbox("Select EOD Signal Date (Pre-Market Baseline):", options=date_labels, index=len(date_labels) - 1, key=f"bt_dt_{idx}")
                        sig_dt = avail_dates[date_labels.index(sel_label)]
                        next_dt = avail_dates[date_labels.index(sel_label) + 1]

                        bt_930_spot = st.number_input(
                            f"Enter {pd.Timestamp(next_dt).strftime('%d %b')} Morning (9:30 AM) Spot Price to Test:",
                            value=float(live_price),
                            step=float(step),
                            key=f"bt_spot_{idx}",
                        )

                        day_eod = bt_df[bt_df["TradDt"] == sig_dt].copy()
                        next_eod = bt_df[bt_df["TradDt"] == next_dt].copy()
                        bt_exps = get_active_expiries(bt_df, sig_dt, skip_expired=True, is_backtest=True)
                        if bt_exps:
                            near_e = bt_exps[0]
                            day_eod = day_eod[day_eod["XpryDt"] == near_e]
                            next_eod = next_eod[next_eod["XpryDt"] == near_e]

                        day_eod = compute_eod_surge_df(day_eod)
                        pos_eod = day_eod[day_eod["ChngInOpnIntrst"] > 0].copy()
                        top_bt = pos_eod[pos_eod["Surge_x"] >= 3.0].sort_values("Surge_x", ascending=False).head(10)

                        bt_rows = []
                        for _, r in top_bt.iterrows():
                            o_t = str(r["OptnTp"]).strip()
                            s_p = float(r["StrkPric"])
                            e_cls = float(r["ClsPric"])
                            nxt_match = next_eod[(next_eod["OptnTp"] == o_t) & (next_eod["StrkPric"] == s_p)]
                            nxt_chg_lots = int(round(nxt_match["ChngInOpnIntrst"].iloc[0] / lot_size)) if not nxt_match.empty else 0
                            nxt_cls = float(nxt_match["ClsPric"].iloc[0]) if not nxt_match.empty else e_cls

                            is_trapped = (o_t == "PE" and bt_930_spot < s_p) or (o_t == "CE" and bt_930_spot > s_p)
                            status_930 = "🔥 TRAPPED AT 9:30 AM" if is_trapped else ("🔻 BREAKING DOWN" if nxt_chg_lots <= -3000 else ("🛡️ DEFENDING" if nxt_chg_lots >= 3000 else "⚪ NEUTRAL"))
                            bt_rows.append({
                                "Strike": f"{int(s_p)} {o_t}",
                                "EOD Surge": f"{r['Surge_x']}x",
                                "Blue Line (Prev Cls)": e_cls,
                                "Status at 9:30 AM Spot": status_930,
                                "Actual Day Lots Chg": f"{nxt_chg_lots:+,}",
                                "Actual Day End Cls": nxt_cls,
                            })
                        st.caption(f"Backtest Replay: **{pd.Timestamp(sig_dt).strftime('%d %b')} EOD Signals** tested against **{pd.Timestamp(next_dt).strftime('%d %b')}** (9:30 AM Spot: **{bt_930_spot}**)")
                        st.dataframe(pd.DataFrame(bt_rows), hide_index=True, use_container_width=True)
                    else:
                        st.info("Upload at least 2 days of EOD Bhavcopy files to unlock multi-day historical backtesting.")
                else:
                    st.info("Upload EOD Bhavcopy files above to backtest previous trading days.")

        # ==============================================================================
        # ⚡ AUTOMATED 10-SECOND ATM BREAKOUT & INTRADAY DIRECTION ENGINE
        # ==============================================================================
        st.divider()
        st.subheader(f"⚡ Automated 10-Second ATM ({int(atm)}) Breakout & Direction Engine")

        if atm in ce_live.index and atm in pe_live.index:
            atm_ce_oich = int(ce_live.loc[atm, "oich"])
            atm_pe_oich = int(pe_live.loc[atm, "oich"])
            atm_ce_ltp = float(ce_live.loc[atm, "ltp"])
            atm_pe_ltp = float(pe_live.loc[atm, "ltp"])
            atm_straddle_ltp = round(atm_ce_ltp + atm_pe_ltp, 2)

            straddle_key = f"prev_straddle_{idx}_{int(atm)}"
            prev_straddle = st.session_state.get(straddle_key, atm_straddle_ltp)
            straddle_diff = round(atm_straddle_ltp - prev_straddle, 2)
            st.session_state[straddle_key] = atm_straddle_ltp

            up_gate = atm + (2 * step)
            dn_gate = atm - (2 * step)
            up_gate_oich = int(ce_live.loc[up_gate, "oich"]) if up_gate in ce_live.index else 0
            dn_gate_oich = int(pe_live.loc[dn_gate, "oich"]) if dn_gate in pe_live.index else 0

            if atm_ce_oich < 0 and atm_pe_oich > 0:
                verdict = "🚀 BULLISH BREAKOUT"
                action = f"Enter **{int(atm - step)} / {int(atm)} CE**; target **{int(up_gate)}–{int(up_gate + 2*step)}**."
                box_fn = st.success
            elif atm_pe_oich < 0 and atm_ce_oich > 0:
                verdict = "🔻 BEARISH BREAKDOWN"
        c1, c2 = st.columns(2)
        cols = [c for c in ["ltp", "prev_eod_oi", "oi", "oich", "volume"] if c in lc_df.columns]
        ce_view = ce_live[(ce_live.index >= atm - 6 * step) & (ce_live.index <= atm + 6 * step)]
        pe_view = pe_live[(pe_live.index >= atm - 6 * step) & (pe_live.index <= atm + 6 * step)]
        with c1:
            st.subheader(f"Live {idx} Call (CE) Option Chain (ATM Centered)")
            st.dataframe(ce_view[cols].sort_index())
        with c2:
            st.subheader(f"Live {idx} Put (PE) Option Chain (ATM Centered)")
            st.dataframe(pe_view[cols].sort_index())

        render_live_institutional(lc_df, lot_size)
        render_eod_vs_live_blocks(eod_master, ce_live, pe_live, live_price, lot_size, skip_expired, idx=idx)

        # ==============================================================================
        # 🧠 AUTOMATED EOD BLOCKS VS. LIVE MARKET ACTION ENGINE (UNIFIED EXPIRY & SURGE)
        # ==============================================================================
        if eod_master is not None and not lc_df.empty:
            latest_dt = eod_master["TradDt"].max()
            active_exps = get_active_expiries(eod_master, latest_dt, skip_expired, is_backtest=False)
            if active_exps:
                near_exp = active_exps[0]
                st.divider()
                st.subheader(
                    f"🧠 Automated EOD vs. Live Institutional Action Plan ({idx} | "
                    f"{latest_dt.strftime('%d %b')} EOD → Exp: {near_exp.strftime('%d %b')})"
                )

                f_col1, f_col2, f_col3 = st.columns(3)
                with f_col1:
                    min_eod_cls = st.number_input(
                        "Min EOD Option Price (₹) — Filters Penny Hedges:",
                        min_value=0.0,
                        value=10.0,
                        step=1.0,
                        key=f"min_cls_{idx}",
                    )
                with f_col2:
                    max_spot_dist = st.number_input(
                        "Max Strike Distance from Live Spot (pts):",
                        min_value=100,
                        value=600,
                        step=50,
                        key=f"max_dist_{idx}",
                    )
                with f_col3:
                    show_hedges = st.checkbox(
                        "Include Deep OTM Hedge Legs in Cheat Sheet",
                        value=False,
                        key=f"show_hedges_{idx}",
                    )

                df_blk = eod_master[(eod_master["TradDt"] == latest_dt) & (eod_master["XpryDt"] == near_exp)].copy()
                df_blk = compute_eod_surge_df(df_blk)

                pos_blk = df_blk[df_blk["ChngInOpnIntrst"] > 0].copy()
                pos_blk["EOD_Surge"] = pos_blk["Surge_x"]
                pos_blk["Is_Active_Wall"] = (
                    (pos_blk["ClsPric"] >= min_eod_cls)
                    & ((pos_blk["StrkPric"] - live_price).abs() <= max_spot_dist)
                )

                if not show_hedges:
                    pos_blk = pos_blk[pos_blk["Is_Active_Wall"]].copy()

                top_blocks = pos_blk[pos_blk["EOD_Surge"] >= 3.0].sort_values("EOD_Surge", ascending=False).head(15)

                trapped_list = []
                breaking_pe = []
                defending_pe = []
                defending_ce = []
                breaking_ce = []
                action_rows = []

                for _, r in top_blocks.iterrows():
                    opt = str(r["OptnTp"]).strip()
                    strk = float(r["StrkPric"])
                    surge = float(r["EOD_Surge"])
                    eod_cls_val = round(float(r["ClsPric"]), 2)
                    is_wall = bool(r["Is_Active_Wall"])

                    live_lots = 0
                    if opt == "CE" and strk in ce_live.index:
                        live_lots = int(round(ce_live.loc[strk, "oich"] / lot_size))
                    elif opt == "PE" and strk in pe_live.index:
                        live_lots = int(round(pe_live.loc[strk, "oich"] / lot_size))

                    crossed = (opt == "PE" and live_price < strk) or (opt == "CE" and live_price > strk)

                    if not is_wall:
                        role_label = "🛡️ Margin Hedge"
                        tag = "⚪ DEEP OTM HEDGE (< ₹10)"
                        meaning = f"Cheap wing (₹{eod_cls_val}) bought by institutions for margin benefit."
                        act = "Ignore for intraday support/resistance."
                    elif crossed:
                        role_label = "🧱 Active Wall"
                        trapped_list.append(f"**{int(strk)} {opt}** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                        tag = "🔥 TRAPPED & UNWINDING (Fuel)"
                        meaning = f"{opt} sellers crossed by spot; forced liquidation fueling trend."
                        act = f"Ride {'downside (Buy PE)' if opt == 'PE' else 'upside (Buy CE)'} until unwinding stops."
                    else:
                        role_label = "🧱 Active Wall"
                        if opt == "PE":
                            if live_lots <= -3000:
                                breaking_pe.append(f"**{int(strk)} PE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                tag = "🔻 BREAKING DOWN (PE)"
                                meaning = "Support wall collapsing before price hits it."
                                act = f"Do NOT buy support at {int(strk)}; hold Put trades through this strike."
                            elif live_lots >= 3000:
                                defending_pe.append(f"**{int(strk)} PE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                tag = "🛡️ DEFENDING FLOOR (PE)"
                                meaning = "Institutions actively defending this support floor."
                                act = f"Book Put profits just above {int(strk)}; look for bounce setups."
                            else:
                                tag = "🟡 WATCHING FLOOR (PE)"
                                meaning = "Active EOD wall awaiting live intraday defense."
                                act = f"Monitor {int(strk)} PE for +3,000 lots defense if spot approaches."
                        else:
                            if live_lots <= -3000:
                                breaking_ce.append(f"**{int(strk)} CE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                tag = "🔻 BREAKING DOWN (CE)"
                                meaning = "Call writers retreating from overhead resistance."
                                act = f"Exit all Put trades immediately; prepare for upside breakout above {int(strk)}."
                            elif live_lots >= 3000:
                                defending_ce.append(f"**{int(strk)} CE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                tag = "🛡️ DEFENDING CEILING (CE)"
                                meaning = "Institutions reinforcing overhead resistance."
                                act = f"Sell rallies below {int(strk)}; book Call profits before hitting it."
                            else:
                                tag = "🟡 WATCHING CEILING (CE)"
                                meaning = "Active EOD wall awaiting live intraday defense."
                                act = f"Monitor {int(strk)} CE for +3,000 lots defense if spot rallies."

                    action_rows.append({
                        "Strike": f"{int(strk)} {opt}",
                        "Role": role_label,
                        "EOD Cls": f"₹{eod_cls_val}",
                        "EOD Surge": f"{surge}x",
                        "Live Lots Chg": f"{live_lots:+,}",
                        "Status Tag": tag,
                        "What It Means": meaning,
                        "Exact Live Action": act,
                    })

                s1, s2 = st.columns(2)
                with s1:
                    st.info(
                        "**Step 1 — Active Trend Fuel (Trapped EOD Blocks):**\n\n"
                        + (", ".join(str(x) for x in trapped_list[:5]) if trapped_list else "None crossed yet — waiting for initial breakout.")
                    )
                    st.success(
                        "**Step 3 — True Support Floors (`DEFENDING FLOOR`):**\n\n"
                        + (", ".join(str(x) for x in defending_pe[:4]) if defending_pe else "No active Put defense (+3,000 lots) detected yet.")
                    )
                with s2:
                    st.error(
                        "**Step 2 — Trap Filter (`BREAKING DOWN` — Do NOT Buy Bounces):**\n\n"
                        + (", ".join(str(x) for x in breaking_pe[:4]) if breaking_pe else "No Put walls breaking down prematurely.")
                    )
                    st.warning(
                        "**Step 4 — Overhead Ceilings (`DEFENDING CEILING`):**\n\n"
                        + (", ".join(str(x) for x in defending_ce[:4]) if defending_ce else "No active Call ceilings (+3,000 lots) detected.")
                    )

                if breaking_ce:
                    ce_msg = ", ".join(str(x) for x in breaking_ce)
                    st.toast(f"🚨 CALL CEILING BREAKING DOWN: {ce_msg}", icon="🚨")
                    st.error(f"🚨 **EARLY REVERSAL ALERT — Call Ceiling Breaking Down:** {ce_msg} → Exit all Put trades immediately!")

                if action_rows:
                    st.markdown("**📋 Live Execution Cheat Sheet (Populated From Your Current EOD + Live Data)**")
                    st.dataframe(pd.DataFrame(action_rows), hide_index=True, use_container_width=True)
    else:
        st.info("Enter your Fyers App ID and Access Token in the sidebar to view live intraday & institutional analysis.")

with tab_eod:
    if eod_master is not None:
        render_bhavcopy_section(eod_master, idx, live_price, skip_expired, part_csv)

        st.divider()
        st.subheader(f"✅ Corrected {idx} EOD OI & Writer Breakeven (Fixed Put Avg_Prem)")
        df_fix = eod_master.copy()
        latest_dt = df_fix["TradDt"].max()
        valid_exps = get_active_expiries(df_fix, latest_dt, skip_expired, is_backtest=False)
        if valid_exps:
            near_exp = valid_exps[0]
            df_fix = df_fix[df_fix["XpryDt"] == near_exp].copy()
            exp_label = pd.Timestamp(near_exp).strftime("%d %b")
        else:
            exp_label = "Active"

        df_fix["prem_val"] = df_fix["ClsPric"] * df_fix["ChngInOpnIntrst"].clip(lower=0)
        pain = df_fix.groupby(["OptnTp", "StrkPric"], as_index=False).agg(
            EOD_OI=("OpnIntrst", "last"),
            MultiDay_Chg=("ChngInOpnIntrst", "sum"),
            EOD_Cls=("ClsPric", "last"),
            Total_Prem=("prem_val", "sum"),
        )
        pain["Avg_Prem"] = np.where(
            pain["MultiDay_Chg"] > 0,
            pain["Total_Prem"] / pain["MultiDay_Chg"],
            pain["EOD_Cls"],
        ).round(2)
        pain["Writer_BE"] = np.where(
            pain["OptnTp"] == "CE",
            pain["StrkPric"] + pain["Avg_Prem"],
            pain["StrkPric"] - pain["Avg_Prem"],
        ).round(1)
        pain["Live_Status"] = np.where(
            pain["OptnTp"] == "CE",
            np.where(live_price > pain["Writer_BE"], "❌ In Pain", "✅ Safe"),
            np.where(live_price < pain["Writer_BE"], "❌ In Pain", "✅ Safe"),
        )
        show_cols = ["StrkPric", "EOD_OI", "MultiDay_Chg", "EOD_Cls", "Avg_Prem", "Writer_BE", "Live_Status"]
        c_ce, c_pe = st.columns(2)
        with c_ce:
            st.markdown(f"**Call (CE) Corrected Pain (Exp: {exp_label})**")
            st.dataframe(pain[pain["OptnTp"] == "CE"].sort_values("EOD_OI", ascending=False).head(10)[show_cols], hide_index=True)
        with c_pe:
            st.markdown(f"**Put (PE) Corrected Pain (Exp: {exp_label})**")
            st.dataframe(pain[pain["OptnTp"] == "PE"].sort_values("EOD_OI", ascending=False).head(10)[show_cols], hide_index=True)
    else:
        st.info("Upload 20–25 NSE (.zip) or BSE (.csv) Bhavcopies above to view EOD positional & institutional analysis.")

with tab_both:
    render_confluence_tab_v2(
        eod_master,
        ce_live,
        pe_live,
        idx,
        live_price,
        step,
        skip_expired,
        call_sq,
        put_sq,
    )

