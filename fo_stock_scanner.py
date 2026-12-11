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
    _normalize_bhav_columns,
    _parse_bhav_dates,
    compute_eod_surge_df,
    get_active_expiries,
    read_bhav_file,
    render_bhavcopy_section,
    render_confluence_tab_v2,
)

IST = pytz.timezone("Asia/Kolkata")

st.set_page_config(page_title="NSE F&O Stocks OI & Institutional Scanner", layout="wide")
st.title("📈 NSE F&O Stocks 3-Mode OI & Institutional Scanner (Live • EOD • Combined)")

if "fyers_token" not in st.session_state:
    st.session_state["fyers_token"] = ""
if "stk_bhav_store" not in st.session_state:
    st.session_state["stk_bhav_store"] = {}


@st.cache_data(show_spinner="Parsing NSE F&O Stocks (Memory-Optimized)...")
def parse_all_fo_stocks(file_blobs):
    """
    Memory-optimized parser for NSE F&O Stock Options (STO / OPTSTK).
    Reads only essential columns and keeps the latest 5 trading dates to stay well within 1GB Cloud RAM.
    """
    frames = []
    keep_cols = {
        "TckrSymb", "FinInstrmTp", "TradDt", "XpryDt",
        "StrkPric", "OptnTp", "ClsPric", "OpnIntrst", "ChngInOpnIntrst",
        "UndrlygPric", "NewBrdLotQty", "LOT_SIZE", "BrdLotQty",
    }
    for fname, raw_bytes in file_blobs:
        try:
            buf = io.BytesIO(raw_bytes)
            buf.name = fname
            df = read_bhav_file(buf)
            if df is None or df.empty:
                continue
            df = _normalize_bhav_columns(df)
            df = df[[c for c in df.columns if c in keep_cols]].copy()

            req = {
                "TckrSymb", "FinInstrmTp", "TradDt", "XpryDt",
                "StrkPric", "OptnTp", "ClsPric", "OpnIntrst", "ChngInOpnIntrst",
            }
            if not req.issubset(set(df.columns)):
                continue

            df["FinInstrmTp"] = df["FinInstrmTp"].astype(str).str.strip().str.upper()
            df["OptnTp"] = df["OptnTp"].astype(str).str.strip().str.upper()
            df = df[(df["FinInstrmTp"].isin(["STO", "OPTSTK"])) & (df["OptnTp"].isin(["CE", "PE"]))].copy()
            if df.empty:
                continue

            df["TckrSymb"] = df["TckrSymb"].astype(str).str.strip().str.upper()
            lot_col = next((c for c in ["NewBrdLotQty", "LOT_SIZE", "BrdLotQty"] if c in df.columns), None)
            df["LotSize"] = pd.to_numeric(df[lot_col], errors="coerce").fillna(1).astype("int32") if lot_col else 1

            for drop_c in ["NewBrdLotQty", "LOT_SIZE", "BrdLotQty"]:
                if drop_c in df.columns:
                    df.drop(columns=[drop_c], inplace=True)

            frames.append(df)
        except Exception:
            pass

    if not frames:
        return None

    master = pd.concat(frames, ignore_index=True)
    master["TradDt"] = _parse_bhav_dates(master["TradDt"])
    master["XpryDt"] = _parse_bhav_dates(master["XpryDt"])
    master = master.dropna(subset=["TradDt", "XpryDt"])

    for num_col in ["StrkPric", "ClsPric", "OpnIntrst", "ChngInOpnIntrst"]:
        master[num_col] = pd.to_numeric(master[num_col], errors="coerce").fillna(0.0).astype("float32")

    master = master.drop_duplicates(subset=["TradDt", "TckrSymb", "XpryDt", "StrkPric", "OptnTp"], keep="last")
    recent_dates = sorted(master["TradDt"].unique())[-5:]
    return master[master["TradDt"].isin(recent_dates)].copy()

def build_stock_metadata_and_ranking(all_stk_df, skip_expired=True):
    """
    Derives each F&O stock's Lot Size, Strike Step, Spot Reference, and Top EOD Surge Score.
    """
    latest_dt = all_stk_df["TradDt"].max()
    day_df = all_stk_df[all_stk_df["TradDt"] == latest_dt].copy()
    exps = get_active_expiries(all_stk_df, latest_dt, skip_expired, is_backtest=False)
    near_exp = exps[0] if exps else day_df["XpryDt"].min()
    near_df = day_df[day_df["XpryDt"] == near_exp].copy()

    meta = {}
    rank_rows = []

    for sym, grp in near_df.groupby("TckrSymb"):
        lot_sz = int(grp["LotSize"].max()) if "LotSize" in grp.columns else 1
        strikes = sorted(grp["StrkPric"].unique())
        if len(strikes) >= 2:
            diffs = np.diff(strikes)
            pos_diffs = diffs[diffs > 0]
            step_sz = float(np.median(pos_diffs)) if len(pos_diffs) > 0 else 10.0
        else:
            step_sz = 10.0

        und_vals = grp["UndrlygPric"].dropna() if "UndrlygPric" in grp.columns else pd.Series(dtype=float)
        spot_ref = float(und_vals.iloc[0]) if (not und_vals.empty and float(und_vals.iloc[0]) > 0) else float(np.median(strikes))

        # Compute EOD Surge per stock
        s_df = compute_eod_surge_df(grp)
        active_walls = s_df[(s_df["ChngInOpnIntrst"] > 0) & (s_df["ClsPric"] >= 2.0) & ((s_df["StrkPric"] - spot_ref).abs() <= 6 * step_sz)]
        max_surge = float(active_walls["Surge_x"].max()) if not active_walls.empty else 0.0
        top_row = active_walls.sort_values("Surge_x", ascending=False).iloc[0] if not active_walls.empty else None

        meta[sym] = {
            "lot": lot_sz,
            "step": step_sz,
            "spot": round(spot_ref, 2),
            "fyers": f"NSE:{sym}-EQ",
            "max_surge": max_surge,
        }

        if top_row is not None and max_surge >= 3.0:
            rank_rows.append({
                "Stock": sym,
                "EOD Spot": round(spot_ref, 2),
                "Lot Size": lot_sz,
                "Strike Step": step_sz,
                "Peak Surge": max_surge,
                "Top EOD Block": f"{int(top_row['StrkPric']) if float(top_row['StrkPric']).is_integer() else top_row['StrkPric']} {top_row['OptnTp']}",
                "Block Cls": f"₹{round(float(top_row['ClsPric']), 2)}",
                "Lots Added": f"{int(round(top_row['ChngInOpnIntrst'] / max(lot_sz, 1))):+,}",
            })

    rank_df = pd.DataFrame(rank_rows).sort_values("Peak Surge", ascending=False) if rank_rows else pd.DataFrame()
    return meta, rank_df, latest_dt, near_exp


