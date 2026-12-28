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

if live_chain:
    lc_df = pd.DataFrame(live_chain)
    lc_df = lc_df[lc_df["option_type"].isin(["CE", "PE"])].copy()
    lc_df["prev_eod_oi"] = lc_df["oi"] - lc_df["oich"]

    ce_live = lc_df[lc_df["option_type"] == "CE"].set_index("strike_price")
    pe_live = lc_df[lc_df["option_type"] == "PE"].set_index("strike_price")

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
        live_pcr = round(pe_live["oi"].sum() / ce_live["oi"].sum(), 2) if ce_live["oi"].sum() > 0 else 0
        res_wall, sup_wall = ce_live["oi"].idxmax(), pe_live["oi"].idxmax()

        trapped_ce = ce_live[(ce_live["prev_eod_oi"] > ce_live["prev_eod_oi"].median()) & (ce_live.index < live_price) & (ce_live["oich"] < 0)].sort_values(by="oich")
        trapped_pe = pe_live[(pe_live["prev_eod_oi"] > pe_live["prev_eod_oi"].median()) & (pe_live.index > live_price) & (pe_live["oich"] < 0)].sort_values(by="oich")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric(f"Live {idx} Spot", live_price)
        m2.metric("Live Intraday PCR", live_pcr)
        m3.metric("Live Call Wall", f"{int(res_wall)} CE")
        m4.metric("Live Put Wall", f"{int(sup_wall)} PE")

        pe_lots_tot = int((lc_df[lc_df["option_type"] == "PE"]["oich"] / lot_size).sum())
        ce_lots_tot = int((lc_df[lc_df["option_type"] == "CE"]["oich"] / lot_size).sum())

        if not trapped_ce.empty and live_pcr > 0.85 and pe_lots_tot >= ce_lots_tot:
            call_sq = True
            st.success(f"🚀 LIVE CALL SQUEEZE ({idx}): Unwinding confirmed at {trapped_ce.index.tolist()[:3]}. Best Strike: **{int(atm)} CE**")
        if not trapped_pe.empty and live_pcr < 0.80 and ce_lots_tot > pe_lots_tot:
            put_sq = True
            st.error(f"🔻 LIVE PUT SQUEEZE ({idx}): Unwinding confirmed at {trapped_pe.index.tolist()[:3]}. Best Strike: **{int(atm)} PE**")
        if not call_sq and not put_sq:
            st.info(f"No confirmed live squeeze. Resistance: **{int(res_wall)} CE** | Support: **{int(sup_wall)} PE**")

        # Placeholders for Unified Cross-Module Banner & Dedicated One-Line Verdict Banner
        unified_grade_slot = st.empty()
        one_line_verdict_slot = st.empty()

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

        # Auto-Record Intraday Snapshots (09:15 AM to 03:40 PM IST) for Anytime Replay
        if "intraday_timeline" not in st.session_state:
            st.session_state["intraday_timeline"] = {}
        idx_day_key = f"{idx}_{ist_now.strftime('%Y-%m-%d')}"
        if idx_day_key not in st.session_state["intraday_timeline"]:
            st.session_state["intraday_timeline"][idx_day_key] = {}

        now_mins = ist_now.hour * 60 + ist_now.minute
        if (9 * 60 + 15) <= now_mins <= (15 * 60 + 40):
            slot_lbl = ist_now.strftime("%H:%M IST")
            st.session_state["intraday_timeline"][idx_day_key][slot_lbl] = {
                "spot": live_price,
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
                action = f"Enter **{int(atm + step)} / {int(atm)} PE**; target **{int(dn_gate)}–{int(dn_gate - 3*step)}**."
                box_fn = st.error
            elif atm_ce_oich > 0 and atm_pe_oich > 0:
                verdict = "⚖️ STRADDLE PIN (CHOPPY / RANGE-BOUND)"
                action = f"**Do Not Buy Options**; market is pinned around **{int(atm)}**."
                box_fn = st.warning
            else:
                verdict = "⏳ LOW CONVICTION / ROLL-OVER"
                action = "Both sides unwinding — wait 15 minutes for fresh institutional positioning."
                box_fn = st.info

            if straddle_diff > 0:
                straddle_note = f"📈 Straddle Expanding (+₹{straddle_diff}) → True Momentum"
            elif straddle_diff < 0:
                straddle_note = f"📉 Straddle Shrinking (₹{straddle_diff}) → Writers Winning Theta"
            else:
                straddle_note = f"⏸️ Straddle Flat (₹{atm_straddle_ltp}) → Baseline Captured"

            up_gate_lots = round(up_gate_oich / lot_size)
            dn_gate_lots = round(dn_gate_oich / lot_size)

            peak_ce_key = f"peak_ce_lots_{idx}_{int(up_gate)}"
            peak_pe_key = f"peak_pe_lots_{idx}_{int(dn_gate)}"
            prev_peak_ce = st.session_state.get(peak_ce_key, up_gate_lots)
            prev_peak_pe = st.session_state.get(peak_pe_key, dn_gate_lots)

            st.session_state[peak_ce_key] = max(prev_peak_ce, up_gate_lots)
            st.session_state[peak_pe_key] = max(prev_peak_pe, dn_gate_lots)

            ce_unwind_drop = up_gate_lots - st.session_state[peak_ce_key]
            pe_unwind_drop = dn_gate_lots - st.session_state[peak_pe_key]

            alert_msgs = list()
            if ce_unwind_drop <= -3000 or up_gate_lots <= -3000:
                alert_msgs.append(f"🚨 **CALL WALL UNWINDING ALERT:** `{int(up_gate)} CE` dropped `{ce_unwind_drop:+,} lots` — Exit Put trades immediately!")
            if pe_unwind_drop <= -3000 or dn_gate_lots <= -3000:
                alert_msgs.append(f"🚨 **PUT WALL UNWINDING ALERT:** `{int(dn_gate)} PE` dropped `{pe_unwind_drop:+,} lots` — Support breaking, exit Call trades!")

            gate_note = (
                f"**{int(up_gate)} CE Gate:** {up_gate_lots:+,} lots ({'Unwinding/Open' if up_gate_lots <= 0 else 'Resistance Wall'}) | "
                f"**{int(dn_gate)} PE Gate:** {dn_gate_lots:+,} lots ({'Weakening/Open' if dn_gate_lots <= 0 else 'Support Wall'})"
            )

            k1, k2, k3, k4 = st.columns(4)
            k1.metric(f"ATM {int(atm)} CE Lots", f"{round(atm_ce_oich / lot_size):+,}", delta="Trapped" if atm_ce_oich < 0 else "Writing", delta_color="inverse")
            k2.metric(f"ATM {int(atm)} PE Lots", f"{round(atm_pe_oich / lot_size):+,}", delta="Trapped" if atm_pe_oich < 0 else "Writing", delta_color="normal")
            k3.metric("ATM Straddle LTP", f"₹{atm_straddle_ltp}", delta=f"{straddle_diff:+.2f}")
            k4.metric("Active Battleground", f"{int(dn_gate)} – {int(up_gate)}")

            box_fn(f"**{verdict}** — {action}\n\n• **LTP Rule:** {straddle_note}\n• **Gate Check:** {gate_note}")

            for msg in alert_msgs:
                st.toast(msg, icon="🚨")
                st.error(msg)

            # --- 🛡️ AUTOMATED "SAFE TO BUY CE / PE" 3-POINT CHECKLIST BANNER ---
            ce_c1 = (atm_ce_oich < 0) and (atm_pe_oich > 0)
            ce_c2 = straddle_diff > 0
            ce_c3 = (up_gate_lots <= 0) or (ce_unwind_drop <= -2500)
            safe_buy_ce = ce_c1 and ce_c2 and ce_c3

            pe_c1 = (atm_pe_oich < 0) and (atm_ce_oich > 0)
            pe_c2 = straddle_diff > 0
            pe_c3 = (dn_gate_lots <= 0) or (pe_unwind_drop <= -2500)
            safe_buy_pe = pe_c1 and pe_c2 and pe_c3

            if safe_buy_ce:
                st.success(
                    f"✅ **SAFE TO BUY CALL (CE) — ALL 3 BREAKOUT CONDITIONS ALIGNED ({idx})**\n\n"
                    f"1. **✅ ATM Shift:** `{int(atm)} CE` sellers trapped (`{round(atm_ce_oich / lot_size):+,} lots`) + Put writers adding (`{round(atm_pe_oich / lot_size):+,} lots`)\n"
                    f"2. **✅ Straddle Expansion:** ATM Straddle expanding (`+₹{straddle_diff}` → Momentum active)\n"
                    f"3. **✅ Ceiling Open:** `{int(up_gate)} CE` gate open/unwinding (`{up_gate_lots:+,} lots`)\n\n"
                    f"👉 **Actionable CE Entry:** Buy **{int(atm - step)} CE** (ITM) or **{int(atm)} CE** (@ **₹{atm_ce_ltp}**) | Target: **{int(up_gate)}**"
                )
            elif safe_buy_pe:
                st.error(
                    f"✅ **SAFE TO BUY PUT (PE) — ALL 3 BREAKDOWN CONDITIONS ALIGNED ({idx})**\n\n"
                    f"1. **✅ ATM Shift:** `{int(atm)} PE` sellers trapped (`{round(atm_pe_oich / lot_size):+,} lots`) + Call writers adding (`{round(atm_ce_oich / lot_size):+,} lots`)\n"
                    f"2. **✅ Straddle Expansion:** ATM Straddle expanding (`+₹{straddle_diff}` → Momentum active)\n"
                    f"3. **✅ Floor Broken:** `{int(dn_gate)} PE` gate open/unwinding (`{dn_gate_lots:+,} lots`)\n\n"
                    f"👉 **Actionable PE Entry:** Buy **{int(atm + step)} PE** (ITM) or **{int(atm)} PE** (@ **₹{atm_pe_ltp}**) | Target: **{int(dn_gate)}**"
                )
            else:
                ce_score = sum([ce_c1, ce_c2, ce_c3])
                pe_score = sum([pe_c1, pe_c2, pe_c3])
                st.warning(
                    f"🛑 **DO NOT BUY OPTIONS YET — WAITING FOR 3/3 BREAKOUT ALIGNMENT**\n\n"
                    f"• **Call (CE) Readiness [{ce_score}/3]:** "
                    f"{'✅' if ce_c1 else '❌'} ATM CE Trap & PE Write | "
                    f"{'✅' if ce_c2 else '❌'} Straddle Expanding ({straddle_diff:+.2f}) | "
                    f"{'✅' if ce_c3 else '❌'} {int(up_gate)} CE Gate Open ({up_gate_lots:+,} lots)\n"
                    f"• **Put (PE) Readiness [{pe_score}/3]:** "
                    f"{'✅' if pe_c1 else '❌'} ATM PE Trap & CE Write | "
                    f"{'✅' if pe_c2 else '❌'} Straddle Expanding ({straddle_diff:+.2f}) | "
                    f"{'✅' if pe_c3 else '❌'} {int(dn_gate)} PE Gate Broken ({dn_gate_lots:+,} lots)"
                )

            range_map = {
                "⚡ Tight Scalping (±2 Strikes / ±100 pts)": 2,
                "🎯 Standard Intraday (±4 Strikes / ±200 pts)": 4,
                "🔭 Wider Positional (±6 Strikes / ±300 pts)": 6,
            }
            view_mode = st.radio(
                "Select Battleground Strike Range:",
                options=list(range_map.keys()),
                index=1,
                horizontal=True,
                key=f"atm_range_{idx}",
            )
            span = range_map[view_mode]

            battle_strikes = [s for s in ce_live.index if (atm - span * step) <= s <= (atm + span * step)]
            diag_rows = list()
            for s in sorted(battle_strikes):
                c_oich = int(ce_live.loc[s, "oich"])
                p_oich = int(pe_live.loc[s, "oich"]) if s in pe_live.index else 0
                c_ltp = float(ce_live.loc[s, "ltp"])
                p_ltp = float(pe_live.loc[s, "ltp"]) if s in pe_live.index else 0.0

                if p_oich > 0 and c_oich <= 0:
                    sig = "🟢 Bullish Support / CE Unwinding"
                elif c_oich > 0 and p_oich <= 0:
                    sig = "🔴 Bearish Resistance / PE Unwinding"
                elif c_oich > 0 and p_oich > 0:
                    sig = "🟡 Straddle Writing (Pin Zone)"
                else:
                    sig = "⚪ Dual Unwinding"

                diag_rows.append({
                    "Strike": int(s),
                    "Zone": "📍 ATM" if s == atm else ("🛡️ Support Side" if s < atm else "🧱 Resistance Side"),
                    "CE LTP": c_ltp,
                    "CE oich": c_oich,
                    "PE LTP": p_ltp,
                    "PE oich": p_oich,
                    "Automated Market Signal": sig,
                })
            st.dataframe(pd.DataFrame(diag_rows), hide_index=True, use_container_width=True)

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
                        value=int(step * 15),
                        step=step,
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

                trapped_list = list()
                trapped_strikes_map = {}
                breaking_pe = list()
                defending_pe = list()
                defending_ce = list()
                breaking_ce = list()
                action_rows = list()
                reclaim_alerts = list()

                wall_mem_key = f"watched_walls_{idx}_{near_exp.strftime('%Y%m%d')}"
                if wall_mem_key not in st.session_state:
                    st.session_state[wall_mem_key] = {"CE": {}, "PE": {}}

                # Rolling 15-minute OI snapshot memory for intraday delta
                oi_15m_key = f"oi_15m_hist_{idx}_{ist_now.strftime('%Y%m%d')}"
                if oi_15m_key not in st.session_state:
                    st.session_state[oi_15m_key] = {}
                now_ts = ist_now.timestamp()

                # Fetch true exchange intraday low_price for top EOD blocks via Fyers quotes
                low_price_map = {}
                if use_fyers and client_id and token and ("symbol" in ce_live.columns or "symbol" in pe_live.columns):
                    try:
                        from fyers_apiv3 import fyersModel
                        q_syms = []
                        for _, _r in top_blocks.iterrows():
                            _o, _s = str(_r["OptnTp"]).strip(), float(_r["StrkPric"])
                            if _o == "CE" and _s in ce_live.index and "symbol" in ce_live.columns:
                                q_syms.append(str(ce_live.loc[_s, "symbol"]))
                            elif _o == "PE" and _s in pe_live.index and "symbol" in pe_live.columns:
                                q_syms.append(str(pe_live.loc[_s, "symbol"]))
                        if q_syms:
                            _fq = fyersModel.FyersModel(client_id=client_id.strip(), token=token.strip(), is_async=False)
                            _qres = _fq.quotes(data={"symbols": ",".join(list(dict.fromkeys(q_syms)))})
                            if _qres.get("s") == "ok":
                                for _item in _qres.get("d", []):
                                    _v = _item.get("v", {})
                                    if "symbol" in _v and "low_price" in _v:
                                        low_price_map[_v["symbol"]] = float(_v["low_price"])
                    except Exception:
                        pass

                for _, r in top_blocks.iterrows():
                    opt = str(r["OptnTp"]).strip()
                    strk = float(r["StrkPric"])
                    strk_int = int(strk)
                    surge = float(r["EOD_Surge"])
                    eod_cls_val = round(float(r["ClsPric"]), 2)
                    is_wall = bool(r["Is_Active_Wall"])

                    live_lots = 0
                    live_ltp = eod_cls_val
                    day_low_ltp = eod_cls_val
                    if opt == "CE" and strk in ce_live.index:
                        live_lots = int(round(ce_live.loc[strk, "oich"] / lot_size))
                        live_ltp = round(float(ce_live.loc[strk, "ltp"]), 2)
                        sym_str = str(ce_live.loc[strk, "symbol"]) if "symbol" in ce_live.columns else ""
                        day_low_ltp = round(low_price_map.get(sym_str, live_ltp), 2)
                    elif opt == "PE" and strk in pe_live.index:
                        live_lots = int(round(pe_live.loc[strk, "oich"] / lot_size))
                        live_ltp = round(float(pe_live.loc[strk, "ltp"]), 2)
                        sym_str = str(pe_live.loc[strk, "symbol"]) if "symbol" in pe_live.columns else ""
                        day_low_ltp = round(low_price_map.get(sym_str, live_ltp), 2)

                    # Track 15-minute rolling OI delta
                    hist_key = f"{strk_int}_{opt}"
                    hist_list = st.session_state[oi_15m_key].setdefault(hist_key, [])
                    hist_list.append((now_ts, live_lots))
                    hist_list[:] = [(t, l) for (t, l) in hist_list if (now_ts - t) <= 1200]
                    ref_15m = [l for (t, l) in hist_list if (now_ts - t) >= 600]
                    base_lots_15m = ref_15m[0] if ref_15m else hist_list[0][1]
                    delta_15m_lots = live_lots - base_lots_15m

                    # Intraday Low-to-LTP EOD Close Reclaim Check
                    reclaimed_eod_cls = (day_low_ltp < eod_cls_val * 0.95) and (live_ltp > eod_cls_val)

                    crossed = (opt == "PE" and live_price < strk) or (opt == "CE" and live_price > strk)
                    is_unwinding = (live_lots < 0) or (live_ltp > eod_cls_val) or (delta_15m_lots <= -1500)

                    if not is_wall:
                        role_label = "🛡️ Margin Hedge"
                        tag = "⚪ DEEP OTM HEDGE (< ₹10)"
                        meaning = f"Cheap wing (₹{eod_cls_val}) bought by institutions for margin benefit."
                        act = "Ignore for intraday support/resistance."
                    elif reclaimed_eod_cls:
                        role_label = "🧱 Active Wall"
                        reclaim_alerts.append(f"**{strk_int} {opt}** (Low ₹{day_low_ltp} → Live **₹{live_ltp}** > EOD ₹{eod_cls_val} | 15m: `{delta_15m_lots:+,}`)")
                        trapped_list.append(f"**{strk_int} {opt}** (EOD Reclaim ₹{eod_cls_val} → ₹{live_ltp} | 15m: `{delta_15m_lots:+,}`)")
                        trapped_strikes_map[(opt, strk_int)] = live_lots
                        tag = "⚡ EOD CLS RECLAIM (Squeeze)"
                        meaning = f"Dipped below EOD Cls (₹{day_low_ltp}) & reclaimed ₹{eod_cls_val} — writers forced to cover."
                        act = f"Buy {strk_int} {opt} momentum breakout; SL below ₹{eod_cls_val}."
                    elif crossed and is_unwinding:
                        role_label = "🧱 Active Wall"
                        trapped_list.append(f"**{strk_int} {opt}** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                        trapped_strikes_map[(opt, strk_int)] = live_lots
                        tag = "🔥 TRAPPED & UNWINDING (Fuel)"
                        meaning = f"{opt} sellers crossed & unwinding/losing; forced liquidation fueling trend."
                        act = f"Ride {'downside (Buy PE)' if opt == 'PE' else 'upside (Buy CE)'} until unwinding stops."
                    elif crossed and not is_unwinding:
                        role_label = "🧱 Active Wall"
                        tag = "⚠️ BREACHED / WRITERS HOLDING (Theta Decay)"
                        meaning = f"Spot crossed {strk_int} {opt}, but writers are still adding (`{live_lots:+,} lots`) & LTP (₹{live_ltp}) < EOD (₹{eod_cls_val})."
                        act = f"Do NOT chase naked {opt}; wait for Live Lots < 0 or LTP > ₹{eod_cls_val}."
                    else:
                        role_label = "🧱 Active Wall"
                        if opt == "PE":
                            if live_lots <= -3000:
                                breaking_pe.append(f"**{strk_int} PE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                tag = "🔻 BREAKING DOWN (PE)"
                                meaning = "Support wall collapsing before price hits it."
                                act = f"Do NOT buy support at {strk_int}; hold Put trades through this strike."
                            elif live_lots >= 3000:
                                defending_pe.append(f"**{strk_int} PE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                prev_pk = st.session_state[wall_mem_key]["PE"].get(strk_int, 0)
                                st.session_state[wall_mem_key]["PE"][strk_int] = max(prev_pk, live_lots)
                                tag = "🛡️ DEFENDING FLOOR (PE)"
                                meaning = "Institutions actively defending this support floor."
                                act = f"Book Put profits just above {strk_int}; look for bounce setups."
                            else:
                                tag = "🟡 WATCHING FLOOR (PE)"
                                meaning = "Active EOD wall awaiting live intraday defense."
                                act = f"Monitor {strk_int} PE for +3,000 lots defense if spot approaches."
                        else:
                            if live_lots <= -3000:
                                breaking_ce.append(f"**{strk_int} CE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                tag = "🔻 BREAKING DOWN (CE)"
                                meaning = "Call writers retreating from overhead resistance."
                                act = f"Exit all Put trades immediately; prepare for upside breakout above {strk_int}."
                            elif live_lots >= 3000:
                                defending_ce.append(f"**{strk_int} CE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                prev_pk = st.session_state[wall_mem_key]["CE"].get(strk_int, 0)
                                st.session_state[wall_mem_key]["CE"][strk_int] = max(prev_pk, live_lots)
                                tag = "🛡️ DEFENDING CEILING (CE)"
                                meaning = "Institutions reinforcing overhead resistance."
                                act = f"Sell rallies below {strk_int}; book Call profits before hitting it."
                            else:
                                tag = "🟡 WATCHING CEILING (CE)"
                                meaning = "Active EOD wall awaiting live intraday defense."
                                act = f"Monitor {strk_int} CE for +3,000 lots defense if spot rallies."

                    action_rows.append({
                        "Strike": f"{strk_int} {opt}",
                        "Role": role_label,
                        "EOD Cls": f"₹{eod_cls_val}",
                        "Live LTP": f"₹{live_ltp}",
                        "EOD Surge": f"{surge}x",
                        "Live Lots Chg": f"{live_lots:+,}",
                        "Last 15m Lots": f"{delta_15m_lots:+,}",
                        "Status Tag": tag,
                        "What It Means": meaning,
                        "Exact Live Action": act,
                    })

                if reclaim_alerts:
                    st.success(
                        f"⚡ **EOD CLOSE RECLAIM SQUEEZE ALERT ({idx}) — Morning Dip Reversed Above EOD Cls!**\n\n"
                        + "\n".join([f"• {item}" for item in reclaim_alerts])
                    )

                breached_ce_walls = [
                    (s, pk, trapped_strikes_map[("CE", s)])
                    for s, pk in st.session_state[wall_mem_key]["CE"].items()
                    if ("CE", s) in trapped_strikes_map
                ]
                breached_pe_walls = [
                    (s, pk, trapped_strikes_map[("PE", s)])
                    for s, pk in st.session_state[wall_mem_key]["PE"].items()
                    if ("PE", s) in trapped_strikes_map
                ]

                for b_strk, pk_lots, cur_lots in breached_ce_walls:
                    st.toast(f"🚨 CALL WALL BREACH SQUEEZE: {b_strk} CE failed!", icon="🚨")
                    st.error(
                        f"🚨 **CALL WALL BREACH SQUEEZE ({idx}):** `{b_strk} CE` was an active Step 4 ceiling "
                        f"(**+{pk_lots:,} lots**) and has now breached into Step 1 (**{cur_lots:+,} lots**)! "
                        f"Enter **{b_strk} / {b_strk + step} CE** on 10-Sec ATM confirmation."
                    )

                for b_strk, pk_lots, cur_lots in breached_pe_walls:
                    st.toast(f"🚨 PUT FLOOR BREACH SQUEEZE: {b_strk} PE failed!", icon="🚨")
                    st.error(
                        f"🚨 **PUT FLOOR BREACH SQUEEZE ({idx}):** `{b_strk} PE` was an active Step 3 floor "
                        f"(**+{pk_lots:,} lots**) and has now breached into Step 1 (**{cur_lots:+,} lots**)! "
                        f"Enter **{b_strk} / {b_strk - step} PE** on 10-Sec ATM confirmation."
                    )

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
                    near_ce_strikes = [s for s in [atm, atm + step] if s in ce_live.index]
                    near_ce_lots = sum(int(round(ce_live.loc[s, "oich"] / lot_size)) for s in near_ce_strikes)

                    if near_ce_lots >= 3000:
                        st.info(
                            f"🔄 **BEARISH CEILING ROLL-DOWN:** {ce_msg} unwound, but institutions added "
                            f"**{near_ce_lots:+,} lots** at ATM/near-ATM Calls (`{int(atm)}`–`{int(atm + step)} CE`) → **Ceiling lowered, Put trades remain valid.**"
                        )
                    else:
                        st.toast(f"🚨 CONFIRMED CALL BREAKOUT: {ce_msg}", icon="🚨")
                        st.error(
                            f"🚨 **EARLY REVERSAL ALERT — Call Ceiling Breaking Down:** {ce_msg} "
                            f"(Near-ATM CE flow: `{near_ce_lots:+,} lots`) → Exit all Put trades immediately!"
                        )
                if breaking_pe:
                    pe_msg = ", ".join(str(x) for x in breaking_pe)
                    near_pe_strikes = [s for s in [atm - step, atm] if s in pe_live.index]
                    near_pe_lots = sum(int(round(pe_live.loc[s, "oich"] / lot_size)) for s in near_pe_strikes)

                    if near_pe_lots >= 3000:
                        st.info(
                            f"🔄 **BULLISH FLOOR ROLL-UP:** {pe_msg} unwound, but institutions added "
                            f"**{near_pe_lots:+,} lots** at ATM/near-ATM Puts (`{int(atm - step)}`–`{int(atm)} PE`) → **Support raised higher, Call/Bullish trades remain valid.**"
                        )
                    else:
                        st.toast(f"🚨 CONFIRMED PUT BREAKDOWN: {pe_msg}", icon="🚨")
                        st.error(
                            f"🚨 **SUPPORT BREAKDOWN ALERT — Put Floor Breaking Down:** {pe_msg} "
                            f"(Near-ATM PE flow: `{near_pe_lots:+,} lots`) → Do NOT buy bounces; exit Call trades!"
                        )

                if action_rows:
                    st.markdown("**📋 Live Execution Cheat Sheet (Populated From Your Current EOD + Live Data — Price Ladder)**")
                    ce_act = sorted(
                        [r for r in action_rows if r["Strike"].endswith("CE")],
                        key=lambda x: float(x["Strike"].split()[0]),
                        reverse=True,
                    )
                    pe_act = sorted(
                        [r for r in action_rows if r["Strike"].endswith("PE")],
                        key=lambda x: float(x["Strike"].split()[0]),
                        reverse=True,
                    )
                    spot_act_row = {
                        "Strike": f"📍 {round(live_price, 2)} SPOT",
                        "Role": "⚡ MARKET",
                        "EOD Cls": "—",
                        "Live LTP": "—",
                        "EOD Surge": "—",
                        "Live Lots Chg": "—",
                        "Last 15m Lots": "—",
                        "Status Tag": "📍 CURRENT SPOT LEVEL",
                        "What It Means": "Ceilings above | Support floors below",
                        "Exact Live Action": "Watch nearest CE ceiling & PE floor",
                    }
                    ladder_act_df = pd.DataFrame(ce_act + [spot_act_row] + pe_act)

                    def _style_action_ladder(row):
                        styles = [""] * len(row)
                        cols = list(row.index)
                        if str(row.get("Strike", "")).startswith("📍"):
                            return ["background-color: rgba(255, 193, 7, 0.22); font-weight: bold; color: #FFD54F;"] * len(row)
                        if "Status Tag" in cols:
                            idx_st = cols.index("Status Tag")
                            tag_val = str(row["Status Tag"])
                            if "TRAPPED" in tag_val or "RECLAIM" in tag_val:
                                styles[idx_st] = "color: #FF8A65; font-weight: bold;"
                            elif "DEFENDING" in tag_val:
                                styles[idx_st] = "color: #66BB6A; font-weight: bold;"
                            elif "BREAKING DOWN" in tag_val:
                                styles[idx_st] = "color: #EF5350; font-weight: bold;"
                            elif "WATCHING" in tag_val or "BREACHED" in tag_val:
                                styles[idx_st] = "color: #FFEE58; font-weight: bold;"
                        return styles

                    styled_act_df = ladder_act_df.style.apply(_style_action_ladder, axis=1)
                    st.dataframe(styled_act_df, hide_index=True, use_container_width=True)
                    st.download_button(
                        f"📥 Export {idx} Execution Plan (CSV)",
                        data=ladder_act_df.to_csv(index=False).encode("utf-8"),
                        file_name=f"{idx}_execution_plan_{datetime.date.today()}.csv",
                        mime="text/csv",
                        key=f"dl_exec_plan_{idx}",
                    )
        # ==============================================================================
        # 🏆 UNIFIED CROSS-MODULE SIGNAL BOX (TOP OF TAB 1 — ADDITIVE ONLY)
        # ==============================================================================
        atm_bull = (atm in ce_live.index and atm in pe_live.index and ce_live.loc[atm, "oich"] < 0 and pe_live.loc[atm, "oich"] > 0)
        atm_bear = (atm in ce_live.index and atm in pe_live.index and pe_live.loc[atm, "oich"] < 0 and ce_live.loc[atm, "oich"] > 0)
        atm_pin  = (atm in ce_live.index and atm in pe_live.index and ce_live.loc[atm, "oich"] > 0 and pe_live.loc[atm, "oich"] > 0)

        tot_pe_lots = int((lc_df[lc_df["option_type"] == "PE"]["oich"] / lot_size).sum())
        tot_ce_lots = int((lc_df[lc_df["option_type"] == "CE"]["oich"] / lot_size).sum())
        inst_bull = tot_pe_lots > tot_ce_lots * 1.25
        inst_bear = tot_ce_lots > tot_pe_lots * 1.25

        eod_bull = bool(locals().get("breached_ce_walls")) or any("**" in x and "CE**" in x for x in locals().get("trapped_list", list()))
        eod_bear = bool(locals().get("breached_pe_walls")) or any("**" in x and "PE**" in x for x in locals().get("trapped_list", list()))

        bull_score = sum([atm_bull, inst_bull, eod_bull])
        bear_score = sum([atm_bear, inst_bear, eod_bear])

        exec_ce_ok = locals().get("safe_buy_ce", False)
        exec_pe_ok = locals().get("safe_buy_pe", False)
        ce_exec_score = sum([
            locals().get("ce_c1", False),
            locals().get("ce_c2", False),
            locals().get("ce_c3", False),
        ])
        pe_exec_score = sum([
            locals().get("pe_c1", False),
            locals().get("pe_c2", False),
            locals().get("pe_c3", False),
        ])

        if atm_pin and bull_score < 2 and bear_score < 2:
            sig_state = "PIN"
        elif bull_score == 3 and exec_ce_ok:
            sig_state = "A+_BULL"
        elif bear_score == 3 and exec_pe_ok:
            sig_state = "A+_BEAR"
        elif bull_score >= 2 and ce_exec_score >= 2:
            sig_state = "B_BULL"
        elif bear_score >= 2 and pe_exec_score >= 2:
            sig_state = "B_BEAR"
        else:
            sig_state = "NO_TRADE"

        sig_mem_key = f"unified_sig_v3_{idx}"
        cur_t_map = locals().get("trapped_strikes_map", {})

        def _find_exact_intraday_trigger_time(t_map):
            try:
                if use_fyers and client_id and token:
                    from fyers_apiv3 import fyersModel
                    f_hist = fyersModel.FyersModel(client_id=client_id.strip(), token=token.strip(), is_async=False)
                    today_str = pd.Timestamp.now(tz="Asia/Kolkata").strftime("%Y-%m-%d")

                    hist_resp = f_hist.history(data={
                        "symbol": cfg["fyers"],
                        "resolution": "5",
                        "date_format": "1",
                        "range_from": today_str,
                        "range_to": today_str,
                        "cont_flag": "1",
                    })
                    candles = hist_resp.get("candles", list())
                    if candles:
                        hdf = pd.DataFrame(candles, columns=["ts", "o", "h", "l", "c", "v"])
                        hdf["dt"] = pd.to_datetime(hdf["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")

                        trapped_ce_s = [s for (o, s) in t_map if o == "CE"] or [int(s) for s in trapped_ce.index.tolist()]
                        trapped_pe_s = [s for (o, s) in t_map if o == "PE"] or [int(s) for s in trapped_pe.index.tolist()]

                        if "BULL" in sig_state and trapped_ce_s:
                            break_lvl = min(trapped_ce_s)
                            hit = hdf[hdf["c"] > break_lvl]
                            if not hit.empty:
                                return hit.iloc[0]["dt"].strftime("%d-%b-%Y %I:%M %p IST")
                        elif "BEAR" in sig_state and trapped_pe_s:
                            break_lvl = max(trapped_pe_s)
                            hit = hdf[hdf["c"] < break_lvl]
                            if not hit.empty:
                                return hit.iloc[0]["dt"].strftime("%d-%b-%Y %I:%M %p IST")
            except Exception:
                pass
            return pd.Timestamp.now(tz="Asia/Kolkata").strftime("%d-%b-%Y %I:%M:%S %p IST")

        if sig_mem_key not in st.session_state or st.session_state[sig_mem_key]["state"] != sig_state:
            st.session_state[sig_mem_key] = {
                "state": sig_state,
                "triggered_at": _find_exact_intraday_trigger_time(cur_t_map),
            }

        trig_time = st.session_state[sig_mem_key]["triggered_at"]
        itm_ce, atm_ce = int(atm - step), int(atm)
        itm_pe, atm_pe = int(atm + step), int(atm)
        atm_ce_ltp = round(float(ce_live.loc[atm, "ltp"]), 1) if atm in ce_live.index else 0.0
        atm_pe_ltp = round(float(pe_live.loc[atm, "ltp"]), 1) if atm in pe_live.index else 0.0
        near_ce_tgt = int(atm + 2 * step)
        near_pe_tgt = int(atm - 2 * step)
        outer_ce_wall = int(res_wall) if res_wall > near_ce_tgt else int(atm + 4 * step)
        outer_pe_wall = int(sup_wall) if sup_wall < near_pe_tgt else int(atm - 4 * step)
        ce_target = f"{near_ce_tgt} (Outer Wall: {outer_ce_wall})"
        pe_target = f"{near_pe_tgt} (Outer Wall: {outer_pe_wall})"

        with unified_grade_slot.container():
            if sig_state == "PIN":
                st.warning(
                    f"⛔ **UNIFIED GRADE: NO-TRADE / STRADDLE PIN ({idx})** `[Active since {trig_time}]` — "
                    f"ATM `{atm_ce}` is pinned by both Call & Put writers. Avoid naked option buying."
                )
            elif sig_state == "A+_BULL":
                st.success(
                    f"🏆 **UNIFIED GRADE: A+ BULLISH SETUP ({idx}) [3/3 Engines Aligned]** `[Triggered at {trig_time}]` — "
                    f"10-Sec ATM Breakout + Institutional Bullish Flow + EOD Call Trap confirmed! "
                    f"**Focus: Buy {itm_ce} CE / {atm_ce} CE (@ ₹{atm_ce_ltp}) | Target: {ce_target}.**"
                )
            elif sig_state == "A+_BEAR":
                st.error(
                    f"🏆 **UNIFIED GRADE: A+ BEARISH SETUP ({idx}) [3/3 Engines Aligned]** `[Triggered at {trig_time}]` — "
                    f"10-Sec ATM Breakdown + Institutional Bearish Flow + EOD Put Trap confirmed! "
                    f"**Focus: Buy {itm_pe} PE / {atm_pe} PE (@ ₹{atm_pe_ltp}) | Target: {pe_target}.**"
                )
            elif sig_state == "B_BULL":
                st.info(
                    f"✅ **UNIFIED GRADE: B BULLISH SETUP ({idx}) [2/3 Engines | 10-Sec {ce_exec_score}/3]** `[Triggered at {trig_time}]` — "
                    f"Bullish momentum building (`ATM:{'✓' if atm_bull else '✗'} | Inst:{'✓' if inst_bull else '✗'} | EOD:{'✓' if eod_bull else '✗'}`). "
                    f"**Focus: Buy {itm_ce} CE / {atm_ce} CE (Half-Size) | Target: {ce_target}.**"
                )
            elif sig_state == "B_BEAR":
                st.info(
                    f"✅ **UNIFIED GRADE: B BEARISH SETUP ({idx}) [2/3 Engines | 10-Sec {pe_exec_score}/3]** `[Triggered at {trig_time}]` — "
                    f"Bearish momentum building (`ATM:{'✓' if atm_bear else '✗'} | Inst:{'✓' if inst_bear else '✗'} | EOD:{'✓' if eod_bear else '✗'}`). "
                    f"**Focus: Buy {itm_pe} PE / {atm_pe} PE (Half-Size) | Target: {pe_target}.**"
                )
            else:
                st.warning(
                    f"⛔ **UNIFIED GRADE: NO-TRADE ({idx}) [Mixed Signals]** `[Since {trig_time}]` — "
                    f"Engines are not aligned yet (`Bull {bull_score}/3` vs `Bear {bear_score}/3`). Wait for clear direction."
                )

            today_key = pd.Timestamp.now(tz="Asia/Kolkata").strftime("%Y%m%d")
            log_mem_key = f"signal_log_{idx}_{today_key}"
            if log_mem_key not in st.session_state:
                st.session_state[log_mem_key] = list()

            if sig_state in ["A+_BULL", "A+_BEAR", "B_BULL", "B_BEAR"]:
                grade_labels = {
                    "A+_BULL": "🏆 A+ BULLISH [3/3]",
                    "A+_BEAR": "🏆 A+ BEARISH [3/3]",
                    "B_BULL": "✅ B BULLISH [2/3]",
                    "B_BEAR": "✅ B BEARISH [2/3]",
                }
                rec_action = (
                    f"Buy {itm_ce} / {atm_ce} CE (@ ₹{atm_ce_ltp})"
                    if "BULL" in sig_state
                    else f"Buy {itm_pe} / {atm_pe} PE (@ ₹{atm_pe_ltp})"
                )
                tgt_wall = f"{ce_target} CE" if "BULL" in sig_state else f"{pe_target} PE"
                cur_entry_sig = f"{sig_state}_{atm_ce if 'BULL' in sig_state else atm_pe}"

                last_sig = st.session_state[log_mem_key][-1]["_sig_id"] if st.session_state[log_mem_key] else ""
                if cur_entry_sig != last_sig:
                    st.session_state[log_mem_key].append({
                        "_sig_id": cur_entry_sig,
                        "Time (IST)": pd.Timestamp.now(tz="Asia/Kolkata").strftime("%I:%M:%S %p"),
                        "Index": idx,
                        "Unified Grade": grade_labels[sig_state],
                        "Spot": round(float(live_price), 2),
                        "Action & Trigger LTP": rec_action,
                        "Target Wall": tgt_wall,
                    })

            if st.session_state[log_mem_key]:
                with st.expander(f"📜 Live Intraday Signal Log ({idx} — {len(st.session_state[log_mem_key])} Alerts Today)", expanded=False):
                    log_df = pd.DataFrame(st.session_state[log_mem_key]).drop(columns=["_sig_id"])
                    st.dataframe(log_df.iloc[::-1], hide_index=True, use_container_width=True)

        # ==============================================================================
        # 🎯 SEPARATE ONE-LINE OPTION BUYING VERDICT BANNER (CE / PE / WAIT)
        # ==============================================================================
        ce_wall_lvl = int(res_wall)
        pe_wall_lvl = int(sup_wall)
        ce_wall_oich_val = int(ce_live.loc[res_wall, "oich"]) if res_wall in ce_live.index else 0
        pe_wall_oich_val = int(pe_live.loc[sup_wall, "oich"]) if sup_wall in pe_live.index else 0
        ce_wall_ltp = float(ce_live.loc[res_wall, "ltp"]) if res_wall in ce_live.index else 0.0
        pe_wall_ltp = float(pe_live.loc[sup_wall, "ltp"]) if sup_wall in pe_live.index else 0.0
        ce_wall_eod_cls = ce_wall_ltp
        pe_wall_eod_cls = pe_wall_ltp

        if eod_master is not None:
            _ldt = eod_master["TradDt"].max()
            _exps = get_active_expiries(eod_master, _ldt, skip_expired, is_backtest=False)
            if _exps:
                _edf = compute_eod_surge_df(eod_master[(eod_master["TradDt"] == _ldt) & (eod_master["XpryDt"] == _exps[0])])
                _walls = _edf[(_edf["Surge_x"] >= 3.0) & (_edf["ClsPric"] >= 10.0) & (_edf["ChngInOpnIntrst"] > 0)]
                _ce_w = _walls[(_walls["OptnTp"] == "CE") & (_walls["StrkPric"] >= live_price)].sort_values("StrkPric")
                _pe_w = _walls[(_walls["OptnTp"] == "PE") & (_walls["StrkPric"] <= live_price)].sort_values("StrkPric", ascending=False)
                if not _ce_w.empty:
                    ce_wall_lvl = int(_ce_w["StrkPric"].iloc[0])
                    ce_wall_eod_cls = float(_ce_w["ClsPric"].iloc[0])
                    if ce_wall_lvl in ce_live.index:
                        ce_wall_oich_val = int(ce_live.loc[ce_wall_lvl, "oich"])
                        ce_wall_ltp = float(ce_live.loc[ce_wall_lvl, "ltp"])
                if not _pe_w.empty:
                    pe_wall_lvl = int(_pe_w["StrkPric"].iloc[0])
                    pe_wall_eod_cls = float(_pe_w["ClsPric"].iloc[0])
                    if pe_wall_lvl in pe_live.index:
                        pe_wall_oich_val = int(pe_live.loc[pe_wall_lvl, "oich"])
                        pe_wall_ltp = float(pe_live.loc[pe_wall_lvl, "ltp"])

        ce_break_trigger = int(ce_wall_lvl + round(step * 0.3))
        pe_break_trigger = int(pe_wall_lvl - round(step * 0.1))

        ce_reclaim_hit = any(" CE**" in x for x in locals().get("reclaim_alerts", []))
        pe_reclaim_hit = any(" PE**" in x for x in locals().get("reclaim_alerts", []))

        ce_confirmed = (
            ((live_price > ce_wall_lvl) and (ce_wall_oich_val < 0 or ce_wall_ltp > ce_wall_eod_cls))
            or ce_reclaim_hit
        )
        pe_confirmed = (
            ((live_price < pe_wall_lvl) and (pe_wall_oich_val < 0 or pe_wall_ltp > pe_wall_eod_cls))
            or pe_reclaim_hit
        )

        with one_line_verdict_slot.container():
            is_late_session = (ist_now.hour > 15) or (ist_now.hour == 15 and ist_now.minute >= 15)
            if is_late_session:
                st.warning(
                    f"⛔ **VERDICT: NO NEW NAKED BUYS (AFTER 3:15 PM IST)** | "
                    f"Range: **{pe_wall_lvl}–{ce_wall_lvl}** | Manage/exit open intraday trades before 3:30 PM close."
                )
            elif ce_confirmed:
                ce_reason = (
                    f"EOD Close Reclaim active (`{reclaim_alerts[0].split(' (')[0].replace('**', '')}`)"
                    if ce_reclaim_hit and live_price <= ce_wall_lvl
                    else f"Spot ({live_price}) broke **{ce_wall_lvl} CE** wall with active unwinding"
                )
                st.success(
                    f"📢 **VERDICT: BUY CALL ({atm_ce} CE @ ₹{atm_ce_ltp})** — "
                    f"{ce_reason} | Target: **{ce_wall_lvl + 2 * step}**"
                )
            elif pe_confirmed:
                pe_reason = (
                    f"EOD Close Reclaim active (`{reclaim_alerts[0].split(' (')[0].replace('**', '')}`)"
                    if pe_reclaim_hit and live_price >= pe_wall_lvl
                    else f"Spot ({live_price}) broke **{pe_wall_lvl} PE** floor with active unwinding"
                )
                st.error(
                    f"📢 **VERDICT: BUY PUT ({atm_pe} PE @ ₹{atm_pe_ltp})** — "
                    f"{pe_reason} | Target: **{pe_wall_lvl - 2 * step}**"
                )
            else:
                st.warning(
                    f"📢 **VERDICT: NO TRADE (RANGE-BOUND {pe_wall_lvl}–{ce_wall_lvl})** | "
                    f"**BUY CE ONLY ABOVE {ce_break_trigger}** | **BUY PE ONLY BELOW {pe_break_trigger}**"
                )

    if not live_chain:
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
