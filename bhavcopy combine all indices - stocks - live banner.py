import zipfile
import streamlit as st
import pandas as pd
import numpy as np

st.set_page_config(page_title="NSE & BSE Bhavcopy Scanner", layout="wide")
st.title("📈 NSE + BSE Multi-Day Bhavcopy & Multi-Strike Options Scanner")

with st.sidebar:
    st.header("🔌 Fyers Broker Settings")
    fy_client_id = st.text_input("Fyers App ID (Client ID)", value="D2B1MP5NVR-100", key="sb_fy_cid")

    with st.expander("🔑 Generate Today's Fyers Access Token", expanded=True):
        fy_secret = st.text_input("Fyers Secret ID", type="password", key="sb_fy_sec")
        fy_redirect = st.text_input("Redirect URI", value="https://127.0.0.1", key="sb_fy_red")

        if fy_client_id and fy_secret and fy_redirect:
            try:
                from fyers_apiv3 import fyersModel
                from urllib.parse import urlparse, parse_qs

                session_fy = fyersModel.SessionModel(
                    client_id=fy_client_id.strip(),
                    secret_key=fy_secret.strip(),
                    redirect_uri=fy_redirect.strip(),
                    response_type="code",
                    grant_type="authorization_code"
                )
                auth_url = session_fy.generate_authcode()
                st.markdown(f"**1.** [Click here to Login to Fyers]({auth_url})")
                redir_input = st.text_input("2. Paste full redirected URL here:", key="sb_fy_url")

                if st.button("Generate Access Token", key="sb_fy_gen_btn"):
                    if "auth_code=" in redir_input:
                        parsed = parse_qs(urlparse(redir_input.strip()).query)
                        auth_code = parsed.get("auth_code", [None])[0]
                    else:
                        auth_code = redir_input.strip()

                    if auth_code:
                        session_fy.set_token(auth_code)
                        tok_resp = session_fy.generate_token()
                        if tok_resp.get("s") == "ok" and "access_token" in tok_resp:
                            st.session_state["fyers_access_token"] = tok_resp["access_token"]
                            st.session_state["fyers_client_id"] = fy_client_id.strip()
                            st.success("✅ Token Generated & Saved!")
                        else:
                            st.error(f"Token Error: {tok_resp}")
                    else:
                        st.warning("Could not extract auth_code from the pasted URL.")
            except Exception as e:
                st.error(f"Fyers SDK Error: {e}")

    manual_tok = st.text_input(
        "Or Paste Access Token Directly",
        value=st.session_state.get("fyers_access_token", ""),
        type="password",
        key="sb_fy_manual_tok"
    )
    if manual_tok:
        st.session_state["fyers_access_token"] = manual_tok.strip()
        st.session_state["fyers_client_id"] = fy_client_id.strip()


SECTORS = {
    "HDFCBANK": "Banking & Finance", "ICICIBANK": "Banking & Finance", "SBIN": "Banking & Finance",
    "KOTAKBANK": "Banking & Finance", "AXISBANK": "Banking & Finance", "INDUSINDBK": "Banking & Finance",
    "BANKBARODA": "Banking & Finance", "PNB": "Banking & Finance", "CANBK": "Banking & Finance",
    "UNIONBANK": "Banking & Finance", "INDIANB": "Banking & Finance", "BANKINDIA": "Banking & Finance",
    "FEDERALBNK": "Banking & Finance", "IDFCFIRSTB": "Banking & Finance", "BANDHANBNK": "Banking & Finance",
    "AUBANK": "Banking & Finance", "RBLBANK": "Banking & Finance", "BAJFINANCE": "Banking & Finance",
    "BAJAJFINSV": "Banking & Finance", "JIOFIN": "Banking & Finance", "CHOLAFIN": "Banking & Finance",
    "SHRIRAMFIN": "Banking & Finance", "MUTHOOTFIN": "Banking & Finance", "MANAPPURAM": "Banking & Finance",
    "PFC": "Banking & Finance", "RECLTD": "Banking & Finance", "IREDA": "Banking & Finance",
    "IRFC": "Banking & Finance", "SBILIFE": "Banking & Finance", "HDFCLIFE": "Banking & Finance",
    "ICICIPRULI": "Banking & Finance", "ICICIGI": "Banking & Finance", "SBICARD": "Banking & Finance",
    "ABCAPITAL": "Banking & Finance", "LTF": "Banking & Finance", "M&MFIN": "Banking & Finance",
    "LICHSGFIN": "Banking & Finance", "CANFINHOME": "Banking & Finance", "POONAWALLA": "Banking & Finance",
    "PEL": "Banking & Finance", "BSE": "Banking & Finance", "MCX": "Banking & Finance",
    "CDSL": "Banking & Finance", "ANGELONE": "Banking & Finance", "CAMS": "Banking & Finance",
    "HDFCAMC": "Banking & Finance", "NAM-INDIA": "Banking & Finance", "MFSL": "Banking & Finance",
    "TCS": "IT & Tech", "INFY": "IT & Tech", "HCLTECH": "IT & Tech", "WIPRO": "IT & Tech",
    "TECHM": "IT & Tech", "LTIM": "IT & Tech", "PERSISTENT": "IT & Tech", "COFORGE": "IT & Tech",
    "MPHASIS": "IT & Tech", "KPITTECH": "IT & Tech", "LTTS": "IT & Tech", "TATAELXSI": "IT & Tech",
    "OFSS": "IT & Tech", "CYIENT": "IT & Tech", "BSOFT": "IT & Tech", "SONATSOFTW": "IT & Tech",
    "NAUKRI": "IT & Tech", "ZOMATO": "IT & Tech", "ETERNAL": "IT & Tech", "SWIGGY": "IT & Tech",
    "PAYTM": "IT & Tech", "POLICYBZR": "IT & Tech", "DELHIVERY": "IT & Tech", "NYKAA": "IT & Tech",
    "RELIANCE": "Energy & Power", "ONGC": "Energy & Power", "NTPC": "Energy & Power",
    "POWERGRID": "Energy & Power", "COALINDIA": "Energy & Power", "BPCL": "Energy & Power",
    "IOC": "Energy & Power", "HINDPETRO": "Energy & Power", "GAIL": "Energy & Power",
    "PETRONET": "Energy & Power", "IGL": "Energy & Power", "MGL": "Energy & Power",
    "GUJGASLTD": "Energy & Power", "TATAPOWER": "Energy & Power", "ADANIPOWER": "Energy & Power",
    "ADANIGREEN": "Energy & Power", "ADANIENSOL": "Energy & Power", "JSWENERGY": "Energy & Power",
    "NHPC": "Energy & Power", "SJVN": "Energy & Power", "TORNTPOWER": "Energy & Power",
    "CESC": "Energy & Power", "IEX": "Energy & Power", "OIL": "Energy & Power",
    "MARUTI": "Auto & Ancillaries", "TATAMOTORS": "Auto & Ancillaries", "M&M": "Auto & Ancillaries",
    "BAJAJ-AUTO": "Auto & Ancillaries", "EICHERMOT": "Auto & Ancillaries", "HEROMOTOCO": "Auto & Ancillaries",
    "TVSMOTOR": "Auto & Ancillaries", "ASHOKLEY": "Auto & Ancillaries", "ESCORTS": "Auto & Ancillaries",
    "BHARATFORG": "Auto & Ancillaries", "MOTHERSON": "Auto & Ancillaries", "BOSCHLTD": "Auto & Ancillaries",
    "MRF": "Auto & Ancillaries", "BALKRISIND": "Auto & Ancillaries", "APOLLOTYRE": "Auto & Ancillaries",
    "EXIDEIND": "Auto & Ancillaries", "ARE&M": "Auto & Ancillaries", "SONACOMS": "Auto & Ancillaries",
    "TIINDIA": "Auto & Ancillaries", "UNOMINDA": "Auto & Ancillaries", "SUNDRMFAST": "Auto & Ancillaries",
    "FORCEMOT": "Auto & Ancillaries",
    "SUNPHARMA": "Pharma & Healthcare", "CIPLA": "Pharma & Healthcare", "DRREDDY": "Pharma & Healthcare",
    "DIVISLAB": "Pharma & Healthcare", "APOLLOHOSP": "Pharma & Healthcare", "LUPIN": "Pharma & Healthcare",
    "AUROPHARMA": "Pharma & Healthcare", "TORNTPHARM": "Pharma & Healthcare", "ZYDUSLIFE": "Pharma & Healthcare",
    "ALKEM": "Pharma & Healthcare", "BIOCON": "Pharma & Healthcare", "MAXHEALTH": "Pharma & Healthcare",
    "FORTIS": "Pharma & Healthcare", "MANKIND": "Pharma & Healthcare", "GLENMARK": "Pharma & Healthcare",
    "IPCALAB": "Pharma & Healthcare", "LAURUSLABS": "Pharma & Healthcare", "GRANULES": "Pharma & Healthcare",
    "SYNGENE": "Pharma & Healthcare", "LALPATHLAB": "Pharma & Healthcare", "METROPOLIS": "Pharma & Healthcare",
    "HINDUNILVR": "FMCG & Retail", "ITC": "FMCG & Retail", "NESTLEIND": "FMCG & Retail",
    "BRITANNIA": "FMCG & Retail", "TATACONSUM": "FMCG & Retail", "GODREJCP": "FMCG & Retail",
    "DABUR": "FMCG & Retail", "MARICO": "FMCG & Retail", "VBL": "FMCG & Retail",
    "COLPAL": "FMCG & Retail", "UNITDSPR": "FMCG & Retail", "UBL": "FMCG & Retail",
    "JUBLFOOD": "FMCG & Retail", "DEVYANI": "FMCG & Retail", "WESTLIFE": "FMCG & Retail",
    "DMART": "FMCG & Retail", "TRENT": "FMCG & Retail", "ABFRL": "FMCG & Retail",
    "PAGEIND": "FMCG & Retail", "BATAINDIA": "FMCG & Retail", "TITAN": "FMCG & Retail",
    "KALYANKJIL": "FMCG & Retail", "INDHOTEL": "FMCG & Retail",
    "TATASTEEL": "Metals & Chemicals", "JSWSTEEL": "Metals & Chemicals", "HINDALCO": "Metals & Chemicals",
    "VEDL": "Metals & Chemicals", "JINDALSTEL": "Metals & Chemicals", "NMDC": "Metals & Chemicals",
    "SAIL": "Metals & Chemicals", "NATIONALUM": "Metals & Chemicals", "HINDZINC": "Metals & Chemicals",
    "HINDCOPPER": "Metals & Chemicals", "APLAPOLLO": "Metals & Chemicals", "JSL": "Metals & Chemicals",
    "PIDILITIND": "Metals & Chemicals", "SRF": "Metals & Chemicals", "PIIND": "Metals & Chemicals",
    "UPL": "Metals & Chemicals", "DEEPAKNTR": "Metals & Chemicals", "NAVINFLUOR": "Metals & Chemicals",
    "TATACHEM": "Metals & Chemicals", "AARTIIND": "Metals & Chemicals", "ATUL": "Metals & Chemicals",
    "CHAMBLFERT": "Metals & Chemicals", "COROMANDEL": "Metals & Chemicals", "GNFC": "Metals & Chemicals",
    "LT": "Defence, Infra & Cap Goods", "HAL": "Defence, Infra & Cap Goods", "BEL": "Defence, Infra & Cap Goods",
    "BHEL": "Defence, Infra & Cap Goods", "MAZDOCK": "Defence, Infra & Cap Goods",
    "COCHINSHIP": "Defence, Infra & Cap Goods", "DATAPATTNS": "Defence, Infra & Cap Goods",
    "BDL": "Defence, Infra & Cap Goods", "SOLARINDS": "Defence, Infra & Cap Goods",
    "SIEMENS": "Defence, Infra & Cap Goods", "ABB": "Defence, Infra & Cap Goods",
    "CUMMINSIND": "Defence, Infra & Cap Goods", "CGPOWER": "Defence, Infra & Cap Goods",
    "THERMAX": "Defence, Infra & Cap Goods", "ASTRAL": "Defence, Infra & Cap Goods",
    "SUPREMEIND": "Defence, Infra & Cap Goods", "POLYCAB": "Defence, Infra & Cap Goods",
    "KEI": "Defence, Infra & Cap Goods", "HAVELLS": "Defence, Infra & Cap Goods",
    "VOLTAS": "Defence, Infra & Cap Goods", "BLUESTARCO": "Defence, Infra & Cap Goods",
    "AMBER": "Defence, Infra & Cap Goods", "DIXON": "Defence, Infra & Cap Goods",
    "CROMPTON": "Defence, Infra & Cap Goods", "WHIRLPOOL": "Defence, Infra & Cap Goods",
    "BHARTIARTL": "Telecom & Media", "INDUSTOWER": "Telecom & Media", "IDEA": "Telecom & Media",
    "TATACOMM": "Telecom & Media", "HFCL": "Telecom & Media", "ITI": "Telecom & Media",
    "ZEEL": "Telecom & Media", "SUNTV": "Telecom & Media", "PVRINOX": "Telecom & Media"
}

KEEP = [
    "TradDt", "TckrSymb", "SctySrs", "ISIN", "FinInstrmTp", "XpryDt", "StrkPric", "OptnTp",
    "OpnPric", "HghPric", "LwPric", "ClsPric", "PrvsClsgPric", "TtlTradgVol", "TtlTrfVal",
    "OpnIntrst", "ChngInOpnIntrst"
]

def read_upload(file_obj, name):
    res = []
    if name.lower().endswith(".zip"):
        with zipfile.ZipFile(file_obj) as z:
            for inner in z.namelist():
                if inner.lower().endswith(".csv") and not inner.startswith("__MACOSX"):
                    with z.open(inner) as f:
                        df = pd.read_csv(f, low_memory=False)
                        df.columns = df.columns.str.strip()
                        res.append(df[[c for c in KEEP if c in df.columns]].copy())
    elif name.lower().endswith(".csv"):
        df = pd.read_csv(file_obj, low_memory=False)
        df.columns = df.columns.str.strip()
        res.append(df[[c for c in KEEP if c in df.columns]].copy())
    return res

@st.cache_data(show_spinner=False)
def load_all(bse_blobs, nse_blobs):
    eq_list, fo_list = [], []
    for name, raw in bse_blobs:
        for df in read_upload(pd.io.common.BytesIO(raw), name):
            has_fo_bse = "OptnTp" in df.columns or (
                "FinInstrmTp" in df.columns and
                df["FinInstrmTp"].astype(str).isin(["STF", "STO", "IDF", "IDO"]).any()
            )
            if has_fo_bse:
                if "FinInstrmTp" in df.columns:
                    df = df[df["FinInstrmTp"].astype(str).isin(["STF", "STO", "IDF", "IDO"])]
                df["TckrSymb"] = df["TckrSymb"].astype(str).str.strip().str.upper()
                df = df[df["TckrSymb"] == "SENSEX"]
                df["Src"] = "BSE"
                fo_list.append(df)
                df["Src"] = "BSE"
                if "SctySrs" in df.columns:
                    srs = df["SctySrs"].astype(str).str.strip()
                    df = df[srs.isin(["A", "B", "X", "T", "EQ", "BE"])]
                eq_list.append(df)
    for name, raw in nse_blobs:
        for df in read_upload(pd.io.common.BytesIO(raw), name):
            has_fo = "OptnTp" in df.columns or (
                "FinInstrmTp" in df.columns and
                df["FinInstrmTp"].astype(str).isin(["STF", "STO", "IDF", "IDO"]).any()
            )
            if has_fo:
                if "FinInstrmTp" in df.columns:
                    df = df[df["FinInstrmTp"].astype(str).isin(["STF", "STO", "IDF", "IDO"])]
                fo_list.append(df)
            else:
                df["Src"] = "NSE"
                if "SctySrs" in df.columns:
                    df = df[df["SctySrs"].astype(str).str.strip().isin(["EQ", "BE"])]
                eq_list.append(df)

    fo_df = pd.concat(fo_list, ignore_index=True) if fo_list else pd.DataFrame()
    if not fo_df.empty:
        fo_df["FinInstrmTp"] = fo_df["FinInstrmTp"].astype(str).str.strip()
        fo_df["TckrSymb"] = fo_df["TckrSymb"].astype(str).str.strip().str.upper()
        fo_df["OptnTp"] = fo_df["OptnTp"].astype(str).str.strip()
        fo_df["TradDt"] = pd.to_datetime(fo_df["TradDt"], format="mixed").dt.strftime("%Y-%m-%d")
        fo_df["XpryDt"] = pd.to_datetime(fo_df["XpryDt"], format="mixed").dt.strftime("%Y-%m-%d")

    if eq_list:
        raw_eq = pd.concat(eq_list, ignore_index=True)
        raw_eq["TradDt"] = pd.to_datetime(raw_eq["TradDt"], format="mixed").dt.strftime("%Y-%m-%d")
        raw_eq["TckrSymb"] = raw_eq["TckrSymb"].astype(str).str.strip()
        if "ISIN" in raw_eq.columns and not raw_eq[raw_eq["Src"] == "NSE"].empty:
            m = raw_eq[raw_eq["Src"] == "NSE"][["ISIN", "TckrSymb"]].drop_duplicates("ISIN")
            raw_eq["Sym"] = raw_eq["ISIN"].map(dict(zip(m["ISIN"], m["TckrSymb"]))).fillna(raw_eq["TckrSymb"])
        else:
            raw_eq["Sym"] = raw_eq["TckrSymb"]
        eq_df = raw_eq.groupby(["TradDt", "Sym"], as_index=False).agg(
            High=("HghPric", "max"), Low=("LwPric", "min"), Close=("ClsPric", "first"),
            Prev=("PrvsClsgPric", "first"), Vol=("TtlTradgVol", "sum"), Val=("TtlTrfVal", "sum"),
            Exch=("Src", lambda x: "+".join(sorted(set(x))))
        )
    
    elif not fo_df.empty:
        fut_fallback = fo_df[fo_df["FinInstrmTp"].isin(["STF", "IDF"])].copy()
        if fut_fallback.empty:
            fut_fallback = fo_df.copy()
        fut_fallback = fut_fallback.sort_values(["TradDt", "TckrSymb", "XpryDt"]).drop_duplicates(["TradDt", "TckrSymb"])
        eq_df = pd.DataFrame({
            "TradDt": fut_fallback["TradDt"].values,
            "Sym": fut_fallback["TckrSymb"].values,
            "High": fut_fallback["HghPric"].values,
            "Low": fut_fallback["LwPric"].values,
            "Close": fut_fallback["ClsPric"].values,
            "Prev": fut_fallback["PrvsClsgPric"].values,
            "Vol": fut_fallback["TtlTradgVol"].values,
            "Val": fut_fallback["TtlTrfVal"].values,
            "Exch": "NSE+BSE-FO"
        })
    else:
        eq_df = pd.DataFrame()
    return eq_df, fo_df
