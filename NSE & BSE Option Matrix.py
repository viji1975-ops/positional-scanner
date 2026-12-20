import datetime as dt
from urllib.parse import urlparse, parse_qs
import pandas as pd
import streamlit as st
from fyers_apiv3 import fyersModel
from matrix_engine import (
    FYERS_OK, first_item, load_bhavcopy, get_fyers_spot_candle,
    fetch_fyers_date, fetch_fyers_5min_candle, build_sqrt_66_table,
    build_excel, build_pine_data_string, build_coupled_pine_string
)

st.set_page_config(page_title="NSE & BSE Option Matrix", layout="wide")
st.title("NSE & BSE Option Matrix & Coupled Plotter")

def calc_fyers_expiry(seg_name, symbol_name, ref_date):
    if seg_name == "F&O Stocks" or symbol_name in ["BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "BANKEX"]:
        return ref_date.strftime("%y%b").upper()
    target_wd = 3 if symbol_name == "SENSEX" else 1
    exp_dt = ref_date + dt.timedelta(days=(target_wd - ref_date.weekday()) % 7)
    if (exp_dt + dt.timedelta(days=7)).month != exp_dt.month:
        return exp_dt.strftime("%y%b").upper()
    m_codes = {1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6", 7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"}
    return f"{exp_dt.strftime('%y')}{m_codes[exp_dt.month]}{exp_dt.strftime('%d')}"

st.sidebar.header("1. Date, Instrument & Strike")
s_date = st.sidebar.date_input("Select Trading Date", value=dt.date(2026, 12, 11))
d_str = s_date.strftime("%d-%b-%y")
exch = st.sidebar.selectbox("Exchange", ["NSE", "BSE"])
seg = st.sidebar.radio("Segment", ["Indices", "F&O Stocks"], horizontal=True)

if seg == "Indices":
    idx_opts = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"] if exch == "NSE" else ["SENSEX", "BANKEX"]
    sym = st.sidebar.selectbox("Select Index", idx_opts)
else:
    top_stocks = ["MARUTI", "DIXON", "ULTRACEMCO", "RELIANCE", "HDFCBANK", "Other (Type Manually)"]
    pick_s = st.sidebar.selectbox("Select F&O Stock", top_stocks)
    sym = st.sidebar.text_input("Enter Stock Symbol", value="ICICIBANK").upper().strip() if pick_s == "Other (Type Manually)" else pick_s

cid_active = st.session_state.get("saved_cid", "D2B1MP5NVR-100")
tok_active = st.session_state.get("fyers_tok", "")
sc_prev = get_fyers_spot_candle(cid_active, tok_active, exch, sym, s_date)
if sc_prev:
    st.sidebar.info(f"**{sym} Close ({d_str}):** `{sc_prev['Close']:,.2f}`")

base = int(st.sidebar.number_input("Base Strike (Manual)", value=25700, step=5))
step = int(st.sidebar.number_input("Strike Distance (Step)", value=100, step=5))

st.sidebar.divider()
mode = st.sidebar.radio("2. Data Feed", ["Fyers API v3 (Auto by Date)", "EOD Bhavcopy CSV / ZIP"])
spot, opt_df, exp_sel, cid, tok = None, None, "", cid_active, tok_active
if mode == "Fyers API v3 (Auto by Date)":
    cid = st.sidebar.text_input("Fyers App ID (Client ID)", value=cid_active)
    st.session_state["saved_cid"] = cid
    with st.sidebar.expander("Generate Today's Fyers Access Token", expanded=not bool(tok_active)):
        sec_key = st.text_input("Fyers Secret ID", type="password")
        redir_uri = st.text_input("Redirect URI", value="https://127.0.0.1")
        if FYERS_OK and cid and sec_key:
            sess = fyersModel.SessionModel(client_id=cid, secret_key=sec_key, redirect_uri=redir_uri, response_type="code", grant_type="authorization_code")
            st.markdown(f"1. [Click here to Login to Fyers]({sess.generate_authcode()})")
        redir_url = st.text_input("2. Paste full redirected URL here:")
        if st.button("Generate Access Token"):
            try:
                auth_code = first_item(parse_qs(urlparse(redir_url.strip()).query).get("auth_code"), "")
                if not auth_code:
                    st.error("auth_code not found in pasted URL.")
                else:
                    sess = fyersModel.SessionModel(client_id=cid, secret_key=sec_key, redirect_uri=redir_uri, response_type="code", grant_type="authorization_code")
                    sess.set_token(auth_code)
                    resp = sess.generate_token()
                    if "access_token" in resp:
                        st.session_state["fyers_tok"] = resp["access_token"]
                        st.success("Token applied!")
                        st.rerun()
                    else:
                        st.error(f"Token Error: {resp}")
            except Exception as ex:
                st.error(str(ex))
    tok = st.sidebar.text_input("Active Fyers Access Token", value=st.session_state.get("fyers_tok", ""), type="password")
    if tok:
        st.session_state["fyers_tok"] = tok
    exp_sel = st.sidebar.text_input("Fyers Expiry Code (e.g. 26D15 / 26DEC)", value=calc_fyers_expiry(seg, sym, s_date), key=f"exp_{seg}_{sym}_{s_date}").upper().strip()
    if st.sidebar.button("Load Data for Selected Date", type="primary"):
        if not cid or not tok:
            st.error("Generate or paste Fyers Access Token first.")
        else:
            try:
                spot, opt_df = fetch_fyers_date(cid, tok, exch, sym, exp_sel, s_date, base, step)
                st.session_state["mdata"] = (spot, opt_df, sym, exp_sel, d_str)
            except Exception as e:
                st.error(str(e))
    if "mdata" in st.session_state:
        spot, opt_df, sym, exp_sel, d_str = st.session_state["mdata"]
else:
    bf = st.sidebar.file_uploader("Upload NSE / BSE UDiFF Bhavcopy (.csv / .zip)", type=["csv", "zip"])
    if bf is not None:
        rdf = load_bhavcopy(bf)
        asyms = sorted(rdf["Symbol"].dropna().unique().tolist())
        if sym not in asyms and asyms:
            sym = st.sidebar.selectbox("Symbols in File", asyms)
        sdf = rdf[rdf["Symbol"] == sym].copy()
        exp_sel = st.sidebar.selectbox("Select Expiry", sorted(sdf["Expiry"].dropna().unique().tolist()))
        uc = float(first_item(sdf["UnderlyingClose"], base)) if "UnderlyingClose" in sdf.columns else float(base)
        c1, c2 = st.sidebar.columns(2)
        spot = {"Open": c1.number_input("Spot Open", value=uc), "High": c2.number_input("Spot High", value=uc), "Low": c1.number_input("Spot Low", value=uc), "Close": c2.number_input("Spot Close", value=uc)}
        opt_df = sdf

if spot is not None and opt_df is not None and not opt_df.empty:
    o, h, l, c = spot["Open"], spot["High"], spot["Low"], spot["Close"]
    edf = opt_df[opt_df["Expiry"] == exp_sel].copy()
    ce_df = edf[(edf["OptionType"] == "CE") & (edf["Strike"].isin([base - 2*step, base - step, base]))].sort_values("Strike")
    pe_df = edf[(edf["OptionType"] == "PE") & (edf["Strike"].isin([base, base + step, base + 2*step]))].sort_values("Strike")

    tab1, tab2, tab3 = st.tabs([
        "1. EOD Option Matrix & 66.66 Levels",
        "2. Multi-Strike Coupled Option Plotter",
        "3. Manual Strike Selector"
    ])

    with tab1:
        st.subheader(f"{sym} | DATE: {d_str} | BASE STRIKE: {base} (Step: {step})")
        st.dataframe(pd.DataFrame([{"Date": d_str, "Open": o, "High": h, "Low": l, "Close": c, "Base Strike": base, "Step": step}]), use_container_width=True, hide_index=True)
        dcols = [col for col in ["Expiry", "OptionType", "Strike", "Open", "High", "Low", "Close", "PrevClose", "LTP", "Change", "PctChange", "Volume", "Value"] if col in ce_df.columns]
        st.markdown("#### Call Option Chain")
        st.dataframe(ce_df[dcols], use_container_width=True, hide_index=True)
        st.markdown("#### Put Option Chain")
        st.dataframe(pe_df[dcols], use_container_width=True, hide_index=True)
        if ce_df[ce_df["Strike"] == base].empty or pe_df[pe_df["Strike"] == base].empty:
            st.warning(f"Base Strike {base} not found for expiry {exp_sel}.")
        else:
            ace = first_item(ce_df[ce_df["Strike"] == base].to_dict("records"))
            ape = first_item(pe_df[pe_df["Strike"] == base].to_dict("records"))
            st.divider()
            c1, c2, c3 = st.columns([1.0, 1.85, 1.35])
            with c1:
                st.markdown(f"**{base} CE & PE H/L Midpoints**")
                st.dataframe(pd.DataFrame({"Metric": ["HIGH", "LOW", "SUM", "MID"], f"{base} CE": [ace["High"], ace["Low"], round(ace["High"]+ace["Low"], 2), round((ace["High"]+ace["Low"])/2, 3)], f"{base} PE": [ape["High"], ape["Low"], round(ape["High"]+ape["Low"], 2), round((ape["High"]+ape["Low"])/2, 3)]}), use_container_width=True, hide_index=True)
            with c2:
                st.markdown("**Straddle Close & BEP**")
                cc, pc = ace["Close"], ape["Close"]
                ss = round(cc + pc, 2)
                st.dataframe(pd.DataFrame([{"Type": "Straddle Sum", "CE": cc, "PE": pc, "Sum": ss, "Mid": round(ss/2, 3)}, {"Type": "Close Range", "CE": round(base+cc, 2), "PE": round(base-pc, 2), "Sum": round(2*base+cc-pc, 2), "Mid": round(base+(cc-pc)/2, 2)}, {"Type": "Straddle BEP", "CE": round(base+ss, 2), "PE": round(base-ss, 2), "Sum": 2*base, "Mid": float(base)}]), use_container_width=True, hide_index=True)
            with c3:
                st.markdown("**Spot OHLC Midpoints**")
                st.dataframe(pd.DataFrame({"Row": ["Val 1", "Val 2", "Sum", "Mid"], "OH": [o, h, round(o+h, 2), round((o+h)/2, 2)], "OL": [o, l, round(o+l, 2), round((o+l)/2, 2)], "OC": [o, c, round(o+c, 2), round((o+c)/2, 2)], "HL": [h, l, round(h+l, 2), round((h+l)/2, 2)]}), use_container_width=True, hide_index=True)
            c5_spot, c5_ce, c5_pe = None, None, None
            if mode == "Fyers API v3 (Auto by Date)" and cid and tok:
                st.divider()
                st.subheader("5-Minute Candle Square-Root (66.66) Levels")
                s_map = {"NIFTY": "NSE:NIFTY50-INDEX", "BANKNIFTY": "NSE:NIFTYBANK-INDEX", "FINNIFTY": "NSE:FINNIFTY-INDEX", "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX"}
                spot_tkr = "BSE:SENSEX-INDEX" if (exch == "BSE" or sym == "SENSEX") else s_map.get(sym, f"NSE:{sym}-EQ")
                pfx = "BSE" if (exch == "BSE" or sym == "SENSEX") else "NSE"
                c5_spot = fetch_fyers_5min_candle(cid, tok, spot_tkr, s_date, ["15:25"])
                c5_ce = fetch_fyers_5min_candle(cid, tok, f"{pfx}:{sym}{exp_sel}{base}CE", s_date, ["15:40", "15:25"])
                c5_pe = fetch_fyers_5min_candle(cid, tok, f"{pfx}:{sym}{exp_sel}{base}PE", s_date, ["15:40", "15:25"])
                m1, m2, m3 = st.columns(3)
            with m1:
                st.markdown(f"**{sym} Spot ({c5_spot['Time'] if c5_spot else '15:25'} 5-Min)**")
                if c5_spot:
                    st.dataframe(build_sqrt_66_table(c5_spot), use_container_width=True, hide_index=True)
                else:
                    st.warning("15:25 5-min Spot candle not found.")
            with m2:
                st.markdown(f"**{base} CE ({c5_ce['Time'] if c5_ce else '15:40'} 5-Min)**")
                if c5_ce:
                    st.dataframe(build_sqrt_66_table(c5_ce), use_container_width=True, hide_index=True)
                else:
                    st.warning("15:40 / 15:25 5-min CE candle not found.")
            with m3:
                st.markdown(f"**{base} PE ({c5_pe['Time'] if c5_pe else '15:40'} 5-Min)**")
                if c5_pe:
                    st.dataframe(build_sqrt_66_table(c5_pe), use_container_width=True, hide_index=True)
                else:
                    st.warning("15:40 / 15:25 5-min PE candle not found.")
            st.divider()
            st.subheader("TradingView Multi-Chart Pine Script Export (Spot + CE + PE)")
            st.code(build_pine_data_string(sym, base, ce_df, pe_df, c5_spot, c5_ce, c5_pe), language="text")
            st.download_button("Download Formatted Excel (.xlsx)", data=build_excel(sym, d_str, spot, ce_df, pe_df, base, c5_spot, c5_ce, c5_pe), file_name=f"{sym}_{base}_{d_str}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")

    with tab2:
        st.subheader(f"{sym} Multi-Strike Coupled Levels (Base: {base}, Step: {step})")
        if ce_df[ce_df["Strike"] == base].empty or pe_df[pe_df["Strike"] == base].empty:
            st.warning(f"Base Strike {base} not found for expiry {exp_sel}.")
        else:
            ace = first_item(ce_df[ce_df["Strike"] == base].to_dict("records"))
            ape = first_item(pe_df[pe_df["Strike"] == base].to_dict("records"))
            pe_3 = pe_df.sort_values("Strike", ascending=True).to_dict("records")
            ce_3 = ce_df.sort_values("Strike", ascending=False).to_dict("records")

            col_a, col_b = st.columns(2)
            with col_a:
                st.markdown(f"#### For `{base} CE` Chart (Base CE + 3 Coupled PE Strikes)")
                ce_view = [{"Leg": f"Base {base} CE", "Close": ace["Close"], "High": ace["High"], "Low": ace["Low"]}]
                for idx_p, pr in enumerate(pe_3, 1):
                    ce_view.append({"Leg": f"Coupled PE {idx_p} ({int(pr['Strike'])} PE)", "Close": pr["Close"], "High": pr["High"], "Low": pr["Low"]})
                st.dataframe(pd.DataFrame(ce_view), use_container_width=True, hide_index=True)

            with col_b:
                st.markdown(f"#### For `{base} PE` Chart (Base PE + 3 Coupled CE Strikes)")
                pe_view = [{"Leg": f"Base {base} PE", "Close": ape["Close"], "High": ape["High"], "Low": ape["Low"]}]
                for idx_c, cr in enumerate(ce_3, 1):
                    pe_view.append({"Leg": f"Coupled CE {idx_c} ({int(cr['Strike'])} CE)", "Close": cr["Close"], "High": cr["High"], "Low": cr["Low"]})
                st.dataframe(pd.DataFrame(pe_view), use_container_width=True, hide_index=True)

            st.divider()
            st.subheader("TradingView Coupled Multi-Strike Data String (09:15 - 15:40)")
            st.caption("Copy this string and paste it into the 'Coupled Multi-Strike Plotter' indicator on TradingView:")
            st.code(build_coupled_pine_string(sym, base, ce_df, pe_df), language="text")

    with tab3:
        import math
        st.subheader(f"MANUAL STRIKE SELECTOR | DATE: {d_str}")

        all_instruments = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX", "BANKEX"]
        if sym not in all_instruments:
            all_instruments.insert(0, sym)

        t3_c1, t3_c2, t3_c3, t3_c4 = st.columns([1.1, 1.0, 1.0, 1.4])
        with t3_c1:
            t3_sym = st.selectbox("Select Index / Instrument", all_instruments, index=all_instruments.index(sym), key="t3_sym_sel")

        default_t3_strike = int(sc_prev["Close"] // 100 * 100) if (t3_sym == sym and sc_prev) else (base if t3_sym == sym else 25700)
        t3_step = 100 if t3_sym in ["BANKNIFTY", "SENSEX", "BANKEX"] else 50

        with t3_c2:
            ce_strike_sel = int(st.number_input("Enter CE Strike", value=default_t3_strike, step=t3_step, key=f"t3_ce_{t3_sym}"))
        with t3_c3:
            pe_strike_sel = int(st.number_input("Enter PE Strike", value=default_t3_strike, step=t3_step, key=f"t3_pe_{t3_sym}"))
        with t3_c4:
            close_round_mode = st.radio(
                "Round Both CE & PE Close",
                ["Next Higher", "Next Lower"],
                horizontal=True,
                key="t3_close_round_mode"
            )

        t3_exch = "BSE" if t3_sym in ["SENSEX", "BANKEX"] else "NSE"
        t3_exp = exp_sel if t3_sym == sym else calc_fyers_expiry("Indices", t3_sym, s_date)

        t3_edf = edf.copy() if t3_sym == sym else pd.DataFrame()
        ce_row_df = t3_edf[(t3_edf["OptionType"] == "CE") & (t3_edf["Strike"] == ce_strike_sel)] if not t3_edf.empty else pd.DataFrame()
        pe_row_df = t3_edf[(t3_edf["OptionType"] == "PE") & (t3_edf["Strike"] == pe_strike_sel)] if not t3_edf.empty else pd.DataFrame()

        if mode == "Fyers API v3 (Auto by Date)" and cid and tok:
            if ce_row_df.empty:
                try:
                    _, df_ce_fetch = fetch_fyers_date(cid, tok, t3_exch, t3_sym, t3_exp, s_date, ce_strike_sel, t3_step)
                    ce_row_df = df_ce_fetch[(df_ce_fetch["OptionType"] == "CE") & (df_ce_fetch["Strike"] == ce_strike_sel)]
                except Exception as ex:
                    st.error(f"Error fetching {ce_strike_sel} CE: {ex}")
            if pe_row_df.empty:
                try:
                    _, df_pe_fetch = fetch_fyers_date(cid, tok, t3_exch, t3_sym, t3_exp, s_date, pe_strike_sel, t3_step)
                    pe_row_df = df_pe_fetch[(df_pe_fetch["OptionType"] == "PE") & (df_pe_fetch["Strike"] == pe_strike_sel)]
                except Exception as ex:
                    st.error(f"Error fetching {pe_strike_sel} PE: {ex}")

        if ce_row_df.empty or pe_row_df.empty:
            st.warning(f"No data found for {t3_sym} {ce_strike_sel} CE / {pe_strike_sel} PE on {d_str} (Expiry: {t3_exp}).")
        else:
            r_ce = first_item(ce_row_df.to_dict("records"))
            r_pe = first_item(pe_row_df.to_dict("records"))

            raw_ce_c = float(r_ce["Close"])
            raw_pe_c = float(r_pe["Close"])

            def apply_close_round(v):
                return int(math.ceil(v)) if close_round_mode == "Next Higher" else int(math.floor(v))

            # Editable boxes pre-filled with rounded CE Close and PE Close
            rc1, rc2 = st.columns(2)
            with rc1:
                ce_c = int(st.number_input(
                    f"Rounded {ce_strike_sel} CE Close (Raw: {raw_ce_c})",
                    value=apply_close_round(raw_ce_c),
                    step=1,
                    key=f"rnd_ce_{t3_sym}_{ce_strike_sel}_{close_round_mode}"
                ))
            with rc2:
                pe_c = int(st.number_input(
                    f"Rounded {pe_strike_sel} PE Close (Raw: {raw_pe_c})",
                    value=apply_close_round(raw_pe_c),
                    step=1,
                    key=f"rnd_pe_{t3_sym}_{pe_strike_sel}_{close_round_mode}"
                ))

            # Option Chain Table showing exact raw prices alongside applied Close
            excel_rows = []
            for r_item, applied_close in [(r_ce, ce_c), (r_pe, pe_c)]:
                excel_rows.append({
                    "Expiry Date": r_item.get("Expiry", t3_exp),
                    "Option Type": r_item.get("OptionType", ""),
                    "Strike Price": int(r_item.get("Strike", 0)),
                    "OPEN": r_item.get("Open", 0.0),
                    "HIGH": r_item.get("High", 0.0),
                    "LOW": r_item.get("Low", 0.0),
                    "RAW CLOSE": r_item.get("Close", 0.0),
                    "ROUNDED CLOSE": applied_close,
                    "PREV. CLOSE": r_item.get("PrevClose", 0.0),
                    "LTP": r_item.get("LTP", r_item.get("Close", 0.0)),
                    "CHANGE": r_item.get("Change", 0.0),
                    "%CHANGE": r_item.get("PctChange", 0.0),
                    "VOLUME": r_item.get("Volume", 0),
                    "VALUE": r_item.get("Value", 0.0),
                })
            st.dataframe(pd.DataFrame(excel_rows), use_container_width=True, hide_index=True)

            # Core Calculations driven by both Rounded Close values
            ce_pe_sum = ce_c + pe_c
            ce_pe_mid = round(ce_pe_sum / 2.0, 2)
            diff_val = ce_c - pe_c
            synth_atm = ce_strike_sel + diff_val

            auto_round_1 = int(math.ceil(ce_pe_mid / 50.0) * 50)
            auto_round_2 = int(math.ceil(ce_pe_sum / 50.0) * 50)

            def render_excel_block(sec_num, auto_green_val, note_text):
                st.divider()
                col_title, col_edit = st.columns([2.2, 1.0])
                with col_title:
                    st.markdown(f"### Section {sec_num} — `{note_text}`")
                with col_edit:
                    green_val = st.number_input(
                        f"Green Round-Off Value ({sec_num})",
                        value=auto_green_val,
                        step=50,
                        key=f"green_val_{sec_num}_{t3_sym}_{ce_strike_sel}_{pe_strike_sel}_{ce_c}_{pe_c}"
                    )

                ce_adj = green_val + diff_val
                pe_adj = green_val - diff_val
                lower_band = ce_strike_sel - green_val
                upper_band = pe_strike_sel + green_val
                band_width = upper_band - lower_band

                html_block = f"""
                <style>
                .xl-grid {{ width: 100%; border-collapse: collapse; font-family: sans-serif; font-size: 14px; text-align: center; color: #f1f5f9; }}
                .xl-grid td {{ border: 1px solid #334155; padding: 7px 10px; }}
                .xl-label {{ text-align: left; font-weight: 600; color: #cbd5e1; }}
                .xl-green {{ background-color: #00b050; color: #000000; font-weight: 700; }}
                .xl-blue {{ background-color: #00b0f0; color: #000000; font-weight: 700; }}
                .xl-grey {{ background-color: #d9d9d9; color: #000000; font-weight: 600; }}
                .xl-white {{ background-color: #ffffff; color: #000000; font-weight: 600; }}
                </style>
                <table class="xl-grid">
                  <tr>
                    <td style="width:6%; font-weight:700;">{sec_num}</td>
                    <td class="xl-label" style="width:16%;">CE</td>
                    <td style="width:10%;">{ce_strike_sel}</td>
                    <td style="width:10%;">{ce_c}</td>
                    <td style="width:10%;">{ce_c}</td>
                    <td style="width:10%;">{ce_strike_sel}</td>
                    <td style="width:4%;"></td>
                    <td colspan="3" style="font-size:13px; color:#94a3b8;">common ATM taken as {green_val}</td>
                  </tr>
                  <tr>
                    <td></td>
                    <td class="xl-label">PE</td>
                    <td>{pe_strike_sel}</td>
                    <td>{pe_c}</td>
                    <td>{pe_c}</td>
                    <td>{synth_atm}</td>
                    <td></td>
                    <td class="xl-white" style="width:11%;">CE</td>
                    <td class="xl-blue" style="width:11%;">{synth_atm}</td>
                    <td class="xl-white" style="width:11%;">PE</td>
                  </tr>
                  <tr>
                    <td></td>
                    <td class="xl-label">{"TOTAL OF CE+PE" if sec_num == "II" else ""}</td>
                    <td></td>
                    <td>{ce_pe_sum}</td>
                    <td>{diff_val}</td>
                    <td></td>
                    <td></td>
                    <td class="xl-grey">{ce_adj}</td>
                    <td class="xl-white">{ce_strike_sel}</td>
                    <td class="xl-grey">{pe_adj}</td>
                  </tr>
                  <tr>
                    <td></td>
                    <td class="xl-label">{"MID ((CE+PE)/2)" if sec_num == "I" else ""}</td>
                    <td></td>
                    <td>{ce_pe_mid}</td>
                    <td></td>
                    <td></td>
                    <td></td>
                    <td class="xl-blue">{lower_band}</td>
                    <td class="xl-grey">{band_width}</td>
                    <td class="xl-blue">{upper_band}</td>
                  </tr>
                  <tr>
                    <td></td>
                    <td></td>
                    <td style="font-weight:600;">round off</td>
                    <td class="xl-green">{green_val}</td>
                    <td></td>
                    <td></td>
                    <td></td>
                    <td></td>
                    <td></td>
                    <td></td>
                  </tr>
                </table>
                """
                st.markdown(html_block, unsafe_allow_html=True)

            render_excel_block("I", auto_round_1, f"Mid = {ce_pe_mid} → Round Off = {auto_round_1}")
            render_excel_block("II", auto_round_2, f"Total = {ce_pe_sum} → Round Off = {auto_round_2}")
else:
    st.info("Select Date, Index/Stock, and Base Strike in the sidebar to load data.")