# ==============================================================================
# 📁 EOD DATA LOADER (AUTO-DISCOVERS ALL 200+ F&O STOCKS FROM NSE BHAVCOPY)
# ==============================================================================
with st.expander("📁 NSE F&O Bhavcopy Loader (Auto-Discovers All F&O Stocks, Lot Sizes & Strike Steps)", expanded=True):
    col_a, col_b = st.columns([2, 1])
    with col_a:
        mode = st.radio("Bhavcopy Source", ["Upload Files Manually", "Auto-Load from GitHub Folder (./bhavcopy_data)"], horizontal=True, key="stk_bhav_mode")
        if mode == "Upload Files Manually":
            nse_uploaded = st.file_uploader(
                "Upload NSE F&O Bhavcopies (.zip / .csv)",
                type=["zip", "csv"],
                accept_multiple_files=True,
                key="stk_nse_uploader",
            )
            for f in (nse_uploaded or []):
                f.seek(0)
                st.session_state["stk_bhav_store"][f.name] = f.read()

            if st.session_state["stk_bhav_store"]:
                c_stat, c_clr = st.columns([3, 1])
                c_stat.success(f"📦 **{len(st.session_state['stk_bhav_store'])}** NSE Bhavcopy file(s) loaded in session memory.")
                if c_clr.button("🗑️ Clear Stored Files", key="stk_clr_btn", use_container_width=True):
                    st.session_state["stk_bhav_store"] = {}
                    st.rerun()

            files = []
            for fname, raw_bytes in st.session_state["stk_bhav_store"].items():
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
        part_csv = st.file_uploader("Optional: NSE Participant OI CSV", type=["csv"], key="stk_part_csv")

skip_expired = st.sidebar.checkbox("Auto-Skip Expired Contracts (Bhavcopy)", value=True, key="stk_skip_exp")
file_blobs = tuple((f.name, f.getvalue()) for f in files) if files else ()
all_stocks_master = parse_all_fo_stocks(file_blobs) if file_blobs else None

if all_stocks_master is not None and not all_stocks_master.empty:
    stock_meta, top_surge_df, latest_bhav_dt, active_near_exp = build_stock_metadata_and_ranking(all_stocks_master, skip_expired)
    avail_symbols = sorted(stock_meta.keys())
else:
    stock_meta = {
        "RELIANCE": {"lot": 500, "step": 10.0, "spot": 1300.0, "fyers": "NSE:RELIANCE-EQ", "max_surge": 0.0},
        "HDFCBANK": {"lot": 550, "step": 10.0, "spot": 1750.0, "fyers": "NSE:HDFCBANK-EQ", "max_surge": 0.0},
        "INFY": {"lot": 400, "step": 20.0, "spot": 1850.0, "fyers": "NSE:INFY-EQ", "max_surge": 0.0},
        "TCS": {"lot": 175, "step": 20.0, "spot": 4100.0, "fyers": "NSE:TCS-EQ", "max_surge": 0.0},
        "ICICIBANK": {"lot": 700, "step": 10.0, "spot": 1320.0, "fyers": "NSE:ICICIBANK-EQ", "max_surge": 0.0},
    }
    top_surge_df = pd.DataFrame()
    avail_symbols = sorted(stock_meta.keys())

# ==============================================================================
# 🔧 SIDEBAR: STOCK SELECTION & BROKER SETTINGS
# ==============================================================================
st.sidebar.header("1. F&O Stock & Broker Settings")
only_high_surge = st.sidebar.checkbox("Filter Dropdown to Top EOD Surge Stocks (>= 3.0x)", value=False)
if only_high_surge and not top_surge_df.empty:
    dropdown_syms = top_surge_df["Stock"].tolist()
else:
    dropdown_syms = avail_symbols

idx = st.sidebar.selectbox("Select F&O Stock (Type to Search)", dropdown_syms)
cfg = stock_meta[idx]
step, lot_size = cfg["step"], cfg["lot"]
st.sidebar.caption(f"Auto-Detected → **Lot Size:** `{lot_size}` | **Strike Step:** `{step}`")

use_fyers = st.sidebar.checkbox("Fetch Live Spot & Option Chain (Fyers)", value=True, key="stk_use_fyers")
client_id = st.sidebar.text_input("Fyers App ID (Client ID)", placeholder="e.g. XC4XXXXM-100", key="stk_cid")

with st.sidebar.expander("🔑 Generate Today's Fyers Access Token"):
    secret_id = st.text_input("Fyers Secret ID", type="password", key="stk_sec")
    redir_uri = st.text_input("Redirect URI", value="https://127.0.0.1", key="stk_redir")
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
        redir_url = st.text_input("2. Paste full redirected URL here:", key="stk_rurl")
        if st.button("Generate Access Token", key="stk_gen_tok") and redir_url:
            try:
                parsed = urllib.parse.urlparse(redir_url.strip())
                q = urllib.parse.parse_qs(parsed.query)
                code = next(iter(q["auth_code"])) if "auth_code" in q else redir_url.strip()
                sess.set_token(code.strip())
                resp = sess.generate_token()
                if "access_token" in resp:
                    st.session_state["fyers_token"] = resp["access_token"]
                    st.session_state["stk_tok"] = resp["access_token"]
                    st.rerun()
                else:
                    st.error(f"Error: {resp}")
            except Exception as e:
                st.error(f"Failed: {e}")

token = st.sidebar.text_input("Fyers Access Token (Daily JWT)", value=st.session_state["fyers_token"], type="password", key="stk_tok")
    
def _fmt_strk(val):
    """Formats strike cleanly as integer if whole number (e.g., 1300), or float if fractional (e.g., 127.5)."""
    v = float(val)
    return int(v) if v.is_integer() else round(v, 2)


def get_fyers_live_chain(cid, tok, sym):
    from fyers_apiv3 import fyersModel
    fyers = fyersModel.FyersModel(client_id=cid.strip(), token=tok.strip(), is_async=False)
    q_res = fyers.quotes(data={"symbols": sym})
    spot = next(iter(q_res["d"]))["v"]["lp"] if q_res.get("s") == "ok" and q_res.get("d") else None
    oc_res = fyers.optionchain(data={"symbol": sym, "strikecount": 8, "timestamp": ""})
    chain_rows = oc_res.get("data", {}).get("optionsChain", []) if oc_res.get("s") == "ok" else []
    return spot, chain_rows