def analyze_institutional_radar(fo_df, target_dt, is_index=False):
    """Detects abnormal Futures OI buildup, Fut OHOL + OI spikes, and Option Writing Walls for Indices (incl. SENSEX) or Stocks."""
    if fo_df is None or fo_df.empty or "FinInstrmTp" not in fo_df.columns:
        return pd.DataFrame(), 0

    inst_fut = "IDF" if is_index else "STF"
    inst_opt = "IDO" if is_index else "STO"

    df = fo_df[fo_df["TradDt"] <= target_dt].copy()
    df["TckrSymb"] = df["TckrSymb"].astype(str).str.strip().str.upper()

    num_cols = ("OpnPric", "HghPric", "LwPric", "ClsPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "StrkPric")
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    all_dates = sorted(df["TradDt"].unique())
    fut_df = df[(df["FinInstrmTp"] == inst_fut) & (df["XpryDt"] >= df["TradDt"])].copy()
    if fut_df.empty:
        return pd.DataFrame(), len(all_dates)

    fut_df = fut_df.sort_values(["TckrSymb", "TradDt", "XpryDt"]).drop_duplicates(subset=["TckrSymb", "TradDt"], keep="first")

    opt_latest = df[(df["TradDt"] == target_dt) & (df["FinInstrmTp"] == inst_opt) & (df["XpryDt"] > target_dt)].copy()
    if not opt_latest.empty:
        nearest_exp_map = opt_latest.groupby("TckrSymb")["XpryDt"].min().to_dict()
        opt_latest = opt_latest[opt_latest["XpryDt"] == opt_latest["TckrSymb"].map(nearest_exp_map)]

    results = []
    footprint_lookup = st.session_state.get("bhav_footprints", {})

    for sym, grp in fut_df.groupby("TckrSymb"):
        grp = grp.sort_values("TradDt").reset_index(drop=True)
        if grp["TradDt"].iloc[-1] != target_dt or len(grp) < 3:
            continue

        last_r = grp.iloc[-1]
        prev_r = grp.iloc[-2]
        price_chg_pct = round(((last_r["ClsPric"] - prev_r["ClsPric"]) / prev_r["ClsPric"]) * 100, 2) if prev_r["ClsPric"] > 0 else 0.0
        oi_chg = float(last_r["ChngInOpnIntrst"])
        oi_chg_pct = round((oi_chg / prev_r["OpnIntrst"]) * 100, 2) if prev_r["OpnIntrst"] > 0 else 0.0

        prior_grp = grp.iloc[:-1]
        avg_abs_oi_chg = prior_grp["ChngInOpnIntrst"].abs().mean()
        avg_vol = prior_grp["TtlTradgVol"].mean()

        oi_spike_ratio = round(abs(oi_chg) / avg_abs_oi_chg, 2) if avg_abs_oi_chg > 0 else 0.0
        vol_spike_ratio = round(last_r["TtlTradgVol"] / avg_vol, 2) if avg_vol > 0 else 0.0

        o, h, l = round(float(last_r["OpnPric"]), 2), round(float(last_r["HghPric"]), 2), round(float(last_r["LwPric"]), 2)
        f_oh = (o > 0 and h != l and o == h)
        f_ol = (o > 0 and h != l and o == l)
        fut_ohol = "Fut Open=Low 🟢" if f_ol else ("Fut Open=High 🔴" if f_oh else "—")

        is_high_prob = False
        if abs(price_chg_pct) <= 0.6 and oi_chg > 0 and oi_spike_ratio >= 2.0:
            footprint, score, is_high_prob = "🕵️ Silent Accumulation (Flat Price + Huge OI)", 5, True
        elif price_chg_pct > 0.5 and oi_chg > 0 and (oi_spike_ratio >= 1.8 or vol_spike_ratio >= 1.8):
            footprint, score, is_high_prob = "🟢 Institutional Long Buildup", 4, True
        elif price_chg_pct < -0.5 and oi_chg > 0 and (oi_spike_ratio >= 1.8 or vol_spike_ratio >= 1.8):
            footprint, score, is_high_prob = "🔴 Institutional Short Buildup", 4, True
        elif (f_ol or f_oh) and oi_spike_ratio >= 2.0:
            footprint, score, is_high_prob = f"🎯 Fut OHOL + {oi_spike_ratio}x OI Spike", 4, True
        elif price_chg_pct > 0.8 and oi_chg < 0 and oi_spike_ratio >= 1.8:
            footprint, score = "⚡ Aggressive Short Covering", 2
        elif price_chg_pct < -0.8 and oi_chg < 0 and oi_spike_ratio >= 1.8:
            footprint, score = "⚠️ Long Unwinding", 2
        else:
            footprint, score = "Normal Flow", 1

        if footprint != "Normal Flow":
            footprint_lookup[sym] = f"{footprint} ({oi_spike_ratio}x OI)"

        sym_opts = opt_latest[opt_latest["TckrSymb"] == sym] if not opt_latest.empty else pd.DataFrame()
        call_wall, put_wall = "—", "—"
        if not sym_opts.empty:
            ce_opts = sym_opts[sym_opts["OptnTp"] == "CE"]
            pe_opts = sym_opts[sym_opts["OptnTp"] == "PE"]
            if not ce_opts.empty:
                top_ce = ce_opts.loc[ce_opts["ChngInOpnIntrst"].idxmax()]
                if top_ce["ChngInOpnIntrst"] > 0:
                    call_wall = f"{int(top_ce['StrkPric'])} CE (+{int(top_ce['ChngInOpnIntrst']):,})"
            if not pe_opts.empty:
                top_pe = pe_opts.loc[pe_opts["ChngInOpnIntrst"].idxmax()]
                if top_pe["ChngInOpnIntrst"] > 0:
                    put_wall = f"{int(top_pe['StrkPric'])} PE (+{int(top_pe['ChngInOpnIntrst']):,})"

        results.append({
            "Symbol": sym,
            "Institutional Footprint": footprint,
            "High Prob": is_high_prob,
            "Fut Close": f"{last_r['ClsPric']:.2f}",
            "Price Chg (%)": f"{price_chg_pct:+.2f}%",
            "OI Chg (%)": f"{oi_chg_pct:+.2f}%",
            "OI Spike": f"{oi_spike_ratio}x",
            "Vol Spike": f"{vol_spike_ratio}x",
            "Fut OHOL": fut_ohol,
            "Max Call Wall (+OI)": call_wall,
            "Max Put Wall (+OI)": put_wall,
            "_score": score,
            "_oi_spike": oi_spike_ratio
        })

    st.session_state["bhav_footprints"] = footprint_lookup
    df_out = pd.DataFrame(results)
    if not df_out.empty:
        df_out = df_out.sort_values(by=["_score", "_oi_spike"], ascending=[False, False]).drop(columns=["_score", "_oi_spike"])
    return df_out, len(all_dates)

def render_institutional_radar_section(fo_df, target_dt, is_index=False, key_prefix="inst"):
    """Renders the Tier-1 High-Probability Footprints & All Unusual Institutional Activity tables with filters & confluence."""
    seg_title = "Indices (NSE + SENSEX)" if is_index else "F&O Stocks"
    st.divider()
    st.subheader(f"🏦 Institutional Bhavcopy Radar — {seg_title} ({target_dt})")

    f_col1, f_col2, f_col3 = st.columns([1.2, 1.3, 1.5])
    with f_col1:
        only_unusual = st.checkbox(
            "🕵️ Show Only Unusual Activity",
            value=(not is_index),
            key=f"{key_prefix}_unusual_{target_dt}"
        )
        only_confluence = st.checkbox(
            "⚡ Only Dual-Scanner Confluence",
            value=False,
            key=f"{key_prefix}_conf_{target_dt}"
        )
    with f_col2:
        min_spike = st.slider(
            "Min OI or Vol Spike (x)",
            min_value=0.0,
            max_value=5.0,
            value=0.0,
            step=0.25,
            key=f"{key_prefix}_spike_{target_dt}"
        )
    with f_col3:
        fp_categories = ["Silent Accumulation", "Long Buildup", "Short Buildup", "Fut OHOL", "Short Covering", "Long Unwinding", "Normal Flow"]
        sel_fp = st.multiselect(
            "Filter Institutional Footprint",
            options=fp_categories,
            default=fp_categories if is_index else [c for c in fp_categories if c != "Normal Flow"],
            key=f"{key_prefix}_fp_{target_dt}"
        )

    df_inst, days_loaded = analyze_institutional_radar(fo_df, target_dt, is_index=is_index)

    if df_inst.empty:
        st.info(f"No institutional OI/Volume data found for {seg_title} on {target_dt} (requires 3+ uploaded trading days).")
        return

    # Cross-check with index1 / stocks1 Option Buying & Breakout Radar setups
    s1_fut, _ = compute_scanner_1_tables(fo_df, target_dt, is_index=is_index, strict_mode=False)
    s1_matches = {}
    if not s1_fut.empty:
        for _, sr in s1_fut.iterrows():
            s_sym = str(sr["SYMBOL"]).strip().upper()
            s_act = str(sr.get("ACTION", "-"))
            s_rad = str(sr.get("BREAKOUT_RADAR", "⚪ NO COIL"))
            tags = []
            if s_act != "-":
                tags.append(s_act)
            if s_rad != "⚪ NO COIL":
                tags.append(s_rad)
            if tags:
                s1_matches[s_sym] = " + ".join(tags)

    df_inst["Scanner Confluence"] = df_inst["Symbol"].map(s1_matches).fillna("—")

    # Apply interactive filters
    if only_unusual:
        df_inst = df_inst[df_inst["Institutional Footprint"] != "Normal Flow"]

    if sel_fp:
        pattern = "|".join(sel_fp)
        df_inst = df_inst[df_inst["Institutional Footprint"].str.contains(pattern, na=False)]

    if min_spike > 0:
        oi_num = pd.to_numeric(df_inst["OI Spike"].astype(str).str.replace("x", "", regex=False), errors="coerce").fillna(0.0)
        vol_num = pd.to_numeric(df_inst["Vol Spike"].astype(str).str.replace("x", "", regex=False), errors="coerce").fillna(0.0)
        df_inst = df_inst[(oi_num >= min_spike) | (vol_num >= min_spike)]

    if only_confluence:
        df_inst = df_inst[df_inst["Scanner Confluence"] != "—"]

    # Reorder columns to show Scanner Confluence prominently next to Symbol
    col_order = [
        "Symbol", "Institutional Footprint", "Scanner Confluence", "High Prob",
        "Fut Close", "Price Chg (%)", "OI Chg (%)", "OI Spike", "Vol Spike",
        "Fut OHOL", "Max Call Wall (+OI)", "Max Put Wall (+OI)"
    ]
    df_inst = df_inst[[c for c in col_order if c in df_inst.columns]]

    st.caption(f"Analyzed **{days_loaded} Trading Days** up to **{target_dt}** | Filtered Setups: **{len(df_inst)}** | Dual-Scanner Matches: **{(df_inst['Scanner Confluence'] != '—').sum()}**")

    if df_inst.empty:
        st.warning("No setups match the selected filter thresholds. Try lowering the Spike slider or selecting more Footprint types.")
        return

    df_high_prob = df_inst[df_inst["High Prob"] == True].drop(columns=["High Prob"])
    df_display_all = df_inst.drop(columns=["High Prob"])

    long_c = df_display_all["Institutional Footprint"].str.contains("Long Buildup|Short Covering").sum()
    short_c = df_display_all["Institutional Footprint"].str.contains("Short Buildup|Long Unwinding").sum()
    conf_c = (df_display_all["Scanner Confluence"] != "—").sum()

    ic1, ic2, ic3, ic4, ic5 = st.columns(5)
    ic1.metric("Filtered Alerts", len(df_display_all))
    ic2.metric("🎯 Tier-1 High-Prob", len(df_high_prob))
    ic3.metric("⚡ Dual Confluence", int(conf_c))
    ic4.metric("🟢 Bullish Buildup", int(long_c))
    ic5.metric("🔴 Bearish Buildup", int(short_c))

    def style_inst(val):
        s = str(val)
        if "Silent Accumulation" in s or "Fut OHOL" in s:
            return "background-color: #d500f9; color: white; font-weight: bold;"
        elif "Long Buildup" in s or "Short Covering" in s:
            return "color: #00e676; font-weight: bold;"
        elif "Short Buildup" in s or "Long Unwinding" in s:
            return "color: #ff5252; font-weight: bold;"
        return ""

    def style_conf(val):
        s = str(val)
        if s != "—":
            return "background-color: #1b5e20; color: #b9f6ca; font-weight: bold;"
        return ""

    if not df_high_prob.empty:
        st.markdown(f"#### 🎯 High-Probability Institutional Footprints ({len(df_high_prob)} Tier-1 Setups)")
        styled_hp = (
            df_high_prob.style
            .map(style_inst, subset=["Institutional Footprint"])
            .map(style_conf, subset=["Scanner Confluence"])
            .map(lambda v: "color: #00e676; font-weight: bold;" if "Open=Low" in str(v) else ("color: #ff5252; font-weight: bold;" if "Open=High" in str(v) else ""), subset=["Fut OHOL"])
        )
        st.dataframe(styled_hp, use_container_width=True, hide_index=True)

    st.markdown("#### 📋 All Filtered Institutional Activity")
    styled_inst = (
        df_display_all.style
        .map(style_inst, subset=["Institutional Footprint"])
        .map(style_conf, subset=["Scanner Confluence"])
        .map(lambda v: "color: #00e676; font-weight: bold;" if "Open=Low" in str(v) else ("color: #ff5252; font-weight: bold;" if "Open=High" in str(v) else ""), subset=["Fut OHOL"])
    )
    st.dataframe(styled_inst, use_container_width=True, hide_index=True)
    st.download_button(
        f"📥 Download {seg_title} Institutional Radar ({target_dt}).csv",
        data=df_display_all.to_csv(index=False).encode("utf-8"),
        file_name=f"institutional_radar_{key_prefix}_{target_dt}.csv",
        mime="text/csv",
        key=f"dl_{key_prefix}_{target_dt}"
    )
def get_strikes(day_fo, sym, spot, opt_tp, high_px=None, low_px=None, trade_dt=None):
    if day_fo.empty:
        return {
            "At-The-Money": "Upload F&O", "1-Step Out-Of-The-Money": "Upload F&O",
            "Highest OI Buildup Strike": "Upload F&O", "OI_Wall": "N/A",
            "Gamma_Watch": "—", "PCR": np.nan, "Next_Target": np.nan
        }
    opts = day_fo[
        (day_fo["TckrSymb"].astype(str).str.strip() == sym) &
        (day_fo["OptnTp"].astype(str).str.strip() == opt_tp)
    ].copy()
    if opts.empty:
        return {
            "At-The-Money": "Non-F&O", "1-Step Out-Of-The-Money": "Non-F&O",
            "Highest OI Buildup Strike": "Non-F&O", "OI_Wall": "Non-F&O",
            "Gamma_Watch": "—", "PCR": np.nan, "Next_Target": np.nan
        }

    valid_exps = opts[opts["XpryDt"] > trade_dt]["XpryDt"] if trade_dt else opts["XpryDt"]
    exp = valid_exps.min() if not valid_exps.empty else opts["XpryDt"].min()
    sub = opts[opts["XpryDt"] == exp].sort_values("StrkPric").reset_index(drop=True)
    all_e = day_fo[(day_fo["TckrSymb"].astype(str).str.strip() == sym) & (day_fo["XpryDt"] == exp)]
    ce_oi = all_e[all_e["OptnTp"] == "CE"]["OpnIntrst"].sum()
    pe_oi = all_e[all_e["OptnTp"] == "PE"]["OpnIntrst"].sum()
    pcr = round(pe_oi / ce_oi, 2) if ce_oi > 0 else np.nan

    atm_i = (sub["StrkPric"] - spot).abs().idxmin()
    otm_i = min(atm_i + 1, len(sub) - 1) if opt_tp == "CE" else max(atm_i - 1, 0)
    oi_i = sub["ChngInOpnIntrst"].idxmax()
    wall_i = sub["OpnIntrst"].idxmax()

    fmt = lambda r: f"{int(r['StrkPric']) if float(r['StrkPric']).is_integer() else r['StrkPric']} {opt_tp} @ ₹{r['ClsPric']:.2f}"
    raw_wall = float(sub.loc[wall_i, "StrkPric"])
    wall_strike = int(raw_wall) if raw_wall.is_integer() else raw_wall
    is_index = sym in ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"]
    gamma_window = 2 if is_index else 4
    dist_pct = abs(spot - raw_wall) / spot if spot > 0 else 1.0
    dte = (pd.to_datetime(exp) - pd.to_datetime(trade_dt)).days if trade_dt else 99
    gamma_flag = f"⚡ Gamma Blast Watch ({dte}d)" if (dte <= gamma_window and dist_pct <= 0.015) else (f"🎯 Near OI Wall ({dist_pct*100:.1f}%)" if dist_pct <= 0.015 else "—")
    target_px = round((2 * ((high_px + low_px + spot) / 3.0) - (low_px if opt_tp == "CE" else high_px)), 2) if (high_px is not None and low_px is not None) else np.nan
    return {"At-The-Money": fmt(sub.loc[atm_i]), "1-Step Out-Of-The-Money": fmt(sub.loc[otm_i]), "Highest OI Buildup Strike": f"{fmt(sub.loc[oi_i])} ({int(sub.loc[oi_i]['ChngInOpnIntrst']):+,} OI)", "OI_Wall": f"{wall_strike} {opt_tp}", "Gamma_Watch": gamma_flag, "PCR": pcr, "Next_Target": target_px}
def scan_option_chain_breakouts(d_fo, d_eq, trade_dt, min_turnover_cr=100.0, top_n=20):
    if d_fo.empty or "OptnTp" not in d_fo.columns:
        return pd.DataFrame()
    sto = d_fo[(d_fo["XpryDt"] > trade_dt) & (d_fo["OptnTp"].isin(["CE", "PE"])) & (d_fo.get("FinInstrmTp", "STO") == "STO")].copy()
    if sto.empty:
        return pd.DataFrame()
    sto["TckrSymb"] = sto["TckrSymb"].astype(str).str.strip()
    sto["Chg%"] = np.where(sto["PrvsClsgPric"] > 0, ((sto["ClsPric"] - sto["PrvsClsgPric"]) / sto["PrvsClsgPric"]) * 100, 0.0)
    sto["Cr"] = sto["TtlTrfVal"] / 1e7

    eq_meta = d_eq.set_index("Sym")[["Close", "CLV", "OI_Signal"]].to_dict("index")
    results = []

    for sym, grp in sto.groupby("TckrSymb"):
        meta = eq_meta.get(sym)
        if not meta or meta["Close"] <= 0:
            continue
        spot, clv, oi_sig = meta["Close"], meta["CLV"], meta["OI_Signal"]

        near_exp = grp["XpryDt"].min()
        sub = grp[grp["XpryDt"] == near_exp]
        strikes = sorted(sub["StrkPric"].unique())
        if len(strikes) < 3:
            continue
        atm_idx = int(np.argmin([abs(s - spot) for s in strikes]))
        if atm_idx == 0 or atm_idx >= len(strikes) - 1:
            continue
        atm_k, otm_ce_k, otm_pe_k = strikes[atm_idx], strikes[atm_idx + 1], strikes[atm_idx - 1]
        fmt_k = lambda k: int(k) if float(k).is_integer() else round(float(k), 2)
        get_leg = lambda k, tp: sub[(sub["StrkPric"] == k) & (sub["OptnTp"] == tp)].iloc[0] if not sub[(sub["StrkPric"] == k) & (sub["OptnTp"] == tp)].empty else None
        atm_ce, otm_ce, atm_pe, otm_pe = get_leg(atm_k, "CE"), get_leg(otm_ce_k, "CE"), get_leg(atm_k, "PE"), get_leg(otm_pe_k, "PE")
        if any(x is None for x in [atm_ce, otm_ce, atm_pe, otm_pe]):
            continue

        is_buy = lambda r: (r["Chg%"] > 3.0) and (r["ChngInOpnIntrst"] > 0)
        is_write = lambda r: (r["Chg%"] < -3.0) and (r["ChngInOpnIntrst"] > 0)
        is_squeeze = lambda r: (r["Chg%"] > 15.0) and (r["ChngInOpnIntrst"] < 0)

        # Check ATM/OTM Short Covering Squeeze
        ce_sq_legs = [f"{fmt_k(r['StrkPric'])} CE (+{r['Chg%']:.1f}%)" for r in (atm_ce, otm_ce) if is_squeeze(r)]
        pe_sq_legs = [f"{fmt_k(r['StrkPric'])} PE (+{r['Chg%']:.1f}%)" for r in (atm_pe, otm_pe) if is_squeeze(r)]
        ce_sq_badge = f"🔥 CE Squeeze: {', '.join(ce_sq_legs)}" if ce_sq_legs else "-"
        pe_sq_badge = f"🔥 PE Squeeze: {', '.join(pe_sq_legs)}" if pe_sq_legs else "-"

        if (is_buy(atm_ce) or is_buy(otm_ce) or is_squeeze(atm_ce) or is_squeeze(otm_ce)) and is_write(atm_pe) and clv >= 0.60 and ("Long Buildup" in oi_sig or "Short Covering" in oi_sig):
            ce_cr = round(float(atm_ce["Cr"] + otm_ce["Cr"]), 2)
            oi_jump = (otm_ce["ChngInOpnIntrst"] / max(float(otm_ce["OpnIntrst"] - otm_ce["ChngInOpnIntrst"]), 1.0)) * 100
            if ce_cr >= min_turnover_cr and (oi_jump >= 10.0 or bool(ce_sq_legs)):
                results.append({"Sym": sym, "Expiry": near_exp, "Spot": round(float(spot), 2), "Bias": "🟢 BULLISH", "Squeeze_Alert": ce_sq_badge, "Support_Wall": fmt_k(atm_k), "Trigger_Level": fmt_k(otm_ce_k), "Recommended_Strike": f"{fmt_k(otm_ce_k)} CE @ ₹{otm_ce['ClsPric']}", "Opt_Turnover_Cr": ce_cr, "OTM_OI_Chg": int(otm_ce["ChngInOpnIntrst"]), "OTM_OI_Jump%": round(float(oi_jump), 1), "Conviction_Score": round(float(ce_cr * 0.1 + max(oi_jump, 0) * 0.5 + (25.0 if ce_sq_legs else 0.0)), 2)})

        if (is_buy(atm_pe) or is_buy(otm_pe) or is_squeeze(atm_pe) or is_squeeze(otm_pe)) and is_write(atm_ce) and clv <= 0.40 and ("Short Buildup" in oi_sig or "Long Unwinding" in oi_sig):
            pe_cr = round(float(atm_pe["Cr"] + otm_pe["Cr"]), 2)
            oi_jump = (otm_pe["ChngInOpnIntrst"] / max(float(otm_pe["OpnIntrst"] - otm_pe["ChngInOpnIntrst"]), 1.0)) * 100
            if pe_cr >= min_turnover_cr and (oi_jump >= 10.0 or bool(pe_sq_legs)):
                results.append({"Sym": sym, "Expiry": near_exp, "Spot": round(float(spot), 2), "Bias": "🔴 BEARISH", "Squeeze_Alert": pe_sq_badge, "Support_Wall": fmt_k(atm_k), "Trigger_Level": fmt_k(otm_pe_k), "Recommended_Strike": f"{fmt_k(otm_pe_k)} PE @ ₹{otm_pe['ClsPric']}", "Opt_Turnover_Cr": pe_cr, "OTM_OI_Chg": int(otm_pe["ChngInOpnIntrst"]), "OTM_OI_Jump%": round(float(oi_jump), 1), "Conviction_Score": round(float(pe_cr * 0.1 + max(oi_jump, 0) * 0.5 + (25.0 if pe_sq_legs else 0.0)), 2)})

    out = pd.DataFrame(results)
    if not out.empty:
        out = out.sort_values("Conviction_Score", ascending=False).head(top_n).reset_index(drop=True)
    return out

def build_straddle_and_shift(day_fo, prev_fo, sym, spot, trade_dt):
    opts = day_fo[(day_fo["TckrSymb"].astype(str).str.strip() == sym) & (day_fo["OptnTp"].isin(["CE", "PE"])) & (day_fo["XpryDt"] > trade_dt)].copy()
    if opts.empty:
        return None
    exp = opts["XpryDt"].min()
    sub = opts[opts["XpryDt"] == exp].copy()
    ce, pe = sub[sub["OptnTp"] == "CE"].copy(), sub[sub["OptnTp"] == "PE"].copy()
    if ce.empty or pe.empty:
        return None
    all_strikes = sorted(set(ce["StrkPric"]).intersection(set(pe["StrkPric"])))
    if not all_strikes:
        return None
    atm_k = min(all_strikes, key=lambda s: abs(s - spot))
    ce_atm_row, pe_atm_row = ce[ce["StrkPric"] == atm_k].iloc[0], pe[pe["StrkPric"] == atm_k].iloc[0]
    straddle_px = round(float(ce_atm_row["ClsPric"] + pe_atm_row["ClsPric"]), 2)
    prev_straddle = float(ce_atm_row["PrvsClsgPric"] + pe_atm_row["PrvsClsgPric"])
    straddle_chg_pct = round(((straddle_px - prev_straddle) / prev_straddle) * 100, 2) if prev_straddle > 0 else 0.0
    exp_move_pct = round((straddle_px / spot) * 100, 2) if spot > 0 else 0.0
    ce_wall, pe_wall = ce.loc[ce["OpnIntrst"].idxmax(), "StrkPric"], pe.loc[pe["OpnIntrst"].idxmax(), "StrkPric"]
    fmt_k = lambda k: int(k) if float(k).is_integer() else round(float(k), 2)

    wall_shift, squeeze_alert = "Need 2+ Days", "—"
    if not prev_fo.empty:
        p_sub = prev_fo[(prev_fo["TckrSymb"].astype(str).str.strip() == sym) & (prev_fo["XpryDt"] == exp) & (prev_fo["OptnTp"].isin(["CE", "PE"]))]
        p_ce, p_pe = p_sub[p_sub["OptnTp"] == "CE"], p_sub[p_sub["OptnTp"] == "PE"]
        if not p_ce.empty and not p_pe.empty:
            prev_ce_wall, prev_pe_wall = p_ce.loc[p_ce["OpnIntrst"].idxmax(), "StrkPric"], p_pe.loc[p_pe["OpnIntrst"].idxmax(), "StrkPric"]
            ce_dir = "⬆️" if ce_wall > prev_ce_wall else ("⬇️" if ce_wall < prev_ce_wall else "➡️")
            pe_dir = "⬆️" if pe_wall > prev_pe_wall else ("⬇️" if pe_wall < prev_pe_wall else "➡️")
            wall_shift = f"Res {fmt_k(prev_ce_wall)}{ce_dir}{fmt_k(ce_wall)} | Sup {fmt_k(prev_pe_wall)}{pe_dir}{fmt_k(pe_wall)}"
    sub["Opt_Chg%"] = np.where(sub["PrvsClsgPric"] > 0, ((sub["ClsPric"] - sub["PrvsClsgPric"]) / sub["PrvsClsgPric"]) * 100, 0.0)
    lot_sz = float(sub["NewBrdLotQty"].iloc[0]) if ("NewBrdLotQty" in sub.columns and pd.notna(sub["NewBrdLotQty"].iloc[0]) and float(sub["NewBrdLotQty"].iloc[0]) > 0) else 25.0
    prev_oi = sub["OpnIntrst"] - sub["ChngInOpnIntrst"]
    oi_drop_pct = np.where(prev_oi > 0, (-sub["ChngInOpnIntrst"] / prev_oi) * 100, 0.0)

    # Only flag ATM/OTM strikes (CE >= 99% Spot, PE <= 101% Spot) with >= 25 lots unwound & >= 10% OI drop
    valid_zone = np.where(sub["OptnTp"] == "CE", sub["StrkPric"] >= spot * 0.99, sub["StrkPric"] <= spot * 1.01)
    sq = sub[
        valid_zone &
        (sub["Opt_Chg%"] >= 15.0) &
        (sub["ChngInOpnIntrst"] <= -(lot_sz * 25)) &
        (oi_drop_pct >= 10.0)
    ]
    if not sq.empty:
        top_sq = sq.sort_values("ChngInOpnIntrst", ascending=True).iloc[0]
        bias_tag = "BULLISH CE Squeeze" if top_sq["OptnTp"] == "CE" else "BEARISH PE Squeeze"
        squeeze_alert = f"🔥 {bias_tag}: {fmt_k(top_sq['StrkPric'])} {top_sq['OptnTp']} (+{top_sq['Opt_Chg%']:.0f}%, OI {int(top_sq['ChngInOpnIntrst']):,})"
    return {"Symbol": sym, "Expiry": exp, "Spot": round(float(spot), 2), "ATM_Strike": fmt_k(atm_k), "Straddle_₹": straddle_px, "Straddle_Chg%": straddle_chg_pct, "Expected_Move%": f"±{exp_move_pct}%", "Expected_Range": f"{round(spot - straddle_px, 1)} – {round(spot + straddle_px, 1)}", "OI_Wall_Shift (T-1 → T)": wall_shift, "Writer_Squeeze_Trap": squeeze_alert}

# ==============================================================================
# AUTOMATED INDEX EOD TRAP & FYERS EXECUTION HELPERS (NON-DESTRUCTIVE ADD-ON)
# ==============================================================================
INDEX_LOT_SIZES = {
    "NIFTY": 75,
    "BANKNIFTY": 30,
    "FINNIFTY": 65,
    "MIDCPNIFTY": 120,
    "NIFTYNXT50": 25,
    "SENSEX": 20,
    "BANKEX": 30
}

INDEX_SPOT_FYERS = {
    "NIFTY": "NSE:NIFTY50-INDEX",
    "BANKNIFTY": "NSE:NIFTYBANK-INDEX",
    "FINNIFTY": "NSE:FINNIFTY-INDEX",
    "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX",
    "NIFTYNXT50": "NSE:NIFTYNXT50-INDEX",
    "SENSEX": "BSE:SENSEX-INDEX",
    "BANKEX": "BSE:BANKEX-INDEX"
}

def format_fyers_option_symbol(sym, expiry_str, strike, opt_tp, all_expiries_for_sym):
    """Builds NSE or BSE Fyers option symbol (auto-detects BSE for SENSEX/BANKEX & Monthly vs Weekly)."""
    exch = "BSE" if sym in ("SENSEX", "BANKEX") else "NSE"
    dt_exp = pd.to_datetime(expiry_str)
    yy = dt_exp.strftime("%y")
    k_str = str(int(strike)) if float(strike).is_integer() else str(round(float(strike), 2))
    same_ym = [e for e in all_expiries_for_sym if pd.to_datetime(e).strftime("%Y-%m") == dt_exp.strftime("%Y-%m")]
    is_monthly = (expiry_str == max(same_ym)) if same_ym else True
    if is_monthly:
        mmm = dt_exp.strftime("%b").upper()
        return f"{exch}:{sym}{yy}{mmm}{k_str}{opt_tp}"
    m_code = {10: "O", 11: "N", 12: "D"}.get(dt_exp.month, str(dt_exp.month))
    dd = dt_exp.strftime("%d")
    return f"{exch}:{sym}{yy}{m_code}{dd}{k_str}{opt_tp}"

def extract_index_eod_traps(active_fo, idx_sym, exp_dt, spot_px=None, allowed_strikes=None, scope_mode="selected"):
    """Finds top trapped CE & PE Option Writing strikes using either Selected Strikes or ATM Zone (±1.5%)."""
    sub = active_fo[
        (active_fo["FinInstrmTp"] == "IDO") &
        (active_fo["TckrSymb"].astype(str).str.strip() == idx_sym) &
        (active_fo["XpryDt"] == exp_dt) &
        (active_fo["OptnTp"].isin(["CE", "PE"]))
    ].copy()
    if sub.empty:
        return None

    sub["Strk_Clean"] = sub["StrkPric"].apply(lambda x: int(x) if float(x).is_integer() else round(float(x), 2))
    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)

    # Full-chain OI walls for broad structural context
    ce_all = sub[sub["OptnTp"] == "CE"]
    pe_all = sub[sub["OptnTp"] == "PE"]
    if ce_all.empty or pe_all.empty:
        return None
    ce_wall_full = fmt_k(ce_all.loc[ce_all["OpnIntrst"].idxmax(), "StrkPric"])
    pe_wall_full = fmt_k(pe_all.loc[pe_all["OpnIntrst"].idxmax(), "StrkPric"])

    # Apply chosen scope filter (float-safe match against picked_strikes)
    if scope_mode == "selected" and allowed_strikes:
        target_ks = [float(x) for x in allowed_strikes]
        sub_focus = sub[sub["StrkPric"].astype(float).round(2).isin([round(x, 2) for x in target_ks])].copy()
    elif spot_px and spot_px > 0:
        sub_focus = sub[(sub["StrkPric"].astype(float) >= float(spot_px) * 0.985) & (sub["StrkPric"].astype(float) <= float(spot_px) * 1.015)].copy()
    else:
        sub_focus = sub.copy()

    if sub_focus.empty:
        sub_focus = sub.copy()

    sub_focus["Chg%"] = np.where(sub_focus["PrvsClsgPric"] > 0, ((sub_focus["ClsPric"] - sub_focus["PrvsClsgPric"]) / sub_focus["PrvsClsgPric"]) * 100, 0.0)
    sub_focus["Is_Writing"] = (sub_focus["Chg%"] < 0) & (sub_focus["ChngInOpnIntrst"] > 0)

    ce_df = sub_focus[sub_focus["OptnTp"] == "CE"].copy()
    pe_df = sub_focus[sub_focus["OptnTp"] == "PE"].copy()
    if ce_df.empty or pe_df.empty:
        return None

    ce_wr = ce_df[ce_df["Is_Writing"]]
    pe_wr = pe_df[pe_df["Is_Writing"]]

    top_ce = (ce_wr if not ce_wr.empty else ce_df).sort_values("ChngInOpnIntrst", ascending=False).iloc[0]
    top_pe = (pe_wr if not pe_wr.empty else pe_df).sort_values("ChngInOpnIntrst", ascending=False).iloc[0]

    all_exps = sorted(active_fo[active_fo["TckrSymb"].astype(str).str.strip() == idx_sym]["XpryDt"].unique())
    if idx_sym in ("SENSEX", "BANKEX") and "FinInstrmNm" in top_ce and pd.notna(top_ce["FinInstrmNm"]):
        ce_fsym = f"BSE:{str(top_ce['FinInstrmNm']).strip()}"
        pe_fsym = f"BSE:{str(top_pe['FinInstrmNm']).strip()}"
    else:
        ce_fsym = format_fyers_option_symbol(idx_sym, exp_dt, top_ce["StrkPric"], "CE", all_exps)
        pe_fsym = format_fyers_option_symbol(idx_sym, exp_dt, top_pe["StrkPric"], "PE", all_exps)

    return {
        "idx": idx_sym,
        "expiry": exp_dt,
        "ce_strike": fmt_k(top_ce["StrkPric"]),
        "ce_eod_close": round(float(top_ce["ClsPric"]), 2),
        "ce_oi_chg": int(top_ce["ChngInOpnIntrst"]),
        "ce_writing": bool(top_ce["Is_Writing"]),
        "ce_fsym": ce_fsym,
        "pe_strike": fmt_k(top_pe["StrkPric"]),
        "pe_eod_close": round(float(top_pe["ClsPric"]), 2),
        "pe_oi_chg": int(top_pe["ChngInOpnIntrst"]),
        "pe_writing": bool(top_pe["Is_Writing"]),
        "pe_fsym": pe_fsym,
        "ce_wall": ce_wall_full,
        "pe_wall": pe_wall_full,
    }

def evaluate_index_playbook(trap_info, ce_ltp, pe_ltp, ce_15m_close=None, pe_15m_close=None):
    """Applies the 4-Quadrant Green Line Playbook + 15m candle filter."""
    ce_line = trap_info["ce_eod_close"]
    pe_line = trap_info["pe_eod_close"]
    ce_above = ce_ltp > ce_line
    pe_above = pe_ltp > pe_line

    if ce_above and not pe_above:
        regime = "🟢 BULLISH SQUEEZE (CE Above EOD Line | PE Below EOD Line)"
        action = "BUY_CE"
        target_sym = trap_info["ce_fsym"]
        strike_lbl = f"{trap_info['ce_strike']} CE"
        eod_line = ce_line
        live_px = ce_ltp
        c15_ok = (ce_15m_close is not None and ce_15m_close > ce_line)
        dist_pct = ((live_px - eod_line) / eod_line * 100) if eod_line > 0 else 0.0
        entry_zone = f"₹{round(eod_line * 1.02, 2)} – ₹{round(eod_line * 1.12, 2)} (Retest near ₹{eod_line})"
        stop_loss = round(eod_line * 0.96, 2)
        target_1 = round(eod_line * 1.30, 2)
        target_2 = round(eod_line * 1.50, 2)
    elif pe_above and not ce_above:
        regime = "🔴 BEARISH BREAKDOWN (PE Above EOD Line | CE Below EOD Line)"
        action = "BUY_PE"
        target_sym = trap_info["pe_fsym"]
        strike_lbl = f"{trap_info['pe_strike']} PE"
        eod_line = pe_line
        live_px = pe_ltp
        c15_ok = (pe_15m_close is not None and pe_15m_close > pe_line)
        dist_pct = ((live_px - eod_line) / eod_line * 100) if eod_line > 0 else 0.0
        entry_zone = f"₹{round(eod_line * 1.02, 2)} – ₹{round(eod_line * 1.12, 2)} (Retest near ₹{eod_line})"
        stop_loss = round(eod_line * 0.96, 2)
        target_1 = round(eod_line * 1.30, 2)
        target_2 = round(eod_line * 1.50, 2)
    elif not ce_above and not pe_above:
        return {
            "regime": "🟡 CHOP / THETA DECAY (Both CE & PE Below EOD Line)",
            "action": "NO_TRADE", "strike_lbl": "—", "target_sym": "",
            "eod_line": 0.0, "live_px": 0.0, "dist_pct": 0.0,
            "c15_ok": False, "entry_zone": "Sit Out — Option Sellers Winning",
            "stop_loss": 0.0, "target_1": 0.0, "target_2": 0.0, "chase_guard": False
        }
    else:
        return {
            "regime": "⚠️ HIGH VOLATILITY EXPANSION (Both CE & PE Above EOD Line)",
            "action": "NO_TRADE", "strike_lbl": "—", "target_sym": "",
            "eod_line": 0.0, "live_px": 0.0, "dist_pct": 0.0,
            "c15_ok": False, "entry_zone": "Avoid — Dual IV Spike",
            "stop_loss": 0.0, "target_1": 0.0, "target_2": 0.0, "chase_guard": False
        }

    chase_guard = dist_pct > 35.0
    return {
        "regime": regime,
        "action": action,
        "strike_lbl": strike_lbl,
        "target_sym": target_sym,
        "eod_line": eod_line,
        "live_px": round(live_px, 2),
        "dist_pct": round(dist_pct, 2),
        "c15_ok": c15_ok,
        "entry_zone": entry_zone,
        "stop_loss": stop_loss,
        "target_1": target_1,
        "target_2": target_2,
        "chase_guard": chase_guard
    }
