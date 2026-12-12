import datetime as dt
from urllib.parse import urlparse, parse_qs
import pandas as pd
import streamlit as st
from fyers_apiv3 import fyersModel
from matrix_engine import FYERS_OK, first_item, fetch_spot_ohlc_auto, load_bhavcopy, fetch_fyers_date, build_excel

st.set_page_config(page_title="NSE & BSE Option Matrix", layout="wide")
st.title("NSE & BSE EOD Option Matrix")

def get_fyers_spot_close(cid, tok, exch, sym, t_date):
    """Fetches Spot Close for the selected symbol and date to preview right below the selector."""
    if not FYERS_OK or not cid or not tok:
        return None
    try:
        fyers = fyersModel.FyersModel(client_id=cid, token=tok, is_async=False, log_path="")
        s_map = {
            "NIFTY": "NSE:NIFTY50-INDEX",
            "BANKNIFTY": "NSE:NIFTYBANK-INDEX",
            "FINNIFTY": "NSE:FINNIFTY-INDEX",
            "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX",
        }
        spot_tkr = "BSE:SENSEX-INDEX" if (exch == "BSE" or sym == "SENSEX") else s_map.get(sym, f"NSE:{sym}-EQ")
        d_to = t_date.strftime("%Y-%m-%d")
        d_from = (t_date - dt.timedelta(days=7)).strftime("%Y-%m-%d")
        r = fyers.history(data={
            "symbol": spot_tkr, "resolution": "D", "date_format": "1",
            "range_from": d_from, "range_to": d_to, "cont_flag": "1"
        })
        if r.get("s") == "ok" and r.get("candles"):
            cs = r["candles"]
            chosen = cs[-1]
            for row in cs:
                if dt.datetime.fromtimestamp(row[0], tz=dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d") == d_to:
                    chosen = row
                    break
            return round(float(chosen[4]), 2)
    except Exception:
        return None
    return None

def default_expiry_code(seg, sym, t_date):
    """Returns monthly YYMMM (e.g., 26DEC) for F&O stocks / monthly indices, and weekly code for NIFTY/SENSEX."""
    yy_mmm = t_date.strftime("%y%b").upper()
    if seg == "F&O Stocks" or sym in ["BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "BANKEX"]:
        return yy_mmm
    if sym == "SENSEX":
        return "26D17"
    return "26D15"

st.sidebar.header("1. Date, Instrument & Strike")
s_date = st.sidebar.date_input("Select Trading Date", value=dt.date(2026, 12, 11))
d_str = s_date.strftime("%d-%b-%y")
exch = st.sidebar.selectbox("Exchange", ["NSE", "BSE"])
seg = st.sidebar.radio("Segment", ["Indices", "F&O Stocks"], horizontal=True)

if seg == "Indices":
    idx_list = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"] if exch == "NSE" else ["SENSEX", "BANKEX"]
    sym = st.sidebar.selectbox("Select Index", idx_list)
else:
    sym = st.sidebar.text_input("F&O Stock Symbol (e.g., RELIANCE, HDFCBANK)", value="RELIANCE").upper().strip()

# Show Closing Price immediately below the selected scrip when Fyers token is active
active_cid = st.session_state.get("saved_cid", "D2B1MP5NVR-100")
active_tok = st.session_state.get("fyers_tok", "")
preview_close = get_fyers_spot_close(active_cid, active_tok, exch, sym, s_date)
if preview_close is not None:
    st.sidebar.info(f"**{sym} Close ({d_str}):** `{preview_close:,.2f}`")
else:
    st.sidebar.caption("Tip: Generate Fyers token below to auto-preview Closing Price here.")

base = int(st.sidebar.number_input("Base Strike (Manual)", value=25900, step=5))
step = int(st.sidebar.number_input("Strike Distance (Step)", value=100 if seg == "Indices" else 20, step=5))

st.sidebar.divider()
mode = st.sidebar.radio("2. Data Feed", ["Fyers API v3 (Auto by Date)", "EOD Bhavcopy CSV / ZIP"])
spot, opt_df, exp_sel = None, None, ""

if mode == "Fyers API v3 (Auto by Date)":
    cid = st.sidebar.text_input("Fyers App ID (Client ID)", value=active_cid)
    st.session_state["saved_cid"] = cid
    with st.sidebar.expander("Generate Today's Fyers Access Token", expanded=not bool(active_tok)):
        sec_key = st.text_input("Fyers Secret ID", type="password")
        redir_uri = st.text_input("Redirect URI", value="https://127.0.0.1")
        if FYERS_OK and cid and sec_key:
            sess = fyersModel.SessionModel(
                client_id=cid, secret_key=sec_key, redirect_uri=redir_uri,
                response_type="code", grant_type="authorization_code"
            )
            st.markdown(f"1. [Click here to Login to Fyers]({sess.generate_authcode()})")
        redir_url = st.text_input("2. Paste full redirected URL here:")
        if st.button("Generate Access Token"):
            try:
                auth_code = first_item(parse_qs(urlparse(redir_url.strip()).query).get("auth_code"), "")
                if not auth_code:
                    st.error("auth_code not found in pasted URL.")
                else:
                    sess = fyersModel.SessionModel(
                        client_id=cid, secret_key=sec_key, redirect_uri=redir_uri,
                        response_type="code", grant_type="authorization_code"
                    )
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

    auto_exp = default_expiry_code(seg, sym, s_date)
    exp_label = "Fyers Monthly Expiry (e.g. 26DEC)" if (seg == "F&O Stocks" or sym in ["BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"]) else "Fyers Expiry Code (e.g. 26D15 / 26DEC)"
    exp_sel = st.sidebar.text_input(exp_label, value=auto_exp, key=f"exp_{seg}_{sym}_{s_date}").upper().strip()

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
        auto_spot = fetch_spot_ohlc_auto(exch, sym, s_date, uc)
        c1, c2 = st.sidebar.columns(2)
        spot = {
            "Open": c1.number_input("Spot Open", value=float(auto_spot["Open"]), format="%.2f"),
            "High": c2.number_input("Spot High", value=float(auto_spot["High"]), format="%.2f"),
            "Low": c1.number_input("Spot Low", value=float(auto_spot["Low"]), format="%.2f"),
            "Close": c2.number_input("Spot Close", value=float(uc if uc > 0 else auto_spot["Close"]), format="%.2f"),
        }
        opt_df = sdf

if spot is not None and opt_df is not None and not opt_df.empty:
    o, h, l, c = spot["Open"], spot["High"], spot["Low"], spot["Close"]
    st.subheader(f"{sym} | DATE: {d_str} | BASE STRIKE: {base} (Step: {step})")
    st.dataframe(pd.DataFrame([{"Date": d_str, "Open": o, "High": h, "Low": l, "Close": c, "Base Strike": base, "Step": step}]), use_container_width=True, hide_index=True)
    edf = opt_df[opt_df["Expiry"] == exp_sel].copy()
    ce_df = edf[(edf["OptionType"] == "CE") & (edf["Strike"].isin([base - 2*step, base - step, base]))].sort_values("Strike")
    pe_df = edf[(edf["OptionType"] == "PE") & (edf["Strike"].isin([base, base + step, base + 2*step]))].sort_values("Strike")
    dcols = [col for col in ["Expiry", "OptionType", "Strike", "Open", "High", "Low", "Close", "PrevClose", "LTP", "Change", "PctChange", "Volume", "Value"] if col in ce_df.columns]
    st.markdown("#### Call Option Chain")
    st.dataframe(ce_df[dcols], use_container_width=True, hide_index=True)
    st.markdown("#### Put Option Chain")
    st.dataframe(pe_df[dcols], use_container_width=True, hide_index=True)
    if ce_df[ce_df["Strike"] == base].empty or pe_df[pe_df["Strike"] == base].empty:
        st.warning(f"Base Strike {base} not found for expiry {exp_sel}.")
    else:
        ace, ape = first_item(ce_df[ce_df["Strike"] == base].to_dict("records")), first_item(pe_df[pe_df["Strike"] == base].to_dict("records"))
        st.divider()
        c1, c2, c3 = st.columns([1.0, 1.85, 1.35])
        with c1:
            st.markdown(f"**{base} CE & PE H/L Midpoints**")
            st.dataframe(pd.DataFrame({"Metric": ["HIGH", "LOW", "SUM", "MID"], f"{base} CE": [ace["High"], ace["Low"], round(ace["High"]+ace["Low"], 2), round((ace["High"]+ace["Low"])/2, 3)], f"{base} PE": [ape["High"], ape["Low"], round(ape["High"]+ape["Low"], 2), round((ape["High"]+ape["Low"])/2, 3)]}), use_container_width=True, hide_index=True)
        with c2:
            st.markdown("**Straddle Close & BEP**")
            cc, pc = ace["Close"], ape["Close"]
            ss = round(cc + pc, 2)