def render_top_fo_stocks_radar(top_df, meta_dict, all_stk_df, skip_exp, cid, tok):
    """
    2-Stage Morning Sniper Funnel across ALL ~220 F&O Stocks:
    Stage 1: Bulk fyers.quotes() across all ~220 stocks (5 API calls, <1 sec) to catch 9:15-9:30 AM breakouts.
    Stage 2: Deep Option Chain Squeeze + EOD Trap check on the Top 15 live movers -> outputs Top 5 Sniper Picks
             plus simultaneous deep-dive breakdown cards for all 5 stocks.
    """
    from fyers_apiv3 import fyersModel
    if "fo_sniper_top5" not in st.session_state:
        st.session_state["fo_sniper_top5"] = None
    if "fo_radar_cache" not in st.session_state:
        st.session_state["fo_radar_cache"] = None
    if "fo_top5_details" not in st.session_state:
        st.session_state["fo_top5_details"] = {}

    c1, c2 = st.columns([3, 1])
    with c1:
        st.caption(
            f"Scans **all {len(meta_dict)} F&O stocks** in ~3 sec (Bulk Quote Pre-Filter → Option Chain Squeeze) "
            "to pinpoint your **Top 5 Morning Breakout Stocks**."
        )
    with c2:
        run_batch = st.button("🎯 Scan All 220+ Stocks (Top 5 Sniper)", use_container_width=True, key="btn_fo_batch")

    if not top_df.empty:
        with st.expander("🏆 View EOD Institutional Surge Ranking (Top 20 F&O Stocks)", expanded=False):
            st.dataframe(top_df.head(20), hide_index=True, use_container_width=True)

    if run_batch:
        fyers = fyersModel.FyersModel(client_id=cid.strip(), token=tok.strip(), is_async=False)
        all_syms = sorted(meta_dict.keys())
        fyers_syms = [meta_dict[s]["fyers"] for s in all_syms]

        # --- STAGE 1: BULK QUOTES ACROSS ALL ~220 STOCKS (50 PER CALL) ---
        quote_candidates = []
        with st.spinner(f"Stage 1: Scanning live quotes across {len(all_syms)} F&O stocks..."):
            for i in range(0, len(fyers_syms), 50):
                batch = ",".join(fyers_syms[i : i + 50])
                try:
                    q_res = fyers.quotes(data={"symbols": batch})
                    if q_res.get("s") == "ok" and q_res.get("d"):
                        for item in q_res["d"]:
                            v = item.get("v", {})
                            n = item.get("n", "")
                            sym = n.replace("NSE:", "").replace("-EQ", "")
                            lp = float(v.get("lp", 0) or 0)
                            op = float(v.get("open_price", 0) or 0)
                            prev_c = float(v.get("prev_close_price", 0) or 0)
                            hi = float(v.get("high_price", 0) or 0)
                            lo = float(v.get("low_price", 0) or 0)
                            vol = float(v.get("volume", 0) or 0)

                            if lp <= 0 or prev_c <= 0 or sym not in meta_dict:
                                continue

                            pct_chg = ((lp - prev_c) / prev_c) * 100.0
                            orb_bull = (lp > op) and (hi > lo) and ((lp - lo) / (hi - lo) >= 0.70)
                            orb_bear = (lp < op) and (hi > lo) and ((hi - lp) / (hi - lo) >= 0.70)
                            eod_surge = meta_dict[sym].get("max_surge", 0.0)

                            momo_score = (abs(pct_chg) * 15.0) + (20.0 if (orb_bull or orb_bear) else 0.0) + min(eod_surge * 2.0, 25.0)
                            if abs(pct_chg) >= 0.8 or eod_surge >= 3.0:
                                quote_candidates.append({
                                    "sym": sym,
                                    "lp": lp,
                                    "pct_chg": round(pct_chg, 2),
                                    "orb": "🟢 Bull ORB" if orb_bull else ("🔴 Bear ORB" if orb_bear else "⚪ Mid-Range"),
                                    "vol": vol,
                                    "momo_score": momo_score,
                                })
                except Exception:
                    pass

        top_candidates = sorted(quote_candidates, key=lambda x: x["momo_score"], reverse=True)[:15]

        # Pre-load latest EOD trapped strikes if Bhavcopy is available
        eod_latest = None
        if all_stk_df is not None and not all_stk_df.empty:
            ldt = all_stk_df["TradDt"].max()
            exps = get_active_expiries(all_stk_df, ldt, skip_exp, is_backtest=False)
            if exps:
                eod_latest = all_stk_df[(all_stk_df["TradDt"] == ldt) & (all_stk_df["XpryDt"] == exps[0])].copy()

        # --- STAGE 2: DEEP OPTION CHAIN SQUEEZE CHECK ON TOP 15 MOVERS ---
        live_rows = []
        with st.spinner(f"Stage 2: Checking Option Chains & Trapped Writers on Top {len(top_candidates)} movers..."):
            for cand in top_candidates:
                sym = cand["sym"]
                m = meta_dict[sym]
                spot = cand["lp"]
                try:
                    oc_res = fyers.optionchain(data={"symbol": m["fyers"], "strikecount": 8, "timestamp": ""})
                    chain = oc_res.get("data", {}).get("optionsChain", []) if oc_res.get("s") == "ok" else []
                    if not chain:
                        continue

                    df = pd.DataFrame(chain)
                    df = df[df["option_type"].isin(["CE", "PE"])].copy()
                    df["prev_oi"] = df["oi"] - df["oich"]
                    df["lots_chg"] = (df["oich"] / max(m["lot"], 1)).round(0)

                    ce = df[df["option_type"] == "CE"].set_index("strike_price")
                    pe = df[df["option_type"] == "PE"].set_index("strike_price")
                    if ce.empty or pe.empty:
                        continue

                    pcr = round(pe["oi"].sum() / ce["oi"].sum(), 2) if ce["oi"].sum() > 0 else 0
                    pe_lots, ce_lots = int(pe["lots_chg"].sum()), int(ce["lots_chg"].sum())
                    atm_s = round(spot / m["step"]) * m["step"]

                    atm_ce_ch = int(ce.loc[atm_s, "oich"]) if atm_s in ce.index else 0
                    atm_pe_ch = int(pe.loc[atm_s, "oich"]) if atm_s in pe.index else 0
                    atm_ce_ltp = round(float(ce.loc[atm_s, "ltp"]), 1) if atm_s in ce.index else 0.0
                    atm_pe_ltp = round(float(pe.loc[atm_s, "ltp"]), 1) if atm_s in pe.index else 0.0

                    trap_ce = ce[(ce["prev_oi"] > ce["prev_oi"].median()) & (ce.index < spot) & (ce["oich"] < 0)]
                    trap_pe = pe[(pe["prev_oi"] > pe["prev_oi"].median()) & (pe.index > spot) & (pe["oich"] < 0)]

                    eod_ce_traps, eod_pe_traps = [], []
                    if eod_latest is not None:
                        s_eod = eod_latest[eod_latest["TckrSymb"] == sym]
                        if not s_eod.empty:
                            s_surg = compute_eod_surge_df(s_eod)
                            eod_ce_traps = s_surg[(s_surg["OptnTp"] == "CE") & (s_surg["Surge_x"] >= 3.0) & (s_surg["StrkPric"] < spot)]["StrkPric"].tolist()
                            eod_pe_traps = s_surg[(s_surg["OptnTp"] == "PE") & (s_surg["Surge_x"] >= 3.0) & (s_surg["StrkPric"] > spot)]["StrkPric"].tolist()

                    conv_score = cand["momo_score"]
                    if not trap_ce.empty or eod_ce_traps:
                        conv_score += 25
                    if not trap_pe.empty or eod_pe_traps:
                        conv_score += 25

                    if (not trap_ce.empty or eod_ce_traps) and pe_lots > ce_lots and cand["pct_chg"] > 0:
                        grade = "🏆 A+ BULL SQUEEZE" if (atm_ce_ch < 0 and atm_pe_ch > 0) else "✅ B BULL SQUEEZE"
                        traps_lbl = [_fmt_strk(x) for x in (eod_ce_traps or trap_ce.index.tolist())[:2]]
                        best = f"Buy {_fmt_strk(atm_s - m['step'])} / {_fmt_strk(atm_s)} CE"
                        focus_ltp = atm_ce_ltp
                        conv_score += 30
                    elif (not trap_pe.empty or eod_pe_traps) and ce_lots > pe_lots and cand["pct_chg"] < 0:
                        grade = "🏆 A+ BEAR SQUEEZE" if (atm_pe_ch < 0 and atm_ce_ch > 0) else "✅ B BEAR SQUEEZE"
                        traps_lbl = [_fmt_strk(x) for x in (eod_pe_traps or trap_pe.index.tolist())[:2]]
                        best = f"Buy {_fmt_strk(atm_s + m['step'])} / {_fmt_strk(atm_s)} PE"
                        focus_ltp = atm_pe_ltp
                        conv_score += 30
                    elif atm_ce_ch > 0 and atm_pe_ch > 0:
                        grade, traps_lbl, best, focus_ltp = "⛔ ATM PINNED", [], "Avoid", round(atm_ce_ltp + atm_pe_ltp, 1)
                        conv_score -= 30
                    else:
                        grade, traps_lbl, best, focus_ltp = "⚖️ Watchlist", [], "—", atm_ce_ltp

                    live_rows.append({
                        "_score": conv_score,
                        "Stock": sym,
                        "% Chg": f"{cand['pct_chg']:+.2f}%",
                        "Morning ORB": cand["orb"],
                        "Live Spot": spot,
                        "PCR": pcr,
                        "Trapped Strikes": str(traps_lbl) if traps_lbl else "None",
                        "Signal Grade": grade,
                        "Actionable Strike": best,
                        "lot_size": m["lot"],
                        "atm_s": _fmt_strk(atm_s),
                        "atm_ce_lots": round(atm_ce_ch / max(m["lot"], 1)),
                        "atm_pe_lots": round(atm_pe_ch / max(m["lot"], 1)),
                        "net_pe_lots": pe_lots,
                        "net_ce_lots": ce_lots,
                        "up_gate": _fmt_strk(atm_s + 2 * m["step"]),
                        "dn_gate": _fmt_strk(atm_s - 2 * m["step"]),
                        "atm_ltp": focus_ltp,
                    })
                except Exception:
                    pass

        if live_rows:
            sorted_rows = sorted(live_rows, key=lambda x: x["_score"], reverse=True)
            st.session_state["fo_top5_details"] = {r["Stock"]: r for r in sorted_rows[:5]}

            summary_cols = ["Stock", "% Chg", "Morning ORB", "Live Spot", "PCR", "Trapped Strikes", "Signal Grade", "Actionable Strike"]
            res_df = pd.DataFrame(sorted_rows)[summary_cols]
            st.session_state["fo_sniper_top5"] = res_df.head(5)
            st.session_state["fo_radar_cache"] = res_df

    if st.session_state["fo_sniper_top5"] is not None and not st.session_state["fo_sniper_top5"].empty:
        st.markdown("#### 🎯 Top 5 Morning Sniper Picks (Highest Conviction Right Now)")
        st.dataframe(st.session_state["fo_sniper_top5"], hide_index=True, use_container_width=True)

    if st.session_state.get("fo_top5_details"):
        st.markdown("#### 🔍 Simultaneous Deep-Dive Breakdown (All Top 5 Sniper Stocks)")
        for rank_i, (s_name, d) in enumerate(st.session_state["fo_top5_details"].items(), start=1):
            hdr = (
                f"#{rank_i} • **{s_name}** (`{d['% Chg']}`) — {d['Signal Grade']} | "
                f"Spot: `{d['Live Spot']}` | Action: **{d['Actionable Strike']}**"
            )
            with st.expander(hdr, expanded=(rank_i == 1)):
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Live Spot / % Chg", f"{d['Live Spot']}", delta=d["% Chg"])
                c2.metric(f"ATM {d.get('atm_s', '')} CE / PE Lots", f"{d.get('atm_ce_lots', 0):+,} / {d.get('atm_pe_lots', 0):+,}")
                c3.metric("Net Inst PE / CE Lots", f"{d.get('net_pe_lots', 0):+,} / {d.get('net_ce_lots', 0):+,}")
                c4.metric("Battleground Gates", f"{d.get('dn_gate', '—')} – {d.get('up_gate', '—')}")

                st.write(
                    f"• **Contract Lot Size:** `{d.get('lot_size', 1)}` | **Morning ORB:** {d['Morning ORB']} | **PCR:** `{d['PCR']}` | **Trapped Strikes:** `{d['Trapped Strikes']}`\n"
                    f"• **Execution Plan:** **{d['Actionable Strike']}** (ATM Option LTP: `₹{d.get('atm_ltp', 0)}`) | "
                    f"Upside Target Gate: **{d.get('up_gate', '—')}** | Downside Target Gate: **{d.get('dn_gate', '—')}**"
                )

    if st.session_state["fo_radar_cache"] is not None and len(st.session_state["fo_radar_cache"]) > 5:
        with st.expander(f"📋 View All {len(st.session_state['fo_radar_cache'])} Scanned Live Movers"):
            st.dataframe(st.session_state["fo_radar_cache"], hide_index=True, use_container_width=True)