# ==============================================================================
# TOP 8 F&O STOCKS EOD TRAP RANKER & BATCH SCANNER HELPERS
# ==============================================================================
def rank_top_fo_stocks(active_fo, top_n=8, eq_ref_df=None):
    """Filters ~200 F&O stocks down to the Top N highest-conviction ATM/near-OTM seller traps."""
    if active_fo is None or active_fo.empty:
        return pd.DataFrame(), {}

    # Build Spot lookup from Stock Futures (STF) first, then Equity Cash (eq_ref_df)
    spot_lookup = {}
    stf = active_fo[active_fo["FinInstrmTp"] == "STF"].copy()
    if not stf.empty:
        stf["Sym"] = stf["TckrSymb"].astype(str).str.strip()
        near_f = stf.sort_values("XpryDt").groupby("Sym", as_index=False).first()
        spot_lookup.update(dict(zip(near_f["Sym"], near_f["ClsPric"].astype(float))))
    if eq_ref_df is not None and not eq_ref_df.empty and "TckrSymb" in eq_ref_df.columns:
        eq_tmp = eq_ref_df.copy()
        eq_tmp["Sym"] = eq_tmp["TckrSymb"].astype(str).str.strip()
        spot_lookup.update(dict(zip(eq_tmp["Sym"], eq_tmp["ClsPric"].astype(float))))

    sto = active_fo[
        (active_fo["FinInstrmTp"] == "STO") &
        (active_fo["OptnTp"].isin(["CE", "PE"]))
    ].copy()
    if sto.empty:
        return pd.DataFrame(), {}

    sto["Sym"] = sto["TckrSymb"].astype(str).str.strip()
    sto["Chg%"] = np.where(sto["PrvsClsgPric"] > 0, ((sto["ClsPric"] - sto["PrvsClsgPric"]) / sto["PrvsClsgPric"]) * 100, 0.0)
    sto["Is_Writing"] = (sto["Chg%"] < 0) & (sto["ChngInOpnIntrst"] > 0)

    near_exps = sto.groupby("Sym")["XpryDt"].min().reset_index().rename(columns={"XpryDt": "NearExp"})
    sto = sto.merge(near_exps, on="Sym")
    sto = sto[sto["XpryDt"] == sto["NearExp"]].copy()

    # Map true Spot price & filter strictly to ATM / near-OTM (±4% of Spot)
    sto["True_Spot"] = sto["Sym"].map(spot_lookup).fillna(sto.get("UndrlygPric", 0.0)).astype(float)
    sto = sto[(sto["True_Spot"] > 0) & (sto["StrkPric"] >= sto["True_Spot"] * 0.96) & (sto["StrkPric"] <= sto["True_Spot"] * 1.04)].copy()

    lot_col = next((c for c in ["NewBrdLotQty", "BrdLotQty", "MinLotQty"] if c in sto.columns), None)

    rows = []
    trap_map = {}
    for sym, grp in sto.groupby("Sym"):
        tot_val_cr = grp["TtlTrfVal"].sum() / 1e7 if "TtlTrfVal" in grp.columns else 0.0
        net_otm_oi_chg = int(grp["ChngInOpnIntrst"].sum())
        if net_otm_oi_chg <= 0:
            continue

        ce_g = grp[grp["OptnTp"] == "CE"]
        pe_g = grp[grp["OptnTp"] == "PE"]
        if ce_g.empty or pe_g.empty:
            continue

        ce_wr = ce_g[ce_g["Is_Writing"]]
        pe_wr = pe_g[pe_g["Is_Writing"]]
        top_ce = (ce_wr if not ce_wr.empty else ce_g).sort_values("ChngInOpnIntrst", ascending=False).iloc[0]
        top_pe = (pe_wr if not pe_wr.empty else pe_g).sort_values("ChngInOpnIntrst", ascending=False).iloc[0]

        lot_qty = int(top_ce[lot_col]) if (lot_col and pd.notna(top_ce[lot_col]) and int(top_ce[lot_col]) > 0) else 500
        exp_str = str(top_ce["NearExp"])
        all_exps = sorted(active_fo[active_fo["TckrSymb"].astype(str).str.strip() == sym]["XpryDt"].unique())
        ce_fsym = format_fyers_option_symbol(sym, exp_str, top_ce["StrkPric"], "CE", all_exps)
        pe_fsym = format_fyers_option_symbol(sym, exp_str, top_pe["StrkPric"], "PE", all_exps)

        fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)
        spot_v = round(float(top_ce["True_Spot"]), 2)
        score = round((tot_val_cr * 0.4) + (net_otm_oi_chg / max(lot_qty, 1)) * 0.6, 1)

        rows.append({
            "Stock": sym,
            "Expiry": exp_str,
            "Spot": spot_v,
            "Lot_Size": lot_qty,
            "Turnover_Cr": round(tot_val_cr, 1),
            "Net_ATM_OI_Chg": net_otm_oi_chg,
            "CE_Trap_Strike": f"{fmt_k(top_ce['StrkPric'])} CE @ ₹{round(float(top_ce['ClsPric']), 2)}",
            "PE_Trap_Strike": f"{fmt_k(top_pe['StrkPric'])} PE @ ₹{round(float(top_pe['ClsPric']), 2)}",
            "Score": score
        })
        trap_map[sym] = {
            "idx": sym,
            "expiry": exp_str,
            "lot_size": lot_qty,
            "ce_strike": fmt_k(top_ce["StrkPric"]),
            "ce_eod_close": round(float(top_ce["ClsPric"]), 2),
            "ce_oi_chg": int(top_ce["ChngInOpnIntrst"]),
            "ce_fsym": ce_fsym,
            "pe_strike": fmt_k(top_pe["StrkPric"]),
            "pe_eod_close": round(float(top_pe["ClsPric"]), 2),
            "pe_oi_chg": int(top_pe["ChngInOpnIntrst"]),
            "pe_fsym": pe_fsym,
        }

    if not rows:
        return pd.DataFrame(), {}
    ranked_df = pd.DataFrame(rows).sort_values(["Turnover_Cr", "Score"], ascending=False).head(top_n).reset_index(drop=True)
    return ranked_df, trap_map

    # Pick near-month expiry per stock
    near_exps = sto.groupby("Sym")["XpryDt"].min().reset_index().rename(columns={"XpryDt": "NearExp"})
    sto = sto.merge(near_exps, on="Sym")
    sto = sto[sto["XpryDt"] == sto["NearExp"]].copy()

    # Keep ATM/near-OTM zone (±4% of Underlying Spot)
    if "UndrlygPric" in sto.columns:
        sto = sto[(sto["UndrlygPric"] > 0) & (sto["StrkPric"] >= sto["UndrlygPric"] * 0.96) & (sto["StrkPric"] <= sto["UndrlygPric"] * 1.04)].copy()

    rows = []
    trap_map = {}
    for sym, grp in sto.groupby("Sym"):
        tot_val_cr = grp["TtlTrfVal"].sum() / 1e7 if "TtlTrfVal" in grp.columns else 0.0
        net_otm_oi_chg = int(grp["ChngInOpnIntrst"].sum())
        if net_otm_oi_chg <= 0:
            continue  # Filters out weak negative-OI traps like TITAN

        ce_g = grp[grp["OptnTp"] == "CE"]
        pe_g = grp[grp["OptnTp"] == "PE"]
        if ce_g.empty or pe_g.empty:
            continue

        ce_wr = ce_g[ce_g["Is_Writing"]]
        pe_wr = pe_g[pe_g["Is_Writing"]]
        top_ce = (ce_wr if not ce_wr.empty else ce_g).sort_values("ChngInOpnIntrst", ascending=False).iloc[0]
        top_pe = (pe_wr if not pe_wr.empty else pe_g).sort_values("ChngInOpnIntrst", ascending=False).iloc[0]

        lot_qty = int(top_ce["NewBrdLotQty"]) if ("NewBrdLotQty" in top_ce and pd.notna(top_ce["NewBrdLotQty"]) and int(top_ce["NewBrdLotQty"]) > 0) else 500
        exp_str = str(top_ce["NearExp"])
        all_exps = sorted(active_fo[active_fo["TckrSymb"].astype(str).str.strip() == sym]["XpryDt"].unique())
        ce_fsym = format_fyers_option_symbol(sym, exp_str, top_ce["StrkPric"], "CE", all_exps)
        pe_fsym = format_fyers_option_symbol(sym, exp_str, top_pe["StrkPric"], "PE", all_exps)

        fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)
        spot_v = round(float(top_ce["UndrlygPric"]), 2) if "UndrlygPric" in top_ce else 0.0

        # Conviction score combines turnover liquidity + positive OI buildup
        score = round((tot_val_cr * 0.4) + (net_otm_oi_chg / max(lot_qty, 1)) * 0.6, 1)

        rows.append({
            "Stock": sym,
            "Expiry": exp_str,
            "Spot": spot_v,
            "Lot_Size": lot_qty,
            "Turnover_Cr": round(tot_val_cr, 1),
            "Net_ATM_OI_Chg": net_otm_oi_chg,
            "CE_Trap_Strike": f"{fmt_k(top_ce['StrkPric'])} CE @ ₹{round(float(top_ce['ClsPric']), 2)}",
            "PE_Trap_Strike": f"{fmt_k(top_pe['StrkPric'])} PE @ ₹{round(float(top_pe['ClsPric']), 2)}",
            "Score": score
        })
        trap_map[sym] = {
            "idx": sym,
            "expiry": exp_str,
            "lot_size": lot_qty,
            "ce_strike": fmt_k(top_ce["StrkPric"]),
            "ce_eod_close": round(float(top_ce["ClsPric"]), 2),
            "ce_oi_chg": int(top_ce["ChngInOpnIntrst"]),
            "ce_fsym": ce_fsym,
            "pe_strike": fmt_k(top_pe["StrkPric"]),
            "pe_eod_close": round(float(top_pe["ClsPric"]), 2),
            "pe_oi_chg": int(top_pe["ChngInOpnIntrst"]),
            "pe_fsym": pe_fsym,
        }

    if not rows:
        return pd.DataFrame(), {}
    ranked_df = pd.DataFrame(rows).sort_values(["Turnover_Cr", "Score"], ascending=False).head(top_n).reset_index(drop=True)
    return ranked_df, trap_map
# ==============================================================================
# PART 1: ENGINE FOR INDEX1 & STOCKS1 (4-TAB POSITIONAL & OPTION SCANNER)
# ==============================================================================
def compute_scanner_1_tables(fo_df, target_dt, is_index=False, strict_mode=False):
    """Builds the 4-Tab Positional & Option Buying dataset from multi-day F&O Bhavcopy."""
    if fo_df is None or fo_df.empty or "FinInstrmTp" not in fo_df.columns:
        return pd.DataFrame(), pd.DataFrame()

    inst_fut = "IDF" if is_index else "STF"
    inst_opt = "IDO" if is_index else "STO"
    massive_pct = 30.0 if strict_mode else 20.0
    coil_lim = 1.0 if strict_mode else 2.5
    oi_3d_lim = 15.0 if strict_mode else 5.0
    min_score = 6 if strict_mode else 4
    pcr_bull = 1.30 if strict_mode else 1.25
    pcr_bear = 0.60 if strict_mode else 0.65

    df = fo_df[fo_df["TradDt"] <= target_dt].copy()
    df["TckrSymb"] = df["TckrSymb"].astype(str).str.strip()

    f_df = df[(df["FinInstrmTp"] == inst_fut) & (df["XpryDt"] >= df["TradDt"])].copy()
    if f_df.empty:
        return pd.DataFrame(), pd.DataFrame()

    f_df = f_df.sort_values(["TckrSymb", "TradDt", "XpryDt"]).drop_duplicates(subset=["TckrSymb", "TradDt"], keep="first").copy()
    g_c = f_df.groupby("TckrSymb")["ClsPric"]
    g_o = f_df.groupby("TckrSymb")["OpnIntrst"]

    for col_n, lag in [("1D_CHG_%", 1), ("3D_CHG_%", 3), ("5D_CHG_%", 5), ("20D_CHG_%", 20), ("22D_CHG_%", 22)]:
        prev_c = g_c.shift(lag)
        f_df[col_n] = np.where(prev_c > 0, ((f_df["ClsPric"] - prev_c) / prev_c) * 100.0, np.nan)

    prev_o1 = g_o.shift(1)
    prev_o3 = g_o.shift(3)
    f_df["FUT_OI_CHG_%"] = np.where(prev_o1 > 0, ((f_df["OpnIntrst"] - prev_o1) / prev_o1) * 100.0, 0.0)
    f_df["3D_OI_CHG_%"] = np.where(prev_o3 > 0, ((f_df["OpnIntrst"] - prev_o3) / prev_o3) * 100.0, np.nan)

    lat_f = f_df[f_df["TradDt"] == target_dt].copy().reset_index(drop=True)
    if lat_f.empty:
        return pd.DataFrame(), pd.DataFrame()

    lat_f = lat_f.rename(columns={
        "TckrSymb": "SYMBOL", "ClsPric": "CLOSE", "HghPric": "HIGH",
        "LwPric": "LOW", "OpnIntrst": "OPEN_INT", "ChngInOpnIntrst": "CHG_IN_OI"
    })

    o_df = df[(df["FinInstrmTp"] == inst_opt) & (df["TradDt"] == target_dt) & (df["XpryDt"] > target_dt) & (df["OpnIntrst"] > 0)].copy()
    if o_df.empty:
        return pd.DataFrame(), pd.DataFrame()

    if is_index:
        weekly_syms = ["NIFTY", "SENSEX"]
        wk_frames = []
        for ws in weekly_syms:
            w_exps = o_df[o_df["TckrSymb"] == ws]["XpryDt"]
            if not w_exps.empty:
                wk_frames.append(o_df[(o_df["TckrSymb"] == ws) & (o_df["XpryDt"] == w_exps.min())])
        other_o = o_df[~o_df["TckrSymb"].isin(weekly_syms)].copy()
        if not other_o.empty:
            other_o["YM"] = pd.to_datetime(other_o["XpryDt"]).dt.to_period("M")
            monthly_exp = other_o.groupby(["TckrSymb", "YM"])["XpryDt"].transform("max")
            other_m = other_o[other_o["XpryDt"] == monthly_exp]
            near_other = other_m.sort_values("XpryDt").drop_duplicates("TckrSymb").set_index("TckrSymb")["XpryDt"]
            other_f = other_m[other_m["XpryDt"] == other_m["TckrSymb"].map(near_other)]
        else:
            other_f = pd.DataFrame()
        o_df = pd.concat(wk_frames + [other_f], ignore_index=True)
        near_exp = o_df.sort_values("XpryDt").drop_duplicates("TckrSymb").set_index("TckrSymb")["XpryDt"]
        o_df = o_df[o_df["XpryDt"] == o_df["TckrSymb"].map(near_exp)].copy()

    o_df = o_df.rename(columns={
        "TckrSymb": "SYMBOL", "StrkPric": "STRIKE", "OptnTp": "OPTION_TYP",
        "ClsPric": "CLOSE", "OpnIntrst": "OPEN_INT", "ChngInOpnIntrst": "CHG_IN_OI"
    })
    o_df["PREV_OI"] = o_df["OPEN_INT"] - o_df["CHG_IN_OI"]
    o_df["OI_CHG_%"] = np.where(o_df["PREV_OI"] > 0, (o_df["CHG_IN_OI"] / o_df["PREV_OI"]) * 100.0, 0.0)
    o_df["OI_ACTION"] = "Neutral"
    o_df.loc[o_df["OI_CHG_%"] >= 5.0, "OI_ACTION"] = "Addition"
    o_df.loc[(o_df["OI_CHG_%"] >= massive_pct) | ((o_df["PREV_OI"] <= 0) & (o_df["CHG_IN_OI"] > 0)), "OI_ACTION"] = "Massive Addition"
    o_df.loc[o_df["OI_CHG_%"] <= -5.0, "OI_ACTION"] = "Windup"
    o_df.loc[o_df["OI_CHG_%"] <= -massive_pct, "OI_ACTION"] = "Massive Windup"

    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)
    records = []

    for _, r in lat_f.iterrows():
        sym = r["SYMBOL"]
        spot = float(r["CLOSE"])
        chg1 = float(r["1D_CHG_%"]) if pd.notna(r["1D_CHG_%"]) else 0.0
        chg3 = float(r["3D_CHG_%"]) if pd.notna(r["3D_CHG_%"]) else 0.0
        fut_oi_1d = float(r["FUT_OI_CHG_%"]) if pd.notna(r["FUT_OI_CHG_%"]) else 0.0
        fut_oi_3d = float(r["3D_OI_CHG_%"]) if pd.notna(r["3D_OI_CHG_%"]) else 0.0

        sub_o = o_df[o_df["SYMBOL"] == sym]
        if sub_o.empty:
            continue

        ce = sub_o[sub_o["OPTION_TYP"] == "CE"].copy()
        pe = sub_o[sub_o["OPTION_TYP"] == "PE"].copy()
        if ce.empty or pe.empty:
            continue

        tot_ce_oi = float(ce["OPEN_INT"].sum())
        tot_pe_oi = float(pe["OPEN_INT"].sum())
        pcr = round(tot_pe_oi / tot_ce_oi, 2) if tot_ce_oi > 0 else 0.0

        net_ce_chg = float(ce["CHG_IN_OI"].sum())
        net_pe_chg = float(pe["CHG_IN_OI"].sum())

        call_wall_k = fmt_k(ce.loc[ce["OPEN_INT"].idxmax(), "STRIKE"])
        put_floor_k = fmt_k(pe.loc[pe["OPEN_INT"].idxmax(), "STRIKE"])
        call_wall = f"{call_wall_k} CE"
        put_floor = f"{put_floor_k} PE"

        all_k = sorted(sub_o["STRIKE"].unique())
        min_pain, max_pain = float("inf"), all_k[0]
        for k in all_k:
            pain = ((k - ce["STRIKE"]).clip(lower=0) * ce["OPEN_INT"]).sum() + ((pe["STRIKE"] - k).clip(lower=0) * pe["OPEN_INT"]).sum()
            if pain < min_pain:
                min_pain, max_pain = pain, k
        max_pain = fmt_k(max_pain)

        ce_act = ce[ce["OI_ACTION"] != "Neutral"].copy()
        ce_act["ABS_OI"] = ce_act["CHG_IN_OI"].abs()
        pe_act = pe[pe["OI_ACTION"] != "Neutral"].copy()
        pe_act["ABS_OI"] = pe_act["CHG_IN_OI"].abs()

        top_ce_str = ", ".join([f"{fmt_k(x['STRIKE'])}CE ({x['OI_ACTION']})" for _, x in ce_act.sort_values("ABS_OI", ascending=False).head(3).iterrows()]) or "-"
        top_pe_str = ", ".join([f"{fmt_k(x['STRIKE'])}PE ({x['OI_ACTION']})" for _, x in pe_act.sort_values("ABS_OI", ascending=False).head(3).iterrows()]) or "-"

        ce_mass_wind = (ce["OI_ACTION"] == "Massive Windup").sum()
        pe_mass_wind = (pe["OI_ACTION"] == "Massive Windup").sum()
        ce_mass_add = (ce["OI_ACTION"] == "Massive Addition").sum()
        pe_mass_add = (pe["OI_ACTION"] == "Massive Addition").sum()

        oi_score = int((ce_mass_wind - ce_mass_add + pe_mass_add - pe_mass_wind) * 4)
        if chg1 > 0 and fut_oi_1d > 0:
            oi_score += 4
        elif chg1 < 0 and fut_oi_1d > 0:
            oi_score -= 4

        if chg1 > 1.5 and (oi_score >= 4 or pcr >= pcr_bull):
            sentiment = "STRONG BULLISH"
        elif chg1 < -1.5 and (oi_score <= -4 or pcr <= pcr_bear):
            sentiment = "STRONG BEARISH"
        elif chg1 > 0.4 and oi_score > 0:
            sentiment = "BULLISH"
        elif chg1 < -0.4 and oi_score < 0:
            sentiment = "BEARISH"
        elif (chg1 > 0 and chg3 < -1.0) or (chg1 < 0 and chg3 > 1.0):
            sentiment = "REVERSAL WATCH"
        else:
            sentiment = "NEUTRAL / SIDEWAYS"

        if pcr >= pcr_bull and net_pe_chg > 0 and net_ce_chg <= 0:
            inst_bias = "STRONG BULLISH (Heavy Put Writing)"
        elif pcr <= pcr_bear and net_ce_chg > 0 and net_pe_chg <= 0:
            inst_bias = "STRONG BEARISH (Heavy Call Writing)"
        elif net_pe_chg > 0 and net_ce_chg < 0:
            inst_bias = "BULLISH (Put Add + Call Unwind)"
        elif net_ce_chg > 0 and net_pe_chg < 0:
            inst_bias = "BEARISH (Call Add + Put Unwind)"
        elif net_ce_chg > 0 and net_pe_chg > 0 and 0.75 <= pcr <= 1.25:
            inst_bias = "RANGEBOUND (Short Strangle)"
        else:
            inst_bias = "NEUTRAL / MIXED"

        action, strike_pick, prem_pick, score, reason = "-", "-", 0.0, 0, "-"
        ce_unwind_any = (ce["OI_ACTION"].isin(["Windup", "Massive Windup"])).any()
        pe_unwind_any = (pe["OI_ACTION"].isin(["Windup", "Massive Windup"])).any()

        if chg1 >= 1.8 and (fut_oi_1d >= 2.0 or ce_unwind_any):
            ce_cand = ce[ce["STRIKE"] <= spot * 1.02].sort_values("STRIKE", ascending=False)
            pick = ce_cand.iloc[0] if not ce_cand.empty else ce.iloc[(ce["STRIKE"] - spot).abs().argsort()[:1]].iloc[0]
            strike_pick = f"{fmt_k(pick['STRIKE'])} CE"
            prem_pick = round(float(pick["CLOSE"]), 2)
            score = 8 if (fut_oi_1d >= 2.0 and ce_unwind_any) else 6
            if score >= min_score:
                action = "🟢 BUY CALL (CE)"
                tag = f"Fut Long (OI {fut_oi_1d:+.1f}%)" if fut_oi_1d >= 2.0 else f"Momentum +{chg1:.1f}%"
                reason = f"{tag} + CE Unwind" if ce_unwind_any else tag
        elif chg1 <= -1.8 and (fut_oi_1d >= 2.0 or pe_unwind_any):
            pe_cand = pe[pe["STRIKE"] >= spot * 0.98].sort_values("STRIKE", ascending=True)
            pick = pe_cand.iloc[0] if not pe_cand.empty else pe.iloc[(pe["STRIKE"] - spot).abs().argsort()[:1]].iloc[0]
            strike_pick = f"{fmt_k(pick['STRIKE'])} PE"
            prem_pick = round(float(pick["CLOSE"]), 2)
            score = -8 if (fut_oi_1d >= 2.0 and pe_unwind_any) else -6
            if abs(score) >= min_score:
                action = "🔴 BUY PUT (PE)"
                tag = f"Fut Short (OI {fut_oi_1d:+.1f}%)" if fut_oi_1d >= 2.0 else f"Momentum {chg1:.1f}%"
                reason = f"{tag} + PE Unwind" if pe_unwind_any else tag

        b_radar, b_level, r_notes = "⚪ NO COIL", "-", "-"
        dist_put = ((spot - float(put_floor_k)) / spot * 100.0) if spot > 0 else 99.0
        dist_call = ((float(call_wall_k) - spot) / spot * 100.0) if spot > 0 else 99.0

        if fut_oi_3d >= oi_3d_lim and chg3 <= -2.5:
            b_radar = "❄️ 3D STEALTH DISTRIBUTION"
            b_level = f"Below {fmt_k(r['LOW'])}"
            r_notes = f"3D Price {chg3:.1f}% with 3D Fut OI +{fut_oi_3d:.1f}%"
        elif fut_oi_3d >= oi_3d_lim and chg3 >= 2.5:
            b_radar = "🔥 3D INSTITUTIONAL ACCUMULATION"
            b_level = f"Above {fmt_k(r['HIGH'])}"
            r_notes = f"3D Price +{chg3:.1f}% with 3D Fut OI +{fut_oi_3d:.1f}%"
        elif 0 <= dist_put <= coil_lim and pcr < 1.0:
            b_radar = "🔻 IMMINENT DOWNSIDE BREAKDOWN"
            b_level = f"Below {put_floor_k}"
            r_notes = f"Spot within {dist_put:.1f}% of {put_floor_k} Put Floor + Call Resistance"
        elif 0 <= dist_call <= coil_lim and pcr >= 0.8:
            b_radar = "🚀 IMMINENT UPSIDE BREAKOUT"
            b_level = f"Above {call_wall_k}"
            r_notes = f"Spot within {dist_call:.1f}% of {call_wall_k} Call Wall + Put Support"

        records.append({
            **r.to_dict(),
            "OI_SCORE": oi_score, "SENTIMENT": sentiment,
            "TOP_CE": top_ce_str, "TOP_PE": top_pe_str,
            "ACTION": action, "STRIKE": strike_pick, "PREM": prem_pick,
            "SCORE": score, "REASON": reason,
            "PCR": pcr, "MAX_PAIN": max_pain,
            "PUT_FLOOR": put_floor, "CALL_WALL": call_wall,
            "NET_PE_CHG": net_pe_chg, "NET_CE_CHG": net_ce_chg,
            "INST_BIAS": inst_bias,
            "BREAKOUT_RADAR": b_radar, "BREAKOUT_LEVEL": b_level, "RADAR_NOTES": r_notes
        })

    out_fut = pd.DataFrame(records)
    return out_fut, o_df

def run_live_morning_scanner(fy_model, eq_df, fo_df, latest_dt, sec_map):
    """Scans all F&O stocks live and ranks them by a 100-point Morning Conviction Score with Fyers symbols."""
    from datetime import datetime
    import pytz

    ist = pytz.timezone("Asia/Kolkata")
    now = datetime.now(ist)
    cur_mins = now.hour * 60 + now.minute
    open_mins, close_mins = 9 * 60 + 15, 15 * 60 + 30

    mins_elapsed = 375 if (cur_mins < open_mins or cur_mins >= close_mins) else max(cur_mins - open_mins, 5)
    expected_vol_fraction = min(max((mins_elapsed / 375.0) * 1.6, 0.04), 1.0)

    base_eq = eq_df[eq_df["TradDt"] == latest_dt].copy()
    if base_eq.empty or fo_df.empty:
        return pd.DataFrame()

    is_fo_fallback = (base_eq["Exch"] == "NSE+BSE-FO").any()

    fut_sub = fo_df[(fo_df["TradDt"] == latest_dt) & (fo_df["FinInstrmTp"] == "STF") & (fo_df["XpryDt"] > latest_dt)].copy()
    fut_sub = fut_sub.sort_values("XpryDt").drop_duplicates("TckrSymb")
    fo_syms = sorted(fut_sub["TckrSymb"].unique())

    lot_map, fut_sym_map = {}, {}
    for _, r in fut_sub.iterrows():
        s = r["TckrSymb"]
        dt_e = pd.to_datetime(r["XpryDt"])
        fut_sym_map[s] = f"NSE:{s}{dt_e.strftime('%y%b').upper()}FUT"
        v_c, p_c, val_c = float(r.get("TtlTradgVol", 0)), float(r.get("ClsPric", 0)), float(r.get("TtlTrfVal", 0))
        calc_lot = round(val_c / (v_c * p_c)) if (v_c > 0 and p_c > 0 and val_c > 0) else 1.0
        lot_map[s] = max(int(calc_lot), 1)

    combined_queries = [f"NSE:{s}-EQ" for s in fo_syms] + [fut_sym_map[s] for s in fo_syms]
    live_data = {}
    for i in range(0, len(combined_queries), 50):
        batch = combined_queries[i:i+50]
        resp = fy_model.quotes({"symbols": ",".join(batch)})
        if resp.get("s") == "ok":
            for item in resp.get("d", []):
                live_data[item.get("n")] = item.get("v", {})

    avg_vol_map = eq_df.groupby("Sym")["Vol"].apply(lambda x: x.tail(5).mean()).to_dict()
    prev_close_map = dict(zip(base_eq["Sym"], base_eq["Close"]))
    prev_high_map = dict(zip(base_eq["Sym"], base_eq["High"]))
    prev_low_map = dict(zip(base_eq["Sym"], base_eq["Low"]))
    day_opts = fo_df[(fo_df["TradDt"] == latest_dt) & (fo_df["FinInstrmTp"] == "STO") & (fo_df["XpryDt"] > latest_dt)].copy()

    raw_rows = []
    for sym in fo_syms:
        sv = live_data.get(f"NSE:{sym}-EQ", {})
        fv = live_data.get(fut_sym_map[sym], {})

        ltp = float(sv.get("lp", 0.0))
        atp = float(sv.get("atp", 0.0))
        raw_vol = float(sv.get("volume", 0.0))
        fut_ltp = float(fv.get("lp", 0.0))

        lot_sz = lot_map.get(sym, 1)
        live_vol = (raw_vol / float(lot_sz)) if is_fo_fallback else raw_vol
        p_close = prev_close_map.get(sym, 0.0)
        avg_5d_vol = avg_vol_map.get(sym, 0.0)
        if ltp <= 0 or p_close <= 0 or avg_5d_vol <= 0:
            continue

        chg_pct = ((ltp - p_close) / p_close) * 100.0
        proj_vol_spike = (live_vol / expected_vol_fraction) / avg_5d_vol

        if fut_ltp > 0:
            basis_pct = ((fut_ltp - ltp) / ltp) * 100.0
            if chg_pct > 0 and basis_pct >= 0.15:
                fut_sig, fut_pts = f"🟢 Aggressive Fut Buy (+{basis_pct:.2f}%)", 15
            elif chg_pct < 0 and basis_pct <= 0.0:
                fut_sig, fut_pts = f"🔴 Aggressive Fut Short ({basis_pct:.2f}%)", 15
            else:
                fut_sig, fut_pts = f"⚪ Basis {basis_pct:+.2f}%", 5
        else:
            fut_sig, fut_pts = "⚪ Spot Move", 0

        if proj_vol_spike >= 1.5 and abs(chg_pct) >= 1.5:
            vwap_ok = (chg_pct > 0 and ltp > atp) or (chg_pct < 0 and ltp < atp)
            pdh_break = ltp > prev_high_map.get(sym, 999999) if chg_pct > 0 else ltp < prev_low_map.get(sym, 0)

            opt_side = "CE" if chg_pct > 0 else "PE"
            sub_o = day_opts[(day_opts["TckrSymb"] == sym) & (day_opts["OptnTp"] == opt_side)]
            strike_pick, fyers_opt_sym, eod_opt_close = "—", "", 0.0
            if not sub_o.empty:
                near_e = sub_o["XpryDt"].min()
                sub_e = sub_o[sub_o["XpryDt"] == near_e]
                atm_r = sub_e.iloc[(sub_e["StrkPric"] - ltp).abs().argsort()[:1]].iloc[0]
                k_val = int(atm_r["StrkPric"]) if float(atm_r["StrkPric"]).is_integer() else atm_r["StrkPric"]
                strike_pick = f"{k_val} {opt_side}"
                eod_opt_close = round(float(atm_r["ClsPric"]), 2)
                all_exps_s = sorted(sub_o["XpryDt"].unique())
                fyers_opt_sym = format_fyers_option_symbol(sym, str(near_e), atm_r["StrkPric"], opt_side, all_exps_s)

            vol_pts = min(proj_vol_spike, 6.0) * 5.0
            brk_pts = 15.0 if pdh_break else 0.0
            vwap_pts = 10.0 if vwap_ok else 0.0

            raw_rows.append({
                "Sym": sym,
                "Sector": sec_map.get(sym, "Other"),
                "Direction": "BULL" if chg_pct > 0 else "BEAR",
                "Live_LTP": round(ltp, 2),
                "Chg%": round(chg_pct, 2),
                "Proj_Vol_Spike": round(proj_vol_spike, 2),
                "Fut_Flow_Signal": fut_sig,
                "VWAP_Aligned": "✅ Above VWAP" if (chg_pct > 0 and vwap_ok) else ("✅ Below VWAP" if vwap_ok else "⚠️ Extended"),
                "Prev_Day_Break": "🚀 PDH Break" if (chg_pct > 0 and pdh_break) else ("🔻 PDL Break" if pdh_break else "Inside Range"),
                "ATM_Option_Pick": strike_pick,
                "EOD_Opt_Close": eod_opt_close,
                "Lot_Size": lot_sz,
                "Fyers_Opt_Sym": fyers_opt_sym,
                "_base_score": vol_pts + brk_pts + vwap_pts + fut_pts
            })

    out = pd.DataFrame(raw_rows)
    if out.empty:
        return out

    peer_counts = out.groupby(["Sector", "Direction"])["Sym"].transform("count")
    out["Sector_Peers"] = np.where(out["Sector"] == "Other", 1, peer_counts)
    sec_pts = np.where(out["Sector"] == "Other", 0.0, np.minimum((out["Sector_Peers"] - 1) * 10.0, 30.0))

    out["Conviction_Score"] = (out["_base_score"] + sec_pts).round(1)
    out = out.sort_values(by=["Conviction_Score", "Proj_Vol_Spike"], ascending=[False, False]).reset_index(drop=True)
    return out.drop(columns=["Direction", "_base_score"])

def render_scanner_1_tabs(fut_df, opt_df, key_prefix):
    """Renders the 4-Tab Positional & Option Buying UI cleanly inside index1 or stocks1."""
    if fut_df.empty:
        st.info("Upload multi-day NSE F&O Bhavcopy files (with Futures & Options) to populate all 4 scanner tabs.")
        return

    t1, t2, t3, t4 = st.tabs([
        "🎯 Next-Day Option Buying",
        "📊 EOD Movers & Sentiment",
        "🏛️ Institutional Bias & Strikes",
        "🚀 Breakout & 3D Radar"
    ])

    c1, c2 = t1.columns(2)
    c1.markdown("### 🟢 Next-Day CALL Buying (BUY CE)")
    ce_df = fut_df[fut_df["ACTION"] == "🟢 BUY CALL (CE)"].sort_values(by=["SCORE", "1D_CHG_%"], ascending=False)
    c1.dataframe(ce_df[["SYMBOL", "CLOSE", "HIGH", "STRIKE", "PREM", "SCORE", "REASON"]], use_container_width=True, hide_index=True)

    c2.markdown("### 🔴 Next-Day PUT Buying (BUY PE)")
    pe_df = fut_df[fut_df["ACTION"] == "🔴 BUY PUT (PE)"].sort_values(by=["SCORE", "1D_CHG_%"], ascending=[True, True])
    c2.dataframe(pe_df[["SYMBOL", "CLOSE", "LOW", "STRIKE", "PREM", "SCORE", "REASON"]], use_container_width=True, hide_index=True)

    col1, col2 = t2.columns(2)
    col1.markdown("### 🟢 Top Gainers (1D %)")
    col1.dataframe(fut_df.nlargest(8, "1D_CHG_%")[["SYMBOL", "CLOSE", "1D_CHG_%", "3D_CHG_%", "5D_CHG_%", "22D_CHG_%", "SENTIMENT"]], use_container_width=True, hide_index=True)
    col2.markdown("### 🔴 Top Losers (1D %)")
    col2.dataframe(fut_df.nsmallest(8, "1D_CHG_%")[["SYMBOL", "CLOSE", "1D_CHG_%", "3D_CHG_%", "5D_CHG_%", "22D_CHG_%", "SENTIMENT"]], use_container_width=True, hide_index=True)

    all_sents = ["STRONG BULLISH", "BULLISH", "STRONG BEARISH", "BEARISH", "REVERSAL WATCH", "NEUTRAL / SIDEWAYS"]
    s_filt = t2.multiselect("Filter by EOD Auto-Sentiment", all_sents, default=all_sents, key=f"{key_prefix}_sfilt")
    t2.dataframe(
        fut_df[fut_df["SENTIMENT"].isin(s_filt)].sort_values(by="1D_CHG_%", ascending=False, na_position="last")[
            ["SYMBOL", "SENTIMENT", "OI_SCORE", "CLOSE", "1D_CHG_%", "3D_CHG_%", "5D_CHG_%", "20D_CHG_%", "22D_CHG_%", "TOP_CE", "TOP_PE"]
        ],
        use_container_width=True, hide_index=True
    )

    t3.markdown("### 🏛️ Overall Institutional Bias (PCR, Max Pain & OI Walls)")
    biases = sorted(fut_df["INST_BIAS"].unique())
    b_filt = t3.multiselect("Filter Institutional Bias", biases, default=biases, key=f"{key_prefix}_bfilt")
    t3.dataframe(
        fut_df[fut_df["INST_BIAS"].isin(b_filt)].sort_values(by="PCR", ascending=False)[
            ["SYMBOL", "CLOSE", "1D_CHG_%", "INST_BIAS", "PCR", "MAX_PAIN", "PUT_FLOOR", "CALL_WALL", "NET_PE_CHG", "NET_CE_CHG"]
        ],
        use_container_width=True, hide_index=True
    )
    t3.divider()
    sel = t3.selectbox("🔍 Drill Down Into Strike-Level Option Chain", sorted(fut_df["SYMBOL"].unique()), key=f"{key_prefix}_sel")
    sr = fut_df[fut_df["SYMBOL"] == sel].iloc[0]
    m1, m2, m3, m4 = t3.columns(4)
    m1.metric("Institutional Bias", str(sr["INST_BIAS"]).split(" (")[0], f"PCR: {sr['PCR']}")
    m2.metric("Max Pain Strike", f"{float(sr['MAX_PAIN']):g}", f"Spot: {sr['CLOSE']}")
    m3.metric("Strongest Put Floor", str(sr["PUT_FLOOR"]), f"Net PE OI: {float(sr['NET_PE_CHG']):+,.0f}")
    m4.metric("Strongest Call Wall", str(sr["CALL_WALL"]), f"Net CE OI: {float(sr['NET_CE_CHG']):+,.0f}")

    only_act = t3.checkbox("Show only Addition / Windup strikes (>= 5% OI change)", value=False, key=f"{key_prefix}_act")
    st_df = opt_df[opt_df["SYMBOL"] == sel].copy()
    st_df["ABS_CHG"] = st_df["CHG_IN_OI"].abs()
    st_df = st_df.sort_values(by="ABS_CHG", ascending=False)
    if only_act:
        st_df = st_df[st_df["OI_ACTION"] != "Neutral"]
    t3.dataframe(st_df[["STRIKE", "OPTION_TYP", "CLOSE", "PREV_OI", "OPEN_INT", "CHG_IN_OI", "OI_CHG_%", "OI_ACTION"]], use_container_width=True, hide_index=True)

    t4.markdown("### 🚀 Advance Breakout & Multi-Day (3D) Institutional Accumulation Radar")
    active_radar = fut_df[fut_df["BREAKOUT_RADAR"] != "⚪ NO COIL"].sort_values(by="3D_OI_CHG_%", ascending=False, na_position="last")
    t4.dataframe(
        active_radar[["SYMBOL", "BREAKOUT_RADAR", "BREAKOUT_LEVEL", "CLOSE", "1D_CHG_%", "3D_CHG_%", "3D_OI_CHG_%", "PCR", "RADAR_NOTES"]],
        use_container_width=True, hide_index=True
    )
    # ==========================================================================
    # LIVE FYERS MONITOR & EXECUTION (GROUPED: SPOT vs OPTIONS + CONFLUENCE)
    # ==========================================================================
    segment_lbl = "Indices" if key_prefix.startswith("index1") else "Stocks"
    st.markdown(f"### 📡 Fyers Live Breakout & Option Monitor — {segment_lbl} (09:15 AM – 10:00 AM)")
    is_idx_mode = key_prefix.startswith("index1")
    EXCLUDED_NON_TRADABLE = {"FOCIT", "INDIAVIX", "NIFTYIT", "NIFTYMIDSELECT"}

    mon_rows = []
    for _, r in fut_df.iterrows():
        sym = str(r["SYMBOL"]).strip()
        if sym in EXCLUDED_NON_TRADABLE:
            continue
        act = str(r["ACTION"])
        rad = str(r["BREAKOUT_RADAR"])
        if act == "-" and rad == "⚪ NO COIL":
            continue

        if "BUY CALL" in act or "UPSIDE" in rad or "ACCUMULATION" in rad:
            side, opt_side = "BULLISH", "CE"
        else:
            side, opt_side = "BEARISH", "PE"

        lvl_str = str(r["BREAKOUT_LEVEL"]).replace("Above", "").replace("Below", "").strip()
        try:
            trig_px = float(lvl_str)
        except Exception:
            trig_px = float(r["HIGH"]) if side == "BULLISH" else float(r["LOW"])

        strike_txt = str(r["STRIKE"])
        eod_prem = float(r["PREM"]) if pd.notna(r["PREM"]) else 0.0
        sub_o_sym = opt_df[(opt_df["SYMBOL"] == sym) & (opt_df["OPTION_TYP"] == opt_side)]

        pick_k = None
        if strike_txt != "-" and " " in strike_txt:
            try:
                pick_k = float(strike_txt.split(" ")[0])
            except Exception:
                pick_k = None
        if pick_k is None and not sub_o_sym.empty:
            near_row = sub_o_sym.iloc[(sub_o_sym["STRIKE"] - float(r["CLOSE"])).abs().argsort()[:1]].iloc[0]
            pick_k = float(near_row["STRIKE"])
            eod_prem = float(near_row["CLOSE"])
            k_disp = int(pick_k) if pick_k.is_integer() else round(pick_k, 2)
            strike_txt = f"{k_disp} {opt_side}"

        spot_fsym = INDEX_SPOT_FYERS.get(sym, f"NSE:{sym}-INDEX") if is_idx_mode else f"NSE:{sym}-EQ"
        opt_fsym = ""
        lot_sz = INDEX_LOT_SIZES.get(sym, 50) if is_idx_mode else 500
        if not sub_o_sym.empty and pick_k is not None:
            m_row = sub_o_sym[sub_o_sym["STRIKE"] == pick_k]
            if not m_row.empty:
                exp_str = str(m_row.iloc[0]["XpryDt"])
                all_exps_s = sorted(sub_o_sym["XpryDt"].unique())
                opt_fsym = format_fyers_option_symbol(sym, exp_str, pick_k, opt_side, all_exps_s)
                for lcol in ["NewBrdLotQty", "BrdLotQty", "MinLotQty"]:
                    if lcol in m_row.columns and pd.notna(m_row.iloc[0][lcol]) and int(m_row.iloc[0][lcol]) > 0:
                        lot_sz = int(m_row.iloc[0][lcol])
                        break

        # Confluence Score: Dual Signal (Tab 1 + Tab 4) + OI Score + 3D OI Surge
        dual_bonus = 10.0 if (act != "-" and rad != "⚪ NO COIL") else 0.0
        oi_3d_val = float(r["3D_OI_CHG_%"]) if pd.notna(r.get("3D_OI_CHG_%", np.nan)) else 0.0
        conf_score = round(dual_bonus + abs(float(r.get("OI_SCORE", 0))) + max(oi_3d_val, 0.0) * 0.25, 1)

        bhav_badge = st.session_state.get("bhav_footprints", {}).get(sym, "—")
        mon_rows.append({
            "SYMBOL": sym,
            "🏦 Bhavcopy Signal": bhav_badge,
            "Setup_Source": f"{act} + {rad}" if (act != "-" and rad != "⚪ NO COIL") else (act if act != "-" else rad),
            "Bias": f"🟢 {side}" if side == "BULLISH" else f"🔴 {side}",
            "Confluence": conf_score, "EOD_Close": round(float(r["CLOSE"]), 2),
            "Trigger_Level": round(trig_px, 2), "Option_Strike": strike_txt,
            "EOD_Prem": round(eod_prem, 2), "spot_fsym": spot_fsym,
            "opt_fsym": opt_fsym, "lot_size": lot_sz
        })

    if not mon_rows:
        st.info(f"No active tradable {segment_lbl} setups found on this date to monitor.")
        return

    mon_df = pd.DataFrame(mon_rows).drop_duplicates(subset=["SYMBOL"], keep="first").sort_values(by="Confluence", ascending=False).reset_index(drop=True)

    with st.expander(f"🔌 {segment_lbl} Live Monitor Queue ({len(mon_df)} Total Picks)", expanded=True):
        if not is_idx_mode:
            top_only = st.checkbox("🏆 Top 8 High-Conviction Confluence Stocks Only (Recommended)", value=True, key=f"{key_prefix}_top8")
            if top_only:
                mon_df = mon_df.head(8).reset_index(drop=True)
                st.caption(f"Showing Top {len(mon_df)} Confluence Picks: {', '.join(mon_df['SYMBOL'].tolist())}")

        view_mode = st.radio(
            f"📂 Choose {segment_lbl} Grouping View",
            [
                "🔀 Split Groups (1. Spot Breakouts | 2. Option Contracts)",
                f"📊 {segment_lbl} Spot / Underlying Only",
                f"🎯 {segment_lbl} Options (CE / PE) Only"
            ],
            horizontal=True, key=f"{key_prefix}_vmode"
        )
        f_c1, f_c2, f_c3, f_c4 = st.columns([1.4, 1.5, 1.5, 0.7])
        if f_c1.button("🔄 Fetch Live Prices", key=f"{key_prefix}_live_btn"):
            st.session_state[f"{key_prefix}_live_on"] = True
        only_trig = f_c2.checkbox("🔔 Show Triggered Only", value=False, key=f"{key_prefix}_only_trig")
        poll_s1 = f_c3.checkbox("⏱️ Auto-Refresh (10s)", key=f"{key_prefix}_poll")
        if f_c4.button("🛑 Stop", key=f"{key_prefix}_stop"):
            st.session_state[f"{key_prefix}_live_on"] = False
        if st.session_state.get(f"{key_prefix}_live_on", False) or poll_s1:
            cid_s1 = st.session_state.get("fyers_client_id", "")
            tok_s1 = st.session_state.get("fyers_access_token", "")
            if not cid_s1 or not tok_s1:
                st.warning("⚠️ Enter your Fyers App ID & Daily Access Token in the left sidebar first.")
            else:
                try:
                    from fyers_apiv3 import fyersModel
                    from datetime import datetime
                    import pytz, time

                    fy_m = fyersModel.FyersModel(client_id=cid_s1.strip(), is_async=False, token=tok_s1.strip(), log_path="")
                    ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
                    q_syms = list(dict.fromkeys([s for s in mon_df["spot_fsym"].tolist() if s] + [s for s in mon_df["opt_fsym"].tolist() if s]))
                    q_res = fy_m.quotes({"symbols": ",".join(q_syms)})
                    if q_res.get("s") != "ok":
                        st.error(f"Fyers Quotes Error: {q_res}")
                    else:
                        q_info = {}
                        for item in q_res.get("d", []):
                            v_d = item.get("v", {})
                            q_info[item.get("n")] = {
                                "lp": float(v_d.get("lp", 0.0)),
                                "open": float(v_d.get("open_price", 0.0)),
                                "vol": float(v_d.get("volume", 0.0))
                            }

                        spot_rows, opt_rows = [], []
                        for _, mr in mon_df.iterrows():
                            s_data = q_info.get(mr["spot_fsym"], {"lp": 0.0, "open": 0.0, "vol": 0.0})
                            o_data = q_info.get(mr["opt_fsym"], {"lp": 0.0, "open": 0.0, "vol": 0.0}) if mr["opt_fsym"] else {"lp": 0.0, "open": 0.0, "vol": 0.0}

                            s_ltp, s_open = s_data["lp"], s_data["open"]
                            o_ltp, o_vol = o_data["lp"], o_data["vol"]
                            spot_chg = (((s_ltp - mr["EOD_Close"]) / mr["EOD_Close"]) * 100.0) if (s_ltp > 0 and mr["EOD_Close"] > 0) else 0.0
                            prem_chg = (((o_ltp - mr["EOD_Prem"]) / mr["EOD_Prem"]) * 100.0) if (o_ltp > 0 and mr["EOD_Prem"] > 0) else 0.0
                            is_bull = "BULLISH" in mr["Bias"]

                            # Pre-Market Gap-Up / Gap-Down Guard (>1.5% past Trigger Level at 9:15 Open)
                            gap_past_pct = 0.0
                            if s_open > 0 and mr["Trigger_Level"] > 0:
                                if is_bull and s_open > mr["Trigger_Level"]:
                                    gap_past_pct = ((s_open - mr["Trigger_Level"]) / mr["Trigger_Level"]) * 100.0
                                elif (not is_bull) and s_open < mr["Trigger_Level"]:
                                    gap_past_pct = ((mr["Trigger_Level"] - s_open) / mr["Trigger_Level"]) * 100.0

                            if s_ltp <= 0:
                                s_stat, is_trig = "⚠️ No Quote", False
                            elif gap_past_pct > 1.5:
                                s_stat, is_trig = f"⚠️ Gapped Past Trigger (+{gap_past_pct:.1f}%) — Wait 15m", False
                            elif is_bull and s_ltp > mr["Trigger_Level"]:
                                s_stat, is_trig = "🚀 SPOT BREAKOUT TRIGGERED", True
                            elif (not is_bull) and s_ltp < mr["Trigger_Level"]:
                                s_stat, is_trig = "🔻 SPOT BREAKDOWN TRIGGERED", True
                            else:
                                cmp_txt = f"Need > {mr['Trigger_Level']}" if is_bull else f"Need < {mr['Trigger_Level']}"
                                s_stat, is_trig = f"👀 Watching ({cmp_txt})", False

                            # Illiquid / Zero-Volume Option Guard
                            if o_ltp <= 0 or o_vol <= 0:
                                o_stat = "⚠️ Illiquid / Zero Vol"
                            elif is_trig:
                                o_stat = f"🔥 BUY {mr['Option_Strike']}"
                            else:
                                o_stat = "⏳ Wait Spot Trigger"

                            spot_rows.append({
                                "SYMBOL": mr["SYMBOL"], "Confluence": mr["Confluence"], "Bias": mr["Bias"],
                                "Setup_Source": mr["Setup_Source"], "EOD_Close": mr["EOD_Close"],
                                "Open_915": round(s_open, 2), "Live_Spot": round(s_ltp, 2),
                                "Spot_Chg%": round(spot_chg, 2), "Trigger_Level": mr["Trigger_Level"],
                                "Spot_Status": s_stat, "_trig": is_trig
                            })
                            opt_rows.append({
                                "SYMBOL": mr["SYMBOL"], "Confluence": mr["Confluence"], "Bias": mr["Bias"],
                                "Option_Strike": mr["Option_Strike"], "Fyers_Option": mr["opt_fsym"],
                                "EOD_Prem": round(mr["EOD_Prem"], 2), "Live_Opt_LTP": round(o_ltp, 2),
                                "Prem_Chg%": round(prem_chg, 2), "Opt_Vol": int(o_vol),
                                "Option_Signal": o_stat, "_trig": is_trig
                            })

                        df_spot_live, df_opt_live = pd.DataFrame(spot_rows), pd.DataFrame(opt_rows)
                        if only_trig:
                            df_spot_live = df_spot_live[df_spot_live["_trig"]]
                            df_opt_live = df_opt_live[df_opt_live["_trig"]]

                        st.caption(f"Last Checked: {ist_now.strftime('%H:%M:%S')} IST | Triggered: {int(df_spot_live['_trig'].sum())}")
                        if view_mode.startswith("🔀") or view_mode.startswith("📊"):
                            st.markdown(f"#### 📊 Group 1: {segment_lbl} Spot / Underlying Breakouts")
                        if not df_spot_live.empty:
                            st.dataframe(df_spot_live.drop(columns=["_trig"]), use_container_width=True, hide_index=True)
                        else:
                            st.info("No spot breakouts triggered yet.")
                        if view_mode.startswith("🔀") or view_mode.startswith("🎯"):
                            st.markdown(f"#### 🎯 Group 2: {segment_lbl} Options (CE / PE) Live Premiums")
                        if not df_opt_live.empty:
                            st.dataframe(df_opt_live.drop(columns=["_trig"]).sort_values(by="Prem_Chg%", ascending=False), use_container_width=True, hide_index=True)
                        else:
                            st.info("No option contracts triggered yet.")

                        st.divider()
                        st.markdown(f"#### ⚡ Quick Trade Execution ({segment_lbl})")
                        oc1, oc2, oc3, oc4, oc5 = st.columns([1.2, 1.3, 1.3, 1.0, 1.4])
                        pick_sym = oc1.selectbox("Symbol", mon_df["SYMBOL"].tolist(), key=f"{key_prefix}_ord_sym")
                        pick_row = mon_df[mon_df["SYMBOL"] == pick_sym].iloc[0]

                        inst_choices = ["🎯 Option (CE / PE)"] if is_idx_mode else ["🎯 Option (CE / PE)", "📊 Equity Cash (-EQ)"]
                        trade_inst = oc2.selectbox("Instrument", inst_choices, key=f"{key_prefix}_ord_inst")
                        ord_mode = oc3.selectbox("Mode", ["🧪 Paper / Signal Only", "🚀 Live Fyers (INTRADAY)"], key=f"{key_prefix}_ord_mode")

                        if trade_inst.startswith("🎯"):
                            qty_ord = int(oc4.number_input(f"Lots (1={pick_row['lot_size']})", min_value=1, max_value=25, value=1, step=1, key=f"{key_prefix}_ord_lots") * pick_row["lot_size"])
                            exec_sym = pick_row["opt_fsym"]
                            exec_side = 1
                            btn_lbl = f"⚡ Buy {pick_row['Option_Strike']} ({qty_ord})"
                        else:
                            qty_ord = int(oc4.number_input("Equity Qty", min_value=1, max_value=5000, value=10, step=1, key=f"{key_prefix}_eq_qty"))
                            exec_sym = pick_row["spot_fsym"]
                            exec_side = 1 if "BULLISH" in pick_row["Bias"] else -1
                            side_txt = "BUY" if exec_side == 1 else "SELL"
                            btn_lbl = f"⚡ {side_txt} {pick_sym} EQ ({qty_ord})"

                        if oc5.button(btn_lbl, key=f"{key_prefix}_fire_btn"):
                            lock_k = f"lock_{key_prefix}_{pick_sym}_{exec_sym}"
                            if st.session_state.get(lock_k, False):
                                st.info("🔒 Order already placed today for this contract.")
                            elif not exec_sym:
                                st.warning("⚠️ Fyers symbol could not be resolved.")
                            elif ord_mode.startswith("🧪"):
                                st.session_state[lock_k] = True
                                st.success(f"🧪 PAPER ORDER LOGGED: {btn_lbl} `{exec_sym}`")
                            else:
                                resp_o = fy_m.place_order(data={
                                    "symbol": exec_sym, "qty": qty_ord, "type": 2, "side": exec_side,
                                    "productType": "INTRADAY", "limitPrice": 0, "stopPrice": 0,
                                    "validity": "DAY", "disclosedQty": 0, "offlineOrder": False
                                })
                                if resp_o.get("s") == "ok":
                                    st.session_state[lock_k] = True
                                    st.success(f"🚀 LIVE ORDER PLACED! ID: {resp_o.get('id')} | {btn_lbl} `{exec_sym}`")
                                else:
                                    st.error(f"❌ Order Rejected: {resp_o}")

                    if poll_s1:
                        time.sleep(10)
                        st.rerun()
                except Exception as ex_s1:
                    st.error(f"Fyers Monitor Error: {ex_s1}")

# ==============================================================================
# BLOCK A: UNIFIED LIVE BANNER HELPERS (SCANNER-1 LIVE & MORNING MOVER LIVE)
# ==============================================================================
def render_s1_live_only(fut_df, opt_df, key_prefix, is_idx_mode=False):
    segment_lbl = "Indices" if is_idx_mode else "Stocks"
    st.markdown(f"### 📡 Fyers Live Breakout & Option Monitor — {segment_lbl} (09:15 AM – 10:00 AM)")
    if fut_df is None or fut_df.empty:
        st.info(f"Upload multi-day NSE F&O Bhavcopy files to populate {segment_lbl} Live Monitor.")
        return

    EXCLUDED = {"FOCIT", "INDIAVIX", "NIFTYIT", "NIFTYMIDSELECT"}
    mon_rows = []
    for _, r in fut_df.iterrows():
        sym = str(r["SYMBOL"]).strip()
        if sym in EXCLUDED:
            continue
        act, rad = str(r["ACTION"]), str(r["BREAKOUT_RADAR"])
        if act == "-" and rad == "⚪ NO COIL":
            continue
        side, opt_side = ("BULLISH", "CE") if ("BUY CALL" in act or "UPSIDE" in rad or "ACCUMULATION" in rad) else ("BEARISH", "PE")
        lvl_str = str(r["BREAKOUT_LEVEL"]).replace("Above", "").replace("Below", "").strip()
        try:
            trig_px = float(lvl_str)
        except Exception:
            trig_px = float(r["HIGH"]) if side == "BULLISH" else float(r["LOW"])

        strike_txt, eod_prem = str(r["STRIKE"]), float(r["PREM"]) if pd.notna(r["PREM"]) else 0.0
        sub_o_sym = opt_df[(opt_df["SYMBOL"] == sym) & (opt_df["OPTION_TYP"] == opt_side)]
        pick_k = float(strike_txt.split(" ")[0]) if (strike_txt != "-" and " " in strike_txt) else None
        if pick_k is None and not sub_o_sym.empty:
            near_row = sub_o_sym.iloc[(sub_o_sym["STRIKE"] - float(r["CLOSE"])).abs().argsort()[:1]].iloc[0]
            pick_k, eod_prem = float(near_row["STRIKE"]), float(near_row["CLOSE"])
            strike_txt = f"{int(pick_k) if pick_k.is_integer() else round(pick_k, 2)} {opt_side}"

        spot_fsym = INDEX_SPOT_FYERS.get(sym, f"NSE:{sym}-INDEX") if is_idx_mode else f"NSE:{sym}-EQ"
        opt_fsym, lot_sz = "", INDEX_LOT_SIZES.get(sym, 50) if is_idx_mode else 500
        if not sub_o_sym.empty and pick_k is not None:
            m_row = sub_o_sym[sub_o_sym["STRIKE"] == pick_k]
            if not m_row.empty:
                opt_fsym = format_fyers_option_symbol(sym, str(m_row.iloc[0]["XpryDt"]), pick_k, opt_side, sorted(sub_o_sym["XpryDt"].unique()))
                for lcol in ["NewBrdLotQty", "BrdLotQty", "MinLotQty"]:
                    if lcol in m_row.columns and pd.notna(m_row.iloc[0][lcol]) and int(m_row.iloc[0][lcol]) > 0:
                        lot_sz = int(m_row.iloc[0][lcol])
                        break

        dual_bonus = 10.0 if (act != "-" and rad != "⚪ NO COIL") else 0.0
        oi_3d_val = float(r["3D_OI_CHG_%"]) if pd.notna(r.get("3D_OI_CHG_%", np.nan)) else 0.0
        conf_score = round(dual_bonus + abs(float(r.get("OI_SCORE", 0))) + max(oi_3d_val, 0.0) * 0.25, 1)
        mon_rows.append({
            "SYMBOL": sym, "Setup_Source": f"{act} + {rad}" if (act != "-" and rad != "⚪ NO COIL") else (act if act != "-" else rad),
            "Bias": f"🟢 {side}" if side == "BULLISH" else f"🔴 {side}", "Confluence": conf_score,
            "EOD_Close": round(float(r["CLOSE"]), 2), "Trigger_Level": round(trig_px, 2),
            "Option_Strike": strike_txt, "EOD_Prem": round(eod_prem, 2), "spot_fsym": spot_fsym, "opt_fsym": opt_fsym, "lot_size": lot_sz
        })

    if not mon_rows:
        st.info(f"No active tradable {segment_lbl} setups found on this date.")
        return

    mon_df = pd.DataFrame(mon_rows).drop_duplicates(subset=["SYMBOL"], keep="first").sort_values(by="Confluence", ascending=False).reset_index(drop=True)
    with st.expander(f"🔌 {segment_lbl} Live Monitor Queue ({len(mon_df)} Total Picks)", expanded=True):
        if not is_idx_mode and st.checkbox("🏆 Top 8 High-Conviction Confluence Stocks Only", value=True, key=f"{key_prefix}_top8"):
            mon_df = mon_df.head(8).reset_index(drop=True)
        f_c1, f_c2, f_c3, f_c4 = st.columns([1.4, 1.5, 1.5, 0.7])
        if f_c1.button("🔄 Fetch Live Prices", key=f"{key_prefix}_live_btn"):
            st.session_state[f"{key_prefix}_live_on"] = True
        only_trig = f_c2.checkbox("🔔 Show Triggered Only", value=False, key=f"{key_prefix}_only_trig")
        poll_s1 = f_c3.checkbox("⏱️ Auto-Refresh (10s)", key=f"{key_prefix}_poll")
        if f_c4.button("🛑 Stop", key=f"{key_prefix}_stop"):
            st.session_state[f"{key_prefix}_live_on"] = False

        if st.session_state.get(f"{key_prefix}_live_on", False) or poll_s1:
            cid_s1, tok_s1 = st.session_state.get("fyers_client_id", ""), st.session_state.get("fyers_access_token", "")
            if not cid_s1 or not tok_s1:
                st.warning("⚠️ Enter your Fyers App ID & Access Token in the sidebar first.")
            else:
                from fyers_apiv3 import fyersModel
                from datetime import datetime
                import pytz, time
                fy_m = fyersModel.FyersModel(client_id=cid_s1.strip(), is_async=False, token=tok_s1.strip(), log_path="")
                q_syms = list(dict.fromkeys([s for s in mon_df["spot_fsym"] if s] + [s for s in mon_df["opt_fsym"] if s]))
                q_res = fy_m.quotes({"symbols": ",".join(q_syms)})
                if q_res.get("s") == "ok":
                    q_info = {i.get("n"): {"lp": float(i.get("v", {}).get("lp", 0.0)), "vol": float(i.get("v", {}).get("volume", 0.0))} for i in q_res.get("d", [])}
                    s_rows, o_rows = [], []
                    for _, mr in mon_df.iterrows():
                        s_ltp = q_info.get(mr["spot_fsym"], {}).get("lp", 0.0)
                        o_ltp = q_info.get(mr["opt_fsym"], {}).get("lp", 0.0) if mr["opt_fsym"] else 0.0
                        is_bull = "BULLISH" in mr["Bias"]
                        is_trig = (s_ltp > mr["Trigger_Level"]) if is_bull else (0 < s_ltp < mr["Trigger_Level"])
                        s_rows.append({"SYMBOL": mr["SYMBOL"], "Bias": mr["Bias"], "EOD_Close": mr["EOD_Close"], "Live_Spot": round(s_ltp, 2), "Trigger": mr["Trigger_Level"], "Status": "🚀 TRIGGERED" if is_trig else "👀 Watching", "_t": is_trig})
                        o_rows.append({"SYMBOL": mr["SYMBOL"], "Strike": mr["Option_Strike"], "Fyers_Opt": mr["opt_fsym"], "EOD_Prem": mr["EOD_Prem"], "Live_Opt": round(o_ltp, 2), "Signal": f"🔥 BUY {mr['Option_Strike']}" if is_trig else "⏳ Wait", "_t": is_trig})
                    df_s, df_o = pd.DataFrame(s_rows), pd.DataFrame(o_rows)
                    if only_trig:
                        df_s, df_o = df_s[df_s["_t"]], df_o[df_o["_t"]]
                    st.dataframe(df_s.drop(columns=["_t"]), use_container_width=True, hide_index=True)
                    st.dataframe(df_o.drop(columns=["_t"]), use_container_width=True, hide_index=True)
                if poll_s1:
                    time.sleep(10)
                    st.rerun()