# Fetch Live Data for Selected F&O Stock
manual_spot = st.sidebar.number_input("Simulated / Fallback Spot Price", value=float(cfg["spot"]), step=float(step), key="stk_man_spot")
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
    with st.expander("🎯 All-220 F&O Stocks Morning Sniper Radar (Top 5 Picks)", expanded=True):
        render_top_fo_stocks_radar(top_surge_df, stock_meta, all_stocks_master, skip_expired, client_id, token)

# Isolate selected stock's EOD DataFrame for all 3 tabs
eod_master = all_stocks_master[all_stocks_master["TckrSymb"] == idx].copy() if all_stocks_master is not None else None

tab_live, tab_eod, tab_both = st.tabs([
    f"⚡ 1. Live {idx} & Institutional Footprint",
    f"📁 2. EOD Bhavcopy & Writer Pain ({idx})",
    f"🎯 3. Combined Confluence ({idx})",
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

with tab_live:
    if live_chain and not ce_live.empty and not pe_live.empty:
        live_pcr = round(pe_live["oi"].sum() / ce_live["oi"].sum(), 2) if ce_live["oi"].sum() > 0 else 0
        res_wall, sup_wall = ce_live["oi"].idxmax(), pe_live["oi"].idxmax()

        trapped_ce = ce_live[(ce_live["prev_eod_oi"] > ce_live["prev_eod_oi"].median()) & (ce_live.index < live_price) & (ce_live["oich"] < 0)].sort_values(by="oich")
        trapped_pe = pe_live[(pe_live["prev_eod_oi"] > pe_live["prev_eod_oi"].median()) & (pe_live.index > live_price) & (pe_live["oich"] < 0)].sort_values(by="oich")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric(f"Live {idx} Spot", live_price)
        m2.metric("Live Intraday PCR", live_pcr)
        m3.metric("Live Call Wall", f"{_fmt_strk(res_wall)} CE")
        m4.metric("Live Put Wall", f"{_fmt_strk(sup_wall)} PE")

        pe_lots_tot = int((lc_df[lc_df["option_type"] == "PE"]["oich"] / max(lot_size, 1)).sum())
        ce_lots_tot = int((lc_df[lc_df["option_type"] == "CE"]["oich"] / max(lot_size, 1)).sum())

        if not trapped_ce.empty and live_pcr > 0.85 and pe_lots_tot >= ce_lots_tot:
            call_sq = True
            st.success(f"🚀 LIVE CALL SQUEEZE ({idx}): Unwinding at {[_fmt_strk(x) for x in trapped_ce.index.tolist()[:3]]}. Best Strike: **{_fmt_strk(atm)} CE**")
        if not trapped_pe.empty and live_pcr < 0.80 and ce_lots_tot > pe_lots_tot:
            put_sq = True
            st.error(f"🔻 LIVE PUT SQUEEZE ({idx}): Unwinding at {[_fmt_strk(x) for x in trapped_pe.index.tolist()[:3]]}. Best Strike: **{_fmt_strk(atm)} PE**")
        if not call_sq and not put_sq:
            st.info(f"No confirmed live squeeze. Resistance: **{_fmt_strk(res_wall)} CE** | Support: **{_fmt_strk(sup_wall)} PE**")

        # Placeholder for Unified Cross-Module A+ / B / No-Trade Banner + Intraday Signal Log
        unified_grade_slot = st.empty()

        # ==============================================================================
        # ⚡ AUTOMATED 10-SECOND ATM BREAKOUT & DIRECTION ENGINE (STOCK-CALIBRATED)
        # ==============================================================================
        st.divider()
        st.subheader(f"⚡ Automated 10-Second ATM ({_fmt_strk(atm)}) Breakout & Direction Engine")

        if atm in ce_live.index and atm in pe_live.index:
            atm_ce_oich = int(ce_live.loc[atm, "oich"])
            atm_pe_oich = int(pe_live.loc[atm, "oich"])
            atm_ce_ltp = float(ce_live.loc[atm, "ltp"])
            atm_pe_ltp = float(pe_live.loc[atm, "ltp"])
            atm_straddle_ltp = round(atm_ce_ltp + atm_pe_ltp, 2)

            straddle_key = f"stk_prev_straddle_{idx}_{_fmt_strk(atm)}"
            prev_straddle = st.session_state.get(straddle_key, atm_straddle_ltp)
            straddle_diff = round(atm_straddle_ltp - prev_straddle, 2)
            st.session_state[straddle_key] = atm_straddle_ltp

            up_gate = atm + (2 * step)
            dn_gate = atm - (2 * step)
            up_gate_oich = int(ce_live.loc[up_gate, "oich"]) if up_gate in ce_live.index else 0
            dn_gate_oich = int(pe_live.loc[dn_gate, "oich"]) if dn_gate in pe_live.index else 0

            if atm_ce_oich < 0 and atm_pe_oich > 0:
                verdict = "🚀 BULLISH BREAKOUT"
                action = f"Enter **{_fmt_strk(atm - step)} / {_fmt_strk(atm)} CE**; target **{_fmt_strk(up_gate)}–{_fmt_strk(up_gate + 2 * step)}**."
                box_fn = st.success
            elif atm_pe_oich < 0 and atm_ce_oich > 0:
                verdict = "🔻 BEARISH BREAKDOWN"
                action = f"Enter **{_fmt_strk(atm + step)} / {_fmt_strk(atm)} PE**; target **{_fmt_strk(dn_gate)}–{_fmt_strk(dn_gate - 2 * step)}**."
                box_fn = st.error
            elif atm_ce_oich > 0 and atm_pe_oich > 0:
                verdict = "⚖️ STRADDLE PIN (CHOPPY / RANGE-BOUND)"
                action = f"**Do Not Buy Options**; {idx} is pinned around **{_fmt_strk(atm)}**."
                box_fn = st.warning
            else:
                verdict = "⏳ LOW CONVICTION / ROLL-OVER"
                action = "Both sides unwinding — wait for fresh institutional positioning."
                box_fn = st.info

            straddle_note = (
                f"📈 Straddle Expanding (+₹{straddle_diff}) → True Momentum"
                if straddle_diff > 0
                else (f"📉 Straddle Shrinking (₹{straddle_diff}) → Writers Winning Theta" if straddle_diff < 0 else f"⏸️ Straddle Flat (₹{atm_straddle_ltp}) → Baseline Captured")
            )

            up_gate_lots = round(up_gate_oich / max(lot_size, 1))
            dn_gate_lots = round(dn_gate_oich / max(lot_size, 1))

            k1, k2, k3, k4 = st.columns(4)
            k1.metric(f"ATM {_fmt_strk(atm)} CE Lots", f"{round(atm_ce_oich / max(lot_size, 1)):+,}", delta="Trapped" if atm_ce_oich < 0 else "Writing", delta_color="inverse")
            k2.metric(f"ATM {_fmt_strk(atm)} PE Lots", f"{round(atm_pe_oich / max(lot_size, 1)):+,}", delta="Trapped" if atm_pe_oich < 0 else "Writing", delta_color="normal")
            k3.metric("ATM Straddle LTP", f"₹{atm_straddle_ltp}", delta=f"{straddle_diff:+.2f}")
            k4.metric("Active Battleground", f"{_fmt_strk(dn_gate)} – {_fmt_strk(up_gate)}")

            box_fn(
                f"**{verdict}** — {action}\n\n"
                f"• **LTP Rule:** {straddle_note}\n"
                f"• **Gate Check:** **{_fmt_strk(up_gate)} CE Gate:** {up_gate_lots:+,} lots | **{_fmt_strk(dn_gate)} PE Gate:** {dn_gate_lots:+,} lots"
            )

            battle_strikes = [s for s in ce_live.index if (atm - 4 * step) <= s <= (atm + 4 * step)]
            diag_rows = []
            for s in sorted(battle_strikes):
                c_oich = int(ce_live.loc[s, "oich"])
                p_oich = int(pe_live.loc[s, "oich"]) if s in pe_live.index else 0
                c_ltp = float(ce_live.loc[s, "ltp"])
                p_ltp = float(pe_live.loc[s, "ltp"]) if s in pe_live.index else 0.0
                sig = (
                    "🟢 Bullish Support / CE Unwinding" if (p_oich > 0 and c_oich <= 0)
                    else ("🔴 Bearish Resistance / PE Unwinding" if (c_oich > 0 and p_oich <= 0)
                    else ("🟡 Straddle Writing (Pin Zone)" if (c_oich > 0 and p_oich > 0) else "⚪ Dual Unwinding"))
                )
                diag_rows.append({
                    "Strike": _fmt_strk(s),
                    "Zone": "📍 ATM" if s == atm else ("🛡️ Support Side" if s < atm else "🧱 Resistance Side"),
                    "CE LTP": c_ltp,
                    "CE Lots Chg": int(round(c_oich / max(lot_size, 1))),
                    "PE LTP": p_ltp,
                    "PE Lots Chg": int(round(p_oich / max(lot_size, 1))),
                    "Automated Market Signal": sig,
                })
            st.dataframe(pd.DataFrame(diag_rows), hide_index=True, use_container_width=True)

        # ==============================================================================
        # 🏦 LIVE INSTITUTIONAL FOOTPRINT (STOCK-CALIBRATED WALL THRESHOLD)
        # ==============================================================================
        st.divider()
        st.subheader(f"🏦 Live Institutional Footprint ({idx} | Lot Size: {lot_size})")
        inst_df = lc_df.copy()
        inst_df["OI_Lots_Chg"] = (inst_df["oich"] / max(lot_size, 1)).round(0)
        pe_lots = int(inst_df[inst_df["option_type"] == "PE"]["OI_Lots_Chg"].sum())
        ce_lots = int(inst_df[inst_df["option_type"] == "CE"]["OI_Lots_Chg"].sum())

        if pe_lots > ce_lots * 1.25:
            bias = "🟢 INSTITUTIONAL BULLISH (Heavy Put Writing)"
        elif ce_lots > pe_lots * 1.25:
            bias = "🔴 INSTITUTIONAL BEARISH (Heavy Call Writing)"
        else:
            bias = "🟡 NEUTRAL / STRADDLE WRITING"

        i1, i2, i3 = st.columns(3)
        i1.metric("Smart Money Intraday Bias", bias)
        i2.metric("Net Put (PE) Lots Added", f"{pe_lots:+,}")
        i3.metric("Net Call (CE) Lots Added", f"{ce_lots:+,}")

        stk_wall_lots = st.number_input(
            "Institutional Stock Wall Threshold (Lots):",
            min_value=25,
            value=150,
            step=25,
            key=f"stk_wall_lots_{idx}",
        )

        inst_walls = inst_df[inst_df["OI_Lots_Chg"] >= stk_wall_lots].sort_values(by="OI_Lots_Chg", ascending=False)
        inst_unwind = inst_df[inst_df["OI_Lots_Chg"] <= -stk_wall_lots].sort_values(by="OI_Lots_Chg")

        w1, w2 = st.columns(2)
        with w1:
            st.caption(f"🧱 Institutional Writing Walls (+{stk_wall_lots} Lots Added)")
            st.dataframe(
                inst_walls[["strike_price", "option_type", "ltp", "OI_Lots_Chg", "volume"]]
                if not inst_walls.empty
                else pd.DataFrame(),
                hide_index=True,
                use_container_width=True,
            )
        with w2:
            st.caption(f"🏃 Institutional Short Covering (-{stk_wall_lots} Lots Unwound)")
            st.dataframe(
                inst_unwind[["strike_price", "option_type", "ltp", "OI_Lots_Chg", "volume"]]
                if not inst_unwind.empty
                else pd.DataFrame(),
                hide_index=True,
                use_container_width=True,
            )

        # ==============================================================================
        # 🧠 AUTOMATED EOD BLOCKS VS. LIVE MARKET ACTION ENGINE + WALL BREACH SQUEEZE
        # ==============================================================================
        trapped_list = []
        trapped_strikes_map = {}
        breached_ce_walls = []
        breached_pe_walls = []

        if eod_master is not None and not eod_master.empty:
            latest_dt = eod_master["TradDt"].max()
            active_exps = get_active_expiries(eod_master, latest_dt, skip_expired, is_backtest=False)
            if active_exps:
                near_exp = active_exps[0]
                st.divider()
                st.subheader(
                    f"🧠 Automated EOD vs. Live Institutional Action Plan ({idx} | "
                    f"{latest_dt.strftime('%d %b')} EOD → Exp: {near_exp.strftime('%d %b')})"
                )

                f_col1, f_col2 = st.columns(2)
                with f_col1:
                    min_eod_cls = st.number_input(
                        "Min EOD Option Price (₹) — Filters Penny Wings:",
                        min_value=0.0,
                        value=2.0,
                        step=0.5,
                        key=f"stk_min_cls_{idx}",
                    )
                with f_col2:
                    max_spot_dist = st.number_input(
                        "Max Strike Distance from Live Spot (pts):",
                        min_value=float(step),
                        value=float(6 * step),
                        step=float(step),
                        key=f"stk_max_dist_{idx}",
                    )

                df_blk = eod_master[(eod_master["TradDt"] == latest_dt) & (eod_master["XpryDt"] == near_exp)].copy()
                df_blk = compute_eod_surge_df(df_blk)

                pos_blk = df_blk[
                    (df_blk["ChngInOpnIntrst"] > 0)
                    & (df_blk["ClsPric"] >= min_eod_cls)
                    & ((df_blk["StrkPric"] - live_price).abs() <= max_spot_dist)
                ].copy()

                top_blocks = pos_blk[pos_blk["Surge_x"] >= 3.0].sort_values("Surge_x", ascending=False).head(15)

                breaking_pe, defending_pe, defending_ce, breaking_ce, action_rows = [], [], [], [], []
                wall_mem_key = f"stk_watched_walls_{idx}_{near_exp.strftime('%Y%m%d')}"
                if wall_mem_key not in st.session_state:
                    st.session_state[wall_mem_key] = {"CE": {}, "PE": {}}

                for _, r in top_blocks.iterrows():
                    opt = str(r["OptnTp"]).strip()
                    strk = float(r["StrkPric"])
                    strk_lbl = _fmt_strk(strk)
                    surge = float(r["Surge_x"])
                    eod_cls_val = round(float(r["ClsPric"]), 2)

                    live_lots = 0
                    if opt == "CE" and strk in ce_live.index:
                        live_lots = int(round(ce_live.loc[strk, "oich"] / max(lot_size, 1)))
                    elif opt == "PE" and strk in pe_live.index:
                        live_lots = int(round(pe_live.loc[strk, "oich"] / max(lot_size, 1)))

                    crossed = (opt == "PE" and live_price < strk) or (opt == "CE" and live_price > strk)

                    if crossed:
                        trapped_list.append(f"**{strk_lbl} {opt}** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                        trapped_strikes_map[(opt, strk)] = live_lots
                        tag = "🔥 TRAPPED & UNWINDING (Fuel)"
                        meaning = f"{opt} sellers crossed by spot; forced liquidation fueling trend."
                        act = f"Ride {'downside (Buy PE)' if opt == 'PE' else 'upside (Buy CE)'} until unwinding stops."
                    else:
                        if opt == "PE":
                            if live_lots <= -stk_wall_lots:
                                breaking_pe.append(f"**{strk_lbl} PE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                tag = "🔻 BREAKING DOWN (PE)"
                                meaning = "Support floor collapsing before price hits it."
                                act = f"Do NOT buy support at {strk_lbl}; hold Put trades through this strike."
                            elif live_lots >= stk_wall_lots:
                                defending_pe.append(f"**{strk_lbl} PE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                prev_pk = st.session_state[wall_mem_key]["PE"].get(strk, 0)
                                st.session_state[wall_mem_key]["PE"][strk] = max(prev_pk, live_lots)
                                tag = "🛡️ DEFENDING FLOOR (PE)"
                                meaning = "Institutions actively defending this support floor."
                                act = f"Book Put profits just above {strk_lbl}; look for bounce setups."
                            else:
                                tag = "🟡 WATCHING FLOOR (PE)"
                                meaning = "Active EOD wall awaiting live intraday defense."
                                act = f"Monitor {strk_lbl} PE for +{stk_wall_lots} lots defense if spot approaches."
                        else:
                            if live_lots <= -stk_wall_lots:
                                breaking_ce.append(f"**{strk_lbl} CE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                tag = "🔻 BREAKING DOWN (CE)"
                                meaning = "Call writers retreating from overhead resistance."
                                act = f"Exit Put trades immediately; prepare for breakout above {strk_lbl}."
                            elif live_lots >= stk_wall_lots:
                                defending_ce.append(f"**{strk_lbl} CE** ({surge}x EOD | ₹{eod_cls_val} → `{live_lots:+,} lots`)")
                                prev_pk = st.session_state[wall_mem_key]["CE"].get(strk, 0)
                                st.session_state[wall_mem_key]["CE"][strk] = max(prev_pk, live_lots)
                                tag = "🛡️ DEFENDING CEILING (CE)"
                                meaning = "Institutions reinforcing overhead resistance."
                                act = f"Book Call profits before hitting {strk_lbl}."
                            else:
                                tag = "🟡 WATCHING CEILING (CE)"
                                meaning = "Active EOD wall awaiting live intraday defense."
                                act = f"Monitor {strk_lbl} CE for +{stk_wall_lots} lots defense if spot rallies."

                    action_rows.append({
                        "Strike": f"{strk_lbl} {opt}",
                        "EOD Cls": f"₹{eod_cls_val}",
                        "EOD Surge": f"{surge}x",
                        "Live Lots Chg": f"{live_lots:+,}",
                        "Status Tag": tag,
                        "What It Means": meaning,
                        "Exact Live Action": act,
                    })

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
                    st.toast(f"🚨 CALL WALL BREACH SQUEEZE ({idx}): {_fmt_strk(b_strk)} CE failed!", icon="🚨")
                    st.error(
                        f"🚨 **CALL WALL BREACH SQUEEZE ({idx}):** `{_fmt_strk(b_strk)} CE` was an active Step 4 ceiling "
                        f"(**+{pk_lots:,} lots**) and has breached into Step 1 (**{cur_lots:+,} lots**)! "
                        f"Enter **{_fmt_strk(b_strk)} / {_fmt_strk(b_strk + step)} CE** on 10-Sec ATM confirmation."
                    )

                for b_strk, pk_lots, cur_lots in breached_pe_walls:
                    st.toast(f"🚨 PUT FLOOR BREACH SQUEEZE ({idx}): {_fmt_strk(b_strk)} PE failed!", icon="🚨")
                    st.error(
                        f"🚨 **PUT FLOOR BREACH SQUEEZE ({idx}):** `{_fmt_strk(b_strk)} PE` was an active Step 3 floor "
                        f"(**+{pk_lots:,} lots**) and has breached into Step 1 (**{cur_lots:+,} lots**)! "
                        f"Enter **{_fmt_strk(b_strk)} / {_fmt_strk(b_strk - step)} PE** on 10-Sec ATM confirmation."
                    )

                s1, s2 = st.columns(2)
                with s1:
                    st.info(
                        "**Step 1 — Active Trend Fuel (Trapped EOD Blocks):**\n\n"
                        + (", ".join(trapped_list[:5]) if trapped_list else "None crossed yet — waiting for initial breakout.")
                    )
                    st.success(
                        f"**Step 3 — True Support Floors (`+{stk_wall_lots} Lots` Defense):**\n\n"
                        + (", ".join(defending_pe[:4]) if defending_pe else f"No active Put defense (+{stk_wall_lots} lots) detected yet.")
                    )
                with s2:
                    st.error(
                        "**Step 2 — Trap Filter (`BREAKING DOWN` — Do NOT Buy Bounces):**\n\n"
                        + (", ".join(breaking_pe[:4]) if breaking_pe else "No Put walls breaking down prematurely.")
                    )
                    st.warning(
                        f"**Step 4 — Overhead Ceilings (`+{stk_wall_lots} Lots` Defense):**\n\n"
                        + (", ".join(defending_ce[:4]) if defending_ce else f"No active Call ceilings (+{stk_wall_lots} lots) detected.")
                    )

                if action_rows:
                    st.markdown(f"**📋 Live Execution Cheat Sheet ({idx})**")
                    st.dataframe(pd.DataFrame(action_rows), hide_index=True, use_container_width=True)
        # ==============================================================================
        # 🏆 UNIFIED CROSS-MODULE SIGNAL BOX + SIGNAL LOG (TOP OF TAB 1)
        # ==============================================================================
        atm_bull = (atm in ce_live.index and atm in pe_live.index and ce_live.loc[atm, "oich"] < 0 and pe_live.loc[atm, "oich"] > 0)
        atm_bear = (atm in ce_live.index and atm in pe_live.index and pe_live.loc[atm, "oich"] < 0 and ce_live.loc[atm, "oich"] > 0)
        atm_pin  = (atm in ce_live.index and atm in pe_live.index and ce_live.loc[atm, "oich"] > 0 and pe_live.loc[atm, "oich"] > 0)

        inst_bull = pe_lots > ce_lots * 1.25
        inst_bear = ce_lots > pe_lots * 1.25

        eod_bull = bool(breached_ce_walls) or any("**" in x and "CE**" in x for x in trapped_list) or call_sq
        eod_bear = bool(breached_pe_walls) or any("**" in x and "PE**" in x for x in trapped_list) or put_sq

        bull_score = sum([atm_bull, inst_bull, eod_bull])
        bear_score = sum([atm_bear, inst_bear, eod_bear])

        if atm_pin and bull_score < 2 and bear_score < 2:
            sig_state = "PIN"
        elif bull_score == 3:
            sig_state = "A+_BULL"
        elif bear_score == 3:
            sig_state = "A+_BEAR"
        elif bull_score == 2:
            sig_state = "B_BULL"
        elif bear_score == 2:
            sig_state = "B_BEAR"
        else:
            sig_state = "NO_TRADE"

        sig_mem_key = f"stk_unified_sig_{idx}"

        def _find_stock_intraday_trigger_time(t_map):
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
                    candles = hist_resp.get("candles", [])
                    if candles:
                        hdf = pd.DataFrame(candles, columns=["ts", "o", "h", "l", "c", "v"])
                        hdf["dt"] = pd.to_datetime(hdf["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
                        trapped_ce_s = [s for (o, s) in t_map if o == "CE"] or [float(s) for s in trapped_ce.index.tolist()]
                        trapped_pe_s = [s for (o, s) in t_map if o == "PE"] or [float(s) for s in trapped_pe.index.tolist()]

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
                "triggered_at": _find_stock_intraday_trigger_time(trapped_strikes_map),
            }

        trig_time = st.session_state[sig_mem_key]["triggered_at"]
        itm_ce, atm_ce = _fmt_strk(atm - step), _fmt_strk(atm)
        itm_pe, atm_pe = _fmt_strk(atm + step), _fmt_strk(atm)
        atm_ce_ltp = round(float(ce_live.loc[atm, "ltp"]), 1) if atm in ce_live.index else 0.0
        atm_pe_ltp = round(float(pe_live.loc[atm, "ltp"]), 1) if atm in pe_live.index else 0.0

        near_ce_tgt = _fmt_strk(atm + 2 * step)
        near_pe_tgt = _fmt_strk(atm - 2 * step)
        outer_ce_wall = _fmt_strk(res_wall) if res_wall > (atm + 2 * step) else _fmt_strk(atm + 4 * step)
        outer_pe_wall = _fmt_strk(sup_wall) if sup_wall < (atm - 2 * step) else _fmt_strk(atm - 4 * step)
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
                    f"✅ **UNIFIED GRADE: B BULLISH SETUP ({idx}) [2/3 Engines Aligned]** `[Triggered at {trig_time}]` — "
                    f"Bullish momentum active (`ATM:{'✓' if atm_bull else '✗'} | Inst:{'✓' if inst_bull else '✗'} | EOD:{'✓' if eod_bull else '✗'}`). "
                    f"**Focus: Buy {itm_ce} CE / {atm_ce} CE (Half-Size) | Target: {ce_target}.**"
                )
            elif sig_state == "B_BEAR":
                st.info(
                    f"✅ **UNIFIED GRADE: B BEARISH SETUP ({idx}) [2/3 Engines Aligned]** `[Triggered at {trig_time}]` — "
                    f"Bearish momentum active (`ATM:{'✓' if atm_bear else '✗'} | Inst:{'✓' if inst_bear else '✗'} | EOD:{'✓' if eod_bear else '✗'}`). "
                    f"**Focus: Buy {itm_pe} PE / {atm_pe} PE (Half-Size) | Target: {pe_target}.**"
                )
            else:
                st.warning(
                    f"⛔ **UNIFIED GRADE: NO-TRADE ({idx}) [Mixed Signals]** `[Since {trig_time}]` — "
                    f"Engines are not aligned yet (`Bull {bull_score}/3` vs `Bear {bear_score}/3`). Wait for clear direction."
                )

            today_key = pd.Timestamp.now(tz="Asia/Kolkata").strftime("%Y%m%d")
            log_mem_key = f"stk_signal_log_{idx}_{today_key}"
            if log_mem_key not in st.session_state:
                st.session_state[log_mem_key] = []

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
                tgt_wall = f"{ce_target}" if "BULL" in sig_state else f"{pe_target}"
                cur_entry_sig = f"{sig_state}_{atm_ce if 'BULL' in sig_state else atm_pe}"

                last_sig = st.session_state[log_mem_key][-1]["_sig_id"] if st.session_state[log_mem_key] else ""
                if cur_entry_sig != last_sig:
                    st.session_state[log_mem_key].append({
                        "_sig_id": cur_entry_sig,
                        "Triggered Time (IST)": trig_time,
                        "Stock": idx,
                        "Lot Size": lot_size,
                        "Unified Grade": grade_labels[sig_state],
                        "Spot": round(float(live_price), 2),
                        "Action & Trigger LTP": rec_action,
                        "Targets": tgt_wall,
                    })

            if st.session_state[log_mem_key]:
                with st.expander(f"📜 Live Intraday Signal Log ({idx} — {len(st.session_state[log_mem_key])} Alerts Today)", expanded=False):
                    log_df = pd.DataFrame(st.session_state[log_mem_key]).drop(columns=["_sig_id"])
                    st.dataframe(log_df.iloc[::-1], hide_index=True, use_container_width=True)

    if not live_chain:
        st.info("Enter your Fyers App ID and Access Token in the sidebar to view live intraday & institutional analysis for F&O stocks.")

with tab_eod:
    if eod_master is not None and not eod_master.empty:
        render_bhavcopy_section(eod_master, idx, live_price, skip_expired, part_csv)
    else:
        st.info(f"Upload NSE F&O Bhavcopy files above to view EOD positional & writer pain analysis for **{idx}**.")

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