# ==============================================================================
# BLOCK B: LIVE MORNING MOVER PANEL & LIVE MODE-3 ORB PANEL
# ==============================================================================
def render_live_morning_mover_panel(eq_df, fo_df, dt, sec_map, key_prefix="banner_morn"):
    st.subheader("⚡ 1. Live Market-Wide Morning Mover Scanner (09:15 AM – 10:00 AM)")
    m_c1, m_c2, m_c3 = st.columns([1.4, 1.4, 1.6])
    run_btn = m_c1.button("🚀 Scan All ~180 F&O Stocks Live", key=f"{key_prefix}_btn_{dt}")
    auto_m = m_c2.checkbox("⏱️ Auto-Refresh Every 15s", key=f"{key_prefix}_auto_{dt}")
    strict_m = m_c3.checkbox("🎯 Strict Filter (VWAP + PDH/PDL Break Only)", value=True, key=f"{key_prefix}_strict_{dt}")

    m_cid, m_tok = st.session_state.get("fyers_client_id", ""), st.session_state.get("fyers_access_token", "")
    cache_k = f"morn_scan_cache_{dt}"
    if run_btn or auto_m:
        if not m_cid or not m_tok:
            st.warning("⚠️ Enter your Fyers App ID & Access Token in the sidebar first.")
        else:
            from fyers_apiv3 import fyersModel
            fy_m = fyersModel.FyersModel(client_id=m_cid.strip(), is_async=False, token=m_tok.strip(), log_path="")
            st.session_state[cache_k] = run_live_morning_scanner(fy_m, eq_df, fo_df, dt, sec_map)

    df_morn = st.session_state.get(cache_k, pd.DataFrame())
    if not df_morn.empty:
        sniper = df_morn[df_morn["VWAP_Aligned"].str.startswith("✅") & (df_morn["Prev_Day_Break"] != "Inside Range")] if strict_m else df_morn
        top5 = sniper.head(5) if not sniper.empty else df_morn.head(5)
        disp_cols = [c for c in top5.columns if c not in ("Fyers_Opt_Sym", "EOD_Opt_Close")]
        st.dataframe(top5[disp_cols], use_container_width=True, hide_index=True)

        tradable_q = top5[top5["Fyers_Opt_Sym"] != ""].reset_index(drop=True)
        if not tradable_q.empty:
            oc1, oc2, oc3, oc4 = st.columns([1.3, 1.3, 1.0, 1.5])
            pick_stk = oc1.selectbox("Pick Stock", tradable_q["Sym"].tolist(), key=f"{key_prefix}_pick_{dt}")
            p_row = tradable_q[tradable_q["Sym"] == pick_stk].iloc[0]
            ord_mode = oc2.selectbox("Order Mode", ["🧪 Paper / Simulate", "🚀 Live Fyers (INTRADAY)"], key=f"{key_prefix}_mode_{dt}")
            lots_m = oc3.number_input(f"Lots (1={int(p_row['Lot_Size'])})", min_value=1, max_value=25, value=1, step=1, key=f"{key_prefix}_lots_{dt}")
            qty_tot = int(lots_m * int(p_row["Lot_Size"]))
            if oc4.button(f"🟢 BUY {p_row['ATM_Option_Pick']} ({qty_tot})", key=f"{key_prefix}_buy_{dt}"):
                lock_m = f"morn_lock_{key_prefix}_{p_row['Fyers_Opt_Sym']}_{dt}"
                if st.session_state.get(lock_m, False):
                    st.info("🔒 Order already placed today for this contract.")
                elif ord_mode.startswith("🧪"):
                    st.session_state[lock_m] = True
                    st.success(f"🧪 PAPER ORDER: BUY {qty_tot} `{p_row['Fyers_Opt_Sym']}`")
                else:
                    from fyers_apiv3 import fyersModel
                    fy_ex = fyersModel.FyersModel(client_id=m_cid.strip(), is_async=False, token=m_tok.strip(), log_path="")
                    res_o = fy_ex.place_order(data={"symbol": p_row["Fyers_Opt_Sym"], "qty": qty_tot, "type": 2, "side": 1, "productType": "INTRADAY", "limitPrice": 0, "stopPrice": 0, "validity": "DAY", "disclosedQty": 0, "offlineOrder": False})
                    if res_o.get("s") == "ok":
                        st.session_state[lock_m] = True
                        st.success(f"🚀 LIVE ORDER PLACED! ID: {res_o.get('id')}")
                    else:
                        st.error(f"❌ Order Rejected: {res_o}")
    if auto_m:
        import time
        time.sleep(15)
        st.rerun()

def render_live_mode3_orb_panel(d_fo, d_eq, dt, key_prefix="banner_m3"):
    st.subheader("📡 2. Fyers Live 09:15 AM – 10:00 AM Breakout Monitor (Mode 3 ORB)")
    opt_brk = scan_option_chain_breakouts(d_fo, d_eq, dt, min_turnover_cr=50.0, top_n=20)
    if opt_brk.empty:
        st.info("No Mode 3 Option-Chain breakouts detected on this date.")
        return

    with st.expander(f"🔌 Run Mode 3 Live Breakout Scanner ({len(opt_brk)} Stocks)", expanded=True):
        cid, tok = st.session_state.get("fyers_client_id", ""), st.session_state.get("fyers_access_token", "")
        b1, b2, b3 = st.columns([1.4, 2.0, 0.8])
        if b1.button("🔄 Fetch Live Prices & ORB", key=f"{key_prefix}_btn_{dt}"):
            st.session_state[f"{key_prefix}_on_{dt}"] = True
        poll = b2.checkbox("⏱️ Auto-Refresh every 10s", key=f"{key_prefix}_auto_{dt}")
        if b3.button("🛑 Stop", key=f"{key_prefix}_stop_{dt}"):
            st.session_state[f"{key_prefix}_on_{dt}"] = False

        if st.session_state.get(f"{key_prefix}_on_{dt}", False) or poll:
            if not cid or not tok:
                st.warning("⚠️ Enter your Fyers App ID & Access Token in the sidebar first.")
            else:
                from fyers_apiv3 import fyersModel
                from datetime import datetime
                import pytz, time
                fy = fyersModel.FyersModel(client_id=cid.strip(), is_async=False, token=tok.strip(), log_path="")
                today_s = datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%Y-%m-%d")
                q_res = fy.quotes({"symbols": ",".join([f"NSE:{s}-EQ" for s in opt_brk["Sym"]])})
                ltp_m = {i.get("n"): float(i.get("v", {}).get("lp", 0.0)) for i in q_res.get("d", [])} if q_res.get("s") == "ok" else {}
                rows = []
                for _, r in opt_brk.iterrows():
                    sym, fsym = r["Sym"], f"NSE:{r['Sym']}-EQ"
                    ltp = ltp_m.get(fsym, 0.0)
                    h_r = fy.history({"symbol": fsym, "resolution": "15", "date_format": "1", "range_from": today_s, "range_to": today_s, "cont_flag": "1"})
                    cndl = h_r.get("candles", [])
                    orh, orl = (float(cndl[0][2]), float(cndl[0][3])) if cndl else (0.0, 0.0)
                    is_bull = "BULLISH" in r["Bias"]
                    trig, wall = float(r["Trigger_Level"]), float(r["Support_Wall"])
                    hit = (ltp > max(orh, trig) and ltp > wall) if (is_bull and orh > 0) else ((0 < ltp < min(orl, trig) and ltp < wall) if orh > 0 else False)
                    rows.append({"Sym": sym, "Bias": r["Bias"], "Live_LTP": round(ltp, 2), "ORH": round(orh, 2), "ORL": round(orl, 2), "Trigger": trig, "Strike": r["Recommended_Strike"], "Status": f"🚀 BREAKOUT! BUY {r['Recommended_Strike']}" if hit else "👀 Watching"})
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
                if poll:
                    time.sleep(10)
                    st.rerun()

# ==============================================================================
# BLOCK C1: LIVE INDEX EOD TRAP PANEL & LIVE TOP-8 STOCKS BATCH PANEL
# ==============================================================================
def render_live_index_trap_panel(d_fo, dt, key_prefix="banner_idx_trap"):
    st.subheader(f"🤖 1. Automated Index EOD Trap Playbook & Live Execution ({dt})")
    active_fo = d_fo[d_fo["XpryDt"] > dt].copy() if (not d_fo.empty and "FinInstrmTp" in d_fo.columns) else pd.DataFrame()
    idx_futs = active_fo[active_fo["FinInstrmTp"] == "IDF"].copy() if not active_fo.empty else pd.DataFrame()
    if idx_futs.empty:
        st.info("Upload F&O Bhavcopy with Index Options (`IDO`) to run the Index Trap Playbook.")
        return

    idx_futs["TckrSymb"] = idx_futs["TckrSymb"].astype(str).str.strip()
    near_idx = idx_futs.sort_values(["TckrSymb", "XpryDt"]).drop_duplicates("TckrSymb", keep="first")
    c1, c2, c3 = st.columns([1.2, 1.2, 1.8])
    sel_idx = c1.selectbox("Select Index", near_idx["TckrSymb"].tolist(), key=f"{key_prefix}_idx_{dt}")
    idx_opts = active_fo[(active_fo["FinInstrmTp"] == "IDO") & (active_fo["TckrSymb"].astype(str).str.strip() == sel_idx) & (active_fo["OptnTp"].isin(["CE", "PE"]))]
    near_exp = c2.selectbox(f"Expiry ({sel_idx})", sorted(idx_opts["XpryDt"].unique()), key=f"{key_prefix}_exp_{sel_idx}_{dt}")
    spot_val = float(near_idx.loc[near_idx["TckrSymb"] == sel_idx, "ClsPric"].iloc[0])
    scope = c3.radio("Scope", ["📐 ATM Zone (±1.5%)", "🎯 Custom Strikes"], horizontal=True, key=f"{key_prefix}_sc_{sel_idx}_{dt}")

    chain = idx_opts[idx_opts["XpryDt"] == near_exp].copy()
    all_k = sorted(chain["StrkPric"].apply(lambda x: int(x) if float(x).is_integer() else round(float(x), 2)).unique())
    picked_k = sorted(sorted(all_k, key=lambda s: abs(s - spot_val))[:3])
    if scope.startswith("🎯"):
        picked_k = st.multiselect("Strikes", all_k, default=picked_k, key=f"{key_prefix}_k_{sel_idx}_{near_exp}_{dt}")

    trap = extract_index_eod_traps(active_fo, sel_idx, near_exp, spot_px=spot_val, allowed_strikes=picked_k, scope_mode="selected" if scope.startswith("🎯") else "atm")
    if not trap:
        return
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Top CE Trap", f"{trap['ce_strike']} CE @ ₹{trap['ce_eod_close']}", f"OI: {trap['ce_oi_chg']:+,}")
    m2.metric("Top PE Trap", f"{trap['pe_strike']} PE @ ₹{trap['pe_eod_close']}", f"OI: {trap['pe_oi_chg']:+,}")
    m3.metric("PE Floor Wall", f"{trap['pe_wall']} PE")
    m4.metric("CE Ceiling Wall", f"{trap['ce_wall']} CE")

    e1, e2, e3, e4 = st.columns([1.4, 1.0, 1.3, 1.3])
    emode = e1.selectbox("Mode", ["🧪 Paper / Signal", "🚀 Live INTRADAY"], key=f"{key_prefix}_em_{sel_idx}_{dt}")
    lots = e2.number_input(f"Lots (1={INDEX_LOT_SIZES.get(sel_idx, 50)})", min_value=1, max_value=50, value=1, key=f"{key_prefix}_lt_{sel_idx}_{dt}")
    run_ev = e3.button(f"🔍 Evaluate {sel_idx} Live", key=f"{key_prefix}_ev_{sel_idx}_{dt}")
    poll_i = e4.checkbox("⏱️ Auto-Poll 15s", key=f"{key_prefix}_pl_{sel_idx}_{dt}")

    if run_ev or poll_i:
        cid, tok = st.session_state.get("fyers_client_id", ""), st.session_state.get("fyers_access_token", "")
        if not cid or not tok:
            st.warning("⚠️ Enter Fyers credentials in sidebar first.")
        else:
            from fyers_apiv3 import fyersModel
            from datetime import datetime
            import pytz, time
            fy = fyersModel.FyersModel(client_id=cid.strip(), is_async=False, token=tok.strip(), log_path="")
            today_d = datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%Y-%m-%d")
            q = fy.quotes({"symbols": f"{trap['ce_fsym']},{trap['pe_fsym']}"})
            qm = {i.get("n"): float(i.get("v", {}).get("lp", 0.0)) for i in q.get("d", [])} if q.get("s") == "ok" else {}
            ce_lp, pe_lp = qm.get(trap["ce_fsym"], 0.0), qm.get(trap["pe_fsym"], 0.0)
            c15 = [float(x[4]) for x in fy.history({"symbol": trap["ce_fsym"], "resolution": "15", "date_format": "1", "range_from": today_d, "range_to": today_d, "cont_flag": "1"}).get("candles", [])]
            p15 = [float(x[4]) for x in fy.history({"symbol": trap["pe_fsym"], "resolution": "15", "date_format": "1", "range_from": today_d, "range_to": today_d, "cont_flag": "1"}).get("candles", [])]
            if ce_lp > 0 and pe_lp > 0:
                plan = evaluate_index_playbook(trap, ce_lp, pe_lp, c15[-2] if len(c15) >= 2 else None, p15[-2] if len(p15) >= 2 else None)
                if plan["action"] == "NO_TRADE":
                    st.warning(f"{plan['regime']} — {plan['entry_zone']}")
                else:
                    st.success(plan["regime"])
                    st.dataframe(pd.DataFrame([{"Action": f"BUY {plan['strike_lbl']}", "Symbol": plan["target_sym"], "EOD_Line": plan["eod_line"], "Live_LTP": plan["live_px"], "15m_OK": plan["c15_ok"], "Entry": plan["entry_zone"], "SL": plan["stop_loss"], "T1/T2": f"{plan['target_1']}/{plan['target_2']}"}]), use_container_width=True, hide_index=True)
                    qty = int(lots * INDEX_LOT_SIZES.get(sel_idx, 50))
                    if st.button(f"⚡ Place {plan['action']} ({qty} Qty)", key=f"{key_prefix}_ord_{sel_idx}_{dt}"):
                        if emode.startswith("🧪"):
                            st.success(f"🧪 PAPER: BUY {qty} `{plan['target_sym']}`")
                        else:
                            r_o = fy.place_order(data={"symbol": plan["target_sym"], "qty": qty, "type": 2, "side": 1, "productType": "INTRADAY", "limitPrice": 0, "stopPrice": 0, "validity": "DAY", "disclosedQty": 0, "offlineOrder": False})
                            st.success(f"🚀 LIVE ORDER ID: {r_o.get('id')}") if r_o.get("s") == "ok" else st.error(r_o)
            if poll_i:
                time.sleep(15)
                st.rerun()

def render_live_top8_stocks_panel(d_fo, d_eq, dt, key_prefix="banner_top8"):
    st.subheader(f"🏆 4. Top 8 F&O Stock Seller Traps & Live Batch Scanner ({dt})")
    eq_fixed = d_eq[["Sym", "Close"]].rename(columns={"Sym": "TckrSymb", "Close": "ClsPric"}) if (d_eq is not None and not d_eq.empty) else pd.DataFrame()
    top_df, trap_map = rank_top_fo_stocks(d_fo, top_n=8, eq_ref_df=eq_fixed)
    if top_df.empty:
        st.info("No F&O stock option data (`STO`) with positive ATM/OTM OI buildup found for this date.")
        return
    st.dataframe(top_df, use_container_width=True, hide_index=True)
    if st.button("⚡ Scan All Top 8 Stocks Live (1-Call Fyers Batch)", key=f"{key_prefix}_batch_{dt}"):
        cid, tok = st.session_state.get("fyers_client_id", ""), st.session_state.get("fyers_access_token", "")
        if not cid or not tok:
            st.warning("⚠️ Enter Fyers App ID & Access Token in the sidebar first.")
        else:
            from fyers_apiv3 import fyersModel
            fy = fyersModel.FyersModel(client_id=cid.strip(), is_async=False, token=tok.strip(), log_path="")
            syms = [x for s in top_df["Stock"] for x in (trap_map[s]["ce_fsym"], trap_map[s]["pe_fsym"])]
            qb = fy.quotes({"symbols": ",".join(syms)})
            if qb.get("s") == "ok":
                qd = {i.get("n"): float(i.get("v", {}).get("lp", 0.0)) for i in qb.get("d", [])}
                lrows = []
                for s in top_df["Stock"]:
                    ti = trap_map[s]
                    cl, pl = qd.get(ti["ce_fsym"], 0.0), qd.get(ti["pe_fsym"], 0.0)
                    if cl > 0 and pl > 0:
                        ev = evaluate_index_playbook(ti, cl, pl)
                        lrows.append({"Stock": s, "Lot": ti["lot_size"], "CE_EOD/Live": f"{ti['ce_strike']}CE: ₹{ti['ce_eod_close']} → ₹{cl}", "PE_EOD/Live": f"{ti['pe_strike']}PE: ₹{ti['pe_eod_close']} → ₹{pl}", "Verdict": ev["regime"], "Signal": f"BUY {ev['strike_lbl']}" if ev["action"] != "NO_TRADE" else "SIT OUT", "Entry": ev["entry_zone"]})
                if lrows:
                    st.dataframe(pd.DataFrame(lrows), use_container_width=True, hide_index=True)

c1, c2, c3 = st.columns(3)

bse_files = c1.file_uploader("1. Upload BSE Bhavcopy (.csv/.zip)", type=["csv", "zip"], accept_multiple_files=True)
nse_files = c2.file_uploader("2. Upload NSE Bhavcopy Equity & F&O (.csv/.zip)", type=["csv", "zip"], accept_multiple_files=True)
sec_file = c3.file_uploader("3. Optional Sector CSV", type=["csv"])

sec_map = dict(zip(pd.read_csv(sec_file)["TckrSymb"], pd.read_csv(sec_file)["Sector"])) if sec_file else SECTORS

if bse_files or nse_files:
    eq_df, fo_df = load_all(
        tuple((f.name, f.getvalue()) for f in bse_files),
        tuple((f.name, f.getvalue()) for f in nse_files)
    )
if bse_files or nse_files:
    eq_df, fo_df = load_all(
        tuple((f.name, f.getvalue()) for f in bse_files),
        tuple((f.name, f.getvalue()) for f in nse_files)
    )
    if eq_df.empty and not fo_df.empty:
        fo_df["FinInstrmTp"] = fo_df["FinInstrmTp"].astype(str).str.strip()
        fo_df["TckrSymb"] = fo_df["TckrSymb"].astype(str).str.strip().str.upper()
        if "OptnTp" in fo_df.columns:
            fo_df["OptnTp"] = fo_df["OptnTp"].astype(str).str.strip()
        fut_fb = fo_df[fo_df["FinInstrmTp"].isin(["STF", "IDF"])].copy()
        if fut_fb.empty:
            fut_fb = fo_df.copy()
        fut_fb = fut_fb.sort_values(["TradDt", "TckrSymb", "XpryDt"]).drop_duplicates(["TradDt", "TckrSymb"])
        eq_df = pd.DataFrame({
            "TradDt": fut_fb["TradDt"].values,
            "Sym": fut_fb["TckrSymb"].values,
            "High": pd.to_numeric(fut_fb["HghPric"], errors="coerce").fillna(0.0).values,
            "Low": pd.to_numeric(fut_fb["LwPric"], errors="coerce").fillna(0.0).values,
            "Close": pd.to_numeric(fut_fb["ClsPric"], errors="coerce").fillna(0.0).values,
            "Prev": pd.to_numeric(fut_fb["PrvsClsgPric"], errors="coerce").fillna(0.0).values,
            "Vol": pd.to_numeric(fut_fb["TtlTradgVol"], errors="coerce").fillna(0.0).values,
            "Val": pd.to_numeric(fut_fb["TtlTrfVal"], errors="coerce").fillna(0.0).values,
            "Exch": "NSE+BSE-FO"
        })
    st.caption(f"Loaded {len(eq_df)} Equity/Spot rows & {len(fo_df)} F&O rows across {fo_df['TradDt'].nunique() if not fo_df.empty else 0} days.")
    if not eq_df.empty:
        eq_df = eq_df.sort_values(["Sym", "TradDt"])
        eq_df["Chg%"] = ((eq_df["Close"] - eq_df["Prev"]) / eq_df["Prev"]) * 100

    st.caption(f"Loaded {len(eq_df)} Equity/Spot rows & {len(fo_df)} F&O rows across {fo_df['TradDt'].nunique() if not fo_df.empty else 0} days.")
    if not eq_df.empty:
        eq_df = eq_df.sort_values(["Sym", "TradDt"])
        eq_df["Chg%"] = ((eq_df["Close"] - eq_df["Prev"]) / eq_df["Prev"]) * 100
        eq_df["Vol_Spike"] = eq_df["Vol"] / eq_df.groupby("Sym")["Vol"].transform(lambda x: x.rolling(5, min_periods=1).mean())
        eq_df["Cr"] = eq_df["Val"] / 1e7
        eq_df["CLV"] = np.where((eq_df["High"] - eq_df["Low"]) > 0, (eq_df["Close"] - eq_df["Low"]) / (eq_df["High"] - eq_df["Low"]), 0.5)
        eq_df["Sector"] = eq_df["Sym"].map(sec_map).fillna("Other / F&O")

        dt = st.selectbox("📅 Select Date", sorted(eq_df["TradDt"].unique(), reverse=True))
        d_eq = eq_df[eq_df["TradDt"] == dt].copy()
        d_fo = fo_df[fo_df["TradDt"] == dt].copy() if not fo_df.empty else pd.DataFrame()

        all_dts_sorted = sorted(eq_df["TradDt"].unique())
        prev_dt = all_dts_sorted[all_dts_sorted.index(dt) - 1] if all_dts_sorted.index(dt) > 0 else None
        prev_fo = fo_df[fo_df["TradDt"] == prev_dt].copy() if (prev_dt and not fo_df.empty) else pd.DataFrame()

        segment = st.radio(
            "🧭 Select Market Segment",
            [
                "🔴 LIVE RESULTS BANNER (All 6 Live Scanners)",
                "📊 Stocks",
                "🏛️ Indices (NIFTY / BANKNIFTY / FINNIFTY / MIDCPNIFTY)"
            ],
            horizontal=True
        )

        # ======================================================================
        # UNIFIED LIVE RESULTS BANNER (2 INDEX LIVE + 4 STOCK LIVE PANELS)
        # ======================================================================
        if segment.startswith("🔴 LIVE RESULTS BANNER"):
            st.header(f"🔴 LIVE RESULTS BANNER — Unified Real-Time Execution Hub ({dt})")
            st.caption("All 6 Live Fyers Scanners (2 Index Live + 4 Stock Live) calculated directly from your uploaded EOD Bhavcopy data.")

            live_tab_idx, live_tab_stk = st.tabs([
                "🏛️ Index Live Scanners (2 Panels)",
                "📊 Stocks Live Scanners (4 Panels)"
            ])

            with live_tab_idx:
                render_live_index_trap_panel(d_fo, dt, key_prefix="banner_idx_trap")
                st.divider()
                st.subheader("📡 2. Fyers Live Breakout & Option Monitor — Indices (index1)")
                b_idx_strict = st.checkbox("🔥 Strict Mode (index1 Live)", value=False, key=f"banner_idx1_strict_{dt}")
                b_idx1_fut, b_idx1_opt = compute_scanner_1_tables(fo_df, dt, is_index=True, strict_mode=b_idx_strict)
                render_s1_live_only(b_idx1_fut, b_idx1_opt, key_prefix=f"banner_index1_{dt}", is_idx_mode=True)

            with live_tab_stk:
                d_eq_live = d_eq.copy()
                if not d_fo.empty and "FinInstrmTp" in d_fo.columns:
                    futs_b = d_fo[d_fo["FinInstrmTp"] == "STF"].groupby("TckrSymb", as_index=False)["ChngInOpnIntrst"].sum()
                    d_eq_live = d_eq_live.merge(futs_b, left_on="Sym", right_on="TckrSymb", how="left")
                    d_eq_live["OI_Signal"] = np.where(
                        d_eq_live["ChngInOpnIntrst"].isna(), "Cash",
                        np.where((d_eq_live["Chg%"] > 0) & (d_eq_live["ChngInOpnIntrst"] > 0), "🟢 Long Buildup",
                        np.where((d_eq_live["Chg%"] < 0) & (d_eq_live["ChngInOpnIntrst"] > 0), "🔴 Short Buildup",
                        np.where(d_eq_live["Chg%"] > 0, "🟡 Short Covering", "🟠 Long Unwinding")))
                    )
                else:
                    d_eq_live["OI_Signal"] = "N/A"

                render_live_morning_mover_panel(eq_df, fo_df, dt, sec_map, key_prefix="banner_morn")
                st.divider()
                render_live_mode3_orb_panel(d_fo, d_eq_live, dt, key_prefix="banner_m3")
                st.divider()
                st.subheader("📡 3. Fyers Live Breakout & Option Monitor — Stocks (stocks1)")
                b_stk_strict = st.checkbox("🔥 Strict Mode (stocks1 Live)", value=False, key=f"banner_stk1_strict_{dt}")
                b_stk1_fut, b_stk1_opt = compute_scanner_1_tables(fo_df, dt, is_index=False, strict_mode=b_stk_strict)
                render_s1_live_only(b_stk1_fut, b_stk1_opt, key_prefix=f"banner_stocks1_{dt}", is_idx_mode=False)
                st.divider()
                render_live_top8_stocks_panel(d_fo, d_eq_live, dt, key_prefix="banner_top8")

      # SEGMENT 1: INDICES SCANNER
        elif segment.startswith("🏛️ Indices"):
            st.subheader(f"🏛️ F&O Indices EOD & Weekly Gamma Scanner ({dt})")
            if not d_fo.empty and "FinInstrmTp" in d_fo.columns:
                active_fo = d_fo[d_fo["XpryDt"] > dt].copy()
                idx_futs = active_fo[active_fo["FinInstrmTp"] == "IDF"].copy()

                if not idx_futs.empty:
                    idx_futs["TckrSymb"] = idx_futs["TckrSymb"].astype(str).str.strip()
                    near_idx = idx_futs.sort_values(["TckrSymb", "XpryDt"]).drop_duplicates("TckrSymb", keep="first").copy()
                    near_idx["Chg%"] = ((near_idx["ClsPric"] - near_idx["PrvsClsgPric"]) / near_idx["PrvsClsgPric"]) * 100
                    near_idx["Cr"] = near_idx["TtlTrfVal"] / 1e7
                    near_idx["CLV"] = np.where((near_idx["HghPric"] - near_idx["LwPric"]) > 0, (near_idx["ClsPric"] - near_idx["LwPric"]) / (near_idx["HghPric"] - near_idx["LwPric"]), 0.5)
                    near_idx["OI_Signal"] = np.where(
                        (near_idx["Chg%"] > 0) & (near_idx["ChngInOpnIntrst"] > 0), "🟢 Long Buildup",
                        np.where((near_idx["Chg%"] < 0) & (near_idx["ChngInOpnIntrst"] > 0), "🔴 Short Buildup",
                        np.where(near_idx["Chg%"] > 0, "🟡 Short Covering", "🟠 Long Unwinding"))
                    )

                    st.markdown("**1️⃣ Index Futures EOD Summary**")
                    cols_f = ["TckrSymb", "XpryDt", "ClsPric", "Chg%", "CLV", "TtlTradgVol", "Cr", "OpnIntrst", "ChngInOpnIntrst", "OI_Signal"]
                    ren_f = {"TckrSymb": "Index", "XpryDt": "Fut_Expiry", "ClsPric": "Close", "TtlTradgVol": "Volume", "OpnIntrst": "OI", "ChngInOpnIntrst": "OI_Chg"}
                    st.dataframe(near_idx[cols_f].rename(columns=ren_f), use_container_width=True, hide_index=True)

                    # 9:15 AM MORNING OPEN TRIGGER, ENTRY, STOP-LOSS & TARGET (NO API NEEDED)
                    st.divider()
                    st.subheader("⏱️ 9:15 AM Morning Open Trigger, Entry, Stop-Loss & Target (Indices)")
                    st.caption("Type today's 9:15 AM Open price in 'Today_Open_915' to get automatic CE / PE Entry, SL, and Target:")

                    def get_idx_inst_summary(fo_data, idx_sym):
                        sub_i = fo_data[(fo_data["FinInstrmTp"] == "IDO") & (fo_data["TckrSymb"].astype(str).str.strip() == idx_sym) & (fo_data["OptnTp"].isin(["CE", "PE"]))].copy()
                        if sub_i.empty:
                            return "N/A", "N/A"
                        near_e = sub_i["XpryDt"].min()
                        sub_i = sub_i[sub_i["XpryDt"] == near_e].copy()
                        sub_i["Chg%"] = np.where(sub_i["PrvsClsgPric"] > 0, ((sub_i["ClsPric"] - sub_i["PrvsClsgPric"]) / sub_i["PrvsClsgPric"]) * 100, 0.0)
                        top10 = sub_i.sort_values("TtlTrfVal", ascending=False).head(10)
                        ce_wr = ((top10["OptnTp"] == "CE") & (top10["Chg%"] < 0) & (top10["ChngInOpnIntrst"] > 0)).sum()
                        pe_wr = ((top10["OptnTp"] == "PE") & (top10["Chg%"] < 0) & (top10["ChngInOpnIntrst"] > 0)).sum()
                        bias = f"🔴 Bearish ({ce_wr} CE vs {pe_wr} PE Writing)" if ce_wr > pe_wr else (f"🟢 Bullish ({pe_wr} PE vs {ce_wr} CE Writing)" if pe_wr > ce_wr else f"🟡 Balanced ({ce_wr} CE / {pe_wr} PE)")

                        fmt_s = lambda x: int(x) if float(x).is_integer() else round(float(x), 2)
                        ce_w_df = top10[(top10["OptnTp"] == "CE") & (top10["ChngInOpnIntrst"] > 0)]
                        pe_w_df = top10[(top10["OptnTp"] == "PE") & (top10["ChngInOpnIntrst"] > 0)]
                        ce_wall_s = f"{fmt_s(ce_w_df.sort_values('TtlTrfVal', ascending=False).iloc[0]['StrkPric'])} CE" if not ce_w_df.empty else "—"
                        pe_wall_s = f"{fmt_s(pe_w_df.sort_values('TtlTrfVal', ascending=False).iloc[0]['StrkPric'])} PE" if not pe_w_df.empty else "—"
                        return bias, f"Sup: {pe_wall_s} | Res: {ce_wall_s}"

                    inst_meta = {sym: get_idx_inst_summary(active_fo, sym) for sym in near_idx["TckrSymb"]}

                    piv_base = near_idx[["TckrSymb", "ClsPric", "HghPric", "LwPric"]].copy()
                    piv_base["Piv"] = ((piv_base["HghPric"] + piv_base["LwPric"] + piv_base["ClsPric"]) / 3.0).round(2)
                    piv_base["CE_R1"] = (2 * piv_base["Piv"] - piv_base["LwPric"]).round(2)
                    piv_base["CE_R2"] = (piv_base["Piv"] + (piv_base["HghPric"] - piv_base["LwPric"])).round(2)
                    piv_base["PE_S1"] = (2 * piv_base["Piv"] - piv_base["HghPric"]).round(2)
                    piv_base["PE_S2"] = (piv_base["Piv"] - (piv_base["HghPric"] - piv_base["LwPric"])).round(2)

                    open_input_df = pd.DataFrame({
                        "Index": piv_base["TckrSymb"],
                        "Prev_Close": piv_base["ClsPric"].round(2),
                        "Today_Open_915": [0.0] * len(piv_base),
                        "EOD_Inst_Bias": [inst_meta[s][0] for s in piv_base["TckrSymb"]],
                        "Nearest_Inst_Wall": [inst_meta[s][1] for s in piv_base["TckrSymb"]],
                        "Pivot": piv_base["Piv"],
                        "CE_R1": piv_base["CE_R1"], "CE_R2": piv_base["CE_R2"],
                        "PE_S1": piv_base["PE_S1"], "PE_S2": piv_base["PE_S2"]
                    })

                    edited_open = st.data_editor(
                        open_input_df,
                        disabled=["Index", "Prev_Close", "EOD_Inst_Bias", "Nearest_Inst_Wall", "Pivot", "CE_R1", "CE_R2", "PE_S1", "PE_S2"],
                        use_container_width=True, hide_index=True, key=f"morning_open_editor_{dt}"
                    )

                    def build_idx_plan(row):
                        op = float(row["Today_Open_915"])
                        if op <= 0:
                            return pd.Series(["⏳ Enter 9:15 Open", "—", "—", "—", "—"])
                        gap_pct = ((op - row["Prev_Close"]) / row["Prev_Close"]) * 100
                        idx_nm = row["Index"]

                        ce_info = get_strikes(active_fo, idx_nm, op, "CE", trade_dt=dt)
                        pe_info = get_strikes(active_fo, idx_nm, op, "PE", trade_dt=dt)
                        ce_pick = f"{ce_info['At-The-Money']} | {ce_info['1-Step Out-Of-The-Money']}"
                        pe_pick = f"{pe_info['At-The-Money']} | {pe_info['1-Step Out-Of-The-Money']}"

                        if op > row["CE_R2"]:
                            tgt = round(row["CE_R1"] + (row["CE_R2"] - row["CE_R1"]) * 2, 2)
                            return pd.Series([f"🟢 BIG GAP-UP: BUY CE ({gap_pct:+.2f}%)", ce_pick, f"Break above 15m High (Open: {op:.2f})", f"Below {row['CE_R2']:.2f} (R2)", f"{tgt:.2f} (R3)"])
                        elif op > row["CE_R1"]:
                            return pd.Series([f"🟢 BUY CE ({gap_pct:+.2f}% > R1)", ce_pick, f"Break above 15m High (Open: {op:.2f})", f"Below {row['CE_R1']:.2f} (R1)", f"{row['CE_R2']:.2f} (R2)"])
                        elif op < row["PE_S2"]:
                            tgt = round(row["PE_S1"] - (row["PE_S1"] - row["PE_S2"]) * 2, 2)
                            return pd.Series([f"🔴 BIG GAP-DOWN: BUY PE ({gap_pct:+.2f}%)", pe_pick, f"Break below 15m Low (Open: {op:.2f})", f"Above {row['PE_S2']:.2f} (S2)", f"{tgt:.2f} (S3)"])
                        elif op < row["PE_S1"]:
                            return pd.Series([f"🔴 BUY PE ({gap_pct:+.2f}% < S1)", pe_pick, f"Break below 15m Low (Open: {op:.2f})", f"Above {row['PE_S1']:.2f} (S1)", f"{row['PE_S2']:.2f} (S2)"])
                        elif op >= row["Prev_Close"]:
                            return pd.Series(["🟡 Neutral-Bullish (Wait R1)", ce_pick, f"Index crosses above {row['CE_R1']:.2f} (R1)", f"Below {row['Prev_Close']:.2f} (Prev Close)", f"{row['CE_R2']:.2f} (R2)"])
                        else:
                            return pd.Series(["🟠 Neutral-Bearish (Wait S1)", pe_pick, f"Index drops below {row['PE_S1']:.2f} (S1)", f"Above {row['Prev_Close']:.2f} (Prev Close)", f"{row['PE_S2']:.2f} (S2)"])

                    edited_open[["Intraday_Action", "Option_Strike_To_Buy", "Index_Entry_Trigger", "Index_Stop_Loss", "Index_Target"]] = edited_open.apply(build_idx_plan, axis=1)
                    if (edited_open["Today_Open_915"] > 0).any():
                        st.dataframe(
                            edited_open[edited_open["Today_Open_915"] > 0][["Index", "Prev_Close", "Today_Open_915", "EOD_Inst_Bias", "Nearest_Inst_Wall", "Intraday_Action", "Option_Strike_To_Buy", "Index_Entry_Trigger", "Index_Stop_Loss", "Index_Target"]],
                            use_container_width=True, hide_index=True
                        )
                    st.success("🟢 Index CALL (CE) Strikes, OI Walls & Gamma Watch (Next Active Expiry)")
                    ce_rows = [{"Index": r["TckrSymb"], "Close": r["ClsPric"], "Chg%": round(r["Chg%"], 2), "OI_Signal": r["OI_Signal"], **get_strikes(active_fo, r["TckrSymb"], r["ClsPric"], "CE", r["HghPric"], r["LwPric"], dt)} for _, r in near_idx.iterrows()]
                    st.dataframe(pd.DataFrame(ce_rows), use_container_width=True, hide_index=True)
                    st.error("🔴 Index PUT (PE) Strikes, OI Walls & Gamma Watch (Next Active Expiry)")
                    pe_rows = [{"Index": r["TckrSymb"], "Close": r["ClsPric"], "Chg%": round(r["Chg%"], 2), "OI_Signal": r["OI_Signal"], **get_strikes(active_fo, r["TckrSymb"], r["ClsPric"], "PE", r["HghPric"], r["LwPric"], dt)} for _, r in near_idx.iterrows()]
                    st.dataframe(pd.DataFrame(pe_rows), use_container_width=True, hide_index=True)
                    st.divider()
                    st.subheader(f"🔎 Inspect Specific Index Strikes ({dt})")
                    sel_idx = st.selectbox("Select Index to Inspect Option Chain Strikes", near_idx["TckrSymb"].tolist(), key=f"idx_pick_{dt}")
                    idx_opts = active_fo[(active_fo["FinInstrmTp"] == "IDO") & (active_fo["TckrSymb"].astype(str).str.strip() == sel_idx) & (active_fo["OptnTp"].isin(["CE", "PE"]))].copy()

                    if not idx_opts.empty:
                        avail_exps = sorted(idx_opts["XpryDt"].unique())
                        near_exp_i = st.selectbox(f"Select Expiry for {sel_idx}", options=avail_exps, index=0, key=f"exp_pick_{sel_idx}_{dt}")
                        chain = idx_opts[idx_opts["XpryDt"] == near_exp_i].copy()
                        chain["Strk_Int"] = chain["StrkPric"].apply(lambda x: int(x) if float(x).is_integer() else round(float(x), 2))
                        spot_val = float(near_idx.loc[near_idx["TckrSymb"] == sel_idx, "ClsPric"].iloc[0])

                        all_strikes_list = sorted(chain["Strk_Int"].unique())
                        closest_3 = sorted(all_strikes_list, key=lambda s: abs(s - spot_val))[:3]
                        picked_strikes = st.multiselect(f"Select Strikes for {sel_idx} (Expiry: {near_exp_i} | Spot: {spot_val})", options=all_strikes_list, default=sorted(closest_3), key=f"strikes_{sel_idx}_{near_exp_i}_{dt}")
                        if picked_strikes:
                            sub_chain = chain[chain["Strk_Int"].isin(picked_strikes)].sort_values(["Strk_Int", "OptnTp"]).copy()
                            sub_chain["Chg%"] = np.where(sub_chain["PrvsClsgPric"] > 0, ((sub_chain["ClsPric"] - sub_chain["PrvsClsgPric"]) / sub_chain["PrvsClsgPric"]) * 100, 0.0)
                            sub_chain["Cr"] = sub_chain["TtlTrfVal"] / 1e7
                            sub_chain["Activity"] = np.where((sub_chain["Chg%"] > 0) & (sub_chain["ChngInOpnIntrst"] > 0), "🟢 Option Buying", np.where((sub_chain["Chg%"] < 0) & (sub_chain["ChngInOpnIntrst"] > 0), "🔴 Option Writing", np.where(sub_chain["Chg%"] > 0, "🟡 Short Covering", "🟠 Long Unwinding")))
                            cols_c = ["TckrSymb", "Strk_Int", "OptnTp", "ClsPric", "Chg%", "TtlTradgVol", "Cr", "OpnIntrst", "ChngInOpnIntrst", "Activity"]
                            ren_c = {"TckrSymb": "Index", "Strk_Int": "Strike", "OptnTp": "Type", "ClsPric": "Close", "TtlTradgVol": "Volume", "OpnIntrst": "OI", "ChngInOpnIntrst": "OI_Chg"}
                            st.dataframe(sub_chain[cols_c].rename(columns=ren_c), use_container_width=True, hide_index=True)
                    
                    # ==========================================================
                    # AUTOMATED INDEX EOD TRAP PLAYBOOK & FYERS EXECUTION ENGINE
                    # ==========================================================
                    st.divider()
                    st.subheader(f"🤖 Automated Index EOD Trap Playbook & Live Execution ({sel_idx} | {near_exp_i})")

                    trap_scope = st.radio(
                        "🎯 Strike Selection Scope for EOD Seller Trap Detection",
                        ["🎯 Selected Strikes (from Table Above)", "📐 ATM Zone (±1.5% of Spot)"],
                        horizontal=True,
                        key=f"trap_scope_{sel_idx}_{near_exp_i}_{dt}"
                    )
                    scope_code = "selected" if trap_scope.startswith("🎯") else "atm"
                    trap_data = extract_index_eod_traps(
                        active_fo, sel_idx, near_exp_i,
                        spot_px=spot_val,
                        allowed_strikes=picked_strikes,
                        scope_mode=scope_code
                    )

                    trap_data = extract_index_eod_traps(active_fo, sel_idx, near_exp_i, spot_px=spot_val, allowed_strikes=picked_strikes, scope_mode=scope_code)
                    if trap_data:
                        t_c1, t_c2, t_c3, t_c4 = st.columns(4)
                        t_c1.metric(
                            "Top CE Seller Trap",
                            f"{trap_data['ce_strike']} CE @ ₹{trap_data['ce_eod_close']}",
                            f"OI Chg: {trap_data['ce_oi_chg']:+,}"
                        )
                        t_c2.metric(
                            "Top PE Seller Trap",
                            f"{trap_data['pe_strike']} PE @ ₹{trap_data['pe_eod_close']}",
                            f"OI Chg: {trap_data['pe_oi_chg']:+,}"
                        )
                        t_c3.metric("Major PE Floor Wall", f"{trap_data['pe_wall']} PE")
                        t_c4.metric("Major CE Ceiling Wall", f"{trap_data['ce_wall']} CE")

                        with st.expander("⚙️ Configure Live Evaluation & Auto-Execution Settings", expanded=True):
                            ec1, ec2, ec3, ec4 = st.columns(4)
                            exec_mode = ec1.selectbox(
                                "Execution Mode",
                                ["🧪 Paper / Signal Only", "🚀 Live Fyers Order (INTRADAY)"],
                                key=f"idx_exec_mode_{sel_idx}_{dt}"
                            )
                            lot_mult = ec2.number_input(
                                f"Lots (1 Lot = {INDEX_LOT_SIZES.get(sel_idx, 50)} Qty)",
                                min_value=1, max_value=50, value=1, step=1,
                                key=f"idx_lots_{sel_idx}_{dt}"
                            )
                            req_15m = ec3.checkbox(
                                "Require 15m Candle Close > EOD Line",
                                value=True,
                                key=f"idx_req15m_{sel_idx}_{dt}"
                            )
                            auto_fire = ec4.checkbox(
                                "⚡ Auto-Fire Order on Trigger (1x/day)",
                                value=False,
                                key=f"idx_autofire_{sel_idx}_{dt}"
                            )

                            man_c1, man_c2, man_c3 = st.columns([1.5, 1.5, 2])
                            manual_ce_ltp = man_c1.number_input(
                                f"Manual/Fallback {trap_data['ce_strike']} CE LTP (₹)",
                                min_value=0.0, value=0.0, step=1.0,
                                key=f"man_ce_{sel_idx}_{dt}"
                            )
                            manual_pe_ltp = man_c2.number_input(
                                f"Manual/Fallback {trap_data['pe_strike']} PE LTP (₹)",
                                min_value=0.0, value=0.0, step=1.0,
                                key=f"man_pe_{sel_idx}_{dt}"
                            )
                            run_eval = man_c3.button(
                                f"🔍 Evaluate Live {sel_idx} Setup Now",
                                key=f"eval_idx_btn_{sel_idx}_{dt}"
                            )
                            auto_poll_idx = man_c3.checkbox(
                                "⏱️ Auto-Poll Every 15s",
                                value=False,
                                key=f"poll_idx_{sel_idx}_{dt}"
                            )

                        if run_eval or auto_poll_idx or manual_ce_ltp > 0 or manual_pe_ltp > 0:
                            ce_live, pe_live = manual_ce_ltp, manual_pe_ltp
                            ce_15m_c, pe_15m_c = None, None
                            fetch_note = "Using Manual LTP Inputs"

                            fy_cid_idx = st.session_state.get("fyers_client_id", "")
                            fy_tok_idx = st.session_state.get("fyers_access_token", "")

                            if fy_cid_idx and fy_tok_idx:
                                try:
                                    from fyers_apiv3 import fyersModel
                                    from datetime import datetime
                                    import pytz, time

                                    fy_obj = fyersModel.FyersModel(
                                        client_id=fy_cid_idx.strip(), is_async=False,
                                        token=fy_tok_idx.strip(), log_path=""
                                    )
                                    ist_t = datetime.now(pytz.timezone("Asia/Kolkata"))
                                    today_d = ist_t.strftime("%Y-%m-%d")

                                    q_opt = fy_obj.quotes({"symbols": f"{trap_data['ce_fsym']},{trap_data['pe_fsym']}"})
                                    if q_opt.get("s") == "ok":
                                        q_map = {item.get("n"): float(item.get("v", {}).get("lp", 0.0)) for item in q_opt.get("d", [])}
                                        if q_map.get(trap_data["ce_fsym"], 0.0) > 0:
                                            ce_live = q_map[trap_data["ce_fsym"]]
                                        if q_map.get(trap_data["pe_fsym"], 0.0) > 0:
                                            pe_live = q_map[trap_data["pe_fsym"]]
                                        fetch_note = f"Live Fyers Feed @ {ist_t.strftime('%H:%M:%S')} IST"

                                    # Fetch latest completed 15m candle closes for confirmation
                                    for opt_key, fsym_opt in [("CE", trap_data["ce_fsym"]), ("PE", trap_data["pe_fsym"])]:
                                        h_opt = fy_obj.history({
                                            "symbol": fsym_opt, "resolution": "15", "date_format": "1",
                                            "range_from": today_d, "range_to": today_d, "cont_flag": "1"
                                        })
                                        c_list = h_opt.get("candles", [])
                                        if len(c_list) >= 2:
                                            last_closed = float(c_list[-2][4])
                                        else:
                                            last_closed = None
                                        if opt_key == "CE":
                                            ce_15m_c = last_closed
                                        else:
                                            pe_15m_c = last_closed
                                except Exception as ex:
                                    st.warning(f"Fyers Live Option Fetch Note: {ex}")

                            if ce_live > 0 and pe_live > 0:
                                plan = evaluate_index_playbook(trap_data, ce_live, pe_live, ce_15m_c, pe_15m_c)
                                st.caption(f"📡 Data Source: {fetch_note} | Symbols: `{trap_data['ce_fsym']}` & `{trap_data['pe_fsym']}`")

                                if plan["action"] == "NO_TRADE":
                                    st.warning(f"**Verdict:** {plan['regime']} — **{plan['entry_zone']}**")
                                else:
                                    st.success(f"**Verdict:** {plan['regime']}")
                                    res_df = pd.DataFrame([{
                                        "Index": sel_idx,
                                        "Action": f"BUY {plan['strike_lbl']}",
                                        "Fyers_Symbol": plan["target_sym"],
                                        "EOD_Green_Line": f"₹{plan['eod_line']}",
                                        "Live_LTP": f"₹{plan['live_px']} ({plan['dist_pct']:+.1f}%)",
                                        "15m_Close_Confirm": "✅ Confirmed" if plan["c15_ok"] else "⏳ Waiting 15m Close",
                                        "Ideal_Entry_Zone": plan["entry_zone"],
                                        "Hard_Stop_Loss": f"₹{plan['stop_loss']}",
                                        "Target_1 / Target_2": f"₹{plan['target_1']} / ₹{plan['target_2']}"
                                    }])
                                    st.dataframe(res_df, use_container_width=True, hide_index=True)

                                    if plan["chase_guard"]:
                                        st.warning(f"⚠️ Anti-Chase Guard Active: Option is already {plan['dist_pct']:.1f}% above its EOD green line. Wait for a dip toward {plan['entry_zone']} before entering.")

                                    qty_total = int(lot_mult * INDEX_LOT_SIZES.get(sel_idx, 50))
                                    cond_15m_pass = (not req_15m) or plan["c15_ok"]
                                    order_lock_key = f"executed_{sel_idx}_{near_exp_i}_{plan['target_sym']}_{dt}"

                                    def execute_fyers_option_order():
                                        if st.session_state.get(order_lock_key, False):
                                            st.info(f"🔒 Order already placed today for {plan['target_sym']}. Duplicate order blocked.")
                                            return
                                        if exec_mode.startswith("🧪"):
                                            st.session_state[order_lock_key] = True

                    st.divider()
                    st.subheader(f"🏦 Institutional Turnover & OI Activity in Index Strikes ({dt})")
                    all_ido = active_fo[(active_fo["FinInstrmTp"] == "IDO") & (active_fo["OptnTp"].isin(["CE", "PE"]))].copy()
                    if not all_ido.empty:
                        all_ido["TckrSymb"] = all_ido["TckrSymb"].astype(str).str.strip()
                        nearest_exp_map = all_ido.groupby("TckrSymb")["XpryDt"].min().to_dict()
                        all_ido = all_ido[all_ido["XpryDt"] == all_ido["TckrSymb"].map(nearest_exp_map)].copy()
                        avail_inst_indices = sorted(all_ido["TckrSymb"].unique())
                        core_defaults = [i for i in ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"] if i in avail_inst_indices]
                        sel_inst_indices = st.multiselect("Select Indices to View Top 10 Strikes by Turnover", options=avail_inst_indices, default=core_defaults if core_defaults else avail_inst_indices, key=f"inst_idx_filter_{dt}")
                        if sel_inst_indices:
                            all_ido = all_ido[all_ido["TckrSymb"].isin(sel_inst_indices)].copy()
                            all_ido["Cr"] = all_ido["TtlTrfVal"] / 1e7
                            all_ido["Chg%"] = np.where(all_ido["PrvsClsgPric"] > 0, ((all_ido["ClsPric"] - all_ido["PrvsClsgPric"]) / all_ido["PrvsClsgPric"]) * 100, 0.0)
                            all_ido["Strk_Int"] = all_ido["StrkPric"].apply(lambda x: int(x) if float(x).is_integer() else round(float(x), 2))
                            all_ido["Activity"] = np.where((all_ido["Chg%"] > 0) & (all_ido["ChngInOpnIntrst"] > 0), "🟢 Option Buying", np.where((all_ido["Chg%"] < 0) & (all_ido["ChngInOpnIntrst"] > 0), "🔴 Option Writing", np.where(all_ido["Chg%"] > 0, "🟡 Short Covering", "🟠 Long Unwinding")))
                            top_per_idx = all_ido.sort_values("Cr", ascending=False).groupby("TckrSymb", as_index=False).head(10).sort_values(["TckrSymb", "Cr"], ascending=[True, False])
                            cols_i = ["TckrSymb", "XpryDt", "Strk_Int", "OptnTp", "ClsPric", "Chg%", "TtlTradgVol", "Cr", "OpnIntrst", "ChngInOpnIntrst", "Activity"]
                            ren_i = {"TckrSymb": "Index", "XpryDt": "Expiry", "Strk_Int": "Strike", "OptnTp": "Type", "ClsPric": "Close", "TtlTradgVol": "Volume", "OpnIntrst": "OI", "ChngInOpnIntrst": "OI_Chg"}
                            st.dataframe(top_per_idx[cols_i].rename(columns=ren_i), use_container_width=True, hide_index=True)
                    st.divider()
                    st.subheader(f"🧱 Index Option Walls, Max Pain & Expiry Risk ({dt})")
                    idx_wall_rows = []
                    for _, r in near_idx.iterrows():
                        sym_i, spot_i = r["TckrSymb"], float(r["ClsPric"])
                        sub_opt_i = active_fo[(active_fo["FinInstrmTp"] == "IDO") & (active_fo["TckrSymb"].astype(str).str.strip() == sym_i) & (active_fo["OptnTp"].isin(["CE", "PE"]))].copy()
                        if sub_opt_i.empty:
                            continue
                        near_exp_w = sub_opt_i["XpryDt"].min()
                        exp_df_i = sub_opt_i[sub_opt_i["XpryDt"] == near_exp_w]
                        dte_i = (pd.to_datetime(near_exp_w) - pd.to_datetime(dt)).days
                        ce_i, pe_i = exp_df_i[exp_df_i["OptnTp"] == "CE"], exp_df_i[exp_df_i["OptnTp"] == "PE"]
                        if ce_i.empty or pe_i.empty:
                            continue
                        res_k, sup_k = ce_i.loc[ce_i["OpnIntrst"].idxmax(), "StrkPric"], pe_i.loc[pe_i["OpnIntrst"].idxmax(), "StrkPric"]
                        strikes_i = sorted(exp_df_i["StrkPric"].unique())
                        min_p, mp_strike = float("inf"), strikes_i[0]
                        for s in strikes_i:
                            pain = ((s - ce_i["StrkPric"]).clip(lower=0) * ce_i["OpnIntrst"]).sum() + ((pe_i["StrkPric"] - s).clip(lower=0) * pe_i["OpnIntrst"]).sum()
                            if pain < min_p:
                                min_p, mp_strike = pain, s
                        idx_wall_rows.append({"Index": sym_i, "Expiry": near_exp_w, "Spot": round(spot_i, 2), "Support_Wall (Max PE OI)": sup_k, "Resistance_Wall (Max CE OI)": res_k, "Max_Pain": mp_strike, "Days_to_Expiry": dte_i, "Theta_Alert": "⚠️ High Decay (Use ATM)" if dte_i <= 2 else "✅ Safe Time Value"})
                    if idx_wall_rows:
                        st.dataframe(pd.DataFrame(idx_wall_rows), use_container_width=True, hide_index=True)

                    st.divider()
                    st.subheader(f"📐 Index ATM Straddle Expected Move, OI Wall Shift & Squeeze Alerts ({dt})")
                    idx_adv_rows = [res for _, r in near_idx.iterrows() if (res := build_straddle_and_shift(active_fo, prev_fo, r["TckrSymb"], float(r["ClsPric"]), dt)) is not None]
                    if idx_adv_rows:
                        idx_adv_df = pd.DataFrame(idx_adv_rows)
                        st.dataframe(idx_adv_df, use_container_width=True, hide_index=True)
                        e1, e2 = st.columns(2)
                        e1.download_button("📥 Download Index Straddle & OI Shift (CSV)", data=idx_adv_df.to_csv(index=False).encode("utf-8"), file_name=f"NSE_Indices_Analysis_{dt}.csv", mime="text/csv")
                        e2.download_button("📺 Export Index Watchlist (TradingView .txt)", data=",".join([f"NSE:{s}" for s in idx_adv_df["Symbol"].unique()]).encode("utf-8"), file_name=f"TV_Indices_Watchlist_{dt}.txt", mime="text/plain")

                    if len(all_dts_sorted) > 1 and not fo_df.empty and "FinInstrmTp" in fo_df.columns:
                        st.divider()
                        first_dt_i, last_dt_i = all_dts_sorted[0], all_dts_sorted[-1]
                        st.subheader(f"📆 Full-Period Index Positional Trend ({first_dt_i} to {last_dt_i})")
                        all_idf = fo_df[fo_df["FinInstrmTp"] == "IDF"].copy()
                        all_idf["TckrSymb"] = all_idf["TckrSymb"].astype(str).str.strip()
                        near_all_idf = all_idf.sort_values(["TradDt", "TckrSymb", "XpryDt"]).drop_duplicates(["TradDt", "TckrSymb"], keep="first")
                        near_all_idf = all_idf.sort_values(["TradDt", "TckrSymb", "XpryDt"]).drop_duplicates(["TradDt", "TckrSymb"], keep="first")
                        s_idx = near_all_idf[near_all_idf["TradDt"] == first_dt_i][["TckrSymb", "ClsPric"]].rename(columns={"TckrSymb": "Index", "ClsPric": "Start_Close"})
                        e_idx = near_all_idf[near_all_idf["TradDt"] == last_dt_i][["TckrSymb", "ClsPric"]].rename(columns={"TckrSymb": "Index", "ClsPric": "End_Close"})
                        v_idx = near_all_idf.groupby("TckrSymb", as_index=False)["TtlTradgVol"].mean().rename(columns={"TckrSymb": "Index", "TtlTradgVol": "Avg_Daily_Vol"})
                        idx_period = e_idx.merge(s_idx, on="Index").merge(v_idx, on="Index")
                        idx_period["Period_Return%"] = (((idx_period["End_Close"] - idx_period["Start_Close"]) / idx_period["Start_Close"]) * 100).round(2)
                        st.dataframe(idx_period.sort_values("Period_Return%", ascending=False), use_container_width=True, hide_index=True)

            # Index ATM/OTM Short-Covering Squeeze Scanner with Dropdown Filter
            if not d_fo.empty and "OptnTp" in d_fo.columns:
                ido = d_fo[(d_fo["FinInstrmTp"] == "IDO") & (d_fo["OptnTp"].isin(["CE", "PE"])) & (d_fo["XpryDt"] >= dt)].copy()
                if not ido.empty:
                    ido["Chg%"] = np.where(ido["PrvsClsgPric"] > 0, ((ido["ClsPric"] - ido["PrvsClsgPric"]) / ido["PrvsClsgPric"]) * 100, 0.0)
                    ido["Cr"] = ido["TtlTrfVal"] / 1e7
                    sq_idx = ido[(ido["Chg%"] > 8.0) & (ido["ChngInOpnIntrst"] < 0) & (ido["Cr"] >= 50.0)].copy()
                    st.divider()
                    st.subheader(f"🔥 Index Option Short-Covering Squeeze Alerts ({dt})")

                    avail_sq_indices = ["All Indices"] + sorted(ido["TckrSymb"].dropna().unique().tolist())
                    sel_sq_idx = st.selectbox(
                        "Select Index to View Short-Covering Squeezes",
                        avail_sq_indices,
                        key="idx_squeeze_filter"
                    )

                    if sel_sq_idx != "All Indices":
                        sq_idx = sq_idx[sq_idx["TckrSymb"] == sel_sq_idx].copy()

                    if not sq_idx.empty:
                        sq_idx["Squeeze_Alert"] = np.where(
                            sq_idx["OptnTp"] == "CE",
                            "🔥 Bullish CE Short Squeeze",
                            "🔥 Bearish PE Short Squeeze"
                        )
                        sq_idx = sq_idx.sort_values("Cr", ascending=False).head(15)
                        st.dataframe(
                            sq_idx[["TckrSymb", "XpryDt", "StrkPric", "OptnTp", "ClsPric", "Chg%", "Cr", "OpnIntrst", "ChngInOpnIntrst", "Squeeze_Alert"]]
                            .rename(columns={"TckrSymb": "Index", "XpryDt": "Expiry", "StrkPric": "Strike", "OptnTp": "Type", "ClsPric": "Close", "OpnIntrst": "OI", "ChngInOpnIntrst": "OI_Chg"}),
                            use_container_width=True,
                            hide_index=True
                        )
                    else:
                        st.info(f"No short-covering squeeze (>8% price jump + OI drop + ₹50 Cr turnover) detected for {sel_sq_idx} on {dt}.")
                        render_institutional_radar_section(fo_df, dt, is_index=True, key_prefix="idx_radar")
            # ==================================================================
            # HEADING: index1 (4-TAB POSITIONAL & OPTION BUYING SCANNER - INDICES)
            # ==================================================================
            st.divider()
            st.header("📈 index1 — Indices Positional & Next-Day Option Scanner")
            idx1_strict = st.checkbox(
                "🔥 Strict / High-Conviction Mode (index1)",
                value=False,
                key=f"idx1_strict_{dt}"
            )
            if idx1_strict:
                st.success("Active: Coil <= 1.0% | 3D OI >= 15% | Massive OI >= 30% | Score >= 6 | PCR >= 1.30 / <= 0.60")
            else:
                st.info("Active: Standard Mode (Coil <= 2.5% | 3D OI >= 5% | Massive OI >= 20% | Score >= 4 | PCR >= 1.25 / <= 0.65)")

            idx1_fut, idx1_opt = compute_scanner_1_tables(fo_df, dt, is_index=True, strict_mode=idx1_strict)
            render_scanner_1_tabs(idx1_fut, idx1_opt, key_prefix=f"index1_{dt}")

        # SEGMENT 2: STOCKS SCANNER
        else:
            if not d_fo.empty and "FinInstrmTp" in d_fo.columns:
                futs = d_fo[d_fo["FinInstrmTp"] == "STF"].groupby("TckrSymb", as_index=False)["ChngInOpnIntrst"].sum()
                d_eq = d_eq.merge(futs, left_on="Sym", right_on="TckrSymb", how="left")
                d_eq["OI_Signal"] = np.where(
                    d_eq["ChngInOpnIntrst"].isna(), "Cash",
                    np.where((d_eq["Chg%"] > 0) & (d_eq["ChngInOpnIntrst"] > 0), "🟢 Long Buildup",
                    np.where((d_eq["Chg%"] < 0) & (d_eq["ChngInOpnIntrst"] > 0), "🔴 Short Buildup",
                    np.where(d_eq["Chg%"] > 0, "🟡 Short Covering", "🟠 Long Unwinding")))
                )
            else:
                d_eq["OI_Signal"] = "N/A"
    
            liq = d_eq[d_eq["Cr"] >= 5.0] if not d_eq[d_eq["Cr"] >= 5.0].empty else d_eq
            st.divider()
            st.subheader("⚡ Live Market-Wide Morning Mover Scanner (09:15 AM – 10:00 AM)")
            m_c1, m_c2, m_c3 = st.columns([1.4, 1.4, 1.6])
            run_morn_btn = m_c1.button("🚀 Scan All ~180 F&O Stocks Live", key=f"morn_scan_btn_{dt}")
            auto_morn = m_c2.checkbox("⏱️ Auto-Refresh Every 15s", key=f"morn_auto_{dt}")
            only_vwap_brk = m_c3.checkbox("🎯 Strict Filter (VWAP + PDH/PDL Break Only)", value=True, key=f"morn_strict_{dt}")

            m_cid = st.session_state.get("fyers_client_id", "")
            m_tok = st.session_state.get("fyers_access_token", "")
            cache_key = f"morn_scan_cache_{dt}"

            if run_morn_btn or auto_morn:
                if not m_cid or not m_tok:
                    st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
                else:
                    from fyers_apiv3 import fyersModel
                    fy_morn = fyersModel.FyersModel(
                        client_id=m_cid.strip(), is_async=False,
                        token=m_tok.strip(), log_path=""
                    )
                    st.session_state[cache_key] = run_live_morning_scanner(fy_morn, eq_df, fo_df, dt, sec_map)

            df_morn = st.session_state.get(cache_key, pd.DataFrame())
            if not df_morn.empty:
                sniper_morn = df_morn.copy()
                if only_vwap_brk:
                    sniper_morn = sniper_morn[
                        sniper_morn["VWAP_Aligned"].str.startswith("✅") &
                        (sniper_morn["Prev_Day_Break"] != "Inside Range")
                    ]

                top5_df = sniper_morn.head(5) if not sniper_morn.empty else df_morn.head(5)
                disp_cols = [c for c in top5_df.columns if c not in ("Fyers_Opt_Sym", "EOD_Opt_Close")]

                st.markdown("### 🏆 Top 5 Highest-Conviction Morning Picks (Best to Trade)")
                if sniper_morn.empty:
                    st.info("No stocks passed the strict VWAP + PDH/PDL filter yet. Showing top 5 overall:")
                st.dataframe(top5_df[disp_cols], use_container_width=True, hide_index=True)

                # --- 1-CLICK OPTION BUY PANEL ---
                st.markdown("#### ⚡ 1-Click Option Buy Execution (Top 5 Sniper Queue)")
                tradable_q = top5_df[top5_df["Fyers_Opt_Sym"] != ""].reset_index(drop=True)
                if not tradable_q.empty:
                    oc1, oc2, oc3, oc4, oc5 = st.columns([1.3, 1.3, 1.0, 1.1, 1.5])
                    pick_stk = oc1.selectbox("1. Pick Stock", tradable_q["Sym"].tolist(), key=f"morn_pick_{dt}")
                    p_row = tradable_q[tradable_q["Sym"] == pick_stk].iloc[0]

                    ord_mode_m = oc2.selectbox(
                        "2. Order Mode",
                        ["🧪 Paper / Simulate", "🚀 Live Fyers (INTRADAY)"],
                        key=f"morn_mode_{dt}"
                    )
                    lots_m = oc3.number_input(
                        f"3. Lots (1={int(p_row['Lot_Size'])})",
                        min_value=1, max_value=25, value=1, step=1,
                        key=f"morn_lots_{dt}"
                    )
                    ord_type_m = oc4.selectbox("4. Type", ["MARKET", "LIMIT (LTP)"], key=f"morn_otype_{dt}")
                    qty_total_m = int(lots_m * int(p_row["Lot_Size"]))

                    btn_text = f"🟢 BUY {p_row['ATM_Option_Pick']} ({qty_total_m} Qty)"
                    if oc5.button(btn_text, key=f"morn_buy_btn_{dt}"):
                        lock_m = f"morn_exec_lock_{p_row['Fyers_Opt_Sym']}_{dt}"
                        if st.session_state.get(lock_m, False):
                            st.info(f"🔒 Order already placed today for `{p_row['Fyers_Opt_Sym']}`.")
                        elif ord_mode_m.startswith("🧪"):
                            st.session_state[lock_m] = True
                            st.success(
                                f"🧪 PAPER ORDER LOGGED: BUY {qty_total_m} Qty `{p_row['Fyers_Opt_Sym']}` "
                                f"({p_row['ATM_Option_Pick']}) | Prev Opt Close: ₹{p_row['EOD_Opt_Close']}"
                            )
                        else:
                            if not m_cid or not m_tok:
                                st.error("⚠️ Missing Fyers credentials in sidebar.")
                            else:
                                from fyers_apiv3 import fyersModel
                                fy_exec = fyersModel.FyersModel(
                                    client_id=m_cid.strip(), is_async=False,
                                    token=m_tok.strip(), log_path=""
                                )
                                lim_px = 0.0
                                o_type_code = 2
                                if ord_type_m.startswith("LIMIT"):
                                    q_opt = fy_exec.quotes({"symbols": p_row["Fyers_Opt_Sym"]})
                                    if q_opt.get("s") == "ok" and q_opt.get("d"):
                                        lim_px = float(q_opt["d"][0].get("v", {}).get("lp", 0.0))
                                        if lim_px > 0:
                                            o_type_code = 1

                                res_ord = fy_exec.place_order(data={
                                    "symbol": p_row["Fyers_Opt_Sym"],
                                    "qty": qty_total_m,
                                    "type": o_type_code,
                                    "side": 1,
                                    "productType": "INTRADAY",
                                    "limitPrice": lim_px,
                                    "stopPrice": 0,
                                    "validity": "DAY",
                                    "disclosedQty": 0,
                                    "offlineOrder": False
                                })
                                if res_ord.get("s") == "ok":
                                    st.session_state[lock_m] = True
                                    st.success(f"🚀 LIVE ORDER PLACED! ID: {res_ord.get('id')} | {btn_text} `{p_row['Fyers_Opt_Sym']}`")
                                else:
                                    st.error(f"❌ Fyers Order Rejected: {res_ord}")

                with st.expander(f"📋 View All {len(df_morn)} Active Movers"):
                    st.dataframe(df_morn[disp_cols], use_container_width=True, hide_index=True)

            if auto_morn:
                import time
                time.sleep(15)
                st.rerun()

            st.subheader(f"🔥 Top 10 Gainers & Losers ({dt})")
            g_col, l_col = st.columns(2)
            g_col.dataframe(liq.nlargest(10, "Chg%")[["Sym", "Exch", "Close", "Chg%", "Vol_Spike", "OI_Signal"]], use_container_width=True, hide_index=True)
            l_col.dataframe(liq.nsmallest(10, "Chg%")[["Sym", "Exch", "Close", "Chg%", "Vol_Spike", "OI_Signal"]], use_container_width=True, hide_index=True)
    
            st.subheader("🏭 Sector Performance (Select a Sector Below to View Stocks)")
            sec_tbl = d_eq.groupby("Sector", as_index=False).agg(Avg_Chg=("Chg%", "mean"), Turnover_Cr=("Cr", "sum"), Adv=("Chg%", lambda x: (x > 0).sum()), Dec=("Chg%", lambda x: (x < 0).sum())).sort_values("Avg_Chg", ascending=False)
            sec_avg_map = dict(zip(sec_tbl["Sector"], sec_tbl["Avg_Chg"]))
            d_eq["Sec_Chg"] = d_eq["Sector"].map(sec_avg_map).fillna(0)
            d_eq["Sector_Check"] = np.where(((d_eq["Chg%"] > 0) & (d_eq["Sec_Chg"] >= 0.3)) | ((d_eq["Chg%"] < 0) & (d_eq["Sec_Chg"] <= -0.3)), "✅ Sector Aligned", "⚠️ Counter-Trend")
    
            ev = st.dataframe(sec_tbl, on_select="rerun", selection_mode="single-row", use_container_width=True, hide_index=True)
            selected_rows = ev.selection.rows if ev and hasattr(ev, "selection") else []
            default_sec = sec_tbl.iloc[selected_rows[0]]["Sector"] if len(selected_rows) > 0 else sec_tbl.iloc[0]["Sector"]
            chosen = st.selectbox("🔍 Drill-Down: View Constituent Stocks in Sector", sec_tbl["Sector"].tolist(), index=sec_tbl["Sector"].tolist().index(default_sec))
            st.dataframe(d_eq[d_eq["Sector"] == chosen].sort_values("Chg%", ascending=False)[["Sym", "Exch", "Close", "Chg%", "Vol_Spike", "Cr", "OI_Signal"]], use_container_width=True, hide_index=True)
    
            st.divider()
            st.subheader("🎯 Next-Day High-Probability Setups (CE / PE Strikes)")
            eq_df["Range%"] = ((eq_df["High"] - eq_df["Low"]) / eq_df["Close"]) * 100
            eq_df["Avg_Range_5D"] = eq_df.groupby("Sym")["Range%"].transform(lambda x: x.rolling(5, min_periods=1).mean())
            d_eq["Range%"] = ((d_eq["High"] - d_eq["Low"]) / d_eq["Close"]) * 100
            d_eq["Range_Ratio"] = d_eq["Range%"] / eq_df.loc[d_eq.index, "Avg_Range_5D"]
            liq = d_eq[d_eq["Cr"] >= 5.0] if not d_eq[d_eq["Cr"] >= 5.0].empty else d_eq
    
            st.markdown("### 🧲 Mode 1: Pre-Breakout Coiling / Early Accumulation")
            coil_bull = liq[(liq["Chg%"].between(0.8, 3.2)) & (liq["Range_Ratio"] <= 1.05) & (liq["Vol_Spike"].between(0.70, 1.49)) & (liq["CLV"] >= 0.70) & (liq["OI_Signal"] == "🟢 Long Buildup")].nlargest(10, "CLV").reset_index(drop=True)
            coil_bear = liq[(liq["Chg%"].between(-3.2, -0.8)) & (liq["Range_Ratio"] <= 1.05) & (liq["Vol_Spike"].between(0.70, 1.49)) & (liq["CLV"] <= 0.30) & (liq["OI_Signal"] == "🔴 Short Buildup")].nsmallest(10, "CLV").reset_index(drop=True)
    
            c_b1, c_b2 = st.columns(2)
            with c_b1:
                st.success("🟢 Early Bullish Coil (CE)")
                if not coil_bull.empty:
                    st.dataframe(pd.concat([coil_bull[["Sym", "Close", "Chg%", "Range_Ratio", "Vol_Spike", "OI_Signal", "Sector_Check"]], pd.DataFrame([get_strikes(d_fo, r["Sym"], r["Close"], "CE", r["High"], r["Low"], dt) for _, r in coil_bull.iterrows()])], axis=1), use_container_width=True, hide_index=True)
                else:
                    st.info("No tight bullish coils detected today.")
            with c_b2:
                st.error("🔴 Early Bearish Coil (PE)")
                if not coil_bear.empty:
                    st.dataframe(pd.concat([coil_bear[["Sym", "Close", "Chg%", "Range_Ratio", "Vol_Spike", "OI_Signal", "Sector_Check"]], pd.DataFrame([get_strikes(d_fo, r["Sym"], r["Close"], "PE", r["High"], r["Low"], dt) for _, r in coil_bear.iterrows()])], axis=1), use_container_width=True, hide_index=True)
                else:
                    st.info("No tight bearish coils detected today.")
    
            st.markdown("### 🚀 Mode 2: Momentum Continuation")
            bull = liq[(liq["Chg%"] >= 1.5) & (liq["Vol_Spike"] >= 1.5) & (liq["CLV"] >= 0.75)].nlargest(8, "Vol_Spike").reset_index(drop=True)
            bear = liq[(liq["Chg%"] <= -1.5) & (liq["Vol_Spike"] >= 1.5) & (liq["CLV"] <= 0.25)].nlargest(8, "Vol_Spike").reset_index(drop=True)
    
            st.success("🟢 Momentum BUY (CE)")
            if not bull.empty:
                st.dataframe(pd.concat([bull[["Sym", "Close", "Chg%", "Vol_Spike", "OI_Signal", "Sector_Check"]], pd.DataFrame([get_strikes(d_fo, r["Sym"], r["Close"], "CE", r["High"], r["Low"], dt) for _, r in bull.iterrows()])], axis=1), use_container_width=True, hide_index=True)
            else:
                st.info("No bullish momentum breakouts detected today.")
    
            st.error("🔴 Momentum SELL (PE)")
            if not bear.empty:
                st.dataframe(pd.concat([bear[["Sym", "Close", "Chg%", "Vol_Spike", "OI_Signal", "Sector_Check"]], pd.DataFrame([get_strikes(d_fo, r["Sym"], r["Close"], "PE", r["High"], r["Low"], dt) for _, r in bear.iterrows()])], axis=1), use_container_width=True, hide_index=True)
            else:
                st.info("No bearish momentum breakdowns detected today.")
            st.markdown("### ⚡ Mode 3: Option-Chain Institutional Accumulation (ATM + OTM Buying & Opposite Writing)")
            opt_breakouts = scan_option_chain_breakouts(d_fo, d_eq, dt, min_turnover_cr=50.0, top_n=20)
            if not opt_breakouts.empty:
                st.dataframe(opt_breakouts, use_container_width=True, hide_index=True)
                st.download_button(
                    "🤖 Export Fyers Morning Auto-Trigger Watchlist (.json)",
                    data=opt_breakouts.to_json(orient="records", indent=2).encode("utf-8"),
                    file_name=f"fyers_watchlist_{dt}.json",
                    mime="application/json",
                    key=f"fyers_json_dl_{dt}"
                )
                st.markdown("#### 🎯 Top-4 High-Momentum Breakout Picks (Wall-Aligned & OTM OI Surge)")
                sniper_df = opt_breakouts.copy()
                sniper_df["Trigger_Dist%"] = ((sniper_df["Trigger_Level"] - sniper_df["Spot"]).abs() / sniper_df["Spot"] * 100).round(2)
                wall_ok = (
                    (sniper_df["Bias"].str.contains("BULLISH") & (sniper_df["Spot"] > sniper_df["Support_Wall"])) |
                    (sniper_df["Bias"].str.contains("BEARISH") & (sniper_df["Spot"] < sniper_df["Support_Wall"]))
                )
                sniper_df["OTM_OI_Jump%"] = sniper_df["OTM_OI_Jump%"].clip(lower=-100.0, upper=500.0)
                sniper_df["Conviction_Score"] = (sniper_df["Opt_Turnover_Cr"] * 0.4) + (sniper_df["OTM_OI_Jump%"] * 0.6)
                top4_sniper = sniper_df[wall_ok & (sniper_df["Trigger_Dist%"] <= 1.5) & (sniper_df["OTM_OI_Jump%"] >= 100.0)].copy()
                if top4_sniper.empty:
                    top4_sniper = sniper_df[wall_ok & (sniper_df["Trigger_Dist%"] <= 2.5)].copy()
    
                if not top4_sniper.empty:
                    top4_sniper["Momentum_Rank"] = (top4_sniper["OTM_OI_Jump%"] * np.log1p(top4_sniper["Opt_Turnover_Cr"])).round(1)
                    top4_sniper = top4_sniper.sort_values("Momentum_Rank", ascending=False).head(4).reset_index(drop=True)
                    st.dataframe(top4_sniper, use_container_width=True, hide_index=True)
                    st.download_button(
                        "🎯 Export Top-4 Sniper Watchlist for Fyers (.json)",
                        data=top4_sniper.to_json(orient="records", indent=2).encode("utf-8"),
                        file_name=f"fyers_top4_sniper_{dt}.json",
                        mime="application/json",
                        key=f"fyers_top4_dl_{dt}"
                    )
                else:
                    st.info("No wall-aligned stocks met the strict Top-4 sniper criteria today.")
    
                # --- UNIFIED MASTER MORNING WATCHLIST (SNIPER + MODE 3 STRADDLE SQUEEZE) ---
                st.markdown("#### 🏆 Unified Master Morning Watchlist (Top Sniper + Mode 3 Straddle Squeeze)")
                master_rows = []
    
                if not top4_sniper.empty:
                    for _, r in top4_sniper.iterrows():
                        master_rows.append({
                            "Sym": r["Sym"],
                            "Setup_Category": "🎯 Top Sniper Pick",
                            "Spot": r["Spot"],
                            "Bias": r["Bias"],
                            "Support_Wall": r["Support_Wall"],
                            "Trigger_Level": r["Trigger_Level"],
                            "Recommended_Strike": r["Recommended_Strike"],
                            "Opt_Turnover_Cr": r["Opt_Turnover_Cr"],
                            "OTM_OI_Jump%": r["OTM_OI_Jump%"],
                            "Squeeze_&_Wall_Confirm": f"Wall-Aligned ({r['Trigger_Dist%']}% to Trigger)"
                        })
    
                if not d_fo.empty and "OptnTp" in d_fo.columns:
                    active_m3_fo = d_fo[(d_fo["XpryDt"] > dt) & (d_fo["OptnTp"].isin(["CE", "PE"]))].copy()
                    for _, r3 in opt_breakouts.iterrows():
                        if r3["Opt_Turnover_Cr"] < 300.0:
                            continue
                        strad_info = build_straddle_and_shift(active_m3_fo, prev_fo, r3["Sym"], float(r3["Spot"]), dt)
                        if not strad_info:
                            continue
    
                        sq_txt = strad_info["Writer_Squeeze_Trap"]
                        w_txt = strad_info["OI_Wall_Shift (T-1 → T)"]
                        is_bull = "BULLISH" in r3["Bias"]
    
                        bull_confirm = is_bull and (("CE (" in sq_txt) or ("Res " in w_txt and "⬆️" in w_txt))
                        bear_confirm = (not is_bull) and (("PE (" in sq_txt) or ("Sup " in w_txt and "⬇️" in w_txt))
    
                        if bull_confirm or bear_confirm:
                            confirm_note = f"{sq_txt if sq_txt != '—' else ''} | {w_txt}".strip(" |")
                            master_rows.append({
                                "Sym": r3["Sym"],
                                "Setup_Category": "🔥 Mode 3 + Straddle Squeeze",
                                "Spot": r3["Spot"],
                                "Bias": r3["Bias"],
                                "Support_Wall": r3["Support_Wall"],
                                "Trigger_Level": r3["Trigger_Level"],
                                "Recommended_Strike": r3["Recommended_Strike"],
                                "Opt_Turnover_Cr": r3["Opt_Turnover_Cr"],
                                "OTM_OI_Jump%": r3["OTM_OI_Jump%"],
                                "Squeeze_&_Wall_Confirm": confirm_note
                            })
    
                if master_rows:
                    master_df = pd.DataFrame(master_rows).drop_duplicates(subset=["Sym"], keep="first").reset_index(drop=True)
                    st.dataframe(master_df, use_container_width=True, hide_index=True)
                    st.download_button(
                        "🏆 Export Master Morning Watchlist (.json)",
                        data=master_df.to_json(orient="records", indent=2).encode("utf-8"),
                        file_name=f"fyers_master_watchlist_{dt}.json",
                        mime="application/json",
                        key=f"fyers_master_dl_{dt}"
                    )
                else:
                    master_df = pd.DataFrame()
                    st.info("No combined Sniper or Straddle-Squeeze setups triggered today.")
    
                # --- INTEGRATED FYERS LIVE BREAKOUT ALERT PANEL ---
                st.markdown("#### 📡 Fyers Live 09:15 AM – 10:00 AM Breakout Monitor")
                with st.expander("🔌 Run Live Breakout Scanner (Uses Sidebar Fyers Login)", expanded=True):
                    fyers_client_id = st.session_state.get("fyers_client_id", "")
                    fyers_token = st.session_state.get("fyers_access_token", "")
                    watch_choice = st.radio("Select Watchlist Scope", ["🏆 Master Watchlist (Sniper + Squeeze)", "🎯 Top-4 High-Momentum", "⚡ All Mode 3 Stocks"], horizontal=True, key=f"fy_scope_{dt}")
                    if "Master Watchlist" in watch_choice:
                        active_watch_df = master_df if not master_df.empty else opt_breakouts
                    elif "Top-4" in watch_choice:
                        active_watch_df = top4_sniper if not top4_sniper.empty else opt_breakouts
                    else:
                        active_watch_df = opt_breakouts
                    st.caption(f"📋 Active Watchlist Queue ({len(active_watch_df)} stocks): {', '.join(active_watch_df['Sym'].tolist())}")
                    b_col1, b_col2, b_col3 = st.columns([1.2, 2.2, 0.8])
                    if b_col1.button("🔄 Fetch Live Prices & Check Breakouts", key=f"fy_btn_{dt}"):
                        st.session_state[f"fy_active_{dt}"] = True
                    auto_poll = b_col2.checkbox("⏱️ Auto-Refresh every 10 seconds (09:15 AM – 10:00 AM)", key=f"fy_auto_{dt}")
                    if b_col3.button("🛑 Stop", key=f"fy_stop_{dt}"):
                        st.session_state[f"fy_active_{dt}"] = False
    
                    if st.session_state.get(f"fy_active_{dt}", False) or auto_poll:
                        if not fyers_client_id or not fyers_token:
                            st.warning("⚠️ Please enter your Fyers App ID and Daily Access Token in the left sidebar first.")
                        else:
                            with st.spinner("Fetching live quotes & 15m candles from Fyers..."):
                                try:
                                    from fyers_apiv3 import fyersModel
                                    from datetime import datetime, time as dt_time
                                    import pytz, time
    
                                    fyers = fyersModel.FyersModel(client_id=fyers_client_id.strip(), is_async=False, token=fyers_token.strip(), log_path="")
                                    ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
                                    today_str = ist_now.strftime("%Y-%m-%d")
                                    now_t = ist_now.time()
    
                                    fyers_syms = [f"NSE:{s}-EQ" for s in active_watch_df["Sym"].tolist()]
                                    q_resp = fyers.quotes({"symbols": ",".join(fyers_syms)})
    
                                    if q_resp.get("s") != "ok":
                                        st.error(f"Fyers Quotes Error: {q_resp}")
    
                                    ltp_map = {}
                                    if q_resp.get("s") == "ok":
                                        for item in q_resp.get("d", []):
                                            v = item.get("v", {})
                                            ltp_map[item.get("n")] = float(v.get("lp", 0.0))
    
                                    live_rows = []
                                    for _, r in active_watch_df.iterrows():
                                        sym = r["Sym"]
                                        fsym = f"NSE:{sym}-EQ"
                                        ltp = ltp_map.get(fsym, 0.0)
                                        bias = "BULLISH" if "BULLISH" in r["Bias"] else "BEARISH"
                                        wall = float(r["Support_Wall"])
                                        trig = float(r["Trigger_Level"])
    
                                        orh, orl = 0.0, 0.0
                                        hist_resp = fyers.history({
                                            "symbol": fsym, "resolution": "15", "date_format": "1",
                                            "range_from": today_str, "range_to": today_str, "cont_flag": "1"
                                        })
                                        candles = hist_resp.get("candles", [])
                                        if candles:
                                            orh = float(candles[0][2])
                                            orl = float(candles[0][3])
    
                                        status = "⏳ Waiting for 09:30 AM ORB (or Market Closed)"
                                        if ltp <= 0:
                                            status = "⚠️ No Live Quote"
                                        elif dt_time(9, 15) <= now_t < dt_time(9, 30):
                                            status = f"📊 Building 15m Range (H: {orh:.2f} | L: {orl:.2f})"
                                        elif orh > 0:
                                            if bias == "BULLISH":
                                                if ltp > orh and ltp > trig and ltp > wall:
                                                    status = f"🚀 INSTANT BREAKOUT! BUY {r['Recommended_Strike']}"
                                                elif ltp < wall:
                                                    status = "❌ Below Support Wall"
                                                else:
                                                    status = f"👀 Watching (Need > {max(orh, trig):.2f})"
                                            else:
                                                if ltp < orl and ltp < trig and ltp < wall:
                                                    status = f"🔻 INSTANT BREAKDOWN! BUY {r['Recommended_Strike']}"
                                                elif ltp > wall:
                                                    status = "❌ Above Resistance Wall"
                                                else:
                                                    status = f"👀 Watching (Need < {min(orl, trig):.2f})"
    
                                        live_rows.append({
                                            "Sym": sym,
                                            "Bias": r["Bias"],
                                            "Live_LTP": round(ltp, 2),
                                            "15m_High (ORH)": round(orh, 2),
                                            "15m_Low (ORL)": round(orl, 2),
                                            "Wall": wall,
                                            "Trigger": trig,
                                            "Strike": r["Recommended_Strike"],
                                            "Live_Status": status
                                        })
    
                                    live_df = pd.DataFrame(live_rows)
                                    triggered_df = live_df[live_df["Live_Status"].str.contains("INSTANT BREAK")]
                                    if not triggered_df.empty:
                                        st.success(f"🔔 BREAKOUT TRIGGERED AT {ist_now.strftime('%H:%M:%S')} IST!")
                                        st.dataframe(triggered_df, use_container_width=True, hide_index=True)
    
                                    st.caption(f"Last Checked: {ist_now.strftime('%H:%M:%S')} IST | Scope: {watch_choice}")
                                    st.dataframe(live_df, use_container_width=True, hide_index=True)
    
                                    if auto_poll:
                                        time.sleep(10)
                                        st.rerun()
                                except Exception as e:
                                    st.error(f"Fyers API Error: {e}")
    
    
            # LIVE 9:15 AM MORNING OPEN TRIGGER, ENTRY, STOP-LOSS & TARGET FOR SHORTLISTED STOCKS
            st.divider()
            st.subheader("⏱️ 9:15 AM Morning Open Trigger, Entry, Stop-Loss & Target (Shortlisted Stocks)")
            st.caption("Enter today's 9:15 AM Open price for any shortlisted stock to get automatic Entry, SL, and Target:")
    
            stk_candidates = []
            for label, df_sub in [("🟢 Bullish Coil (CE)", coil_bull), ("🔴 Bearish Coil (PE)", coil_bear), ("🚀 Momentum BUY (CE)", bull), ("📉 Momentum SELL (PE)", bear)]:
                for _, r in df_sub.iterrows():
                    piv_s = round((r["High"] + r["Low"] + r["Close"]) / 3.0, 2)
                    stk_candidates.append({"Stock": r["Sym"], "Scanner_Setup": label, "Prev_Close": round(float(r["Close"]), 2), "Today_Open_915": 0.0, "Pivot": piv_s, "CE_R1": round(2 * piv_s - r["Low"], 2), "CE_R2": round(piv_s + (r["High"] - r["Low"]), 2), "PE_S1": round(2 * piv_s - r["High"], 2), "PE_S2": round(piv_s - (r["High"] - r["Low"]), 2)})
    
            if not opt_breakouts.empty:
                for _, r_opt in opt_breakouts.iterrows():
                    eq_match = d_eq[d_eq["Sym"] == r_opt["Sym"]]
                    if not eq_match.empty:
                        rm = eq_match.iloc[0]
                        piv_s = round((rm["High"] + rm["Low"] + rm["Close"]) / 3.0, 2)
                        opt_lbl = "⚡ Option-Chain Bull (CE)" if "BULLISH" in r_opt["Bias"] else "⚡ Option-Chain Bear (PE)"
                        stk_candidates.append({"Stock": rm["Sym"], "Scanner_Setup": opt_lbl, "Prev_Close": round(float(rm["Close"]), 2), "Today_Open_915": 0.0, "Pivot": piv_s, "CE_R1": round(2 * piv_s - rm["Low"], 2), "CE_R2": round(piv_s + (rm["High"] - rm["Low"]), 2), "PE_S1": round(2 * piv_s - rm["High"], 2), "PE_S2": round(piv_s - (rm["High"] - rm["Low"]), 2)})
    
            if stk_candidates:
                stk_open_df = pd.DataFrame(stk_candidates).drop_duplicates(subset=["Stock"], keep="first")
                edited_stk_open = st.data_editor(stk_open_df, disabled=["Stock", "Scanner_Setup", "Prev_Close", "Pivot", "CE_R1", "CE_R2", "PE_S1", "PE_S2"], use_container_width=True, hide_index=True, key=f"stk_morning_open_{dt}")
    
                def build_stk_plan(row):
                    op = float(row["Today_Open_915"])
                    if op <= 0:
                        return pd.Series(["⏳ Enter 9:15 Open", "—", "—", "—", "—"])
                    gap_pct = ((op - row["Prev_Close"]) / row["Prev_Close"]) * 100
                    stk_nm = row["Stock"]
                    is_bull_setup = "CE" in row["Scanner_Setup"]
                    opt_side = "CE" if is_bull_setup else "PE"
                    s_info = get_strikes(d_fo, stk_nm, op, opt_side, trade_dt=dt)
                    strike_pick = f"{s_info['At-The-Money']} | {s_info['1-Step Out-Of-The-Money']}"
    
                    if is_bull_setup and op > row["CE_R2"]:
                        r3 = round(row["CE_R1"] + (row["CE_R2"] - row["CE_R1"]) * 2, 2)
                        return pd.Series([f"🟢 BIG GAP-UP: BUY CE ({gap_pct:+.2f}%)", strike_pick, f"Break above 15m High (Open: {op:.2f})", f"Below {row['CE_R2']:.2f} (R2)", f"{r3:.2f} (R3)"])
                    elif is_bull_setup and op > row["CE_R1"]:
                        return pd.Series([f"🟢 CONFIRMED CE BUY ({gap_pct:+.2f}% > R1)", strike_pick, f"Break above 15m High (Open: {op:.2f})", f"Below {row['CE_R1']:.2f} (R1)", f"{row['CE_R2']:.2f} (R2)"])
                    elif not is_bull_setup and op < row["PE_S2"]:
                        s3 = round(row["PE_S1"] - (row["PE_S1"] - row["PE_S2"]) * 2, 2)
                        return pd.Series([f"🔴 BIG GAP-DOWN: BUY PE ({gap_pct:+.2f}%)", strike_pick, f"Break below 15m Low (Open: {op:.2f})", f"Above {row['PE_S2']:.2f} (S2)", f"{s3:.2f} (S3)"])
                    elif not is_bull_setup and op < row["PE_S1"]:
                        return pd.Series([f"🔴 CONFIRMED PE BUY ({gap_pct:+.2f}% < S1)", strike_pick, f"Break below 15m Low (Open: {op:.2f})", f"Above {row['PE_S1']:.2f} (S1)", f"{row['PE_S2']:.2f} (S2)"])
                    elif (is_bull_setup and op < row["PE_S1"]) or (not is_bull_setup and op > row["CE_R1"]):
                        return pd.Series([f"⚠️ TRAP / SKIP (Gapped {gap_pct:+.2f}% against setup)", "Do Not Trade", "—", "—", "—"])
                    elif is_bull_setup:
                        return pd.Series(["🟡 Watch CE Breakout", strike_pick, f"Stock crosses above {row['CE_R1']:.2f} (R1)", f"Below {row['Prev_Close']:.2f} (Prev Close)", f"{row['CE_R2']:.2f} (R2)"])
                    else:
                        return pd.Series(["🟠 Watch PE Breakdown", strike_pick, f"Stock drops below {row['PE_S1']:.2f} (S1)", f"Above {row['Prev_Close']:.2f} (Prev Close)", f"{row['PE_S2']:.2f} (S2)"])
    
                edited_stk_open[["Morning_Action", "Option_Strike_To_Buy", "Stock_Entry_Trigger", "Stock_Stop_Loss", "Stock_Target"]] = edited_stk_open.apply(build_stk_plan, axis=1)
                if (edited_stk_open["Today_Open_915"] > 0).any():
                    st.dataframe(
                        edited_stk_open[edited_stk_open["Today_Open_915"] > 0][["Stock", "Scanner_Setup", "Prev_Close", "Today_Open_915", "Morning_Action", "Option_Strike_To_Buy", "Stock_Entry_Trigger", "Stock_Stop_Loss", "Stock_Target"]],
                        use_container_width=True, hide_index=True
                    )
            else:
                st.info("No Mode 1 or Mode 2 stocks shortlisted for this date.")
    
            all_syms = sorted(d_eq["Sym"].unique())
            auto_picks = (coil_bull["Sym"].tolist() + bull["Sym"].tolist())[:3]
            inspect_syms = st.multiselect(f"🔎 Inspect Specific Stocks on {dt}", options=all_syms, default=[s for s in auto_picks if s in all_syms], key=f"inspect_{dt}")
            if inspect_syms:
                st.dataframe(d_eq[d_eq["Sym"].isin(inspect_syms)][["Sym", "TradDt", "Close", "Chg%", "Range_Ratio", "Vol_Spike", "CLV", "OI_Signal"]], use_container_width=True, hide_index=True)
    
            st.subheader("🏦 Institutional Turnover & Volume Spikes")
            st.dataframe(liq[(liq["Vol_Spike"] >= 2.0) & (liq["Cr"] >= 50)].sort_values("Cr", ascending=False).head(15)[["Sym", "Sector", "Close", "Chg%", "Vol_Spike", "Cr", "OI_Signal"]], use_container_width=True, hide_index=True)
    
            # --- INSTITUTIONAL TURNOVER & OI ACTIVITY IN F&O STOCK STRIKES ---
            st.divider()
            st.subheader(f"🏦 Institutional Turnover & OI Activity in F&O Stock Strikes ({dt})")
            if not d_fo.empty and "FinInstrmTp" in d_fo.columns and "OptnTp" in d_fo.columns:
                all_sto = d_fo[
                    (d_fo["FinInstrmTp"].astype(str).str.strip() == "STO") &
                    (d_fo["OptnTp"].astype(str).str.strip().isin(["CE", "PE"]))
                ].copy()
    
                if not all_sto.empty:
                    all_sto["TckrSymb"] = all_sto["TckrSymb"].astype(str).str.strip()
                    all_sto["Sector"] = all_sto["TckrSymb"].map(sec_map).fillna("Other / F&O")
                    all_sto["Cr"] = all_sto["TtlTrfVal"] / 1e7
                    all_sto["Chg%"] = np.where(
                        all_sto["PrvsClsgPric"] > 0,
                        ((all_sto["ClsPric"] - all_sto["PrvsClsgPric"]) / all_sto["PrvsClsgPric"]) * 100,
                        0.0
                    )
                    all_sto["Strk_Int"] = all_sto["StrkPric"].apply(
                        lambda x: int(x) if float(x).is_integer() else round(float(x), 2)
                    )
                    all_sto["Activity"] = np.where(
                        (all_sto["Chg%"] > 0) & (all_sto["ChngInOpnIntrst"] > 0), "🟢 Option Buying",
                        np.where((all_sto["Chg%"] < 0) & (all_sto["ChngInOpnIntrst"] > 0), "🔴 Option Writing",
                        np.where(all_sto["Chg%"] > 0, "🟡 Short Covering", "🟠 Long Unwinding"))
                    )
    
                    f1, f2 = st.columns(2)
                    avail_sectors = sorted(all_sto["Sector"].unique())
                    sel_sto_sectors = f1.multiselect(
                        "Filter by Sector (Empty = All)",
                        options=avail_sectors,
                        default=[],
                        key=f"inst_stk_sec_{dt}"
                    )
                    activity_opts = ["🟢 Option Buying", "🔴 Option Writing", "🟡 Short Covering", "🟠 Long Unwinding"]
                    sel_sto_activity = f2.multiselect(
                        "Filter by Activity Signal (Empty = All)",
                        options=activity_opts,
                        default=[],
                        key=f"inst_stk_act_{dt}"
                    )
    
                    filtered_sto = all_sto.copy()
                    if sel_sto_sectors:
                        filtered_sto = filtered_sto[filtered_sto["Sector"].isin(sel_sto_sectors)]
                    if sel_sto_activity:
                        filtered_sto = filtered_sto[filtered_sto["Activity"].isin(sel_sto_activity)]
    
                    s_col1, s_col2, s_col3 = st.columns([3, 1, 1])
                    avail_fo_stocks = sorted(filtered_sto["TckrSymb"].unique())
                    sel_fo_stocks = s_col1.multiselect(
                        "Filter F&O Stocks (Leave empty for Top Active Stocks)",
                        options=avail_fo_stocks,
                        default=[],
                        key=f"inst_stk_filter_{dt}"
                    )
                    top_n_stocks = s_col2.number_input(
                        "Top Active Stocks",
                        min_value=5,
                        max_value=50,
                        value=15,
                        step=5,
                        key=f"top_n_fo_stk_{dt}"
                    )
                    top_n_stk_strikes = s_col3.number_input(
                        "Top Strikes / Stock",
                        min_value=1,
                        max_value=10,
                        value=2,
                        step=1,
                        key=f"top_n_stk_strk_{dt}"
                    )
    
            st.subheader("🧱 F&O Option Walls, Max Pain & Expiry Risk (Selected Date)")
            if not d_fo.empty and "OptnTp" in d_fo.columns:
                active_stock_fo = d_fo[(d_fo["XpryDt"] > dt) & (d_fo["OptnTp"].isin(["CE", "PE"]))].copy()
                wall_rows = []
                top_fo_syms = liq.nlargest(20, "Cr")["Sym"].tolist()
                for sym in top_fo_syms:
                    sub_opt = active_stock_fo[active_stock_fo["TckrSymb"].astype(str).str.strip() == sym].copy()
                    if sub_opt.empty:
                        continue
                    near_exp = sub_opt["XpryDt"].min()
                    exp_df = sub_opt[sub_opt["XpryDt"] == near_exp]
                    dte = (pd.to_datetime(near_exp) - pd.to_datetime(dt)).days
                    ce_df, pe_df = exp_df[exp_df["OptnTp"] == "CE"], exp_df[exp_df["OptnTp"] == "PE"]
                    if ce_df.empty or pe_df.empty:
                        continue
                    res_strike, sup_strike = ce_df.loc[ce_df["OpnIntrst"].idxmax(), "StrkPric"], pe_df.loc[pe_df["OpnIntrst"].idxmax(), "StrkPric"]
                    strikes = sorted(exp_df["StrkPric"].unique())
                    min_pain, max_pain_strike = float("inf"), strikes[0]
                    for s in strikes:
                        pain = ((s - ce_df["StrkPric"]).clip(lower=0) * ce_df["OpnIntrst"]).sum() + ((pe_df["StrkPric"] - s).clip(lower=0) * pe_df["OpnIntrst"]).sum()
                        if pain < min_pain:
                            min_pain, max_pain_strike = pain, s
                    spot_vals = d_eq.loc[d_eq["Sym"] == sym, "Close"].values
                    wall_rows.append({"Sym": sym, "Expiry": near_exp, "Spot": round(float(spot_vals[0]), 2) if len(spot_vals) > 0 else np.nan, "Support_Wall (Max PE OI)": sup_strike, "Resistance_Wall (Max CE OI)": res_strike, "Max_Pain": max_pain_strike, "Days_to_Expiry": dte, "Theta_Alert": "⚠️ High Decay (Use ATM)" if dte <= 4 else "✅ Safe Time Value"})
                if wall_rows:
                    st.dataframe(pd.DataFrame(wall_rows), use_container_width=True, hide_index=True)
    
                st.divider()
                st.subheader(f"🔎 Inspect Specific Stock Option Strikes ({dt})")
                sto_opts = active_stock_fo[active_stock_fo["FinInstrmTp"] == "STO"].copy() if "FinInstrmTp" in active_stock_fo.columns else active_stock_fo.copy()
                if not sto_opts.empty:
                    sto_opts["TckrSymb"] = sto_opts["TckrSymb"].astype(str).str.strip()
                    fo_stock_list = sorted(sto_opts["TckrSymb"].unique())
                    default_fo_stock = next((s for s in (coil_bull["Sym"].tolist() + bull["Sym"].tolist() + top_fo_syms) if s in fo_stock_list), fo_stock_list[0])
                    sel_fo_stock = st.selectbox("Select F&O Stock to Inspect Option Chain Strikes", options=fo_stock_list, index=fo_stock_list.index(default_fo_stock), key=f"sto_pick_{dt}")
                    stock_chain_all = sto_opts[sto_opts["TckrSymb"] == sel_fo_stock].copy()
                    sel_sto_exp = st.selectbox(f"Select Expiry for {sel_fo_stock}", options=sorted(stock_chain_all["XpryDt"].unique()), index=0, key=f"sto_exp_{sel_fo_stock}_{dt}")
                    chain_s = stock_chain_all[stock_chain_all["XpryDt"] == sel_sto_exp].copy()
                    chain_s["Strk_Val"] = chain_s["StrkPric"].apply(lambda x: int(x) if float(x).is_integer() else round(float(x), 2))
                    spot_match = d_eq.loc[d_eq["Sym"] == sel_fo_stock, "Close"].values
                    spot_s = round(float(spot_match[0]), 2) if len(spot_match) > 0 else float(chain_s["Strk_Val"].median())
                    all_s_strikes = sorted(chain_s["Strk_Val"].unique())
                    picked_s_strikes = st.multiselect(f"Select Strikes for {sel_fo_stock} (Expiry: {sel_sto_exp} | Spot: {spot_s})", options=all_s_strikes, default=sorted(sorted(all_s_strikes, key=lambda s: abs(s - spot_s))[:3]), key=f"sto_strikes_{sel_fo_stock}_{sel_sto_exp}_{dt}")
                    if picked_s_strikes:
                        sub_s_chain = chain_s[chain_s["Strk_Val"].isin(picked_s_strikes)].sort_values(["Strk_Val", "OptnTp"]).copy()
                        sub_s_chain["Chg%"] = np.where(sub_s_chain["PrvsClsgPric"] > 0, ((sub_s_chain["ClsPric"] - sub_s_chain["PrvsClsgPric"]) / sub_s_chain["PrvsClsgPric"]) * 100, 0.0)
                        sub_s_chain["Cr"] = sub_s_chain["TtlTrfVal"] / 1e7
                        sub_s_chain["Activity"] = np.where((sub_s_chain["Chg%"] > 0) & (sub_s_chain["ChngInOpnIntrst"] > 0), "🟢 Option Buying", np.where((sub_s_chain["Chg%"] < 0) & (sub_s_chain["ChngInOpnIntrst"] > 0), "🔴 Option Writing", np.where(sub_s_chain["Chg%"] > 0, "🟡 Short Covering", "🟠 Long Unwinding")))
                        cols_s = ["TckrSymb", "Strk_Val", "OptnTp", "ClsPric", "Chg%", "TtlTradgVol", "Cr", "OpnIntrst", "ChngInOpnIntrst", "Activity"]
                        ren_s = {"TckrSymb": "Stock", "Strk_Val": "Strike", "OptnTp": "Type", "ClsPric": "Close", "TtlTradgVol": "Volume", "OpnIntrst": "OI", "ChngInOpnIntrst": "OI_Chg"}
                        st.dataframe(sub_s_chain[cols_s].rename(columns=ren_s), use_container_width=True, hide_index=True)
    
                st.divider()
                st.subheader(f"📐 F&O Stocks ATM Straddle Expected Move, OI Wall Shift & Squeeze Alerts ({dt})")
                scan_focus_syms = list(dict.fromkeys(coil_bull["Sym"].tolist() + coil_bear["Sym"].tolist() + bull["Sym"].tolist() + bear["Sym"].tolist() + top_fo_syms[:15]))
                stk_adv_rows = [res for sym in scan_focus_syms if len(sp_vals := d_eq.loc[d_eq["Sym"] == sym, "Close"].values) > 0 and (res := build_straddle_and_shift(active_stock_fo, prev_fo, sym, float(sp_vals[0]), dt)) is not None]
                if stk_adv_rows:
                    stk_adv_df = pd.DataFrame(stk_adv_rows)
                    st.dataframe(stk_adv_df, use_container_width=True, hide_index=True)
                    s_exp1, s_exp2 = st.columns(2)
                    s_exp1.download_button("📥 Download F&O Stocks Straddle & Squeeze Report (CSV)", data=stk_adv_df.to_csv(index=False).encode("utf-8"), file_name=f"NSE_FO_Stocks_Analysis_{dt}.csv", mime="text/csv")
                    tv_stk_symbols = list(dict.fromkeys(coil_bull["Sym"].tolist() + coil_bear["Sym"].tolist() + bull["Sym"].tolist() + bear["Sym"].tolist())) or stk_adv_df["Symbol"].tolist()
                    s_exp2.download_button("📺 Export Scanner Picks Watchlist (TradingView .txt)", data=",".join([f"NSE:{s}" for s in tv_stk_symbols]).encode("utf-8"), file_name=f"TV_Stocks_Watchlist_{dt}.txt", mime="text/plain")
    
            st.divider()
            all_dates = sorted(eq_df["TradDt"].unique())
            if len(all_dates) > 1:
                first_dt, last_dt = all_dates[0], all_dates[-1]
                st.subheader(f"📆 Full-Period Positional Trend ({first_dt} to {last_dt})")
                period_df = eq_df[eq_df["TradDt"] == last_dt][["Sym", "Sector", "Close"]].rename(columns={"Close": "End_Close"}).merge(eq_df[eq_df["TradDt"] == first_dt][["Sym", "Close"]].rename(columns={"Close": "Start_Close"}), on="Sym").merge(eq_df.groupby("Sym", as_index=False)["Vol_Spike"].mean().rename(columns={"Vol_Spike": "Avg_Vol_Spike"}), on="Sym")
                period_df["Period_Return%"] = (((period_df["End_Close"] - period_df["Start_Close"]) / period_df["Start_Close"]) * 100).round(2)
                p1, p2 = st.columns(2)
                p_cols = ["Sym", "Sector", "Start_Close", "End_Close", "Period_Return%", "Avg_Vol_Spike"]
                p1.markdown("**🏆 Top 10 Positional Gainers (Full Window)**")
                p1.dataframe(period_df.nlargest(10, "Period_Return%")[p_cols], use_container_width=True, hide_index=True)
                p2.markdown("**📉 Top 10 Positional Losers (Full Window)**")
                p2.dataframe(period_df.nsmallest(10, "Period_Return%")[p_cols], use_container_width=True, hide_index=True)
                render_institutional_radar_section(fo_df, dt, is_index=False, key_prefix="stk_radar")
            # ==================================================================
            # HEADING: stocks1 (4-TAB POSITIONAL & OPTION BUYING SCANNER - STOCKS)
            # ==================================================================
            st.divider()
            st.header("📈 stocks1 — F&O Stocks Positional & Next-Day Option Scanner")
            stk1_strict = st.checkbox(
                "🔥 Strict / High-Conviction Mode (stocks1)",
                value=False,
                key=f"stk1_strict_{dt}"
            )
            if stk1_strict:
                st.success("Active: Coil <= 1.0% | 3D OI >= 15% | Massive OI >= 30% | Score >= 6 | PCR >= 1.30 / <= 0.60")
            else:
                st.info("Active: Standard Mode (Coil <= 2.5% | 3D OI >= 5% | Massive OI >= 20% | Score >= 4 | PCR >= 1.25 / <= 0.65)")

            stk1_fut, stk1_opt = compute_scanner_1_tables(fo_df, dt, is_index=False, strict_mode=stk1_strict)
            render_scanner_1_tabs(stk1_fut, stk1_opt, key_prefix=f"stocks1_{dt}")

            # ==============================================================================
            # SEGMENT: TOP 8 F&O STOCKS EOD TRAP SHORTLIST & LIVE BATCH EXECUTION ENGINE
            # ==============================================================================
            st.divider()
            st.subheader(f"🏆 Top 8 F&O Stock Seller Traps & Live Batch Scanner ({dt})")
            _fo_src = day_fo if "day_fo" in locals() and not day_fo.empty else (fo_df[fo_df["TradDt"] == dt] if "fo_df" in locals() and not fo_df.empty else pd.DataFrame())
            _eq_src = day_eq if "day_eq" in locals() and not day_eq.empty else (eq_df[eq_df["TradDt"] == dt] if "eq_df" in locals() and not eq_df.empty else pd.DataFrame())
            top_stocks_df, stock_trap_map = rank_top_fo_stocks(_fo_src, top_n=8, eq_ref_df=_eq_src)
        
        
            
            if top_stocks_df.empty:
                st.info("No F&O stock option data (`STO`) with positive ATM/OTM OI buildup found for this date.")
            else:
                st.dataframe(top_stocks_df, use_container_width=True, hide_index=True)
            
                sc1, sc2, sc3 = st.columns([1.6, 1.4, 2])
                sel_fo_stock = sc1.selectbox(
                    "🎯 Select Shortlisted Stock to Trade",
                    top_stocks_df["Stock"].tolist(),
                    key=f"sel_top_sto_{dt}"
                )
                stk_exec_mode = sc2.selectbox(
                    "Execution Mode",
                    ["🧪 Paper / Signal Only", "🚀 Live Fyers Order (INTRADAY)"],
                    key=f"sto_exec_mode_{dt}"
                )
                run_batch_sto = sc3.button(
                    "⚡ Scan All Top 8 Stocks Live (1-Call Fyers Batch)",
                    key=f"batch_scan_sto_{dt}"
                )
            
                fy_cid_s = st.session_state.get("fyers_client_id", "")
                fy_tok_s = st.session_state.get("fyers_access_token", "")
            
                if run_batch_sto:
                    if not fy_cid_s or not fy_tok_s:
                        st.warning("⚠️ Enter your Fyers App ID & Access Token in the sidebar to run the live 8-stock batch scan.")
                    else:
                        try:
                            from fyers_apiv3 import fyersModel
                            from datetime import datetime
                            import pytz
            
                            fy_s = fyersModel.FyersModel(
                                client_id=fy_cid_s.strip(), is_async=False,
                                token=fy_tok_s.strip(), log_path=""
                            )
                            all_syms = []
                            for s_name in top_stocks_df["Stock"]:
                                t_info = stock_trap_map[s_name]
                                all_syms.extend([t_info["ce_fsym"], t_info["pe_fsym"]])
            
                            q_batch = fy_s.quotes({"symbols": ",".join(all_syms)})
                            if q_batch.get("s") == "ok":
                                q_dict = {item.get("n"): float(item.get("v", {}).get("lp", 0.0)) for item in q_batch.get("d", [])}
                                live_rows = []
                                for s_name in top_stocks_df["Stock"]:
                                    t_info = stock_trap_map[s_name]
                                    c_ltp = q_dict.get(t_info["ce_fsym"], 0.0)
                                    p_ltp = q_dict.get(t_info["pe_fsym"], 0.0)
                                    if c_ltp > 0 and p_ltp > 0:
                                        ev = evaluate_index_playbook(t_info, c_ltp, p_ltp, ce_15m_close=None, pe_15m_close=None)
                                        live_rows.append({
                                            "Stock": s_name,
                                            "Lot_Size": t_info["lot_size"],
                                            "CE_Strike / EOD": f"{t_info['ce_strike']} CE (₹{t_info['ce_eod_close']})",
                                            "CE_Live": f"₹{c_ltp}",
                                            "PE_Strike / EOD": f"{t_info['pe_strike']} PE (₹{t_info['pe_eod_close']})",
                                            "PE_Live": f"₹{p_ltp}",
                                            "Live_Verdict": ev["regime"],
                                            "Action_Signal": f"BUY {ev['strike_lbl']} ({ev['dist_pct']:+.1f}%)" if ev["action"] != "NO_TRADE" else "SIT OUT",
                                            "Ideal_Entry": ev["entry_zone"]
                                        })
                                if live_rows:
                                    ist_now_s = datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%H:%M:%S")
                                    st.caption(f"📡 Live 8-Stock Batch Scan Completed @ {ist_now_s} IST (1 API Call)")
                                    st.dataframe(pd.DataFrame(live_rows), use_container_width=True, hide_index=True)
                            else:
                                st.error(f"Fyers Batch Quote Error: {q_batch}")
                        except Exception as b_err:
                            st.error(f"Batch Scan Error: {b_err}")
            
                # Single-Stock Detailed Evaluation & Order Execution Panel
                s_trap = stock_trap_map[sel_fo_stock]
                s_lot = s_trap["lot_size"]
                with st.expander(f"🎯 Detailed Live Evaluation & Order Execution: {sel_fo_stock} (Lot = {s_lot})", expanded=True):
                    sc_a, sc_b, sc_c = st.columns([1.2, 1.2, 1.6])
                    s_lots = sc_a.number_input(f"Lots (1 Lot = {s_lot} Qty)", min_value=1, max_value=25, value=1, step=1, key=f"s_lots_{sel_fo_stock}_{dt}")
                    s_req15 = sc_b.checkbox("Require 15m Close > EOD Line", value=True, key=f"s_req15_{sel_fo_stock}_{dt}")
                    s_eval_btn = sc_c.button(f"🔍 Evaluate {sel_fo_stock} Live Now", key=f"s_eval_btn_{sel_fo_stock}_{dt}")
            
                    if s_eval_btn:
                        if not fy_cid_s or not fy_tok_s:
                            st.warning("⚠️ Connect Fyers in the sidebar first.")
                        else:
                            try:
                                from fyers_apiv3 import fyersModel
                                from datetime import datetime
                                import pytz
            
                                fy_one = fyersModel.FyersModel(
                                    client_id=fy_cid_s.strip(), is_async=False,
                                    token=fy_tok_s.strip(), log_path=""
                                )
                                today_s = datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%Y-%m-%d")
                                q_one = fy_one.quotes({"symbols": f"{s_trap['ce_fsym']},{s_trap['pe_fsym']}"})
                                q_m = {item.get("n"): float(item.get("v", {}).get("lp", 0.0)) for item in q_one.get("d", [])}
                                c_px = q_m.get(s_trap["ce_fsym"], 0.0)
                                p_px = q_m.get(s_trap["pe_fsym"], 0.0)
            
                                c15_s, p15_s = None, None
                                for ok_s, fs_s in [("CE", s_trap["ce_fsym"]), ("PE", s_trap["pe_fsym"])]:
                                    h_s = fy_one.history({
                                        "symbol": fs_s, "resolution": "15", "date_format": "1",
                                        "range_from": today_s, "range_to": today_s, "cont_flag": "1"
                                    })
                                    cl_s = h_s.get("candles", [])
                                    lc_s = float(cl_s[-2][4]) if len(cl_s) >= 2 else None
                                    if ok_s == "CE":
                                        c15_s = lc_s
                                    else:
                                        p15_s = lc_s
            
                                if c_px > 0 and p_px > 0:
                                    s_plan = evaluate_index_playbook(s_trap, c_px, p_px, c15_s, p15_s)
                                    if s_plan["action"] == "NO_TRADE":
                                        st.warning(f"**{sel_fo_stock} Verdict:** {s_plan['regime']} — **{s_plan['entry_zone']}**")
                                    else:
                                        st.success(f"**{sel_fo_stock} Verdict:** {s_plan['regime']}")
                                        st.dataframe(pd.DataFrame([{
                                            "Stock": sel_fo_stock,
                                            "Action": f"BUY {s_plan['strike_lbl']}",
                                            "Fyers_Symbol": s_plan["target_sym"],
                                            "EOD_Green_Line": f"₹{s_plan['eod_line']}",
                                            "Live_LTP": f"₹{s_plan['live_px']} ({s_plan['dist_pct']:+.1f}%)",
                                            "15m_Confirm": "✅ Confirmed" if s_plan["c15_ok"] else "⏳ Waiting 15m Close",
                                            "Ideal_Entry": s_plan["entry_zone"],
                                            "Stop_Loss": f"₹{s_plan['stop_loss']}",
                                            "Target_1 / Target_2": f"₹{s_plan['target_1']} / ₹{s_plan['target_2']}"
                                        }]), use_container_width=True, hide_index=True)
            
                                        s_qty = int(s_lots * s_lot)
                                        s_lock = f"exec_sto_{sel_fo_stock}_{s_plan['target_sym']}_{dt}"
                                        if st.button(f"⚡ Execute {sel_fo_stock} {s_plan['action']} ({s_qty} Qty)", key=f"btn_exec_sto_{sel_fo_stock}_{dt}"):
                                            if st.session_state.get(s_lock, False):
                                                st.info("🔒 Order already placed today for this stock option.")
                                            elif stk_exec_mode.startswith("🧪"):
                                                st.session_state[s_lock] = True
                                                st.success(f"🧪 PAPER ORDER LOGGED: BUY {s_qty} Qty `{s_plan['target_sym']}` @ ~₹{s_plan['live_px']} | SL: ₹{s_plan['stop_loss']} | T1: ₹{s_plan['target_1']}")
                                            else:
                                                ord_s = fy_one.place_order(data={
                                                    "symbol": s_plan["target_sym"],
                                                    "qty": s_qty,
                                                    "type": 2,
                                                    "side": 1,
                                                    "productType": "INTRADAY",
                                                    "limitPrice": 0,
                                                    "stopPrice": 0,
                                                    "validity": "DAY",
                                                    "disclosedQty": 0,
                                                    "offlineOrder": False
                                                })
                                                if ord_s.get("s") == "ok":
                                                    st.session_state[s_lock] = True
                                                    st.success(f"🚀 LIVE STOCK OPTION ORDER PLACED! ID: {ord_s.get('id')} | BUY {s_qty} Qty `{s_plan['target_sym']}`")
                                                else:
                                                    st.error(f"❌ Fyers Order Rejected: {ord_s}")
                            except Exception as se_err:
                                st.error(f"Stock Evaluation Error: {se_err}")
else:
                st.info("Upload files above to start.")
