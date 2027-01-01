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

    num_cols = ("OpnPric", "HghPric", "LwPric", "ClsPric", "PrvsClsgPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "StrkPric")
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
                    ce_prev = float(top_ce.get("PrvsClsgPric", 0.0))
                    ce_cls = float(top_ce.get("ClsPric", 0.0))
                    ce_trap = " 🔥 WRITER TRAPPED" if (ce_cls > ce_prev > 0) else ""
                    call_wall = (
                        f"{int(top_ce['StrkPric'])} CE "
                        f"[₹{ce_prev:.2f} → ₹{ce_cls:.2f}] "
                        f"(+{int(top_ce['ChngInOpnIntrst']):,}){ce_trap}"
                    )
            if not pe_opts.empty:
                top_pe = pe_opts.loc[pe_opts["ChngInOpnIntrst"].idxmax()]
                if top_pe["ChngInOpnIntrst"] > 0:
                    pe_prev = float(top_pe.get("PrvsClsgPric", 0.0))
                    pe_cls = float(top_pe.get("ClsPric", 0.0))
                    pe_trap = " 🔥 WRITER TRAPPED" if (pe_cls > pe_prev > 0) else ""
                    put_wall = (
                        f"{int(top_pe['StrkPric'])} PE "
                        f"[₹{pe_prev:.2f} → ₹{pe_cls:.2f}] "
                        f"(+{int(top_pe['ChngInOpnIntrst']):,}){pe_trap}"
                    )

        results.append({
            "Symbol": sym,
            "Institutional Footprint": footprint,
            "High Prob": is_high_prob,
            "Prev Fut Close": f"{prev_r['ClsPric']:.2f}",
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
        only_trapped = st.checkbox(
            "🔥 Only Writer-Trapped Walls",
            value=False,
            key=f"{key_prefix}_trapped_{target_dt}"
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
    # Cross-check with index1 / stocks1 Option Buying & Breakout Radar setups
    s1_fut, _ = compute_scanner_1_tables(fo_df, target_dt, is_index=is_index, strict_mode=False)
    s1_matches = {}
    if not s1_fut.empty:
        for _, sr in s1_fut.iterrows():
            s_sym = str(sr["SYMBOL"]).strip().upper()
            s_act = str(sr.get("ACTION", "-"))
            s_strk = str(sr.get("STRIKE", "-"))
            s_prev_p = float(sr.get("PREV_PREM", 0.0))
            s_curr_p = float(sr.get("PREM", 0.0))
            s_rad = str(sr.get("BREAKOUT_RADAR", "⚪ NO COIL"))
            tags = []
            if s_act != "-":
                if s_strk != "-" and s_curr_p > 0:
                    tags.append(f"{s_act} [{s_strk}: ₹{s_prev_p:.2f} → ₹{s_curr_p:.2f}]")
                else:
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

    if only_trapped:
        df_inst = df_inst[
            df_inst["Max Call Wall (+OI)"].str.contains("TRAPPED", na=False) |
            df_inst["Max Put Wall (+OI)"].str.contains("TRAPPED", na=False)
        ]    
    # Reorder columns to show Scanner Confluence prominently next to Symbol
    col_order = [
        "Symbol", "Institutional Footprint", "Scanner Confluence", "High Prob",
        "Prev Fut Close", "Fut Close", "Price Chg (%)", "OI Chg (%)", "OI Spike", "Vol Spike",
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

    def style_wall(val):
        s = str(val)
        if "TRAPPED" in s:
            return "background-color: #b71c1c; color: #ffcdd2; font-weight: bold;"
        return ""

    if not df_high_prob.empty:
        st.markdown(f"#### 🎯 High-Probability Institutional Footprints ({len(df_high_prob)} Tier-1 Setups)")
        styled_hp = (
            df_high_prob.style
            .map(style_inst, subset=["Institutional Footprint"])
            .map(style_conf, subset=["Scanner Confluence"])
            .map(style_wall, subset=["Max Call Wall (+OI)", "Max Put Wall (+OI)"])
            .map(lambda v: "color: #00e676; font-weight: bold;" if "Open=Low" in str(v) else ("color: #ff5252; font-weight: bold;" if "Open=High" in str(v) else ""), subset=["Fut OHOL"])
        )
        st.dataframe(styled_hp, use_container_width=True, hide_index=True)

    st.markdown("#### 📋 All Filtered Institutional Activity")
    styled_inst = (
        df_display_all.style
        .map(style_inst, subset=["Institutional Footprint"])
        .map(style_conf, subset=["Scanner Confluence"])
        .map(style_wall, subset=["Max Call Wall (+OI)", "Max Put Wall (+OI)"])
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
    if not is_index:
        st.divider()
        st.subheader(f"⚡ Live Intraday Writer-Trap Radar (Base EOD: {target_dt} → Catching Moves Early)")
        st.caption(
            f"Scans up to Top 100 liquid F&O stocks (including midcaps) against {target_dt} EOD walls. "
            f"Fires audio + toast alerts on new breakouts and enables 1-click Fyers option buying."
        )
        lr1, lr2, lr3, lr4 = st.columns([1.3, 1.4, 1.1, 1.1])
        run_lr = lr1.button("🚨 Scan Intraday Writer Traps", key=f"lr_btn_{target_dt}")
        lr_replay = lr2.checkbox("⏪ Replay Next Session (After-Hours)", value=False, key=f"lr_rep_{target_dt}")
        lr_topn = lr3.number_input("Top Liquid Stocks", min_value=15, max_value=100, value=65, step=5, key=f"lr_topn_{target_dt}")
        lr_auto = lr4.checkbox("⏱️ Auto-Refresh 30s + Alert", value=False, key=f"lr_auto_{target_dt}")

        rep_session_str = None
        if lr_replay:
            from datetime import datetime
            import pytz
            def_d = datetime.now(pytz.timezone("Asia/Kolkata")).date()
            rep_d_obj = st.date_input("📅 Select Session Date to Replay", value=def_d, key=f"lr_rep_dt_{target_dt}")
            rep_session_str = rep_d_obj.strftime("%Y-%m-%d")

        lr_state_key = f"lr_df_{target_dt}"
        seen_key = f"lr_seen_{target_dt}"
        if seen_key not in st.session_state:
            st.session_state[seen_key] = set()

        if run_lr or lr_auto:
            cid_lr = st.session_state.get("fyers_client_id", "")
            tok_lr = st.session_state.get("fyers_access_token", "")
            if not cid_lr or not tok_lr:
                st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
            else:
                with st.spinner(f"Scanning Top {int(lr_topn)} F&O stocks against {target_dt} EOD baselines..."):
                    try:
                        from fyers_apiv3 import fyersModel
                        fy_lr = fyersModel.FyersModel(client_id=cid_lr.strip(), is_async=False, token=tok_lr.strip(), log_path="")
                        df_lr = run_live_intraday_writer_trap_radar(
                            fy_lr, fo_df, target_dt,
                            replay_date=rep_session_str if lr_replay else None,
                            top_n_scan=int(lr_topn)
                        )
                        st.session_state[lr_state_key] = df_lr
                    except Exception as lr_ex:
                        st.error(f"Intraday Writer-Trap Radar Error: {lr_ex}")

        df_lr_cached = st.session_state.get(lr_state_key, pd.DataFrame())
        if isinstance(df_lr_cached, pd.DataFrame) and not df_lr_cached.empty:
            # Check for newly triggered symbols and fire Toast + Audio chime
            new_hits = []
            for _, rr in df_lr_cached.iterrows():
                sig_id = f"{rr['Symbol']}_{rr['Option_To_Buy']}_{rr['Time_Of_Move']}"
                if sig_id not in st.session_state[seen_key]:
                    st.session_state[seen_key].add(sig_id)
                    new_hits.append(f"{rr['Symbol']} ({rr['Option_To_Buy']} @ {rr['Time_Of_Move']})")

            if new_hits:
                st.toast(f"🚨 NEW WRITER TRAP: {', '.join(new_hits)}", icon="🔥")
                st.components.v1.html(
                    """<script>
                    try {
                        const ctx = new (window.AudioContext || window.webkitAudioContext)();
                        const osc = ctx.createOscillator();
                        osc.type = 'triangle';
                        osc.frequency.setValueAtTime(880, ctx.currentTime);
                        osc.connect(ctx.destination);
                        osc.start();
                        osc.stop(ctx.currentTime + 0.35);
                    } catch(e) {}
                    </script>""",
                    height=0
                )

            st.success(f"🔥 Found {len(df_lr_cached)} Intraday Writer-Trap Breakouts (Sorted by Earliest Time of Occurrence)!")
            disp_cols_lr = [c for c in df_lr_cached.columns if not c.startswith("_")]
            st.dataframe(df_lr_cached[disp_cols_lr], use_container_width=True, hide_index=True)

            # 1-Click Fyers Option Buy Execution Panel
            st.markdown("##### ⚡ 1-Click Fyers Option Buy Execution")
            ex1, ex2, ex3, ex4, ex5 = st.columns([1.8, 0.9, 1.0, 1.0, 1.2])
            pick_labels = [
                f"{r['Symbol']} | {r['Option_To_Buy']} (Lot: {r['_lot_size']} | LTP: ₹{r['_cur_opt']})"
                for _, r in df_lr_cached.iterrows()
            ]
            sel_idx = ex1.selectbox("Select Setup", range(len(pick_labels)), format_func=lambda i: pick_labels[i], key=f"lr_ex_sel_{target_dt}")
            sel_row = df_lr_cached.iloc[sel_idx]
            lots_to_buy = ex2.number_input("Lots", min_value=1, max_value=50, value=1, step=1, key=f"lr_ex_lots_{target_dt}")
            ord_type = ex3.selectbox("Order Type", ["MARKET", "LIMIT"], key=f"lr_ex_type_{target_dt}")
            lim_px = ex4.number_input("Limit Price (₹)", min_value=0.05, value=float(max(sel_row["_cur_opt"], 0.05)), step=0.05, key=f"lr_ex_px_{target_dt}")
            tot_qty = int(lots_to_buy) * int(sel_row["_lot_size"])

            if ex5.button(f"🟢 BUY {tot_qty} Qty", key=f"lr_ex_btn_{target_dt}", use_container_width=True):
                cid_ex = st.session_state.get("fyers_client_id", "")
                tok_ex = st.session_state.get("fyers_access_token", "")
                if not cid_ex or not tok_ex:
                    st.error("Fyers credentials missing in sidebar.")
                else:
                    try:
                        from fyers_apiv3 import fyersModel
                        fy_ex = fyersModel.FyersModel(client_id=cid_ex.strip(), is_async=False, token=tok_ex.strip(), log_path="")
                        order_payload = {
                            "symbol": sel_row["_fyers_sym"],
                            "qty": tot_qty,
                            "type": 2 if ord_type == "MARKET" else 1,
                            "side": 1,  # 1 = BUY
                            "productType": "INTRADAY",
                            "limitPrice": 0 if ord_type == "MARKET" else float(lim_px),
                            "stopPrice": 0,
                            "validity": "DAY",
                            "disclosedQty": 0,
                            "offlineOrder": False
                        }
                        ord_resp = fy_ex.place_order(data=order_payload)
                        if ord_resp.get("s") == "ok":
                            st.success(f"✅ Order Placed! `{sel_row['_fyers_sym']}` | Qty: **{tot_qty}** | ID: `{ord_resp.get('id')}`")
                        else:
                            st.error(f"❌ Order Rejected: {ord_resp}")
                    except Exception as ex_err:
                        st.error(f"Order Execution Error: {ex_err}")
        elif (run_lr or lr_auto):
            st.info("No intraday option-writer traps triggered yet for the selected session.")

        if lr_auto and not lr_replay:
            import time
            time.sleep(30)
            st.rerun()
    
def run_live_intraday_writer_trap_radar(fy_model, fo_df, base_dt, replay_date=None, top_n_scan=65):
    """
    Compares 20-22 day EOD Bhavcopy baselines (anchored on `base_dt`, e.g., 2026-12-30)
    against Fyers Live (or Replay `replay_date`) to detect:
      1) Exact IST timestamp when option writers got trapped intraday
      2) Strong Upmove (CE) vs Strong Downmove (PE) direction forecast
      3) Option Buyer Entry, Stop-Loss, Targets & Fyers Execution metadata
    """
    from datetime import datetime
    import pytz

    ist_tz = pytz.timezone("Asia/Kolkata")
    ist_now = datetime.now(ist_tz)
    session_dt = replay_date if replay_date else ist_now.strftime("%Y-%m-%d")
    is_replay = bool(replay_date)

    df = fo_df[fo_df["TradDt"] <= base_dt].copy()
    df["TckrSymb"] = df["TckrSymb"].astype(str).str.strip().str.upper()
    for c in ("OpnPric", "HghPric", "LwPric", "ClsPric", "PrvsClsgPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "TtlTrfVal", "StrkPric", "NewBrdLotQty"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)

    fut_df = df[(df["FinInstrmTp"] == "STF") & (df["XpryDt"] >= df["TradDt"])].copy()
    if fut_df.empty:
        return pd.DataFrame()
    fut_df = fut_df.sort_values(["TckrSymb", "TradDt", "XpryDt"]).drop_duplicates(["TckrSymb", "TradDt"], keep="first")

    opt_base = df[(df["TradDt"] == base_dt) & (df["FinInstrmTp"] == "STO") & (df["XpryDt"] > session_dt) & (df["OptnTp"].isin(["CE", "PE"]))].copy()
    if opt_base.empty:
        return pd.DataFrame()
    near_exp_map = opt_base.groupby("TckrSymb")["XpryDt"].min().to_dict()
    opt_base = opt_base[opt_base["XpryDt"] == opt_base["TckrSymb"].map(near_exp_map)].copy()

    # Rank Top N liquid F&O stocks (includes midcaps when top_n_scan >= 60)
    liq_rank = opt_base.groupby("TckrSymb")["TtlTrfVal"].sum().nlargest(top_n_scan).index.tolist()
    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)

    candidates = {}
    batch_syms = []
    for sym in liq_rank:
        g = fut_df[fut_df["TckrSymb"] == sym].sort_values("TradDt").reset_index(drop=True)
        if g.empty or g["TradDt"].iloc[-1] != base_dt or len(g) < 3:
            continue

        last_f = g.iloc[-1]
        base_spot = float(last_f["ClsPric"])
        pdh, pdl = float(last_f["HghPric"]), float(last_f["LwPric"])
        oi_3d_ago = float(g.iloc[-4]["OpnIntrst"]) if len(g) >= 4 else float(g.iloc[0]["OpnIntrst"])
        oi_3d_chg_pct = round(((float(last_f["OpnIntrst"]) - oi_3d_ago) / oi_3d_ago) * 100.0, 1) if oi_3d_ago > 0 else 0.0

        sub_o = opt_base[opt_base["TckrSymb"] == sym].copy()
        ce_o = sub_o[(sub_o["OptnTp"] == "CE") & (sub_o["StrkPric"] >= base_spot * 0.98) & (sub_o["StrkPric"] <= base_spot * 1.06)]
        pe_o = sub_o[(sub_o["OptnTp"] == "PE") & (sub_o["StrkPric"] <= base_spot * 1.02) & (sub_o["StrkPric"] >= base_spot * 0.94)]
        if ce_o.empty or pe_o.empty:
            continue

        top_ce = ce_o.sort_values(["ChngInOpnIntrst", "OpnIntrst"], ascending=False).iloc[0]
        top_pe = pe_o.sort_values(["ChngInOpnIntrst", "OpnIntrst"], ascending=False).iloc[0]

        exp_str = str(top_ce["XpryDt"])
        all_exps = sorted(df[df["TckrSymb"] == sym]["XpryDt"].unique())
        ce_fsym = format_fyers_option_symbol(sym, exp_str, top_ce["StrkPric"], "CE", all_exps)
        pe_fsym = format_fyers_option_symbol(sym, exp_str, top_pe["StrkPric"], "PE", all_exps)
        eq_fsym = f"NSE:{sym}-EQ"
        lot_sz = int(top_ce["NewBrdLotQty"]) if ("NewBrdLotQty" in top_ce and top_ce["NewBrdLotQty"] > 0) else 1

        candidates[sym] = {
            "base_spot": base_spot, "pdh": pdh, "pdl": pdl,
            "oi_3d_chg_pct": oi_3d_chg_pct, "lot_size": lot_sz,
            "ce_strike": fmt_k(top_ce["StrkPric"]), "ce_eod_close": round(float(top_ce["ClsPric"]), 2),
            "ce_eod_oi": float(top_ce["OpnIntrst"]), "ce_eod_oi_add": int(top_ce["ChngInOpnIntrst"]),
            "ce_fsym": ce_fsym,
            "pe_strike": fmt_k(top_pe["StrkPric"]), "pe_eod_close": round(float(top_pe["ClsPric"]), 2),
            "pe_eod_oi": float(top_pe["OpnIntrst"]), "pe_eod_oi_add": int(top_pe["ChngInOpnIntrst"]),
            "pe_fsym": pe_fsym, "eq_fsym": eq_fsym
        }
        batch_syms.extend([eq_fsym, ce_fsym, pe_fsym])

    if not candidates:
        return pd.DataFrame()

    q_map = {}
    if not is_replay:
        unique_q = list(dict.fromkeys(batch_syms))
        for i in range(0, len(unique_q), 50):
            resp = fy_model.quotes({"symbols": ",".join(unique_q[i:i+50])})
            if resp.get("s") == "ok":
                for item in resp.get("d", []):
                    q_map[item.get("n")] = item.get("v", {})

    def find_exact_trap_time(opt_fsym, eod_opt_line):
        try:
            h_res = fy_model.history({
                "symbol": opt_fsym, "resolution": "5", "date_format": "1",
                "range_from": session_dt, "range_to": session_dt, "cont_flag": "1"
            })
            candles = h_res.get("candles", [])
            if len(candles) < 4:
                return None, 0.0, 0.0, 0.0
            orh_930 = max(float(c[2]) for c in candles[:3])
            cum_pv, cum_v = 0.0, 0.0
            trig_time, trig_px, last_px, vwap_now = None, 0.0, float(candles[-1][4]), 0.0
            for idx_c, c in enumerate(candles):
                ts_str = datetime.fromtimestamp(c[0], ist_tz).strftime("%H:%M")
                hi, lo, cl, vol = float(c[2]), float(c[3]), float(c[4]), max(float(c[5]), 1.0)
                typ = (hi + lo + cl) / 3.0
                cum_pv += typ * vol
                cum_v += vol
                vwap_now = cum_pv / cum_v
                if idx_c >= 3 and trig_time is None:
                    if cl > eod_opt_line and cl > orh_930 and cl > vwap_now:
                        trig_time = f"{ts_str} IST"
                        trig_px = round(cl, 2)
            return trig_time, trig_px, round(last_px, 2), round(vwap_now, 2)
        except Exception:
            return None, 0.0, 0.0, 0.0

    alerts = []
    for sym, info in candidates.items():
        if not is_replay:
            sv = q_map.get(info["eq_fsym"], {})
            cv = q_map.get(info["ce_fsym"], {})
            pv = q_map.get(info["pe_fsym"], {})
            s_ltp, s_vwap = float(sv.get("lp", 0.0)), float(sv.get("atp", 0.0))
            ce_ltp, ce_live_oi = float(cv.get("lp", 0.0)), float(cv.get("oi", 0.0))
            pe_ltp, pe_live_oi = float(pv.get("lp", 0.0)), float(pv.get("oi", 0.0))
        else:
            s_c = fy_model.history({
                "symbol": info["eq_fsym"], "resolution": "5", "date_format": "1",
                "range_from": session_dt, "range_to": session_dt, "cont_flag": "1"
            }).get("candles", [])
            if not s_c:
                continue
            s_ltp = float(s_c[-1][4])
            s_vwap = sum((float(x[2]) + float(x[3]) + float(x[4])) / 3.0 for x in s_c) / len(s_c)
            ce_ltp, ce_live_oi = 0.0, info["ce_eod_oi"]
            pe_ltp, pe_live_oi = 0.0, info["pe_eod_oi"]

        if s_ltp <= 0:
            continue

        spot_chg_pct = round(((s_ltp - info["base_spot"]) / info["base_spot"]) * 100.0, 2)
        bull_trap = (s_ltp > info["pdh"] or spot_chg_pct >= 1.2) and (s_ltp >= s_vwap) and (is_replay or ce_ltp > info["ce_eod_close"])
        bear_trap = (s_ltp < info["pdl"] or spot_chg_pct <= -1.2) and (s_ltp <= s_vwap) and (is_replay or pe_ltp > info["pe_eod_close"])

        if not bull_trap and not bear_trap:
            continue

        if bull_trap:
            t_time, t_px, last_opt_px, opt_vwap = find_exact_trap_time(info["ce_fsym"], info["ce_eod_close"])
            if not t_time:
                continue
            cur_opt = ce_ltp if ce_ltp > 0 else last_opt_px
            oi_held = (ce_live_oi >= info["ce_eod_oi"] * 0.95)
            forecast = "🚀 STRONG UPMOVE (Call Writers Trapped)" if oi_held else "🟢 UPMOVE (Short Covering)"
            buy_strike = f"BUY {info['ce_strike']} CE"
            eod_line = info["ce_eod_close"]
            wall_oi_note = f"+{info['ce_eod_oi_add']:,} OI on {base_dt}"
            chosen_fsym = info["ce_fsym"]
        else:
            t_time, t_px, last_opt_px, opt_vwap = find_exact_trap_time(info["pe_fsym"], info["pe_eod_close"])
            if not t_time:
                continue
            cur_opt = pe_ltp if pe_ltp > 0 else last_opt_px
            oi_held = (pe_live_oi >= info["pe_eod_oi"] * 0.95)
            forecast = "🔻 STRONG DOWNMOVE (Put Writers Trapped)" if oi_held else "🔴 DOWNMOVE (Long Unwinding)"
            buy_strike = f"BUY {info['pe_strike']} PE"
            eod_line = info["pe_eod_close"]
            wall_oi_note = f"+{info['pe_eod_oi_add']:,} OI on {base_dt}"
            chosen_fsym = info["pe_fsym"]

        opt_gain_pct = round(((cur_opt - eod_line) / eod_line) * 100.0, 1) if eod_line > 0 else 0.0
        entry_lvl = round(max(eod_line * 1.03, t_px), 2)
        hard_sl = round(min(eod_line * 0.95, opt_vwap * 0.92), 2) if opt_vwap > 0 else round(eod_line * 0.92, 2)
        tgt_1 = round(entry_lvl * 1.30, 2)
        tgt_2 = round(entry_lvl * 1.60, 2)

        alerts.append({
            "Symbol": sym,
            "Time_Of_Move": t_time,
            "Direction_Forecast": forecast,
            "Option_To_Buy": buy_strike,
            "Spot_Move": f"{info['base_spot']:.1f} → {s_ltp:.1f} ({spot_chg_pct:+.2f}%)",
            "Opt_Jump (EOD → Now)": f"₹{eod_line:.2f} → ₹{cur_opt:.2f} ({opt_gain_pct:+.1f}%)",
            "Trapped_Wall_OI": f"{wall_oi_note} | 3D Fut OI: {info['oi_3d_chg_pct']:+.1f}%",
            "Opt_Entry_Trigger": f"Above ₹{entry_lvl:.2f} (Triggered @ ₹{t_px:.2f})",
            "Opt_Hard_SL": f"₹{hard_sl:.2f}",
            "Opt_Targets (T1 / T2)": f"₹{tgt_1:.2f} / ₹{tgt_2:.2f}",
            "_fyers_sym": chosen_fsym,
            "_lot_size": info["lot_size"],
            "_cur_opt": round(cur_opt, 2),
            "_gain": opt_gain_pct
        })

    out = pd.DataFrame(alerts)
    if not out.empty:
        out = out.sort_values(by=["Time_Of_Move", "_gain"], ascending=[True, False]).drop(columns=["_gain"]).reset_index(drop=True)
    return out
    
    if not is_index:
        st.divider()
        st.subheader(f"⚡ Live Intraday Writer-Trap Radar (Base EOD: {target_dt} → Catching Moves Early)")
        st.caption(
            f"Keep yesterday's EOD selected above (e.g. 2026-12-29 with 20–22 prior days loaded) and scan live intraday—"
            f"or enable After-Hours Replay (e.g. 2026-12-30) to see the exact IST time PHOENIXLTD / KAYNES trapped writers."
        )
        lr1, lr2, lr3, lr4 = st.columns([1.3, 1.4, 1.1, 1.1])
        run_lr = lr1.button("🚨 Scan Intraday Writer Traps", key=f"lr_btn_{target_dt}")
        lr_replay = lr2.checkbox("⏪ Replay Next Session (After-Hours)", value=False, key=f"lr_rep_{target_dt}")
        lr_topn = lr3.number_input("Top Liquid Stocks", min_value=15, max_value=60, value=35, step=5, key=f"lr_topn_{target_dt}")
        lr_auto = lr4.checkbox("⏱️ Auto-Refresh 30s", value=False, key=f"lr_auto_{target_dt}")

        rep_session_str = None
        if lr_replay:
            from datetime import datetime
            import pytz
            def_d = datetime.now(pytz.timezone("Asia/Kolkata")).date()
            rep_d_obj = st.date_input("📅 Select Session Date to Replay (e.g., 2026-12-30)", value=def_d, key=f"lr_rep_dt_{target_dt}")
            rep_session_str = rep_d_obj.strftime("%Y-%m-%d")

        if run_lr or lr_auto:
            cid_lr = st.session_state.get("fyers_client_id", "")
            tok_lr = st.session_state.get("fyers_access_token", "")
            if not cid_lr or not tok_lr:
                st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
            else:
                with st.spinner(f"Scanning Top {int(lr_topn)} F&O stocks against {target_dt} EOD baselines..."):
                    try:
                        from fyers_apiv3 import fyersModel
                        import time
                        fy_lr = fyersModel.FyersModel(client_id=cid_lr.strip(), is_async=False, token=tok_lr.strip(), log_path="")
                        df_lr = run_live_intraday_writer_trap_radar(
                            fy_lr, fo_df, target_dt,
                            replay_date=rep_session_str if lr_replay else None,
                            top_n_scan=int(lr_topn)
                        )
                        if not df_lr.empty:
                            st.success(f"🔥 Found {len(df_lr)} Intraday Writer-Trap Breakouts (Sorted by Earliest Time of Occurrence)!")
                            st.dataframe(df_lr, use_container_width=True, hide_index=True)
                        else:
                            st.info("No intraday option-writer traps triggered yet for the selected session.")
                        if lr_auto and not lr_replay:
                            time.sleep(30)
                            st.rerun()
                    except Exception as lr_ex:
                        st.error(f"Intraday Writer-Trap Radar Error: {lr_ex}")
    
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
def classify_straddle_conviction(strad_row, active_fo_day, eq_day_row, trade_dt):
    """Grades EOD Straddle/Squeeze setups into Very Strong, Strong, Moderate, or Conflicting + picks liquid ATM/1-OTM strike (>₹20)."""
    sym = strad_row["Symbol"]
    spot = float(strad_row["Spot"])
    exp = strad_row["Expiry"]
    w_shift = str(strad_row["OI_Wall_Shift (T-1 → T)"])
    sq_txt = str(strad_row["Writer_Squeeze_Trap"])
    exp_rng = str(strad_row["Expected_Range"])

    # Parse OI Wall Shift arrows & levels
    res_up, res_dn, sup_up, sup_dn = False, False, False, False
    res_prev, res_curr, sup_prev, sup_curr = 0.0, 0.0, 0.0, 0.0
    if "Res " in w_shift and "|" in w_shift:
        try:
            r_part, s_part = [p.strip() for p in w_shift.split("|")]
            res_up = "⬆️" in r_part
            res_dn = "⬇️" in r_part
            sup_up = "⬆️" in s_part
            sup_dn = "⬇️" in s_part
            r_nums = r_part.replace("Res ", "").replace("⬆️", " ").replace("⬇️", " ").replace("➡️", " ").split()
            s_nums = s_part.replace("Sup ", "").replace("⬆️", " ").replace("⬇️", " ").replace("➡️", " ").split()
            res_prev, res_curr = float(r_nums[0]), float(r_nums[1])
            sup_prev, sup_curr = float(s_nums[0]), float(s_nums[1])
        except Exception:
            pass

    has_ce_sq = "BULLISH CE Squeeze" in sq_txt
    has_pe_sq = "BEARISH PE Squeeze" in sq_txt

    # Parse squeezed strike & % spike
    sq_strike, sq_pct = 0.0, 0.0
    if has_ce_sq or has_pe_sq:
        try:
            after_colon = sq_txt.split(":")[1].strip()
            sq_strike = float(after_colon.split()[0])
            pct_str = after_colon.split("(+")[1].split("%")[0]
            sq_pct = float(pct_str)
        except Exception:
            pass

    # 1. Conflict Blocker (e.g., PE Squeeze + Call Res shifting UP, or CE Squeeze + Put Sup shifting DOWN)
    if (has_pe_sq and (res_up or sup_up)) or (has_ce_sq and (sup_dn or res_dn)):
        return {
            "Conviction": "⛔ Conflicting / No-Trade",
            "Bias_Action": "AVOID / WAIT",
            "Tradable_Strike": "—",
            "Fyers_Opt_Sym": "",
            "EOD_Opt_Close": 0.0,
            "Trigger_Condition": "Mixed Squeeze vs OI Wall Shift — Skip",
            "Expected_Mid": "—",
            "Lot_Size": 500,
            "_rank": 0
        }

    # Determine direction
    if has_ce_sq or res_up or sup_up:
        direction = "CE"
        bias_lbl = "🟢 Buy CE"
    elif has_pe_sq or sup_dn or res_dn:
        direction = "PE"
        bias_lbl = "🔴 Buy PE"
    else:
        return None

    # 2. Conviction Grading (Strict Split: Very Strong vs Strong)
    if direction == "CE":
        if has_ce_sq and (res_up or sup_up or (res_curr > 0 and spot > res_curr) or sq_pct >= 200):
            conv, rank = "🔥 Very Strong", 4
        elif has_ce_sq and sq_pct >= 20:
            conv, rank = "💪 Strong", 3
        elif has_ce_sq or res_up:
            conv, rank = "👀 Moderate / Watch", 2
        else:
            return None
    else:
        if has_pe_sq and (sup_dn or res_dn or (sup_curr > 0 and spot < sup_curr) or sq_pct >= 80):
            conv, rank = "🔥 Very Strong", 4
        elif has_pe_sq and sq_pct >= 20:
            conv, rank = "💪 Strong", 3
        elif has_pe_sq or sup_dn:
            conv, rank = "👀 Moderate / Watch", 2
        else:
            return None
    
    # 3. Smart Strike Selector: ATM or 1-Strike OTM with EOD Close > ₹20 (avoids illiquid deep OTM)
    sub_o = active_fo_day[
        (active_fo_day["TckrSymb"].astype(str).str.strip() == sym) &
        (active_fo_day["XpryDt"] == exp) &
        (active_fo_day["OptnTp"] == direction)
    ].sort_values("StrkPric").reset_index(drop=True)

    if sub_o.empty:
        return None

    atm_idx = int((sub_o["StrkPric"] - spot).abs().idxmin())
    cand_indices = [atm_idx, min(atm_idx + 1, len(sub_o) - 1)] if direction == "CE" else [atm_idx, max(atm_idx - 1, 0)]
    chosen_row = sub_o.loc[cand_indices[0]]
    for idx_c in cand_indices:
        if float(sub_o.loc[idx_c, "ClsPric"]) >= 20.0:
            chosen_row = sub_o.loc[idx_c]
            break

    k_val = int(chosen_row["StrkPric"]) if float(chosen_row["StrkPric"]).is_integer() else round(float(chosen_row["StrkPric"]), 2)
    eod_opt_px = round(float(chosen_row["ClsPric"]), 2)
    all_exps = sorted(active_fo_day[active_fo_day["TckrSymb"].astype(str).str.strip() == sym]["XpryDt"].unique())
    fyers_opt_sym = format_fyers_option_symbol(sym, exp, chosen_row["StrkPric"], direction, all_exps)

    lot_sz = 500
    for lcol in ["NewBrdLotQty", "BrdLotQty", "MinLotQty"]:
        if lcol in chosen_row and pd.notna(chosen_row[lcol]) and int(chosen_row[lcol]) > 0:
            lot_sz = int(chosen_row[lcol])
            break

    # Key Spot Trigger Level (PDH / Broken Res Wall for CE, PDL / Squeezed Strike for PE)
    pdh = float(eq_day_row["High"]) if eq_day_row is not None else spot
    pdl = float(eq_day_row["Low"]) if eq_day_row is not None else spot
    if direction == "CE":
        key_lvl = round(max(pdh, res_curr if (res_curr > 0 and spot >= res_curr * 0.98) else pdh), 2)
        trig_txt = f"Spot > {key_lvl} (PDH/Wall) + Opt > 9:30 ORH & VWAP"
    else:
        key_lvl = round(min(pdl, sq_strike if (sq_strike > 0 and sq_strike <= spot) else pdl), 2)
        trig_txt = f"Spot < {key_lvl} (PDL/Trap) + Opt > 9:30 ORH & VWAP"

    # Expected Range Midpoint for Target 1 reference
    try:
        lo_r, hi_r = [float(x.strip()) for x in exp_rng.split("–")]
        mid_r = round((lo_r + hi_r) / 2.0, 2)
    except Exception:
        mid_r = spot

    return {
        "Conviction": conv,
        "Bias_Action": bias_lbl,
        "Symbol": sym,
        "Spot": round(spot, 2),
        "Squeeze_&_Wall": f"{sq_txt if sq_txt != '—' else ''} | {w_shift}".strip(" |"),
        "Tradable_Strike": f"{k_val} {direction} @ ₹{eod_opt_px}",
        "Key_Spot_Trigger": key_lvl,
        "Trigger_Condition": trig_txt,
        "Expected_Mid": mid_r,
        "Fyers_Opt_Sym": fyers_opt_sym,
        "EOD_Opt_Close": eod_opt_px,
        "Lot_Size": lot_sz,
        "_rank": rank
    }
def render_sq_order_bar(q_list, dt):
    """Renders the 1-Click Fyers Squeeze Option Execution Bar with Paper/Live toggle & duplicate lock."""
    tradable_ord_df = q_list[q_list["Fyers_Opt_Sym"] != ""].reset_index(drop=True)
    if tradable_ord_df.empty:
        return

    st.divider()
    st.markdown("#### ⚡ 1-Click Squeeze Option Execution (Paper / Live + Duplicate Lock)")
    ex1, ex2, ex3, ex4, ex5 = st.columns([1.3, 1.4, 1.0, 1.1, 1.5])
    pick_sq_sym = ex1.selectbox("1. Pick Stock", tradable_ord_df["Symbol"].tolist(), key=f"sq_ord_sym_{dt}")
    sel_qr = tradable_ord_df[tradable_ord_df["Symbol"] == pick_sq_sym].iloc[0]

    sq_ord_mode = ex2.selectbox(
        "2. Mode",
        ["🧪 Paper / Simulate", "🚀 Live Fyers (INTRADAY)"],
        key=f"sq_ord_mode_{dt}"
    )
    sq_lot_sz = int(sel_qr["Lot_Size"])
    sq_lots = ex3.number_input(
        f"3. Lots (1={sq_lot_sz})",
        min_value=1, max_value=25, value=1, step=1,
        key=f"sq_ord_lots_{dt}"
    )
    sq_ord_type = ex4.selectbox("4. Order Type", ["MARKET", "LIMIT (LTP)"], key=f"sq_ord_type_{dt}")

    total_sq_qty = int(sq_lots * sq_lot_sz)
    strike_lbl_ord = sel_qr["Tradable_Strike"].split("@")[0].strip()
    fire_lbl = f"⚡ BUY {strike_lbl_ord} ({total_sq_qty} Qty)"

    if ex5.button(fire_lbl, key=f"sq_fire_btn_{dt}"):
        sq_lock_key = f"sq_exec_lock_{sel_qr['Fyers_Opt_Sym']}_{dt}"
        if st.session_state.get(sq_lock_key, False):
            st.info(f"🔒 Order already placed today for `{sel_qr['Fyers_Opt_Sym']}`. Duplicate blocked.")
        elif sq_ord_mode.startswith("🧪"):
            st.session_state[sq_lock_key] = True
            st.success(
                f"🧪 PAPER ORDER LOGGED: BUY {total_sq_qty} Qty `{sel_qr['Fyers_Opt_Sym']}` "
                f"({strike_lbl_ord}) | EOD Close: ₹{sel_qr['EOD_Opt_Close']}"
            )
        else:
            cid_o = st.session_state.get("fyers_client_id", "")
            tok_o = st.session_state.get("fyers_access_token", "")
            if not cid_o or not tok_o:
                st.error("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
            else:
                try:
                    from fyers_apiv3 import fyersModel
                    fy_ord = fyersModel.FyersModel(
                        client_id=cid_o.strip(), is_async=False,
                        token=tok_o.strip(), log_path=""
                    )
                    lim_p = 0.0
                    o_tp_code = 2
                    if sq_ord_type.startswith("LIMIT"):
                        q_chk = fy_ord.quotes({"symbols": sel_qr["Fyers_Opt_Sym"]})
                        if q_chk.get("s") == "ok" and q_chk.get("d"):
                            lim_p = float(q_chk["d"][0].get("v", {}).get("lp", 0.0))
                            if lim_p > 0:
                                o_tp_code = 1

                    ord_res = fy_ord.place_order(data={
                        "symbol": sel_qr["Fyers_Opt_Sym"],
                        "qty": total_sq_qty,
                        "type": o_tp_code,
                        "side": 1,
                        "productType": "INTRADAY",
                        "limitPrice": lim_p,
                        "stopPrice": 0,
                        "validity": "DAY",
                        "disclosedQty": 0,
                        "offlineOrder": False
                    })
                    if ord_res.get("s") == "ok":
                        st.session_state[sq_lock_key] = True
                        st.success(f"🚀 LIVE ORDER PLACED! ID: {ord_res.get('id')} | {fire_lbl} `{sel_qr['Fyers_Opt_Sym']}`")
                    else:
                        st.error(f"❌ Fyers Order Rejected: {ord_res}")
                except Exception as ord_ex:
                    st.error(f"Order Execution Error: {ord_ex}")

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
    """
    Formats Fyers option symbols using exact exchange rules:
      - NIFTY (Tue) & SENSEX (Thu): Weekly `YYMDD` format, except final expiry of month (`YYMMM`).
      - BANKNIFTY, FINNIFTY, MIDCPNIFTY, BANKEX & Stocks: Always Monthly `YYMMM` format.
    """
    exch = "BSE" if sym in ("SENSEX", "BANKEX") else "NSE"
    dt_exp = pd.to_datetime(expiry_str)
    yy = dt_exp.strftime("%y")
    k_str = str(int(strike)) if float(strike).is_integer() else str(round(float(strike), 2))

    # Only NIFTY and SENSEX have weekly expiries; all other indices/stocks are monthly
    if sym not in ("NIFTY", "SENSEX"):
        is_monthly = True
    else:
        same_ym = [e for e in all_expiries_for_sym if pd.to_datetime(e).strftime("%Y-%m") == dt_exp.strftime("%Y-%m")]
        is_monthly = (dt_exp.day >= 25) and (expiry_str == max(same_ym)) if same_ym else (dt_exp.day >= 25)

    if is_monthly:
        mmm = dt_exp.strftime("%b").upper()
        return f"{exch}:{sym}{yy}{mmm}{k_str}{opt_tp}"
    m_code = {10: "O", 11: "N", 12: "D"}.get(dt_exp.month, str(dt_exp.month))
    dd = dt_exp.strftime("%d")
    return f"{exch}:{sym}{yy}{m_code}{dd}{k_str}{opt_tp}"

def format_tv_option_symbol(sym, expiry_str, strike):
    """Formats NSE & BSE Index Options for TradingView (e.g., NSE:NIFTY261215C26000, BSE:BSX261217C84400)."""
    dt_exp = pd.to_datetime(expiry_str)
    yymmdd = dt_exp.strftime("%y%m%d")
    k_str = str(int(strike)) if float(strike).is_integer() else str(round(float(strike), 2))
    if sym == "SENSEX":
        return f"BSE:BSX{yymmdd}C{k_str}", f"BSE:BSX{yymmdd}P{k_str}"
    exch = "BSE" if sym == "BANKEX" else "NSE"
    return f"{exch}:{sym}{yymmdd}C{k_str}", f"{exch}:{sym}{yymmdd}P{k_str}"

def build_tv_multi_index_export(active_fo, near_idx_df, selected_strikes_dict):
    """Builds TradingView Watchlist (.txt), FYERS Watchlist (.csv), and Pine Script Master String."""
    wl_lines = []
    fyers_rows = []
    pine_entries = []
    fyers_m_codes = {1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6", 7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"}

    for idx_sym, strikes in selected_strikes_dict.items():
        if not strikes:
            continue
        sub = active_fo[
            (active_fo["FinInstrmTp"] == "IDO") &
            (active_fo["TckrSymb"].astype(str).str.strip() == idx_sym) &
            (active_fo["OptnTp"].isin(["CE", "PE"]))
        ].copy()
        if sub.empty:
            continue

        all_exps = sorted(sub["XpryDt"].dropna().unique())
        near_exp = all_exps[0]
        sub = sub[sub["XpryDt"] == near_exp].copy()

        # Check if near_exp is the final (monthly) expiry of its month
        dt_exp = pd.to_datetime(near_exp)
        same_month_exps = [e for e in all_exps if pd.to_datetime(e).year == dt_exp.year and pd.to_datetime(e).month == dt_exp.month]
        is_monthly = (near_exp == max(same_month_exps)) and (dt_exp.day >= 22)

        exch_fy = "BSE" if idx_sym in ("SENSEX", "BANKEX") else "NSE"
        yy = dt_exp.strftime("%y")
        if is_monthly:
            exp_code = f"{yy}{dt_exp.strftime('%b').upper()}"
        else:
            exp_code = f"{yy}{fyers_m_codes[dt_exp.month]}{dt_exp.strftime('%d')}"

        sub["Strk_Float"] = pd.to_numeric(sub["StrkPric"], errors="coerce").round(2)
        target_floats = [round(float(x), 2) for x in strikes]

        sub = sub[sub["Strk_Float"].isin(target_floats)].sort_values(["Strk_Float", "OptnTp"])
        if sub.empty:
            continue

        sub["Chg%"] = np.where(
            sub["PrvsClsgPric"] > 0,
            ((sub["ClsPric"] - sub["PrvsClsgPric"]) / sub["PrvsClsgPric"]) * 100,
            0.0
        )
        sub["Act_Tag"] = np.where(
            (sub["Chg%"] > 0) & (sub["ChngInOpnIntrst"] > 0), "BUYING",
            np.where((sub["Chg%"] < 0) & (sub["ChngInOpnIntrst"] > 0), "WRITING",
            np.where(sub["Chg%"] > 0, "COVERING", "UNWINDING"))
        )

        wl_lines.append(f"###{idx_sym}")
        for k in sorted(target_floats):
            ce_tv, pe_tv = format_tv_option_symbol(idx_sym, near_exp, k)
            wl_lines.append(ce_tv)
            if pe_tv != ce_tv:
                wl_lines.append(pe_tv)

            k_clean = str(int(k)) if float(k).is_integer() else str(round(float(k), 2))
            fyers_rows.append({"Symbol": f"{exch_fy}:{idx_sym}{exp_code}{k_clean}CE"})
            fyers_rows.append({"Symbol": f"{exch_fy}:{idx_sym}{exp_code}{k_clean}PE"})

        for _, r in sub.iterrows():
            k_raw = float(r["Strk_Float"])
            k_val = int(k_raw) if k_raw.is_integer() else k_raw
            opt_tp = str(r["OptnTp"]).strip()
            close_px = round(float(r["ClsPric"]), 2)
            oi_chg = int(r["ChngInOpnIntrst"])
            act_tag = r["Act_Tag"]
            pine_entries.append(f"{idx_sym}_{k_val}_{opt_tp}:{close_px}:{oi_chg}:{act_tag}")

    fyers_csv = ",".join([r["Symbol"] for r in fyers_rows]) if fyers_rows else ""
    return "\n".join(wl_lines), fyers_csv, ",".join(pine_entries)

# ==============================================================================
# 3:00 PM – 3:30 PM BTST INSTITUTIONAL SELLER-TRAP SCANNER (TOGGLEABLE EMA/VWAP)
# ==============================================================================
def run_315pm_btst_trap_scanner(fy_model, active_fo, near_idx_df, base_dt, replay_date=None, enforce_ema_vwap=True, full_fo_df=None):
    """
    Compares prior-day EOD Bhavcopy anchors (base_dt) against Fyers 15:15 IST data.
    Features:
      - Toggleable 20-EMA & VWAP filter (`enforce_ema_vwap=True/False`).
      - Symmetric detection for both Put-Writer Traps (Bearish) & Call-Writer Traps (Bullish).
      - Uses exact historical Bhavcopy OI when replaying a past date present in `full_fo_df`.
    """
    from datetime import datetime
    import pytz

    ist_tz = pytz.timezone("Asia/Kolkata")
    ist_now = datetime.now(ist_tz)
    target_session_dt = replay_date if replay_date else ist_now.strftime("%Y-%m-%d")
    is_replay = bool(replay_date)

    target_indices = [i for i in ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX"] if i in near_idx_df["TckrSymb"].values]
    if not target_indices:
        return pd.DataFrame()

    # 1. Fetch Spot Prices (Live quotes OR 15:15 IST 5m candle close in Replay mode)
    spot_syms = [INDEX_SPOT_FYERS[i] for i in target_indices if i in INDEX_SPOT_FYERS]
    spot_live_map = {}

    if not is_replay:
        q_spot = fy_model.quotes({"symbols": ",".join(spot_syms)})
        if q_spot.get("s") == "ok":
            for item in q_spot.get("d", []):
                v = item.get("v", {})
                spot_live_map[item.get("n")] = {
                    "lp": float(v.get("lp", 0.0)),
                    "atp": float(v.get("atp", 0.0))
                }
    else:
        for idx_s in target_indices:
            fs_sp = INDEX_SPOT_FYERS.get(idx_s)
            if not fs_sp:
                continue
            h_sp = fy_model.history({
                "symbol": fs_sp, "resolution": "5", "date_format": "1",
                "range_from": target_session_dt, "range_to": target_session_dt, "cont_flag": "1"
            }).get("candles", [])
            c_315 = [c for c in h_sp if datetime.fromtimestamp(c[0], ist_tz).strftime("%H:%M") <= "15:10"]
            if not c_315:
                c_315 = h_sp
            if c_315:
                typ_vwap = sum((float(x[2]) + float(x[3]) + float(x[4])) / 3.0 for x in c_315) / len(c_315)
                spot_live_map[fs_sp] = {
                    "lp": float(c_315[-1][4]),
                    "atp": round(typ_vwap, 2)
                }

    bnf_data = spot_live_map.get("NSE:NIFTYBANK-INDEX", {})
    bnf_lp, bnf_atp = bnf_data.get("lp", 0.0), bnf_data.get("atp", 0.0)
    bnf_prev = float(near_idx_df.loc[near_idx_df["TckrSymb"] == "BANKNIFTY", "ClsPric"].iloc[0]) if "BANKNIFTY" in near_idx_df["TckrSymb"].values else 0.0
    bnf_weak = (bnf_lp > 0 and bnf_prev > 0 and bnf_lp < bnf_prev) or (bnf_lp > 0 and bnf_atp > 0 and bnf_lp < bnf_atp)
    bnf_strong = (bnf_lp > 0 and bnf_prev > 0 and bnf_lp > bnf_prev) and (bnf_atp <= 0 or bnf_lp >= bnf_atp)

    def eval_option_trend_315(opt_fsym, fallback_ltp, dte_days=2):
        """Returns (px_315, ema20_val, vwap_val, trend_ok, fade_flag, absorb_flag)."""
        px_315 = fallback_ltp
        ema20_val, vwap_val = 0.0, 0.0
        trend_ok, fade_flag, absorb_flag = False, False, False
        if not opt_fsym:
            return px_315, ema20_val, vwap_val, trend_ok, fade_flag, absorb_flag
        try:
            h_raw = fy_model.history({
                "symbol": opt_fsym, "resolution": "5", "date_format": "1",
                "range_from": target_session_dt, "range_to": target_session_dt, "cont_flag": "1"
            }).get("candles", [])
            h_sliced = [c for c in h_raw if datetime.fromtimestamp(c[0], ist_tz).strftime("%H:%M") <= "15:10"] if is_replay else h_raw
            if h_sliced:
                closes = pd.Series([float(c[4]) for c in h_sliced])
                highs = pd.Series([float(c[2]) for c in h_sliced])
                lows = pd.Series([float(c[3]) for c in h_sliced])
                vols = pd.Series([max(float(c[5]), 1.0) for c in h_sliced])

                if is_replay:
                    px_315 = float(closes.iloc[-1])

                ema20_series = closes.ewm(span=20, adjust=False).mean()
                ema20_val = round(float(ema20_series.iloc[-1]), 2)
                ema20_prev = float(ema20_series.iloc[-4]) if len(ema20_series) >= 4 else ema20_val
                ema_rising = ema20_val > ema20_prev

                typ_p = (highs + lows + closes) / 3.0
                vwap_val = round(float((typ_p * vols).sum() / vols.sum()), 2)

                if dte_days <= 1:
                    trend_ok = (px_315 > ema20_val) and (px_315 > vwap_val) and ema_rising
                else:
                    trend_ok = (px_315 >= ema20_val * 0.975) and (px_315 >= vwap_val * 0.975)

                if len(h_sliced) >= 4:
                    day_hi = float(highs.max())
                    day_lo = float(lows.min())
                    fade_flag = (px_315 < day_hi * 0.80) and (float(closes.iloc[-1]) < float(closes.iloc[-3]))
                    absorb_flag = (px_315 > day_lo * 1.08) and (float(closes.iloc[-1]) >= float(closes.iloc[-3]))
        except Exception:
            pass
        return px_315, ema20_val, vwap_val, trend_ok, fade_flag, absorb_flag

    # Check if historical Bhavcopy exists for replay date (gives exact historical OI!)
    hist_bhav_day = pd.DataFrame()
    if is_replay and full_fo_df is not None and not full_fo_df.empty:
        hist_bhav_day = full_fo_df[full_fo_df["TradDt"] == target_session_dt].copy()

    results = []
    for idx_sym in target_indices:
        fsym_spot = INDEX_SPOT_FYERS.get(idx_sym)
        sp_info = spot_live_map.get(fsym_spot, {})
        live_spot = sp_info.get("lp", 0.0)
        if live_spot <= 0:
            continue

        sub_eod = active_fo[
            (active_fo["FinInstrmTp"] == "IDO") &
            (active_fo["TckrSymb"].astype(str).str.strip() == idx_sym) &
            (active_fo["OptnTp"].isin(["CE", "PE"]))
        ].copy()
        if sub_eod.empty:
            continue

        # Pick nearest expiry strictly > target_session_dt (skips 0-DTE contracts that expire at 3:30 PM)
        valid_exps = sorted([e for e in sub_eod["XpryDt"].unique() if e > target_session_dt])
        if not valid_exps:
            continue
        near_exp = valid_exps[0]
        dte_days = int((pd.to_datetime(near_exp) - pd.to_datetime(target_session_dt)).days)

        sub_eod = sub_eod[sub_eod["XpryDt"] == near_exp].copy()
        sub_eod["Strk_F"] = pd.to_numeric(sub_eod["StrkPric"], errors="coerce").round(2)
        all_exps_sym = sorted(active_fo[active_fo["TckrSymb"].astype(str).str.strip() == idx_sym]["XpryDt"].unique())

        # Use historical Bhavcopy OI if available for replay_date; otherwise live Fyers optionchain
        sub_hist_oi = pd.DataFrame()
        if not hist_bhav_day.empty:
            sub_hist_oi = hist_bhav_day[
                (hist_bhav_day["FinInstrmTp"] == "IDO") &
                (hist_bhav_day["TckrSymb"].astype(str).str.strip() == idx_sym) &
                (hist_bhav_day["XpryDt"] == near_exp) &
                (hist_bhav_day["OptnTp"].isin(["CE", "PE"]))
            ].copy()

        if not sub_hist_oi.empty:
            sub_hist_oi["Strk_F"] = pd.to_numeric(sub_hist_oi["StrkPric"], errors="coerce").round(2)
            sub_hist_oi["Live_LTP"] = pd.to_numeric(sub_hist_oi["ClsPric"], errors="coerce").fillna(0.0)
            sub_hist_oi["Live_OI"] = pd.to_numeric(sub_hist_oi["OpnIntrst"], errors="coerce").fillna(0.0)
            sub_hist_oi["Live_Vol"] = pd.to_numeric(sub_hist_oi["TtlTradgVol"], errors="coerce").fillna(0.0)
            sub_hist_oi["Fyers_Sym"] = sub_hist_oi.apply(
                lambda r: format_fyers_option_symbol(idx_sym, near_exp, r["Strk_F"], r["OptnTp"], all_exps_sym), axis=1
            )
            df_live_oc = sub_hist_oi[["Strk_F", "OptnTp", "Live_LTP", "Live_OI", "Live_Vol", "Fyers_Sym"]]
        else:
            oc_resp = fy_model.optionchain({"symbol": fsym_spot, "strikecount": 8, "timestamp": ""})
            if oc_resp.get("s") != "ok":
                continue
            oc_chains = oc_resp.get("data", {}).get("optionsChain", [])
            live_oc_rows = [
                {
                    "Strk_F": round(float(row.get("strike_price", 0.0)), 2),
                    "OptnTp": str(row.get("option_type", "")).strip(),
                    "Live_LTP": float(row.get("ltp", 0.0)),
                    "Live_OI": float(row.get("oi", 0.0)),
                    "Live_Vol": float(row.get("volume", 0.0)),
                    "Fyers_Sym": str(row.get("symbol", "")).strip()
                }
                for row in oc_chains if str(row.get("option_type", "")).strip() in ("CE", "PE")
            ]
            df_live_oc = pd.DataFrame(live_oc_rows)

        if df_live_oc.empty:
            continue

        merged = pd.merge(
            sub_eod[["Strk_F", "OptnTp", "ClsPric", "OpnIntrst", "TtlTrfVal"]],
            df_live_oc,
            on=["Strk_F", "OptnTp"],
            how="inner"
        )
        if merged.empty:
            continue

        merged["EOD_Close"] = pd.to_numeric(merged["ClsPric"], errors="coerce").fillna(0.0)
        merged["EOD_OI"] = pd.to_numeric(merged["OpnIntrst"], errors="coerce").fillna(0.0)
        merged["OI_Diff_vs_EOD"] = merged["Live_OI"] - merged["EOD_OI"]
        merged["Live_Turnover_Est"] = merged["Live_LTP"] * merged["Live_Vol"]

        # Restrict strictly to ATM + 2 OTM strikes (max 3 strikes per side)
        all_k_sorted = sorted(merged["Strk_F"].unique())
        atm_k = min(all_k_sorted, key=lambda k: abs(k - live_spot))
        ce_3_strikes = [k for k in all_k_sorted if k >= atm_k][:3]
        pe_3_strikes = [k for k in all_k_sorted if k <= atm_k][-3:]

        ce_zone = merged[(merged["OptnTp"] == "CE") & (merged["Strk_F"].isin(ce_3_strikes))].copy()
        pe_zone = merged[(merged["OptnTp"] == "PE") & (merged["Strk_F"].isin(pe_3_strikes))].copy()
        if ce_zone.empty or pe_zone.empty:
            continue

        top_ce = ce_zone.sort_values("Live_Turnover_Est", ascending=False).iloc[0]
        top_pe = pe_zone.sort_values("Live_Turnover_Est", ascending=False).iloc[0]
        top_pe_write = pe_zone.sort_values("OI_Diff_vs_EOD", ascending=False).iloc[0]
        top_ce_write = ce_zone.sort_values("OI_Diff_vs_EOD", ascending=False).iloc[0]

        ce_315_px, _, _, _, late_ce_fade, _ = eval_option_trend_315(top_ce["Fyers_Sym"], float(top_ce["Live_LTP"]), dte_days)
        _, _, _, _, late_pe_fade, _ = eval_option_trend_315(top_pe["Fyers_Sym"], float(top_pe["Live_LTP"]), dte_days)
        pe_315_px, pe_ema20, pe_vwap, pe_trend_ok, _, late_pe_absorb = eval_option_trend_315(top_pe_write["Fyers_Sym"], float(top_pe_write["Live_LTP"]), dte_days)
        ce_w_315_px, ce_ema20, ce_vwap, ce_trend_ok, _, late_ce_absorb = eval_option_trend_315(top_ce_write["Fyers_Sym"], float(top_ce_write["Live_LTP"]), dte_days)

        fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)
        spot_buffer_to_pe = round(live_spot - float(top_pe_write["Strk_F"]), 2)
        spot_buffer_to_ce = round(float(top_ce_write["Strk_F"]) - live_spot, 2)

        # --- SCORE BEARISH PUT-WRITER TRAP ---
        bear_score, bear_reasons = 0, []
        if live_spot < float(top_ce["Strk_F"]):
            bear_score += 20
            bear_reasons.append(f"Spot ({live_spot:.1f}) < CE Pivot ({fmt_k(top_ce['Strk_F'])})")
        if top_pe_write["OI_Diff_vs_EOD"] > 0:
            bear_score += 25
            bear_reasons.append(f"Crowded {fmt_k(top_pe_write['Strk_F'])} PE ({int(top_pe_write['OI_Diff_vs_EOD']):+,} OI, {spot_buffer_to_pe:+.0f} pts)")
        if pe_trend_ok:
            bear_score += 25
            bear_reasons.append(f"PE > EMA (₹{pe_ema20}) & VWAP (₹{pe_vwap})")
        if late_ce_fade or late_pe_absorb:
            bear_score += 15
            bear_reasons.append("3PM Bearish Flow")
        if bnf_weak:
            bear_score += 15
            bear_reasons.append("BANKNIFTY Weak")

        # --- SCORE BULLISH CALL-WRITER TRAP ---
        bull_score, bull_reasons = 0, []
        if live_spot > float(top_pe["Strk_F"]):
            bull_score += 20
            bull_reasons.append(f"Spot ({live_spot:.1f}) > PE Pivot ({fmt_k(top_pe['Strk_F'])})")
        if top_ce_write["OI_Diff_vs_EOD"] > 0:
            bull_score += 25
            bull_reasons.append(f"Crowded {fmt_k(top_ce_write['Strk_F'])} CE ({int(top_ce_write['OI_Diff_vs_EOD']):+,} OI, {spot_buffer_to_ce:+.0f} pts)")
        if ce_trend_ok:
            bull_score += 25
            bull_reasons.append(f"CE > EMA (₹{ce_ema20}) & VWAP (₹{ce_vwap})")
        if late_pe_fade or late_ce_absorb:
            bull_score += 15
            bull_reasons.append("3PM Bullish Flow")
        if bnf_strong:
            bull_score += 15
            bull_reasons.append("BANKNIFTY Strong")

        # Decide dominant side & apply optional 20-EMA / VWAP toggle
        if bear_score >= bull_score:
            dom_side = "BEAR"
            trap_score = bear_score
            reasons = bear_reasons
            wall_col = f"{fmt_k(top_pe_write['Strk_F'])} PE ({int(top_pe_write['OI_Diff_vs_EOD']):+,} OI)"
            buf_col = f"{spot_buffer_to_pe:+.1f} pts"
            trend_badge = f"✅ PE > EMA (₹{pe_ema20}) & VWAP (₹{pe_vwap})" if pe_trend_ok else f"❌ PE < EMA (₹{pe_ema20}) — Theta Risk"
            min_req = 70 if enforce_ema_vwap else 55
            if trap_score >= min_req and (pe_trend_ok or not enforce_ema_vwap):
                verdict = "🚨 CONFIRMED PUT-WRITER TRAP (Bearish BTST)" + ("" if pe_trend_ok else " [EMA Bypassed]")
                btst_pick = f"BUY {fmt_k(top_pe_write['Strk_F'])} PE @ ₹{pe_315_px:.2f} (SL < ₹{min(pe_ema20, pe_vwap):.1f})"
            elif trap_score >= 55 and enforce_ema_vwap and not pe_trend_ok:
                verdict = "⏳ THETA-PINNED TRAP (Wait Break > 20EMA)"
                btst_pick = f"Wait {fmt_k(top_pe_write['Strk_F'])} PE > ₹{max(pe_ema20, pe_vwap):.2f}"
            else:
                verdict = "⚖️ BALANCED / NO CONFIRMED TRAP"
                btst_pick = "Sit Out Overnight"
        else:
            dom_side = "BULL"
            trap_score = bull_score
            reasons = bull_reasons
            wall_col = f"{fmt_k(top_ce_write['Strk_F'])} CE ({int(top_ce_write['OI_Diff_vs_EOD']):+,} OI)"
            buf_col = f"{spot_buffer_to_ce:+.1f} pts"
            trend_badge = f"✅ CE > EMA (₹{ce_ema20}) & VWAP (₹{ce_vwap})" if ce_trend_ok else f"❌ CE < EMA (₹{ce_ema20}) — Theta Risk"
            min_req = 70 if enforce_ema_vwap else 55
            if trap_score >= min_req and (ce_trend_ok or not enforce_ema_vwap):
                verdict = "🚀 CONFIRMED CALL-WRITER TRAP (Bullish BTST)" + ("" if ce_trend_ok else " [EMA Bypassed]")
                btst_pick = f"BUY {fmt_k(top_ce_write['Strk_F'])} CE @ ₹{ce_w_315_px:.2f} (SL < ₹{min(ce_ema20, ce_vwap):.1f})"
            elif trap_score >= 55 and enforce_ema_vwap and not ce_trend_ok:
                verdict = "⏳ THETA-PINNED TRAP (Wait Break > 20EMA)"
                btst_pick = f"Wait {fmt_k(top_ce_write['Strk_F'])} CE > ₹{max(ce_ema20, ce_vwap):.2f}"
            else:
                verdict = "⚖️ BALANCED / NO CONFIRMED TRAP"
                btst_pick = "Sit Out Overnight"

        results.append({
            "Index": idx_sym,
            "Mode": f"⏪ Replay {target_session_dt} 15:15" if is_replay else "📡 Live Feed",
            "Expiry": f"{near_exp} ({dte_days}d)",
            "Spot_315PM": round(live_spot, 2),
            "Crowded_Wall (3-Strike)": wall_col,
            "Spot_Buffer": buf_col,
            "Opt_Trend_20EMA_VWAP": trend_badge,
            "Trap_Score": f"{trap_score}/100",
            "3:15_PM_Verdict": verdict,
            "BTST_Action_Strike": btst_pick,
            "Trap_Logic_Breakdown": " | ".join(reasons)
        })

    return pd.DataFrame(results)

# ==============================================================================
# 3:00 PM – 3:30 PM F&O STOCKS BTST SELLER-TRAP SCANNER (TOP LIQUID STOCKS)
# ==============================================================================
def run_315pm_stock_btst_scanner(fy_model, d_fo_base, d_eq_base, base_dt, top_n=10, replay_date=None, enforce_ema_vwap=True, full_fo_df=None):
    """
    Scans the Top N highest-turnover F&O stocks at 3:15 PM IST (Live or After-Hours Replay)
    comparing prior-day EOD Bhavcopy anchors against Fyers option prices, 20-EMA & VWAP.
    """
    from datetime import datetime
    import pytz

    ist_tz = pytz.timezone("Asia/Kolkata")
    ist_now = datetime.now(ist_tz)
    target_session_dt = replay_date if replay_date else ist_now.strftime("%Y-%m-%d")
    is_replay = bool(replay_date)

    if d_fo_base is None or d_fo_base.empty or "FinInstrmTp" not in d_fo_base.columns:
        return pd.DataFrame()

    # 1. Select Top N most liquid F&O stocks by EOD Option Turnover (STO)
    sto_base = d_fo_base[
        (d_fo_base["FinInstrmTp"].astype(str).str.strip() == "STO") &
        (d_fo_base["OptnTp"].astype(str).str.strip().isin(["CE", "PE"])) &
        (d_fo_base["XpryDt"] > target_session_dt)
    ].copy()
    if sto_base.empty:
        return pd.DataFrame()

    sto_base["Sym"] = sto_base["TckrSymb"].astype(str).str.strip().str.upper()
    sto_base["TtlTrfVal"] = pd.to_numeric(sto_base["TtlTrfVal"], errors="coerce").fillna(0.0)
    top_syms = sto_base.groupby("Sym")["TtlTrfVal"].sum().nlargest(top_n).index.tolist()
    if not top_syms:
        return pd.DataFrame()

    # 2. Fetch Spot Prices (1 batch call in Live mode, or 15:15 IST 5m candle close in Replay mode)
    spot_map = {}
    if not is_replay:
        eq_syms = [f"NSE:{s}-EQ" for s in top_syms]
        q_sp = fy_model.quotes({"symbols": ",".join(eq_syms)})
        if q_sp.get("s") == "ok":
            for item in q_sp.get("d", []):
                sym_clean = str(item.get("n", "")).replace("NSE:", "").replace("-EQ", "").strip()
                v = item.get("v", {})
                spot_map[sym_clean] = {"lp": float(v.get("lp", 0.0)), "atp": float(v.get("atp", 0.0))}
    else:
        for s in top_syms:
            h_sp = fy_model.history({
                "symbol": f"NSE:{s}-EQ", "resolution": "5", "date_format": "1",
                "range_from": target_session_dt, "range_to": target_session_dt, "cont_flag": "1"
            }).get("candles", [])
            c_315 = [c for c in h_sp if datetime.fromtimestamp(c[0], ist_tz).strftime("%H:%M") <= "15:10"]
            if not c_315:
                c_315 = h_sp
            if c_315:
                typ_vwap = sum((float(x[2]) + float(x[3]) + float(x[4])) / 3.0 for x in c_315) / len(c_315)
                spot_map[s] = {"lp": float(c_315[-1][4]), "atp": round(typ_vwap, 2)}

    # Historical Bhavcopy OI lookup when replaying past dates
    hist_bhav_day = pd.DataFrame()
    if is_replay and full_fo_df is not None and not full_fo_df.empty:
        hist_bhav_day = full_fo_df[full_fo_df["TradDt"] == target_session_dt].copy()

    def eval_stk_opt_315(opt_fsym, fallback_ltp, dte_days):
        px_315 = fallback_ltp
        ema20_val, vwap_val = 0.0, 0.0
        trend_ok, fade_flag, absorb_flag = False, False, False
        if not opt_fsym:
            return px_315, ema20_val, vwap_val, trend_ok, fade_flag, absorb_flag
        try:
            h_raw = fy_model.history({
                "symbol": opt_fsym, "resolution": "5", "date_format": "1",
                "range_from": target_session_dt, "range_to": target_session_dt, "cont_flag": "1"
            }).get("candles", [])
            h_sliced = [c for c in h_raw if datetime.fromtimestamp(c[0], ist_tz).strftime("%H:%M") <= "15:10"] if is_replay else h_raw
            if h_sliced:
                closes = pd.Series([float(c[4]) for c in h_sliced])
                highs = pd.Series([float(c[2]) for c in h_sliced])
                lows = pd.Series([float(c[3]) for c in h_sliced])
                vols = pd.Series([max(float(c[5]), 1.0) for c in h_sliced])

                if is_replay:
                    px_315 = float(closes.iloc[-1])

                ema20_series = closes.ewm(span=20, adjust=False).mean()
                ema20_val = round(float(ema20_series.iloc[-1]), 2)
                ema20_prev = float(ema20_series.iloc[-4]) if len(ema20_series) >= 4 else ema20_val
                ema_rising = ema20_val > ema20_prev

                typ_p = (highs + lows + closes) / 3.0
                vwap_val = round(float((typ_p * vols).sum() / vols.sum()), 2)

                if dte_days <= 2:
                    trend_ok = (px_315 > ema20_val) and (px_315 > vwap_val) and ema_rising
                else:
                    trend_ok = (px_315 >= ema20_val * 0.975) and (px_315 >= vwap_val * 0.975)

                if len(h_sliced) >= 4:
                    day_hi, day_lo = float(highs.max()), float(lows.min())
                    fade_flag = (px_315 < day_hi * 0.80) and (float(closes.iloc[-1]) < float(closes.iloc[-3]))
                    absorb_flag = (px_315 > day_lo * 1.08) and (float(closes.iloc[-1]) >= float(closes.iloc[-3]))
        except Exception:
            pass
        return px_315, ema20_val, vwap_val, trend_ok, fade_flag, absorb_flag

    # 3. Build candidate ATM + 2 OTM strikes per stock & fetch live option quotes in 1 batch
    stock_candidates = {}
    batch_opt_syms = []

    for sym in top_syms:
        sp_info = spot_map.get(sym, {})
        live_spot = sp_info.get("lp", 0.0)
        if live_spot <= 0:
            continue

        sub_s = sto_base[sto_base["Sym"] == sym].copy()
        valid_exps = sorted([e for e in sub_s["XpryDt"].unique() if e > target_session_dt])
        if not valid_exps:
            continue
        near_exp = valid_exps[0]
        dte_days = int((pd.to_datetime(near_exp) - pd.to_datetime(target_session_dt)).days)

        sub_s = sub_s[sub_s["XpryDt"] == near_exp].copy()
        sub_s["Strk_F"] = pd.to_numeric(sub_s["StrkPric"], errors="coerce").round(2)
        sub_s["EOD_Close"] = pd.to_numeric(sub_s["ClsPric"], errors="coerce").fillna(0.0)
        sub_s["EOD_OI"] = pd.to_numeric(sub_s["OpnIntrst"], errors="coerce").fillna(0.0)
        sub_s["EOD_OIChg"] = pd.to_numeric(sub_s["ChngInOpnIntrst"], errors="coerce").fillna(0.0)

        all_k = sorted(sub_s["Strk_F"].unique())
        if not all_k:
            continue
        atm_k = min(all_k, key=lambda k: abs(k - live_spot))
        ce_3k = [k for k in all_k if k >= atm_k][:3]
        pe_3k = [k for k in all_k if k <= atm_k][-3:]

        ce_sub = sub_s[(sub_s["OptnTp"] == "CE") & (sub_s["Strk_F"].isin(ce_3k))].copy()
        pe_sub = sub_s[(sub_s["OptnTp"] == "PE") & (sub_s["Strk_F"].isin(pe_3k))].copy()
        if ce_sub.empty or pe_sub.empty:
            continue

        # Identify most crowded EOD/live writer walls in the 3-strike ATM/OTM zone
        top_ce_r = ce_sub.sort_values(["EOD_OIChg", "TtlTrfVal"], ascending=False).iloc[0]
        top_pe_r = pe_sub.sort_values(["EOD_OIChg", "TtlTrfVal"], ascending=False).iloc[0]

        all_exps_s = sorted(d_fo_base[d_fo_base["TckrSymb"].astype(str).str.strip() == sym]["XpryDt"].unique())
        ce_fsym = format_fyers_option_symbol(sym, near_exp, top_ce_r["Strk_F"], "CE", all_exps_s)
        pe_fsym = format_fyers_option_symbol(sym, near_exp, top_pe_r["Strk_F"], "PE", all_exps_s)

        lot_sz = 500
        for lcol in ["NewBrdLotQty", "BrdLotQty", "MinLotQty"]:
            if lcol in top_ce_r and pd.notna(top_ce_r[lcol]) and int(top_ce_r[lcol]) > 0:
                lot_sz = int(top_ce_r[lcol])
                break

        stock_candidates[sym] = {
            "expiry": near_exp, "dte": dte_days, "live_spot": live_spot, "spot_vwap": sp_info.get("atp", 0.0),
            "ce_row": top_ce_r, "pe_row": top_pe_r, "ce_fsym": ce_fsym, "pe_fsym": pe_fsym, "lot_size": lot_sz
        }
        batch_opt_syms.extend([ce_fsym, pe_fsym])

    if not stock_candidates:
        return pd.DataFrame()

    # Batch fetch live option quotes (LTP & Live OI)
    opt_live_quotes = {}
    if batch_opt_syms:
        q_opt = fy_model.quotes({"symbols": ",".join(list(dict.fromkeys(batch_opt_syms)))})
        if q_opt.get("s") == "ok":
            for item in q_opt.get("d", []):
                v = item.get("v", {})
                opt_live_quotes[item.get("n")] = {"lp": float(v.get("lp", 0.0)), "oi": float(v.get("oi", 0.0))}

    # 4. Evaluate each stock symmetrically for Put-Writer Traps (Bearish) & Call-Writer Traps (Bullish)
    results = []
    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)

    for sym, info in stock_candidates.items():
        live_spot = info["live_spot"]
        spot_vwap = info["spot_vwap"]
        near_exp = info["expiry"]
        dte_days = info["dte"]
        ce_r, pe_r = info["ce_row"], info["pe_row"]
        ce_fsym, pe_fsym = info["ce_fsym"], info["pe_fsym"]

        # Resolve OI change vs Base EOD (uses historical Bhavcopy if replaying past date)
        ce_oi_diff = float(ce_r["EOD_OIChg"])
        pe_oi_diff = float(pe_r["EOD_OIChg"])
        if is_replay and not hist_bhav_day.empty:
            h_sub = hist_bhav_day[(hist_bhav_day["TckrSymb"].astype(str).str.strip() == sym) & (hist_bhav_day["XpryDt"] == near_exp)].copy()
            if not h_sub.empty:
                h_sub["Strk_F"] = pd.to_numeric(h_sub["StrkPric"], errors="coerce").round(2)
                h_ce = h_sub[(h_sub["OptnTp"] == "CE") & (h_sub["Strk_F"] == ce_r["Strk_F"])]
                h_pe = h_sub[(h_sub["OptnTp"] == "PE") & (h_sub["Strk_F"] == pe_r["Strk_F"])]
                if not h_ce.empty:
                    ce_oi_diff = float(h_ce.iloc[0]["OpnIntrst"]) - float(ce_r["EOD_OI"])
                if not h_pe.empty:
                    pe_oi_diff = float(h_pe.iloc[0]["OpnIntrst"]) - float(pe_r["EOD_OI"])
        elif not is_replay:
            live_ce_oi = opt_live_quotes.get(ce_fsym, {}).get("oi", 0.0)
            live_pe_oi = opt_live_quotes.get(pe_fsym, {}).get("oi", 0.0)
            if live_ce_oi > 0:
                ce_oi_diff = live_ce_oi - float(ce_r["EOD_OI"])
            if live_pe_oi > 0:
                pe_oi_diff = live_pe_oi - float(pe_r["EOD_OI"])

        ce_fb = opt_live_quotes.get(ce_fsym, {}).get("lp", float(ce_r["EOD_Close"]))
        pe_fb = opt_live_quotes.get(pe_fsym, {}).get("lp", float(pe_r["EOD_Close"]))

        ce_px, ce_ema, ce_vwap, ce_trend_ok, ce_fade, ce_absorb = eval_stk_opt_315(ce_fsym, ce_fb, dte_days)
        pe_px, pe_ema, pe_vwap, pe_trend_ok, pe_fade, pe_absorb = eval_stk_opt_315(pe_fsym, pe_fb, dte_days)

        buf_pe_pct = round(((live_spot - float(pe_r["Strk_F"])) / live_spot) * 100.0, 2)
        buf_ce_pct = round(((float(ce_r["Strk_F"]) - live_spot) / live_spot) * 100.0, 2)

        # Bearish Score (Put-Writer Trap)
        bear_score, bear_reasons = 0, []
        if live_spot < float(ce_r["Strk_F"]):
            bear_score += 20
            bear_reasons.append(f"Spot < {fmt_k(ce_r['Strk_F'])} CE")
        if pe_oi_diff > 0 and buf_pe_pct <= 1.5:
            bear_score += 25
            bear_reasons.append(f"Crowded {fmt_k(pe_r['Strk_F'])} PE ({int(pe_oi_diff):+,} OI, {buf_pe_pct:+.1f}%)")
        if pe_trend_ok:
            bear_score += 25
            bear_reasons.append(f"PE > EMA (₹{pe_ema}) & VWAP (₹{pe_vwap})")
        if ce_fade or pe_absorb:
            bear_score += 15
            bear_reasons.append("3PM Bearish Flow")
        if spot_vwap > 0 and live_spot < spot_vwap:
            bear_score += 15
            bear_reasons.append("Spot < VWAP")

        # Bullish Score (Call-Writer Trap)
        bull_score, bull_reasons = 0, []
        if live_spot > float(pe_r["Strk_F"]):
            bull_score += 20
            bull_reasons.append(f"Spot > {fmt_k(pe_r['Strk_F'])} PE")
        if ce_oi_diff > 0 and buf_ce_pct <= 1.5:
            bull_score += 25
            bull_reasons.append(f"Crowded {fmt_k(ce_r['Strk_F'])} CE ({int(ce_oi_diff):+,} OI, {buf_ce_pct:+.1f}%)")
        if ce_trend_ok:
            bull_score += 25
            bull_reasons.append(f"CE > EMA (₹{ce_ema}) & VWAP (₹{ce_vwap})")
        if pe_fade or ce_absorb:
            bull_score += 15
            bull_reasons.append("3PM Bullish Flow")
        if spot_vwap > 0 and live_spot > spot_vwap:
            bull_score += 15
            bull_reasons.append("Spot > VWAP")

        if bear_score >= bull_score:
            trap_score, reasons = bear_score, bear_reasons
            wall_col = f"{fmt_k(pe_r['Strk_F'])} PE ({int(pe_oi_diff):+,} OI)"
            buf_col = f"{buf_pe_pct:+.2f}%"
            trend_badge = f"✅ PE > EMA (₹{pe_ema}) & VWAP (₹{pe_vwap})" if pe_trend_ok else f"❌ PE < EMA (₹{pe_ema}) — Theta Risk"
            min_req = 70 if enforce_ema_vwap else 55
            if trap_score >= min_req and (pe_trend_ok or not enforce_ema_vwap):
                verdict = "🚨 CONFIRMED PUT-WRITER TRAP (Bearish BTST)" + ("" if pe_trend_ok else " [EMA Bypassed]")
                btst_pick = f"BUY {fmt_k(pe_r['Strk_F'])} PE @ ₹{pe_px:.2f} (SL < ₹{min(pe_ema, pe_vwap):.1f})"
            elif trap_score >= 55 and enforce_ema_vwap and not pe_trend_ok:
                verdict = "⏳ THETA-PINNED TRAP (Wait Break > 20EMA)"
                btst_pick = f"Wait {fmt_k(pe_r['Strk_F'])} PE > ₹{max(pe_ema, pe_vwap):.2f}"
            else:
                verdict = "⚖️ BALANCED / NO CONFIRMED TRAP"
                btst_pick = "Sit Out Overnight"
        else:
            trap_score, reasons = bull_score, bull_reasons
            wall_col = f"{fmt_k(ce_r['Strk_F'])} CE ({int(ce_oi_diff):+,} OI)"
            buf_col = f"{buf_ce_pct:+.2f}%"
            trend_badge = f"✅ CE > EMA (₹{ce_ema}) & VWAP (₹{ce_vwap})" if ce_trend_ok else f"❌ CE < EMA (₹{ce_ema}) — Theta Risk"
            min_req = 70 if enforce_ema_vwap else 55
            if trap_score >= min_req and (ce_trend_ok or not enforce_ema_vwap):
                verdict = "🚀 CONFIRMED CALL-WRITER TRAP (Bullish BTST)" + ("" if ce_trend_ok else " [EMA Bypassed]")
                btst_pick = f"BUY {fmt_k(ce_r['Strk_F'])} CE @ ₹{ce_px:.2f} (SL < ₹{min(ce_ema, ce_vwap):.1f})"
            elif trap_score >= 55 and enforce_ema_vwap and not ce_trend_ok:
                verdict = "⏳ THETA-PINNED TRAP (Wait Break > 20EMA)"
                btst_pick = f"Wait {fmt_k(ce_r['Strk_F'])} CE > ₹{max(ce_ema, ce_vwap):.2f}"
            else:
                verdict = "⚖️ BALANCED / NO CONFIRMED TRAP"
                btst_pick = "Sit Out Overnight"

        results.append({
            "Stock": sym,
            "Expiry": f"{near_exp} ({dte_days}d)",
            "Spot_315PM": round(live_spot, 2),
            "Crowded_Wall (3-Strike)": wall_col,
            "Spot_Buffer%": buf_col,
            "Opt_Trend_20EMA_VWAP": trend_badge,
            "Trap_Score": f"{trap_score}/100",
            "3:15_PM_Verdict": verdict,
            "BTST_Action_Strike": btst_pick,
            "Trap_Logic_Breakdown": " | ".join(reasons) if reasons else "No late-day seller squeeze",
            "_score": trap_score
        })

    out = pd.DataFrame(results)
    if not out.empty:
        out = out.sort_values(by="_score", ascending=False).drop(columns=["_score"]).reset_index(drop=True)
    return out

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

        action, strike_pick, prev_prem_pick, prem_pick, score, reason = "-", "-", 0.0, 0.0, 0, "-"
        ce_unwind_any = (ce["OI_ACTION"].isin(["Windup", "Massive Windup"])).any()
        pe_unwind_any = (pe["OI_ACTION"].isin(["Windup", "Massive Windup"])).any()

        if chg1 >= 1.8 and (fut_oi_1d >= 2.0 or ce_unwind_any):
            ce_cand = ce[ce["STRIKE"] <= spot * 1.02].sort_values("STRIKE", ascending=False)
            pick = ce_cand.iloc[0] if not ce_cand.empty else ce.iloc[(ce["STRIKE"] - spot).abs().argsort()[:1]].iloc[0]
            strike_pick = f"{fmt_k(pick['STRIKE'])} CE"
            prev_prem_pick = round(float(pick.get("PrvsClsgPric", 0.0)), 2)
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
            prev_prem_pick = round(float(pick.get("PrvsClsgPric", 0.0)), 2)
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
            "ACTION": action, "STRIKE": strike_pick, "PREV_PREM": prev_prem_pick, "PREM": prem_pick,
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
def build_drilldown_verdict(sr, st_df_all, step_override=None, window_steps=5):
    """Generates Section 1 (Automated EOD Verdict) for any selected Index or Stock around its EOD Close."""
    sym = str(sr["SYMBOL"]).strip()
    spot_close = float(sr["CLOSE"])
    pcr = float(sr["PCR"])
    max_pain = float(sr["MAX_PAIN"])
    net_ce_chg = float(sr["NET_CE_CHG"])
    net_pe_chg = float(sr["NET_PE_CHG"])
    call_wall_k = int(float(str(sr["CALL_WALL"]).split()[0]))
    put_floor_k = int(float(str(sr["PUT_FLOOR"]).split()[0]))
    inst_bias_raw = str(sr["INST_BIAS"])

    strikes_sorted = sorted(st_df_all["STRIKE"].unique())
    if step_override:
        step = step_override
    elif len(strikes_sorted) >= 2:
        diffs = np.diff(strikes_sorted)
        positive_diffs = diffs[diffs > 0]
        step = float(np.median(positive_diffs)) if len(positive_diffs) > 0 else 100.0
    else:
        step = 50.0 if sym in ("NIFTY", "FINNIFTY") else 100.0

    atm_strike = round(spot_close / step) * step
    min_k = atm_strike - (window_steps * step)
    max_k = atm_strike + (window_steps * step)

    focus_df = st_df_all[(st_df_all["STRIKE"] >= min_k) & (st_df_all["STRIKE"] <= max_k)].copy()
    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)

    if "BEARISH" in inst_bias_raw or (pcr <= 0.90 and net_ce_chg > 0):
        bias = "BEARISH"
    elif "BULLISH" in inst_bias_raw or (pcr >= 1.15 and net_pe_chg > 0):
        bias = "BULLISH"
    else:
        bias = "NEUTRAL / RANGE-BOUND"

    bullets = []

    if bias == "BEARISH":
        itm_ce = focus_df[
            (focus_df["OPTION_TYP"] == "CE") &
            (focus_df["STRIKE"] <= atm_strike + step) &
            (focus_df["OI_ACTION"].isin(["Addition", "Massive Addition"]))
        ].sort_values("STRIKE")
        if not itm_ce.empty:
            s_lo, s_hi = fmt_k(itm_ce["STRIKE"].min()), fmt_k(itm_ce["STRIKE"].max())
            details = ", ".join([f"`{fmt_k(r['STRIKE'])} CE ({r['OI_CHG_%']:+.2f}%)`" for _, r in itm_ce.head(5).iterrows()])
            bullets.append(
                f"**Aggressive ITM & ATM Call Writing (`{s_lo} CE` – `{s_hi} CE`):** Even with Spot at `{spot_close:,.2f}`, "
                f"institutions wrote Calls at {details}. Writing ITM calls below spot signals institutional conviction for a breakdown below `{s_lo}`."
            )
            supply_zone = (s_lo, s_hi)
        else:
            supply_zone = (fmt_k(atm_strike), fmt_k(atm_strike + step))
    elif bias == "BULLISH":
        itm_pe = focus_df[
            (focus_df["OPTION_TYP"] == "PE") &
            (focus_df["STRIKE"] >= atm_strike - step) &
            (focus_df["OI_ACTION"].isin(["Addition", "Massive Addition"]))
        ].sort_values("STRIKE")
        if not itm_pe.empty:
            s_lo, s_hi = fmt_k(itm_pe["STRIKE"].min()), fmt_k(itm_pe["STRIKE"].max())
            details = ", ".join([f"`{fmt_k(r['STRIKE'])} PE ({r['OI_CHG_%']:+.2f}%)`" for _, r in itm_pe.head(5).iterrows()])
            bullets.append(
                f"**Aggressive ITM & ATM Put Writing (`{s_lo} PE` – `{s_hi} PE`):** With Spot at `{spot_close:,.2f}`, "
                f"institutions wrote Puts at {details}. Writing ITM puts above spot signals conviction for a rally above `{s_hi}`."
            )
            supply_zone = (s_lo, s_hi)
        else:
            supply_zone = (fmt_k(atm_strike - step), fmt_k(atm_strike))
    else:
        supply_zone = (fmt_k(atm_strike - step), fmt_k(atm_strike + step))

    windup_side = "PE" if bias == "BEARISH" else "CE"
    windups = focus_df[
        (focus_df["OPTION_TYP"] == windup_side) &
        (focus_df["OI_ACTION"].isin(["Windup", "Massive Windup"]))
    ].sort_values("OI_CHG_%")
    windup_txt = ""
    if not windups.empty:
        w_items = ", ".join([f"`{fmt_k(r['STRIKE'])} {windup_side} ({r['OI_CHG_%']:+.2f}%)`" for _, r in windups.head(2).iterrows()])
        windup_txt = f" — highlighted by {windup_side} windups at {w_items}"

    bullets.append(
        f"**Net OI Divergence (`{net_ce_chg:+,.0f}` CE vs. `{net_pe_chg:+,.0f}` PE):** "
        f"Across the chain, PCR stands at `{pcr}` (**{bias}**){windup_txt}."
    )

    mp_diff = spot_close - max_pain
    mp_dir = "Downward" if mp_diff > 0 else ("Upward" if mp_diff < 0 else "Pinned")
    bullets.append(
        f"**{abs(mp_diff):,.0f}-Point {mp_dir} Max Pain Pull:** With Spot at `{spot_close:,.2f}` and **Max Pain at `{fmt_k(max_pain)}`**, "
        f"option sellers positioned for a ~{abs(mp_diff):,.0f}-point move toward `{fmt_k(max_pain)}`."
    )

    if bias == "BEARISH" and put_floor_k > spot_close and net_pe_chg < 0:
        bullets.append(
            f"**Note on `{put_floor_k} PE` Label:** Although the dashboard card lists `{put_floor_k} PE` as the highest cumulative Put OI strike, "
            f"its deep ITM status (`Spot: {spot_close:,.2f}`) combined with net Put unwinding (`{net_pe_chg:+,.0f}`) means Put writers are retreating rather than defending upside levels."
        )
    elif bias == "BULLISH" and call_wall_k < spot_close and net_ce_chg < 0:
        bullets.append(
            f"**Note on `{call_wall_k} CE` Label:** Although the dashboard card lists `{call_wall_k} CE` as the highest cumulative Call OI strike, "
            f"its deep ITM status (`Spot: {spot_close:,.2f}`) combined with net Call unwinding (`{net_ce_chg:+,.0f}`) means Call writers are covering rather than capping upside."
        )

    return {
        "sym": sym,
        "spot_close": spot_close,
        "bias": bias,
        "pcr": pcr,
        "net_ce_chg": net_ce_chg,
        "net_pe_chg": net_pe_chg,
        "max_pain": fmt_k(max_pain),
        "call_wall": call_wall_k,
        "put_floor": put_floor_k,
        "supply_zone": supply_zone,
        "bullets": bullets
    }

def build_verdict_comparison_table(verdict, next_ohlc, next_dt_label):
    """Generates Section 2 (Verdict Comparison Table) against Next-Day Open, High, Low, Close."""
    o = float(next_ohlc.get("open", 0))
    h = float(next_ohlc.get("high", 0))
    l = float(next_ohlc.get("low", 0))
    c = float(next_ohlc.get("close", 0))
    prev_c = float(verdict["spot_close"])
    mp = float(verdict["max_pain"])
    cw = float(verdict["call_wall"])
    pf = float(verdict["put_floor"])
    sz_lo, sz_hi = verdict["supply_zone"]

    rows = list()

    if verdict["bias"] == "BEARISH":
        implied = "Rallies will be sold into; net downside bias."
        drop_from_hi = h - c
        reality = f"Opened at {o:,.2f}, spiked to {h:,.2f}, reversed {drop_from_hi:,.2f} pts from high to close at {c:,.2f} ({c - prev_c:+.2f} vs prev close)."
        align = "Confirmed" if c < prev_c else "Invalidated (Short Squeeze)"
    elif verdict["bias"] == "BULLISH":
        implied = "Dips will be bought into; net upside bias."
        rally_from_lo = c - l
        reality = f"Opened at {o:,.2f}, dipped to {l:,.2f}, rallied {rally_from_lo:,.2f} pts from low to close at {c:,.2f} ({c - prev_c:+.2f} vs prev close)."
        align = "Confirmed" if c > prev_c else "Invalidated (Long Unwinding)"
    else:
        implied = "Two-sided consolidation within option walls."
        reality = f"Traded in range {l:,.2f} – {h:,.2f}, settling at {c:,.2f}."
        align = "Confirmed"

    rows.append({
        "Scanner Metric / Signal": f"Institutional Bias: {verdict['bias']} (PCR: {verdict['pcr']}) & {verdict['net_ce_chg']:+,.0f} Net CE",
        "Implied Verdict": implied,
        f"Market Reality ({next_dt_label})": reality,
        "Alignment": align
    })

    if verdict["bias"] == "BEARISH":
        imp_z = f"{sz_lo}–{sz_hi} acts as a supply zone once initial morning liquidity fades."
        if o >= sz_lo and c <= sz_hi:
            real_z = f"Morning buyers briefly trapped {sz_lo}–{sz_hi} CE writers up to {h:,.2f}, then faded back inside the zone to {c:,.2f}."
            al_z = "Confirmed (after morning bull trap)"
        elif c < sz_lo:
            real_z = f"Rejected below {sz_hi} and closed beneath {sz_lo} at {c:,.2f}."
            al_z = "Confirmed"
        else:
            real_z = f"Sustained above {sz_hi} and closed at {c:,.2f}."
            al_z = "Breached"
        rows.append({
            "Scanner Metric / Signal": f"ITM/ATM Call Writing ({sz_lo} – {sz_hi} CE)",
            "Implied Verdict": imp_z,
            f"Market Reality ({next_dt_label})": real_z,
            "Alignment": al_z
        })
    elif verdict["bias"] == "BULLISH":
        imp_z = f"{sz_lo}–{sz_hi} acts as a demand zone on morning dips."
        if o <= sz_hi and c > sz_hi:
            real_z = f"Morning dip trapped {sz_lo}–{sz_hi} PE writers down to {l:,.2f}, then rallied above {sz_hi} to {c:,.2f}."
            al_z = "Confirmed (after morning bear trap)"
        elif c > sz_hi:
            real_z = f"Held above {sz_lo} and closed above {sz_hi} at {c:,.2f}."
            al_z = "Confirmed"
        else:
            real_z = f"Broke below {sz_lo} and closed at {c:,.2f}."
            al_z = "Breached"
        rows.append({
            "Scanner Metric / Signal": f"ITM/ATM Put Writing ({sz_lo} – {sz_hi} PE)",
            "Implied Verdict": imp_z,
            f"Market Reality ({next_dt_label})": real_z,
            "Alignment": al_z
        })

    dist_pct = abs(c - mp) / mp * 100.0 if mp > 0 else 99.0
    if verdict["bias"] == "BEARISH":
        mp_real = f"Intraday selling bottomed at {l:,.2f} before settling at {c:,.2f} — within {dist_pct:.2f}% of {int(mp)}."
    else:
        mp_real = f"Intraday rally reached {h:,.2f} before settling at {c:,.2f} — within {dist_pct:.2f}% of {int(mp)}."

    rows.append({
        "Scanner Metric / Signal": f"Max Pain Strike: {int(mp)}",
        "Implied Verdict": f"Gravitational pull from {prev_c:,.2f} toward {int(mp)}.",
        f"Market Reality ({next_dt_label})": mp_real,
        "Alignment": "Exact Hit" if dist_pct <= 0.25 else ("Directional Pull" if abs(c - mp) < abs(prev_c - mp) else "Missed")
    })

    if verdict["bias"] == "BEARISH":
        rows.append({
            "Scanner Metric / Signal": f"Strongest Call Wall: {int(cw)} CE",
            "Implied Verdict": "Hard upper ceiling capping any breakout attempt.",
            f"Market Reality ({next_dt_label})": f"Index peaked at {h:,.2f} — {cw - h:,.2f} points below {int(cw)}." if h < cw else f"Breached {int(cw)} (High: {h:,.2f}).",
            "Alignment": "Held Easily" if h < cw else "Breached"
        })
    else:
        rows.append({
            "Scanner Metric / Signal": f"Strongest Put Floor: {int(pf)} PE",
            "Implied Verdict": "Hard lower floor cushioning any selloff.",
            f"Market Reality ({next_dt_label})": f"Index bottomed at {l:,.2f} — {l - pf:,.2f} points above {int(pf)}." if l > pf else f"Breached {int(pf)} (Low: {l:,.2f}).",
            "Alignment": "Held Easily" if l > pf else "Breached"
        })

    return pd.DataFrame(rows)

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
    if key_prefix.startswith("index1"):
        with t3.expander("🌐 Multi-Index EOD Verdict Summary (NIFTY | BANKNIFTY | SENSEX)", expanded=True):
            target_indices = ["NIFTY", "BANKNIFTY", "SENSEX"]
            m_cols = st.columns(3)
            for idx_pos, idx_name in enumerate(target_indices):
                with m_cols[idx_pos]:
                    sub_sr = fut_df[fut_df["SYMBOL"] == idx_name]
                    sub_opt = opt_df[opt_df["SYMBOL"] == idx_name].copy()
                    if not sub_sr.empty and not sub_opt.empty:
                        v_m = build_drilldown_verdict(sub_sr.iloc[0], sub_opt)
                        bias_icon = "🔴" if v_m["bias"] == "BEARISH" else ("🟢" if v_m["bias"] == "BULLISH" else "🟡")
                        st.markdown(f"#### {bias_icon} {idx_name} — `{v_m['bias']}`")
                        st.caption(
                            f"Spot: **{v_m['spot_close']:,.2f}** | PCR: **{v_m['pcr']}** | "
                            f"Max Pain: **{v_m['max_pain']}** | Wall: **{v_m['call_wall']} CE**"
                        )
                        for b_line in v_m["bullets"]:
                            st.markdown(f"* {b_line}")
                    else:
                        st.info(f"{idx_name} data not present in selected Bhavcopy.")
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
    # ==========================================================================
    # AUTOMATED EOD VERDICT & NEXT-DAY MARKET COMPARISON (FOR SELECTED SYMBOL)
    # ==========================================================================
    t3.divider()
    st_full_sym = opt_df[opt_df["SYMBOL"] == sel].copy()
    cur_trade_dt = str(st_full_sym["TradDt"].iloc[0]) if not st_full_sym.empty else ""
    verdict_obj = build_drilldown_verdict(sr, st_full_sym)

    t3.markdown(f"### 🧠 1. What the {cur_trade_dt} EOD Data Reveals — {sel}")
    for b_txt in verdict_obj["bullets"]:
        t3.markdown(f"* {b_txt}")

    t3.divider()
    t3.markdown(f"### ⚖️ 2. Verdict Comparison: {sel} Scanner Signals vs. Next-Day Market Move")

    next_ohlc_auto = None
    next_dt_lbl = "Next Session"
    if "fo_df" in globals() and not fo_df.empty and cur_trade_dt:
        future_dts = sorted([d for d in fo_df["TradDt"].unique() if str(d) > cur_trade_dt])
        if future_dts:
            nxt_d = future_dts[0]
            nxt_fut = fo_df[
                (fo_df["TradDt"] == nxt_d) &
                (fo_df["TckrSymb"].astype(str).str.strip() == sel) &
                (fo_df["FinInstrmTp"].isin(["IDF", "STF"]))
            ].sort_values("XpryDt")
            if not nxt_fut.empty:
                nf_row = nxt_fut.iloc[0]
                next_ohlc_auto = {
                    "open": float(nf_row["OpnPric"]),
                    "high": float(nf_row["HghPric"]),
                    "low": float(nf_row["LwPric"]),
                    "close": float(nf_row["ClsPric"])
                }
                next_dt_lbl = f"{nxt_d} Bhavcopy"

    if next_ohlc_auto is None:
        c_fy1, c_fy2 = t3.columns(2)
        use_fyers_cmp = c_fy1.button(f"📡 Fetch Live/Today OHLC from Fyers ({sel})", key=f"{key_prefix}_fy_cmp_{sel}")
        if use_fyers_cmp:
            cid_c = st.session_state.get("fyers_client_id", "")
            tok_c = st.session_state.get("fyers_access_token", "")
            if cid_c and tok_c:
                try:
                    from fyers_apiv3 import fyersModel
                    fy_c = fyersModel.FyersModel(client_id=cid_c.strip(), is_async=False, token=tok_c.strip(), log_path="")
                    q_sym_c = INDEX_SPOT_FYERS.get(sel, f"NSE:{sel}-INDEX") if key_prefix.startswith("index1") else f"NSE:{sel}-EQ"
                    q_resp_c = fy_c.quotes({"symbols": q_sym_c})
                    if q_resp_c.get("s") == "ok" and q_resp_c.get("d"):
                        v_c = q_resp_c["d"][0].get("v", {})
                        if float(v_c.get("lp", 0)) > 0:
                            next_ohlc_auto = {
                                "open": float(v_c.get("open_price", 0)),
                                "high": float(v_c.get("high_price", 0)),
                                "low": float(v_c.get("low_price", 0)),
                                "close": float(v_c.get("lp", 0))
                            }
                            next_dt_lbl = "Live / Today Fyers"
                except Exception as ex_c:
                    t3.warning(f"Fyers OHLC Fetch Note: {ex_c}")
            else:
                t3.warning("⚠️ Enter Fyers credentials in the sidebar first.")

    with t3.expander("✏️ Manual / Custom Next-Day OHLC Override", expanded=(next_ohlc_auto is None)):
        oc1, oc2, oc3, oc4 = st.columns(4)
        m_o = oc1.number_input("Open", value=float(next_ohlc_auto["open"]) if next_ohlc_auto else 0.0, step=10.0, key=f"{key_prefix}_cmp_o_{sel}")
        m_h = oc2.number_input("High", value=float(next_ohlc_auto["high"]) if next_ohlc_auto else 0.0, step=10.0, key=f"{key_prefix}_cmp_h_{sel}")
        m_l = oc3.number_input("Low", value=float(next_ohlc_auto["low"]) if next_ohlc_auto else 0.0, step=10.0, key=f"{key_prefix}_cmp_l_{sel}")
        m_c = oc4.number_input("Close", value=float(next_ohlc_auto["close"]) if next_ohlc_auto else 0.0, step=10.0, key=f"{key_prefix}_cmp_c_{sel}")
        if m_o > 0 and m_h > 0 and m_l > 0 and m_c > 0:
            next_ohlc_auto = {"open": m_o, "high": m_h, "low": m_l, "close": m_c}
            if next_dt_lbl == "Next Session":
                next_dt_lbl = "Manual / Today OHLC"

    if next_ohlc_auto and next_ohlc_auto["close"] > 0:
        cmp_df = build_verdict_comparison_table(verdict_obj, next_ohlc_auto, next_dt_lbl)
        t3.table(cmp_df)
    else:
        t3.info("Upload the next day's Bhavcopy (to auto-compare historical dates) or click Fetch Live/Today OHLC from Fyers / enter today's OHLC above.")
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
            ["📊 Stocks", "🏛️ Indices (NIFTY / BANKNIFTY / FINNIFTY / MIDCPNIFTY)"],
            horizontal=True
        )
        # SEGMENT 1: INDICES SCANNER
        if segment.startswith("🏛️ Indices"):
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

                    idx_open_key = f"idx_open_map_{dt}"
                    if idx_open_key not in st.session_state:
                        st.session_state[idx_open_key] = {}

                    io_c1, io_c2 = st.columns([1.6, 2.4])
                    if io_c1.button("📡 Auto-Fetch Today's 9:15 Open from Fyers (Indices)", key=f"btn_fetch_idx_open_{dt}"):
                        cid_io = st.session_state.get("fyers_client_id", "")
                        tok_io = st.session_state.get("fyers_access_token", "")
                        if not cid_io or not tok_io:
                            st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
                        else:
                            try:
                                from fyers_apiv3 import fyersModel
                                fy_io = fyersModel.FyersModel(client_id=cid_io.strip(), is_async=False, token=tok_io.strip(), log_path="")
                                q_map_io = {s: INDEX_SPOT_FYERS.get(s, f"NSE:{s}-INDEX") for s in piv_base["TckrSymb"]}
                                resp_io = fy_io.quotes({"symbols": ",".join(q_map_io.values())})
                                if resp_io.get("s") == "ok":
                                    rev_io = {v: k for k, v in q_map_io.items()}
                                    fetched_io = {}
                                    for item in resp_io.get("d", []):
                                        sym_k = rev_io.get(item.get("n"))
                                        v_d = item.get("v", {})
                                        op_val = float(v_d.get("open_price", 0.0) or v_d.get("lp", 0.0))
                                        if sym_k and op_val > 0:
                                            fetched_io[sym_k] = round(op_val, 2)
                                    st.session_state[idx_open_key].update(fetched_io)
                                    st.success(f"✅ Fetched 9:15 Open for {len(fetched_io)} indices!")
                                else:
                                    st.error(f"Fyers Quotes Error: {resp_io}")
                            except Exception as ex_io:
                                st.error(f"Fyers 9:15 Open Fetch Error: {ex_io}")

                    saved_idx_opens = st.session_state.get(idx_open_key, {})
                    open_input_df = pd.DataFrame({
                        "Index": piv_base["TckrSymb"],
                        "Prev_Close": piv_base["ClsPric"].round(2),
                        "Today_Open_915": [float(saved_idx_opens.get(s, 0.0)) for s in piv_base["TckrSymb"]],
                        "EOD_Inst_Bias": [inst_meta[s][0] for s in piv_base["TckrSymb"]],
                        "Nearest_Inst_Wall": [inst_meta[s][1] for s in piv_base["TckrSymb"]],
                        "Pivot": piv_base["Piv"],
                        "CE_R1": piv_base["CE_R1"], "CE_R2": piv_base["CE_R2"],
                        "PE_S1": piv_base["PE_S1"], "PE_S2": piv_base["PE_S2"]
                    })

                    edited_open = st.data_editor(
                        open_input_df,
                        disabled=["Index", "Prev_Close", "EOD_Inst_Bias", "Nearest_Inst_Wall", "Pivot", "CE_R1", "CE_R2", "PE_S1", "PE_S2"],
                        use_container_width=True, hide_index=True,
                        key=f"morning_open_editor_{dt}_{hash(tuple(sorted(saved_idx_opens.items())))}"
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

                        if sel_idx in ("NIFTY", "BANKNIFTY", "SENSEX") and not sub_chain.empty:
                            st.session_state[f"saved_strikes_{dt}_{sel_idx}"] = sorted(sub_chain["Strk_Int"].unique().tolist())



                    # ==========================================================
                    # TRADINGVIEW 2-CHART LAYOUT + AUTO-SYNCED WATCHLIST & PINE EXPORT
                    # ==========================================================
                    st.divider()
                    st.subheader("📺 TradingView 2-Chart Multi-Index Export (NIFTY • BANKNIFTY • SENSEX)")
                    st.caption("Automatically syncs with strikes selected above (defaults to 2 closest ATM strikes per index).")

                    tv_target_indices = [i for i in ["NIFTY", "BANKNIFTY", "SENSEX"] if i in near_idx["TckrSymb"].values]
                    tv_cols = st.columns(max(len(tv_target_indices), 1))
                    tv_selections = {}

                    for col_ui, idx_name in zip(tv_cols, tv_target_indices):
                        idx_sub = active_fo[
                            (active_fo["FinInstrmTp"] == "IDO") &
                            (active_fo["TckrSymb"].astype(str).str.strip() == idx_name) &
                            (active_fo["OptnTp"].isin(["CE", "PE"]))
                        ].copy()
                        if not idx_sub.empty:
                            n_exp = idx_sub["XpryDt"].min()
                            idx_sub = idx_sub[idx_sub["XpryDt"] == n_exp].copy()
                            avail_k = sorted([int(x) if float(x).is_integer() else round(float(x), 2) for x in idx_sub["StrkPric"].unique()])
                            sp_v = float(near_idx.loc[near_idx["TckrSymb"] == idx_name, "ClsPric"].iloc[0])

                            # Use strikes picked in the top inspector if available; otherwise auto-pick 2 closest ATM strikes
                            saved_k = st.session_state.get(f"saved_strikes_{dt}_{idx_name}", [])
                            valid_saved = [k for k in saved_k if k in avail_k]
                            auto_def = valid_saved if valid_saved else sorted(sorted(avail_k, key=lambda s: abs(float(s) - sp_v))[:3])

                            tv_selections[idx_name] = col_ui.multiselect(
                                f"{idx_name} Strikes ({n_exp})",
                                options=avail_k,
                                default=auto_def,
                                key=f"tv_auto_{idx_name}_{dt}_{hash(tuple(auto_def))}"
                            )

                    tv_wl_txt, fy_wl_csv, tv_pine_str = build_tv_multi_index_export(active_fo, near_idx, tv_selections)
                    if tv_pine_str:
                        st.markdown("**📋 Copy & Paste into TradingView / FYERS Pine Script Indicator (Click the Copy Icon on the Right):**")
                        st.code(tv_pine_str, language="text")
                        dl_c1, dl_c2 = st.columns(2)
                        dl_c1.download_button(
                            "📥 Download TradingView Watchlist (.txt)",
                            data=tv_wl_txt.encode("utf-8"),
                            file_name=f"TV_Options_Watchlist_{dt}.txt",
                            mime="text/plain",
                            key=f"tv_wl_dl_{dt}"
                        )
                        dl_c2.download_button(
                            "📥 Download FYERS Web Watchlist (.csv - Includes Live SENSEX Options)",
                            data=fy_wl_csv.encode("utf-8"),
                            file_name=f"FYERS_Options_Watchlist_{dt}.csv",
                            mime="text/csv",
                            key=f"fy_wl_dl_{dt}"
                        )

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
                    # ==========================================================
                    # 3:00 PM – 3:30 PM BTST SELLER-TRAP SCANNER (LIVE + REPLAY)
                    # ==========================================================
                    st.divider()
                    st.subheader(f"🕒 3:00 PM – 3:30 PM BTST Seller-Trap Scanner (Base EOD: {dt} vs Fyers)")
                    st.caption("Keep yesterday's EOD date selected above (e.g., 2026-12-18) and run live at 3:15 PM—or enable After-Hours Replay to test any session's 15:15 IST candles.")

                    btst_c1, btst_c2, btst_c3, btst_c4 = st.columns([1.2, 1.3, 1.4, 1.1])
                    run_btst_btn = btst_c1.button("🚨 Scan 3:15 PM Traps Now", key=f"btst_315_btn_{dt}")
                    use_replay = btst_c2.checkbox("⏪ After-Hours 15:15 IST Replay", value=True, key=f"btst_replay_chk_{dt}")
                    enforce_ema = btst_c3.checkbox("📈 Require Opt > 20-EMA & VWAP", value=True, key=f"btst_ema_chk_{dt}")
                    auto_btst = btst_c4.checkbox("⏱️ Auto-Refresh 30s", value=False, key=f"btst_315_auto_{dt}")

                    replay_dt_str = None
                    if use_replay:
                        from datetime import datetime
                        import pytz
                        default_rep = datetime.now(pytz.timezone("Asia/Kolkata")).date()
                        rep_date_obj = st.date_input(
                            "📅 Select Session Date to Replay at 15:15 IST",
                            value=default_rep,
                            key=f"btst_rep_date_{dt}"
                        )
                        replay_dt_str = rep_date_obj.strftime("%Y-%m-%d")

                    if run_btst_btn or auto_btst:
                        cid_b = st.session_state.get("fyers_client_id", "")
                        tok_b = st.session_state.get("fyers_access_token", "")
                        if not cid_b or not tok_b:
                            st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
                        else:
                            with st.spinner(f"Analyzing Base EOD ({dt}) vs {'15:15 IST Replay (' + replay_dt_str + ')' if replay_dt_str else 'Live Fyers Feed'}..."):
                                try:
                                    from fyers_apiv3 import fyersModel
                                    import time

                                    fy_btst = fyersModel.FyersModel(
                                        client_id=cid_b.strip(), is_async=False,
                                        token=tok_b.strip(), log_path=""
                                    )
                                    df_btst = run_315pm_btst_trap_scanner(
                                        fy_btst, active_fo, near_idx, dt,
                                        replay_date=replay_dt_str if use_replay else None,
                                        enforce_ema_vwap=enforce_ema,
                                        full_fo_df=fo_df
                                    )
                                    if not df_btst.empty:
                                        st.dataframe(df_btst, use_container_width=True, hide_index=True)
                                    else:
                                        st.info("No candle/option chain data returned from Fyers for that date.")

                                    if auto_btst and not use_replay:
                                        time.sleep(30)
                                        st.rerun()
                                except Exception as btst_ex:
                                    st.error(f"3:15 PM BTST Scanner Error: {btst_ex}")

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
                        # ======================================================
                        # AUTOMATED STRADDLE PLAYBOOK, TRADING LESSON & NEXT-DAY COMPARE
                        # ======================================================
                        st.markdown("#### 🧠 Straddle Playbook, Expected Trading Lesson & Next-Day Reality Check")
                        sel_strad_idx = st.selectbox(
                            "Select Index for Detailed Straddle Breakdown & Next-Day Comparison",
                            options=idx_adv_df["Symbol"].tolist(),
                            index=idx_adv_df["Symbol"].tolist().index("SENSEX") if "SENSEX" in idx_adv_df["Symbol"].tolist() else 0,
                            key=f"strad_lesson_idx_{dt}"
                        )
                        sr_row = idx_adv_df[idx_adv_df["Symbol"] == sel_strad_idx].iloc[0]
                        s_spot = float(sr_row["Spot"])
                        s_atm = sr_row["ATM_Strike"]
                        s_px = float(sr_row["Straddle_₹"])
                        s_mv = sr_row["Expected_Move%"]
                        s_rng = str(sr_row["Expected_Range"])
                        s_wall = str(sr_row["OI_Wall_Shift (T-1 → T)"])
                        s_sq = str(sr_row["Writer_Squeeze_Trap"])
                        s_exp = str(sr_row["Expiry"])

                        lo_band, hi_band = [float(x.strip()) for x in s_rng.split("–")]

                        # Parse Wall Directions & Squeeze Conflict
                        r_part, s_part = [p.strip() for p in s_wall.split("|")] if "|" in s_wall else ("", "")
                        res_up, res_dn = "⬆️" in r_part, "⬇️" in r_part
                        sup_up, sup_dn = "⬆️" in s_part, "⬇️" in s_part
                        has_ce_sq = "BULLISH CE Squeeze" in s_sq
                        has_pe_sq = "BEARISH PE Squeeze" in s_sq

                        if (has_pe_sq and (res_up or sup_up)) or (has_ce_sq and (sup_dn or res_dn)):
                            verdict_title = "⛔ CONFLICTING / EXPIRY-DAY REVERSAL TRAP"
                            what_may_happen = (
                                f"**Conflict Rule Triggered:** `{s_wall}` shifted **{'upward' if res_up or sup_up else 'downward'}**, "
                                f"directly contradicting `{s_sq}`. Do **not** blindly chase the isolated squeeze."
                            )
                            trading_lesson = (
                                f"**Trading Lesson (What May Happen Next Session):** Always trust **`OI_Wall_Shift` (`⬆️` vs `⬇️`)** over a single-strike squeeze when they disagree. "
                                f"If an early dip holds above the **Lower Straddle Band (`{lo_band:,.1f}`)**, expect short-covering back toward the **ATM (`{s_atm}`)** "
                                f"and **Upper Straddle Band (`{hi_band:,.1f}`)**—which acts as a hard profit-booking ceiling."
                            )
                        elif has_pe_sq or (res_dn and not sup_up):
                            verdict_title = "🔴 BEARISH ALIGNMENT (Downside Pressure)"
                            what_may_happen = (
                                f"**Bearish Confluence:** Call resistance shifted lower (`{r_part}`) alongside `{s_sq if has_pe_sq else 'weakening Put support'}`."
                            )
                            trading_lesson = (
                                f"**Trading Lesson (What May Happen Next Session):** Rallies toward the new Call resistance (`{r_part}`) or Upper Straddle Band (`{hi_band:,.1f}`) "
                                f"are likely to be sold into. Watch for a breakdown toward the **Lower Straddle Band (`{lo_band:,.1f}`)**; if `{lo_band:,.1f}` holds on a morning dip, book PE profits."
                            )
                        elif has_ce_sq or (sup_up and not res_dn):
                            verdict_title = "🟢 BULLISH ALIGNMENT (Upside Squeeze Potential)"
                            what_may_happen = (
                                f"**Bullish Confluence:** Put support shifted higher (`{s_part}`) alongside `{s_sq if has_ce_sq else 'retreating Call resistance'}`."
                            )
                            trading_lesson = (
                                f"**Trading Lesson (What May Happen Next Session):** Early dips toward the **Lower Straddle Band (`{lo_band:,.1f}`)** or new Put floor (`{s_part}`) "
                                f"offer high-probability bounce entries targeting the **Upper Straddle Band (`{hi_band:,.1f}`)**."
                            )
                        else:
                            verdict_title = "🟡 RANGE-BOUND / THETA DECAY REGIME"
                            what_may_happen = f"**Balanced Walls:** Both Call and Put writers are defending `{s_wall}` inside `{s_rng}`."
                            trading_lesson = (
                                f"**Trading Lesson (What May Happen Next Session):** Expect mean-reverting chop between **`{lo_band:,.1f}`** and **`{hi_band:,.1f}`**. "
                                f"Fade breakouts near the straddle edges instead of chasing momentum."
                            )

                        with st.container(border=True):
                            st.markdown(f"### {sel_strad_idx} ({s_exp} Expiry) — `{verdict_title}`")
                            st.markdown(
                                f"* **Scanner Baseline (`{dt}`):** Spot Close **`{s_spot:,.2f}`** (`{s_atm}` ATM) | "
                                f"ATM Straddle **`₹{s_px:,.2f}`** (`{s_mv}`) → **Expected Range: `{lo_band:,.1f} – {hi_band:,.1f}`**\n"
                                f"* **OI Wall Shift & Squeeze:** `{s_wall}` | `{s_sq}`\n"
                                f"* **Setup Diagnosis:** {what_may_happen}\n"
                                f"* {trading_lesson}"
                            )

                            # --- NEXT-DAY ACTUAL OHLC COMPARISON ---
                            st.markdown("##### ⚖️ Next-Day Market Reality Comparison")
                            nxt_ohlc = None
                            nxt_lbl = "Next Session"

                            # 1. Auto-check if next trading day's Bhavcopy is already uploaded
                            future_dates_idx = [d for d in all_dts_sorted if d > dt]
                            if future_dates_idx and not fo_df.empty:
                                nxt_dt_i = future_dates_idx[0]
                                nxt_f_rows = fo_df[
                                    (fo_df["TradDt"].astype(str) == nxt_dt_i) &
                                    (fo_df["TckrSymb"].astype(str).str.strip() == sel_strad_idx) &
                                    (fo_df["FinInstrmTp"] == "IDF")
                                ].sort_values("XpryDt")
                                if not nxt_f_rows.empty:
                                    r_n = nxt_f_rows.iloc[0]
                                    nxt_ohlc = {"o": float(r_n["OpnPric"]), "h": float(r_n["HghPric"]), "l": float(r_n["LwPric"]), "c": float(r_n["ClsPric"])}
                                    nxt_lbl = f"{nxt_dt_i} Bhavcopy"

                            # 2. Optional Fyers Live/Today Fetch or Manual Input
                            nc1, nc2, nc3, nc4, nc5 = st.columns([1.1, 1.1, 1.1, 1.1, 1.4])
                            in_o = nc1.number_input("Next Open", value=nxt_ohlc["o"] if nxt_ohlc else 0.0, step=10.0, key=f"st_cmp_o_{sel_strad_idx}_{dt}")
                            in_h = nc2.number_input("Next High", value=nxt_ohlc["h"] if nxt_ohlc else 0.0, step=10.0, key=f"st_cmp_h_{sel_strad_idx}_{dt}")
                            in_l = nc3.number_input("Next Low", value=nxt_ohlc["l"] if nxt_ohlc else 0.0, step=10.0, key=f"st_cmp_l_{sel_strad_idx}_{dt}")
                            in_c = nc4.number_input("Next Close", value=nxt_ohlc["c"] if nxt_ohlc else 0.0, step=10.0, key=f"st_cmp_c_{sel_strad_idx}_{dt}")

                            if nc5.button("📡 Fetch Fyers OHLC", key=f"st_fy_btn_{sel_strad_idx}_{dt}"):
                                cid_st = st.session_state.get("fyers_client_id", "")
                                tok_st = st.session_state.get("fyers_access_token", "")
                                if cid_st and tok_st:
                                    try:
                                        from fyers_apiv3 import fyersModel
                                        fy_st = fyersModel.FyersModel(client_id=cid_st.strip(), is_async=False, token=tok_st.strip(), log_path="")
                                        q_st = fy_st.quotes({"symbols": INDEX_SPOT_FYERS.get(sel_strad_idx, f"NSE:{sel_strad_idx}-INDEX")})
                                        if q_st.get("s") == "ok" and q_st.get("d"):
                                            vd = q_st["d"][0].get("v", {})
                                            if float(vd.get("lp", 0)) > 0:
                                                st.session_state[f"fy_st_ohlc_{sel_strad_idx}_{dt}"] = {
                                                    "o": float(vd.get("open_price", 0)),
                                                    "h": float(vd.get("high_price", 0)),
                                                    "l": float(vd.get("low_price", 0)),
                                                    "c": float(vd.get("lp", 0))
                                                }
                                                st.rerun()
                                    except Exception as st_ex:
                                        st.warning(f"Fyers Fetch Note: {st_ex}")

                            fy_saved = st.session_state.get(f"fy_st_ohlc_{sel_strad_idx}_{dt}")
                            if fy_saved and in_c == 0.0:
                                in_o, in_h, in_l, in_c = fy_saved["o"], fy_saved["h"], fy_saved["l"], fy_saved["c"]
                                nxt_lbl = "Live / Today Fyers"

                            if in_c > 0 and in_h > 0 and in_l > 0:
                                pts_chg = in_c - s_spot
                                pct_chg = (pts_chg / s_spot) * 100.0 if s_spot > 0 else 0.0
                                inside_rng = (in_l >= lo_band) and (in_h <= hi_band)
                                dist_hi = hi_band - in_h
                                dist_lo = in_l - lo_band

                                if inside_rng:
                                    play_note = (
                                        f"Contained Inside Straddle Range: Held {dist_lo:+.1f} pts above lower band ({lo_band:,.1f}) "
                                        f"and peaked {dist_hi:+.1f} pts from upper band ({hi_band:,.1f}), closing at {in_c:,.2f} ({pct_chg:+.2f}%)."
                                    )
                                elif in_h > hi_band:
                                    play_note = f"**Upside Straddle Breakout:** Broke above upper band (`{hi_band:,.1f}`) to `{in_h:,.2f}`, closing at `{in_c:,.2f}` (`{pct_chg:+.2f}%`)."
                                else:
                                    play_note = f"**Downside Straddle Breakdown:** Broke below lower band (`{lo_band:,.1f}`) to `{in_l:,.2f}`, closing at `{in_c:,.2f}` (`{pct_chg:+.2f}%`)."

                                comp_table = pd.DataFrame([{
                                    "Index": sel_strad_idx,
                                    f"{dt} Expected Range": f"{lo_band:,.1f} – {hi_band:,.1f}",
                                    f"{dt} OI Wall Shift": s_wall,
                                    f"Actual OHLC ({nxt_lbl})": f"O: {in_o:,.2f} | H: {in_h:,.2f} | L: {in_l:,.2f} | C: {in_c:,.2f} ({pct_chg:+.2f}%)",
                                    "How It Played Out": play_note
                                }])
                                st.dataframe(comp_table, use_container_width=True, hide_index=True)
                            else:
                                st.caption("Upload the next day's Bhavcopy, click **📡 Fetch Fyers OHLC**, or enter Next Open/High/Low/Close above to auto-generate the reality comparison.")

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
                stk_open_df = pd.DataFrame(stk_candidates).drop_duplicates(subset=["Stock"], keep="first").reset_index(drop=True)
                stk_open_key = f"stk_open_map_{dt}"
                if stk_open_key not in st.session_state:
                    st.session_state[stk_open_key] = {}

                so_c1, so_c2 = st.columns([1.8, 2.2])
                if so_c1.button("📡 Auto-Fetch Today's 9:15 Open from Fyers (All Shortlisted)", key=f"btn_fetch_stk_open_{dt}"):
                    cid_so = st.session_state.get("fyers_client_id", "")
                    tok_so = st.session_state.get("fyers_access_token", "")
                    if not cid_so or not tok_so:
                        st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
                    else:
                        try:
                            from fyers_apiv3 import fyersModel
                            fy_so = fyersModel.FyersModel(client_id=cid_so.strip(), is_async=False, token=tok_so.strip(), log_path="")
                            all_so_syms = [f"NSE:{s}-EQ" for s in stk_open_df["Stock"].tolist()]
                            fetched_so = {}
                            for i in range(0, len(all_so_syms), 50):
                                resp_so = fy_so.quotes({"symbols": ",".join(all_so_syms[i:i+50])})
                                if resp_so.get("s") == "ok":
                                    for item in resp_so.get("d", []):
                                        clean_s = str(item.get("n", "")).replace("NSE:", "").replace("-EQ", "").strip()
                                        v_d = item.get("v", {})
                                        op_val = float(v_d.get("open_price", 0.0) or v_d.get("lp", 0.0))
                                        if clean_s and op_val > 0:
                                            fetched_so[clean_s] = round(op_val, 2)
                            st.session_state[stk_open_key].update(fetched_so)
                            st.success(f"✅ Auto-filled 9:15 AM Open prices for {len(fetched_so)} shortlisted stocks!")
                        except Exception as ex_so:
                            st.error(f"Fyers 9:15 Open Fetch Error: {ex_so}")

                saved_stk_opens = st.session_state.get(stk_open_key, {})
                stk_open_df["Today_Open_915"] = stk_open_df["Stock"].map(saved_stk_opens).fillna(0.0).astype(float)

                edited_stk_open = st.data_editor(
                    stk_open_df,
                    disabled=["Stock", "Scanner_Setup", "Prev_Close", "Pivot", "CE_R1", "CE_R2", "PE_S1", "PE_S2"],
                    use_container_width=True, hide_index=True,
                    key=f"stk_morning_open_{dt}_{hash(tuple(sorted(saved_stk_opens.items())))}"
                )
    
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
                scan_focus_syms = list(dict.fromkeys(coil_bull["Sym"].tolist() + coil_bear["Sym"].tolist() + bull["Sym"].tolist() + bear["Sym"].tolist() + top_fo_syms[:20]))
                stk_adv_rows = [res for sym in scan_focus_syms if len(sp_vals := d_eq.loc[d_eq["Sym"] == sym, "Close"].values) > 0 and (res := build_straddle_and_shift(active_stock_fo, prev_fo, sym, float(sp_vals[0]), dt)) is not None]
                if stk_adv_rows:
                    stk_adv_df = pd.DataFrame(stk_adv_rows)
                    st.dataframe(stk_adv_df, use_container_width=True, hide_index=True)
                    # ==========================================================
                    # STOCKS STRADDLE PLAYBOOK, TRADING LESSON & NEXT-DAY COMPARE
                    # ==========================================================
                    st.markdown("#### 🧠 Stock Straddle Playbook, Expected Trading Lesson & Next-Day Reality Check")
                    sel_strad_stk = st.selectbox(
                        "Select F&O Stock for Detailed Straddle Breakdown & Next-Day Comparison",
                        options=stk_adv_df["Symbol"].tolist(),
                        index=0,
                        key=f"stk_strad_lesson_sym_{dt}"
                    )
                    sr_stk = stk_adv_df[stk_adv_df["Symbol"] == sel_strad_stk].iloc[0]
                    st_spot = float(sr_stk["Spot"])
                    st_atm = sr_stk["ATM_Strike"]
                    st_px = float(sr_stk["Straddle_₹"])
                    st_mv = sr_stk["Expected_Move%"]
                    st_rng = str(sr_stk["Expected_Range"])
                    st_wall = str(sr_stk["OI_Wall_Shift (T-1 → T)"])
                    st_sq = str(sr_stk["Writer_Squeeze_Trap"])
                    st_exp = str(sr_stk["Expiry"])

                    st_lo, st_hi = [float(x.strip()) for x in st_rng.split("–")]

                    # Parse Wall Directions & Squeeze Conflict
                    sr_part, ss_part = [p.strip() for p in st_wall.split("|")] if "|" in st_wall else ("", "")
                    s_res_up, s_res_dn = "⬆️" in sr_part, "⬇️" in sr_part
                    s_sup_up, s_sup_dn = "⬆️" in ss_part, "⬇️" in ss_part
                    s_has_ce_sq = "BULLISH CE Squeeze" in st_sq
                    s_has_pe_sq = "BEARISH PE Squeeze" in st_sq

                    if (s_has_pe_sq and (s_res_up or s_sup_up)) or (s_has_ce_sq and (s_sup_dn or s_res_dn)):
                        st_verdict = "⛔ CONFLICTING / REVERSAL TRAP"
                        st_happen = (
                            f"**Conflict Rule Triggered:** `{st_wall}` shifted **{'upward' if s_res_up or s_sup_up else 'downward'}**, "
                            f"directly contradicting `{st_sq}`. Do **not** blindly chase the isolated squeeze."
                        )
                        st_lesson = (
                            f"**Trading Lesson (What May Happen Next Session):** Always trust **`OI_Wall_Shift` (`⬆️` vs `⬇️`)** over a single-strike squeeze when they disagree. "
                            f"If an early dip holds above the **Lower Straddle Band (`₹{st_lo:,.2f}`)**, expect short-covering back toward the **ATM (`{st_atm}`)** "
                            f"and **Upper Straddle Band (`₹{st_hi:,.2f}`)**—which acts as a hard profit-booking ceiling."
                        )
                    elif s_has_pe_sq or (s_res_dn and not s_sup_up):
                        st_verdict = "🔴 BEARISH ALIGNMENT (Downside Pressure)"
                        st_happen = (
                            f"**Bearish Confluence:** Call resistance shifted lower (`{sr_part}`) alongside `{st_sq if s_has_pe_sq else 'weakening Put support'}`."
                        )
                        st_lesson = (
                            f"**Trading Lesson (What May Happen Next Session):** Rallies toward the new Call resistance (`{sr_part}`) or Upper Straddle Band (`₹{st_hi:,.2f}`) "
                            f"are likely to be sold into. Watch for a breakdown toward the **Lower Straddle Band (`₹{st_lo:,.2f}`)**; if `₹{st_lo:,.2f}` holds on a morning dip, book PE profits."
                        )
                    elif s_has_ce_sq or (s_sup_up and not s_res_dn):
                        st_verdict = "🟢 BULLISH ALIGNMENT (Upside Squeeze Potential)"
                        st_happen = (
                            f"**Bullish Confluence:** Put support shifted higher (`{ss_part}`) alongside `{st_sq if s_has_ce_sq else 'retreating Call resistance'}`."
                        )
                        st_lesson = (
                            f"**Trading Lesson (What May Happen Next Session):** Early dips toward the **Lower Straddle Band (`₹{st_lo:,.2f}`)** or new Put floor (`{ss_part}`) "
                            f"offer high-probability bounce entries targeting the **Upper Straddle Band (`₹{st_hi:,.2f}`)**."
                        )
                    else:
                        st_verdict = "🟡 RANGE-BOUND / THETA DECAY REGIME"
                        st_happen = f"**Balanced Walls:** Both Call and Put writers are defending `{st_wall}` inside `{st_rng}`."
                        st_lesson = (
                            f"**Trading Lesson (What May Happen Next Session):** Expect mean-reverting chop between **`₹{st_lo:,.2f}`** and **`₹{st_hi:,.2f}`**. "
                            f"Fade breakouts near the straddle edges instead of chasing momentum."
                        )

                    with st.container(border=True):
                        st.markdown(f"### {sel_strad_stk} ({st_exp} Expiry) — `{st_verdict}`")
                        st.markdown(
                            f"* **Scanner Baseline (`{dt}`):** Spot Close **`₹{st_spot:,.2f}`** (`{st_atm}` ATM) | "
                            f"ATM Straddle **`₹{st_px:,.2f}`** (`{st_mv}`) → **Expected Range: `₹{st_lo:,.2f} – ₹{st_hi:,.2f}`**\n"
                            f"* **OI Wall Shift & Squeeze:** `{st_wall}` | `{st_sq}`\n"
                            f"* **Setup Diagnosis:** {st_happen}\n"
                            f"* {st_lesson}"
                        )

                        # --- NEXT-DAY ACTUAL OHLC COMPARISON ---
                        st.markdown("##### ⚖️ Next-Day Market Reality Comparison")
                        stk_nxt_ohlc = None
                        stk_nxt_lbl = "Next Session"

                        # 1. Auto-check if next trading day's Bhavcopy is already uploaded
                        future_dates_stk = [d for d in all_dts_sorted if d > dt]
                        if future_dates_stk and not eq_df.empty:
                            nxt_dt_s = future_dates_stk[0]
                            nxt_eq_rows = eq_df[
                                (eq_df["TradDt"].astype(str) == nxt_dt_s) &
                                (eq_df["Sym"].astype(str).str.strip() == sel_strad_stk)
                            ]
                            if not nxt_eq_rows.empty:
                                rn_s = nxt_eq_rows.iloc[0]
                                stk_nxt_ohlc = {
                                    "o": float(rn_s.get("Open", rn_s["Prev"])),
                                    "h": float(rn_s["High"]),
                                    "l": float(rn_s["Low"]),
                                    "c": float(rn_s["Close"])
                                }
                                stk_nxt_lbl = f"{nxt_dt_s} Bhavcopy"

                        # 2. Check Fyers saved state or manual inputs
                        fy_stk_saved = st.session_state.get(f"fy_stk_ohlc_{sel_strad_stk}_{dt}")
                        if fy_stk_saved and not stk_nxt_ohlc:
                            stk_nxt_ohlc = fy_stk_saved
                            stk_nxt_lbl = "Live / Today Fyers"

                        snc1, snc2, snc3, snc4, snc5 = st.columns([1.1, 1.1, 1.1, 1.1, 1.4])
                        sin_o = snc1.number_input("Next Open", value=stk_nxt_ohlc["o"] if stk_nxt_ohlc else 0.0, step=1.0, key=f"stk_cmp_o_{sel_strad_stk}_{dt}")
                        sin_h = snc2.number_input("Next High", value=stk_nxt_ohlc["h"] if stk_nxt_ohlc else 0.0, step=1.0, key=f"stk_cmp_h_{sel_strad_stk}_{dt}")
                        sin_l = snc3.number_input("Next Low", value=stk_nxt_ohlc["l"] if stk_nxt_ohlc else 0.0, step=1.0, key=f"stk_cmp_l_{sel_strad_stk}_{dt}")
                        sin_c = snc4.number_input("Next Close", value=stk_nxt_ohlc["c"] if stk_nxt_ohlc else 0.0, step=1.0, key=f"stk_cmp_c_{sel_strad_stk}_{dt}")

                        if snc5.button("📡 Fetch Fyers OHLC", key=f"stk_fy_btn_{sel_strad_stk}_{dt}"):
                            cid_s = st.session_state.get("fyers_client_id", "")
                            tok_s = st.session_state.get("fyers_access_token", "")
                            if cid_s and tok_s:
                                try:
                                    from fyers_apiv3 import fyersModel
                                    fy_s_obj = fyersModel.FyersModel(client_id=cid_s.strip(), is_async=False, token=tok_s.strip(), log_path="")
                                    q_s = fy_s_obj.quotes({"symbols": f"NSE:{sel_strad_stk}-EQ"})
                                    if q_s.get("s") == "ok" and q_s.get("d"):
                                        vds = q_s["d"][0].get("v", {})
                                        if float(vds.get("lp", 0)) > 0:
                                            st.session_state[f"fy_stk_ohlc_{sel_strad_stk}_{dt}"] = {
                                                "o": float(vds.get("open_price", 0)),
                                                "h": float(vds.get("high_price", 0)),
                                                "l": float(vds.get("low_price", 0)),
                                                "c": float(vds.get("lp", 0))
                                            }
                                            st.rerun()
                                except Exception as stk_ex:
                                    st.warning(f"Fyers Fetch Note: {stk_ex}")
                            else:
                                st.warning("⚠️ Enter Fyers credentials in the sidebar first.")

                        if sin_c > 0 and sin_h > 0 and sin_l > 0:
                            s_pts_chg = sin_c - st_spot
                            s_pct_chg = (s_pts_chg / st_spot) * 100.0 if st_spot > 0 else 0.0
                            s_inside = (sin_l >= st_lo) and (sin_h <= st_hi)
                            s_dist_hi = st_hi - sin_h
                            s_dist_lo = sin_l - st_lo

                            if s_inside:
                                s_play_note = (
                                    f"Contained Inside Straddle Range: Held +{s_dist_lo:.2f} pts above lower band ({st_lo:,.2f}) "
                                    f"and peaked {s_dist_hi:.2f} pts below upper band ({st_hi:,.2f}), closing at {sin_c:,.2f} ({s_pct_chg:+.2f}%)."
                                )
                            elif sin_h > st_hi:
                                s_play_note = f"Upside Straddle Breakout: Broke above upper band ({st_hi:,.2f}) to {sin_h:,.2f}, closing at {sin_c:,.2f} ({s_pct_chg:+.2f}%)."
                            else:
                                s_play_note = f"Downside Straddle Breakdown: Broke below lower band ({st_lo:,.2f}) to {sin_l:,.2f}, closing at {sin_c:,.2f} ({s_pct_chg:+.2f}%)."

                            stk_comp_table = pd.DataFrame([{
                                "Stock": sel_strad_stk,
                                f"{dt} Expected Range": f"{st_lo:,.2f} – {st_hi:,.2f}",
                                f"{dt} OI Wall Shift": st_wall,
                                f"Actual OHLC ({stk_nxt_lbl})": f"O: {sin_o:,.2f} | H: {sin_h:,.2f} | L: {sin_l:,.2f} | C: {sin_c:,.2f} ({s_pct_chg:+.2f}%)",
                                "How It Played Out": s_play_note
                            }])
                            st.dataframe(stk_comp_table, use_container_width=True, hide_index=True)
                        else:
                            st.caption("Upload the next day's Bhavcopy, click 📡 Fetch Fyers OHLC, or enter Next Open/High/Low/Close above to auto-generate the reality comparison.")

                    # 1. AUTOMATED CONVICTION & CONFLICT FILTER TABLE
                    st.markdown("#### 🎯 Option Buying Conviction & Conflict Filter (Next-Day Playbook)")
                    conv_rows = []
                    for _, s_r in stk_adv_df.iterrows():
                        eq_r_df = d_eq[d_eq["Sym"] == s_r["Symbol"]]
                        eq_r = eq_r_df.iloc[0] if not eq_r_df.empty else None
                        c_info = classify_straddle_conviction(s_r, active_stock_fo, eq_r, dt)
                        if c_info:
                            conv_rows.append(c_info)

                    if conv_rows:
                        conv_df = pd.DataFrame(conv_rows)
                        if "Symbol" not in conv_df.columns and "SYMBOL" in conv_df.columns:
                            conv_df.rename(columns={"SYMBOL": "Symbol"}, inplace=True)
                        sort_cols = [c for c in ["_rank", "Symbol"] if c in conv_df.columns]
                        if sort_cols:
                            conv_df = conv_df.sort_values(
                                by=sort_cols,
                                ascending=[False, True][:len(sort_cols)]
                            ).reset_index(drop=True)

                        hide_conflicts = st.checkbox("🚫 Hide Conflicting / No-Trade Setups", value=True, key=f"hide_conf_{dt}")
                        disp_conv = conv_df[conv_df["_rank"] > 0].copy() if hide_conflicts else conv_df.copy()

                        show_cols = [c for c in ["Conviction", "Bias_Action", "Symbol", "Spot", "Tradable_Strike", "Key_Spot_Trigger", "Squeeze_&_Wall", "Trigger_Condition"] if c in disp_conv.columns]
                        st.dataframe(disp_conv[show_cols], use_container_width=True, hide_index=True)

                        # 2. LIVE 09:30 AM – 11:15 AM SQUEEZE & CRUSH ENGINE
                        st.markdown("#### ⚡ Live 09:30 AM – 11:15 AM Squeeze Execution & Straddle Crush Monitor")
                        tradable_conv = conv_df[conv_df["_rank"] >= 2].copy()
                        if not tradable_conv.empty:
                            with st.expander(f"🔌 Run Live Squeeze & IV Crush Engine ({len(tradable_conv)} Qualified Setups)", expanded=True):
                                sq_c1, sq_c2, sq_c3, sq_c4, sq_c5 = st.columns([1.3, 1.3, 1.4, 1.1, 0.7])
                                run_sq_live = sq_c1.button("🔄 Check 9:30 AM Triggers & OI", key=f"sq_live_btn_{dt}")
                                only_vs = sq_c2.checkbox("🔥 Very Strong & Strong Only", value=True, key=f"sq_vs_{dt}")
                                sim_morning = sq_c3.checkbox("⏪ Replay 9:30–11:15 AM (After-Hours)", value=False, key=f"sq_sim_{dt}")
                                auto_sq_poll = sq_c4.checkbox("⏱️ Auto-Refresh (15s)", key=f"sq_poll_{dt}")
                                if sq_c5.button("🛑 Stop", key=f"sq_stop_{dt}"):
                                    st.session_state[f"sq_live_on_{dt}"] = False

                                if run_sq_live:
                                    st.session_state[f"sq_live_on_{dt}"] = True
                                q_list = tradable_conv[tradable_conv["_rank"] >= 3].reset_index(drop=True) if only_vs else tradable_conv.reset_index(drop=True)
                                if q_list.empty:
                                    q_list = tradable_conv.reset_index(drop=True)

                                if st.session_state.get(f"sq_live_on_{dt}", False) or auto_sq_poll:
                                    cid_sq = st.session_state.get("fyers_client_id", "")
                                    tok_sq = st.session_state.get("fyers_access_token", "")
                                    if not cid_sq or not tok_sq:
                                        st.warning("⚠️ Enter your Fyers App ID & Access Token in the sidebar first.")
                                    else:
                                        try:
                                            from fyers_apiv3 import fyersModel
                                            from datetime import datetime, time as dt_time
                                            import pytz, time

                                            fy_sq = fyersModel.FyersModel(
                                                client_id=cid_sq.strip(), is_async=False,
                                                token=tok_sq.strip(), log_path=""
                                            )
                                            ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
                                            today_str = ist_now.strftime("%Y-%m-%d")
                                            now_t = ist_now.time()

                                            q_list = tradable_conv[tradable_conv["_rank"] >= 3] if only_vs else tradable_conv
                                            spot_syms = [f"NSE:{s}-EQ" for s in q_list["Symbol"]]
                                            opt_syms = [s for s in q_list["Fyers_Opt_Sym"] if s]

                                            q_resp = fy_sq.quotes({"symbols": ",".join(list(dict.fromkeys(spot_syms + opt_syms)))})
                                            q_map = {}
                                            if q_resp.get("s") == "ok":
                                                for item in q_resp.get("d", []):
                                                    q_map[item.get("n")] = item.get("v", {})

                                            live_sq_rows = []
                                            for _, qr in q_list.iterrows():
                                                sym = qr["Symbol"]
                                                opt_fsym = qr["Fyers_Opt_Sym"]
                                                is_ce = "CE" in qr["Bias_Action"]
                                                key_trig = float(qr["Key_Spot_Trigger"])

                                                sv = q_map.get(f"NSE:{sym}-EQ", {})
                                                ov = q_map.get(opt_fsym, {})
                                                s_ltp = float(sv.get("lp", 0.0))
                                                o_ltp = float(ov.get("lp", 0.0))
                                                o_vwap = float(ov.get("atp", 0.0))

                                                s_hist = fy_sq.history({"symbol": f"NSE:{sym}-EQ", "resolution": "15", "date_format": "1", "range_from": today_str, "range_to": today_str, "cont_flag": "1"}).get("candles", [])
                                                o_hist = fy_sq.history({"symbol": opt_fsym, "resolution": "15", "date_format": "1", "range_from": today_str, "range_to": today_str, "cont_flag": "1"}).get("candles", [])

                                                s_orh = float(s_hist[0][2]) if s_hist else 0.0
                                                s_orl = float(s_hist[0][3]) if s_hist else 0.0
                                                o_orh = float(o_hist[0][2]) if o_hist else 0.0

                                                if sim_morning and len(s_hist) >= 2 and len(o_hist) >= 2:
                                                    # Slice candles strictly from 09:30 AM (index 1) up to 11:15 AM (index 7)
                                                    s_win = s_hist[1:8]
                                                    o_win = o_hist[1:8]
                                                    s_eval_px = max(float(c[2]) for c in s_win) if is_ce else min(float(c[3]) for c in s_win)
                                                    s_last_c = max(float(c[4]) for c in s_win) if is_ce else min(float(c[4]) for c in s_win)
                                                    o_eval_px = max(float(c[2]) for c in o_win)
                                                    o_brk_low = float(o_win[0][3])
                                                    # Estimate morning VWAP from 9:15–11:15 typical prices
                                                    morn_candles = o_hist[:8]
                                                    o_eval_vwap = round(sum((float(c[2]) + float(c[3]) + float(c[4])) / 3.0 for c in morn_candles) / len(morn_candles), 2)
                                                    eff_time = dt_time(10, 15)
                                                else:
                                                    s_eval_px = s_ltp
                                                    s_last_c = float(s_hist[-2][4]) if len(s_hist) >= 2 else s_ltp
                                                    o_eval_px = o_ltp
                                                    o_brk_low = float(o_hist[-1][3]) if o_hist else o_ltp
                                                    o_eval_vwap = o_vwap
                                                    eff_time = now_t

                                                spot_broke = (s_last_c > key_trig and s_eval_px > key_trig) if is_ce else (s_last_c < key_trig and s_eval_px < key_trig)
                                                opt_broke = (o_eval_px > o_orh > 0) and (o_eval_px >= o_eval_vwap)

                                                hard_sl = round(max(o_brk_low, o_eval_px * 0.82), 2) if o_eval_px > 0 else 0.0
                                                t1_px = round(o_eval_px * 1.28, 2) if o_eval_px > 0 else 0.0
                                                t2_trail = f"Trail Opt VWAP (₹{round(o_eval_vwap, 2)}) / 15m Low"
                                                spot_inval = f"Spot < {round(s_orh, 2)} (ORH)" if is_ce else f"Spot > {round(s_orl, 2)} (ORL)"

                                                if eff_time < dt_time(9, 30):
                                                    status = "⏳ 9:15–9:30 Observation Window (No Orders)"
                                                elif eff_time > dt_time(11, 15):
                                                    status = "⌛ EXPIRED (11:15 AM Time Stop)"
                                                elif spot_broke and not opt_broke:
                                                    status = "🚨 ABORT: Straddle Crush / IV Drop (Opt < 9:30 ORH)"
                                                elif spot_broke and opt_broke and not oi_unwind_ok:
                                                    status = "⚠️ CAUTION: Price Break but Writers Adding OI"
                                                elif spot_broke and opt_broke and oi_unwind_ok:
                                                    status = f"🚀 CONFIRMED ENTRY! BUY {strike_clean}"
                                                else:
                                                    status = f"👀 Watching (Spot Need {'>' if is_ce else '<'} {key_trig})"

                                                row_dict = dict(
                                                    Conviction=qr["Conviction"],
                                                    Symbol=sym,
                                                    Strike=qr["Tradable_Strike"].split("@")[0].strip(),
                                                    Spot_vs_Trig=f"{s_eval_px} / {key_trig}",
                                                    Opt_vs_ORH=f"₹{o_eval_px} / ₹{round(o_orh, 2)}",
                                                    Opt_VWAP=f"₹{round(o_eval_vwap, 2)}",
                                                    Live_Signal=status,
                                                    Hard_SL=f"₹{hard_sl}",
                                                    Spot_Invalidation=spot_inval,
                                                    Target_1=f"₹{t1_px}",
                                                    Target_2=t2_trail
                                                )
                                                live_sq_rows.append(row_dict)

                                            if live_sq_rows:
                                                st.caption(f"Last Checked: {ist_now.strftime('%H:%M:%S')} IST | Window: 09:30 AM – 11:15 AM")
                                                st.dataframe(pd.DataFrame(live_sq_rows), use_container_width=True, hide_index=True)

                                            if auto_sq_poll:
                                                time.sleep(15)
                                                st.rerun()
                                        except Exception as sq_ex:
                                            st.error(f"Live Squeeze Engine Error: {sq_ex}")

                                render_sq_order_bar(q_list, dt)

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

            # ==================================================================
            # 3:00 PM – 3:30 PM F&O STOCKS BTST SELLER-TRAP SCANNER (LIVE + REPLAY)
            # ==================================================================
            st.divider()
            st.subheader(f"🕒 3:00 PM – 3:30 PM F&O Stocks BTST Seller-Trap Scanner (Base EOD: {dt} vs Fyers)")
            st.caption("Scans the Top 10 most liquid F&O stocks at 3:15 PM IST using the 3-strike ATM/OTM window + 20-EMA & VWAP trend gate.")

            sb1, sb2, sb3, sb4 = st.columns([1.2, 1.3, 1.4, 1.1])
            run_stk_btst = sb1.button("🚨 Scan Top 10 Stocks (3:15 PM)", key=f"stk_btst_btn_{dt}")
            stk_use_replay = sb2.checkbox("⏪ After-Hours 15:15 IST Replay", value=True, key=f"stk_btst_rep_{dt}")
            stk_enforce_ema = sb3.checkbox("📈 Require Opt > 20-EMA & VWAP", value=True, key=f"stk_btst_ema_{dt}")
            stk_top_n = sb4.number_input("Top Liquid Stocks", min_value=5, max_value=20, value=10, step=5, key=f"stk_btst_topn_{dt}")

            stk_rep_str = None
            if stk_use_replay:
                from datetime import datetime
                import pytz
                def_stk_rep = datetime.now(pytz.timezone("Asia/Kolkata")).date()
                stk_rep_obj = st.date_input(
                    "📅 Select Stock Session Date to Replay at 15:15 IST",
                    value=def_stk_rep,
                    key=f"stk_btst_rep_dt_{dt}"
                )
                stk_rep_str = stk_rep_obj.strftime("%Y-%m-%d")

            if run_stk_btst:
                cid_sb = st.session_state.get("fyers_client_id", "")
                tok_sb = st.session_state.get("fyers_access_token", "")
                if not cid_sb or not tok_sb:
                    st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
                else:
                    with st.spinner(f"Scanning Top {int(stk_top_n)} Liquid F&O Stocks at 15:15 IST..."):
                        try:
                            from fyers_apiv3 import fyersModel
                            fy_sb = fyersModel.FyersModel(
                                client_id=cid_sb.strip(), is_async=False,
                                token=tok_sb.strip(), log_path=""
                            )
                            df_stk_btst = run_315pm_stock_btst_scanner(
                                fy_sb, d_fo, d_eq, dt,
                                top_n=int(stk_top_n),
                                replay_date=stk_rep_str if stk_use_replay else None,
                                enforce_ema_vwap=stk_enforce_ema,
                                full_fo_df=fo_df
                            )
                            if not df_stk_btst.empty:
                                st.dataframe(df_stk_btst, use_container_width=True, hide_index=True)
                            else:
                                st.info("No F&O stock option setups returned for the selected date.")
                        except Exception as sb_ex:
                            st.error(f"Stock 3:15 PM BTST Scanner Error: {sb_ex}")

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
# ==============================================================================
# SINGLE-STOCK GAMMA SQUEEZE TRIGGER & OFA PROXY ANALYZER (EOD + FYERS 5M)
# ==============================================================================
def analyze_single_stock_gamma_ofa(fy_model, fo_df, eq_df, sym, base_dt, session_dt):
    """Pinpoints the exact Gamma Squeeze trigger strike, 5m OFA proxy phases, and next-session key levels."""
    from datetime import datetime
    import pytz

    ist_tz = pytz.timezone("Asia/Kolkata")
    sym = sym.strip().upper()
    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)

    # 1. Extract Base EOD Bhavcopy Option Chain & Futures
    sub_fo = fo_df[(fo_df["TradDt"] == base_dt) & (fo_df["TckrSymb"].astype(str).str.strip() == sym) & (fo_df["XpryDt"] > session_dt)].copy()
    if sub_fo.empty:
        return None

    for c in ("OpnPric", "HghPric", "LwPric", "ClsPric", "PrvsClsgPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "StrkPric"):
        if c in sub_fo.columns:
            sub_fo[c] = pd.to_numeric(sub_fo[c], errors="coerce").fillna(0.0)

    fut_rows = sub_fo[sub_fo["FinInstrmTp"] == "STF"].sort_values("XpryDt")
    opt_rows = sub_fo[(sub_fo["FinInstrmTp"] == "STO") & (sub_fo["OptnTp"].isin(["CE", "PE"]))].copy()
    if opt_rows.empty:
        return None

    near_exp = opt_rows["XpryDt"].min()
    opt_rows = opt_rows[opt_rows["XpryDt"] == near_exp].copy()
    base_close = float(fut_rows.iloc[0]["ClsPric"]) if not fut_rows.empty else float(eq_df[(eq_df["TradDt"] == base_dt) & (eq_df["Sym"] == sym)]["Close"].iloc[0])

    # Identify EOD Call Wall & Put Floor
    ce_eod = opt_rows[opt_rows["OptnTp"] == "CE"].sort_values("OpnIntrst", ascending=False)
    pe_eod = opt_rows[opt_rows["OptnTp"] == "PE"].sort_values("OpnIntrst", ascending=False)
    eod_call_wall = fmt_k(ce_eod.iloc[0]["StrkPric"])
    eod_put_floor = fmt_k(pe_eod.iloc[0]["StrkPric"])

    # 2. Fetch Fyers 5-Minute Intraday Candles for `session_dt`
    eq_fsym = f"NSE:{sym}-EQ"
    h_eq = fy_model.history({
        "symbol": eq_fsym, "resolution": "5", "date_format": "1",
        "range_from": session_dt, "range_to": session_dt, "cont_flag": "1"
    }).get("candles", [])
    if not h_eq:
        return None

    df_5m = pd.DataFrame(h_eq, columns=["ts", "open", "high", "low", "close", "vol"])
    df_5m["time"] = df_5m["ts"].apply(lambda t: datetime.fromtimestamp(t, ist_tz).strftime("%H:%M"))
    df_5m["range"] = (df_5m["high"] - df_5m["low"]).replace(0, np.nan)
    # OFA Buying/Selling Delta Proxy: ((Close - Low) - (High - Close)) / Range * Volume
    df_5m["est_delta"] = (((df_5m["close"] - df_5m["low"]) - (df_5m["high"] - df_5m["close"])) / df_5m["range"]).fillna(0.0) * df_5m["vol"]
    df_5m["cvd"] = df_5m["est_delta"].cumsum()
    typ = (df_5m["high"] + df_5m["low"] + df_5m["close"]) / 3.0
    df_5m["vwap"] = (typ * df_5m["vol"]).cumsum() / df_5m["vol"].replace(0, 1).cumsum()

    sess_open = float(df_5m["open"].iloc[0])
    sess_high = float(df_5m["high"].max())
    sess_low = float(df_5m["low"].min())
    sess_close = float(df_5m["close"].iloc[-1])
    sess_vwap = round(float(df_5m["vwap"].iloc[-1]), 2)
    is_bull_squeeze = sess_close >= base_close

    # 3. Pinpoint Exact Trigger Strike & Ignition Timestamp
    strikes_sorted = sorted(opt_rows["StrkPric"].unique())
    step = float(np.median(np.diff(strikes_sorted))) if len(strikes_sorted) >= 2 else 50.0
    if is_bull_squeeze:
        cand_strikes = [k for k in strikes_sorted if base_close * 0.99 <= k <= sess_high]
        trig_strike = fmt_k(cand_strikes[0]) if cand_strikes else eod_call_wall
        trig_bars = df_5m[df_5m["close"] > float(trig_strike)]
        trig_time = trig_bars["time"].iloc[0] if not trig_bars.empty else "09:15"
        opt_side = "CE"
    else:
        cand_strikes = [k for k in strikes_sorted if sess_low <= k <= base_close * 1.01]
        trig_strike = fmt_k(cand_strikes[-1]) if cand_strikes else eod_put_floor
        trig_bars = df_5m[df_5m["close"] < float(trig_strike)]
        trig_time = trig_bars["time"].iloc[0] if not trig_bars.empty else "09:15"
        opt_side = "PE"

    # Check Trigger Option's EOD -> Session Jump via Fyers
    all_exps = sorted(fo_df[fo_df["TckrSymb"].astype(str).str.strip() == sym]["XpryDt"].unique())
    trig_fsym = format_fyers_option_symbol(sym, near_exp, float(trig_strike), opt_side, all_exps)
    eod_opt_row = opt_rows[(opt_rows["StrkPric"] == float(trig_strike)) & (opt_rows["OptnTp"] == opt_side)]
    eod_opt_px = round(float(eod_opt_row.iloc[0]["ClsPric"]), 2) if not eod_opt_row.empty else 0.0

    h_opt = fy_model.history({
        "symbol": trig_fsym, "resolution": "5", "date_format": "1",
        "range_from": session_dt, "range_to": session_dt, "cont_flag": "1"
    }).get("candles", [])
    opt_peak = round(max(float(c[2]) for c in h_opt), 2) if h_opt else 0.0
    opt_last = round(float(h_opt[-1][4]), 2) if h_opt else 0.0

    # 4. Map Next-Session Key Levels
    next_ce_wall = fmt_k(np.ceil(sess_high / step) * step)
    next_pe_floor = fmt_k(np.floor(sess_close / step) * step)
    pivot_mid = round((sess_high + sess_low + sess_close) / 3.0, 2)
    fail_strike = fmt_k(next_pe_floor - step) if is_bull_squeeze else fmt_k(next_ce_wall + step)

    levels_df = pd.DataFrame([
        {"Zone": "1. Major Resistance (Call Wall)", "Price / Strike": f"{next_ce_wall} (Peak: {sess_high:.2f})", "Actionable Plan": f"Book longs near {next_ce_wall}; buy CE only on 15m close > {next_ce_wall}."},
        {"Zone": "2. Intraday Pivot / Supply", "Price / Strike": f"{pivot_mid:.2f}", "Actionable Plan": "Bullish continuation stays intact above this equilibrium level."},
        {"Zone": "3. Immediate Support (New Put Wall)", "Price / Strike": f"{next_pe_floor} (VWAP: {sess_vwap:.2f})", "Actionable Plan": f"Defended floor by Put writers; look for bounce entries near {next_pe_floor}–{sess_vwap:.2f}."},
        {"Zone": "4. Squeeze Failure / Breakdown", "Price / Strike": f"{fail_strike}", "Actionable Plan": f"Break below {fail_strike} traps today's Put writers; triggers mean reversion to {trig_strike}."}
    ])

    return {
        "sym": sym, "expiry": near_exp, "base_close": base_close,
        "sess_open": sess_open, "sess_high": sess_high, "sess_low": sess_low, "sess_close": sess_close,
        "sess_vwap": sess_vwap, "eod_call_wall": eod_call_wall, "eod_put_floor": eod_put_floor,
        "trig_strike": f"{trig_strike} {opt_side}", "trig_time": f"{trig_time} IST",
        "trig_fsym": trig_fsym, "eod_opt_px": eod_opt_px, "opt_peak": opt_peak, "opt_last": opt_last,
        "df_5m": df_5m, "levels_df": levels_df
    }
st.divider()
st.subheader(f"🔬 Single-Stock Gamma Squeeze & OFA Footprint Analyzer (Base EOD: {dt})")
g_c1, g_c2, g_c3 = st.columns([1.4, 1.4, 1.2])
all_fo_list = sorted(d_fo["TckrSymb"].astype(str).str.strip().unique()) if not d_fo.empty else []
def_idx_g = all_fo_list.index("MCX") if "MCX" in all_fo_list else 0
sel_g_sym = g_c1.selectbox("Select Stock (e.g., MCX)", all_fo_list, index=def_idx_g, key=f"gamma_sym_{dt}")
g_sess_dt = g_c2.date_input("Session Date to Analyze", key=f"gamma_dt_{dt}").strftime("%Y-%m-%d")
run_g_btn = g_c3.button("⚡ Analyze Squeeze & Levels", key=f"gamma_btn_{dt}")

if run_g_btn and sel_g_sym:
    cid_g = st.session_state.get("fyers_client_id", "")
    tok_g = st.session_state.get("fyers_access_token", "")
    if not cid_g or not tok_g:
        st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
    else:
        from fyers_apiv3 import fyersModel
        fy_g = fyersModel.FyersModel(client_id=cid_g.strip(), is_async=False, token=tok_g.strip(), log_path="")
        g_res = analyze_single_stock_gamma_ofa(fy_g, fo_df, eq_df, sel_g_sym, dt, g_sess_dt)
        if g_res:
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Gamma Trigger Strike", g_res["trig_strike"], f"Triggered @ {g_res['trig_time']}")
            m2.metric("Trigger Option Surge", f"₹{g_res['eod_opt_px']} → ₹{g_res['opt_peak']}", f"Close: ₹{g_res['opt_last']}")
            m3.metric("Pre-Move EOD Walls", f"Res {g_res['eod_call_wall']} | Sup {g_res['eod_put_floor']}")
            m4.metric("Session Range & VWAP", f"{g_res['sess_low']} – {g_res['sess_high']}", f"VWAP: {g_res['sess_vwap']}")

            st.markdown("#### 🗺️ Next-Session Key Levels & Execution Plan")
            st.dataframe(g_res["levels_df"], use_container_width=True, hide_index=True)

            st.markdown("#### 📊 5-Minute OFA Proxy (Estimated Bar Delta & Cumulative Volume Delta)")
            ofa_view = g_res["df_5m"][["time", "open", "high", "low", "close", "vol", "vwap", "est_delta", "cvd"]].copy()
            ofa_view["est_delta"] = ofa_view["est_delta"].round(0)
            ofa_view["cvd"] = ofa_view["cvd"].round(0)
            ofa_view["vwap"] = ofa_view["vwap"].round(2)
            st.dataframe(ofa_view.head(20), use_container_width=True, hide_index=True)
        else:
            st.info("Could not fetch 5m candles or EOD option chain for the selected dates.")
# ==============================================================================
# MARKET-WIDE 09:20 AM GAMMA SQUEEZE & OFA AUTO-SCANNER (ALL ~200 F&O STOCKS)
# ==============================================================================
def scan_all_fo_gamma_squeezes_920am(fy_model, fo_df, eq_df, base_dt, session_dt, min_spot_chg=1.0):
    """
    Scans ALL F&O stocks in 4 batch API calls (~3-4 seconds) against `base_dt` EOD Option Walls,
    derives exact F&O Lot Sizes, pinpoints Trigger_Time, and flags PRIME vs Extended entries.
    """
    from datetime import datetime
    import pytz

    ist_tz = pytz.timezone("Asia/Kolkata")
    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)

    sub_fo = fo_df[(fo_df["TradDt"] == base_dt) & (fo_df["XpryDt"] > session_dt)].copy()
    if sub_fo.empty:
        return pd.DataFrame()

    sub_fo["TckrSymb"] = sub_fo["TckrSymb"].astype(str).str.strip().str.upper()
    for c in ("OpnPric", "HghPric", "LwPric", "ClsPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "TtlTrfVal", "StrkPric", "NewBrdLotQty"):
        if c in sub_fo.columns:
            sub_fo[c] = pd.to_numeric(sub_fo[c], errors="coerce").fillna(0.0)

    fut_df = sub_fo[sub_fo["FinInstrmTp"] == "STF"].sort_values("XpryDt").drop_duplicates("TckrSymb")
    opt_df = sub_fo[(sub_fo["FinInstrmTp"] == "STO") & (sub_fo["OptnTp"].isin(["CE", "PE"]))].copy()
    if fut_df.empty or opt_df.empty:
        return pd.DataFrame()

    near_exp_map = opt_df.groupby("TckrSymb")["XpryDt"].min().to_dict()
    opt_df = opt_df[opt_df["XpryDt"] == opt_df["TckrSymb"].map(near_exp_map)].copy()

    # 1. Pre-map EOD Call/Put Trigger Strikes, Option Symbols & Exact Lot Sizes
    meta_map = {}
    eq_syms = []
    for _, fr in fut_df.iterrows():
        sym = fr["TckrSymb"]
        base_close = float(fr["ClsPric"])
        if base_close <= 0:
            continue

        # Derive exact F&O lot size from Futures Turnover / (Contracts * Price)
        f_vol, f_val = float(fr.get("TtlTradgVol", 0.0)), float(fr.get("TtlTrfVal", 0.0))
        derived_lot = int(round(f_val / (f_vol * base_close))) if (f_vol > 0 and f_val > 0) else 1
        lot_sz = int(fr["NewBrdLotQty"]) if ("NewBrdLotQty" in fr and fr["NewBrdLotQty"] > 0) else max(derived_lot, 1)

        s_opts = opt_df[opt_df["TckrSymb"] == sym]
        ce_o = s_opts[(s_opts["OptnTp"] == "CE") & (s_opts["StrkPric"] >= base_close * 0.99) & (s_opts["StrkPric"] <= base_close * 1.05)].sort_values("OpnIntrst", ascending=False)
        pe_o = s_opts[(s_opts["OptnTp"] == "PE") & (s_opts["StrkPric"] <= base_close * 1.01) & (s_opts["StrkPric"] >= base_close * 0.95)].sort_values("OpnIntrst", ascending=False)
        if ce_o.empty or pe_o.empty:
            continue

        top_ce = ce_o.iloc[0]
        top_pe = pe_o.iloc[0]
        exp_str = str(top_ce["XpryDt"])
        all_exps = sorted(fo_df[fo_df["TckrSymb"].astype(str).str.strip().str.upper() == sym]["XpryDt"].unique())

        ce_fsym = format_fyers_option_symbol(sym, exp_str, top_ce["StrkPric"], "CE", all_exps)
        pe_fsym = format_fyers_option_symbol(sym, exp_str, top_pe["StrkPric"], "PE", all_exps)

        meta_map[sym] = {
            "base_close": base_close, "lot_size": lot_sz,
            "ce_k": fmt_k(top_ce["StrkPric"]), "ce_eod": round(float(top_ce["ClsPric"]), 2), "ce_fsym": ce_fsym,
            "pe_k": fmt_k(top_pe["StrkPric"]), "pe_eod": round(float(top_pe["ClsPric"]), 2), "pe_fsym": pe_fsym
        }
        eq_syms.append(f"NSE:{sym}-EQ")

    # 2. Batch-fetch Live Quotes for all ~200 Stocks
    q_spot = {}
    for i in range(0, len(eq_syms), 50):
        resp = fy_model.quotes({"symbols": ",".join(eq_syms[i:i+50])})
        if resp.get("s") == "ok":
            for item in resp.get("d", []):
                q_spot[item.get("n")] = item.get("v", {})

    # 3. Filter candidates breaking their EOD Call/Put Wall with VWAP & OFA Delta alignment
    triggered_candidates = []
    opt_batch_syms = []
    for sym, m in meta_map.items():
        sv = q_spot.get(f"NSE:{sym}-EQ", {})
        ltp = float(sv.get("lp", 0.0))
        op = float(sv.get("open_price", 0.0))
        hi = float(sv.get("high_price", 0.0))
        lo = float(sv.get("low_price", 0.0))
        vwap = float(sv.get("atp", 0.0))
        vol = float(sv.get("volume", 0.0))
        if ltp <= 0 or hi == lo:
            continue

        chg_pct = ((ltp - m["base_close"]) / m["base_close"]) * 100.0
        clv = (ltp - lo) / (hi - lo)

        if chg_pct >= min_spot_chg and ltp > float(m["ce_k"]) and ltp >= vwap and clv >= 0.65:
            triggered_candidates.append((sym, "BULLISH_CE", ltp, op, hi, lo, vwap, vol, chg_pct, clv, m))
            opt_batch_syms.append(m["ce_fsym"])
        elif chg_pct <= -min_spot_chg and ltp < float(m["pe_k"]) and ltp <= vwap and clv <= 0.35:
            triggered_candidates.append((sym, "BEARISH_PE", ltp, op, hi, lo, vwap, vol, chg_pct, clv, m))
            opt_batch_syms.append(m["pe_fsym"])

    if not triggered_candidates:
        return pd.DataFrame()

    # 4. Batch-fetch Option Quotes for triggered stocks
    q_opt = {}
    unique_opts = list(dict.fromkeys(opt_batch_syms))
    for i in range(0, len(unique_opts), 50):
        resp_o = fy_model.quotes({"symbols": ",".join(unique_opts[i:i+50])})
        if resp_o.get("s") == "ok":
            for item in resp_o.get("d", []):
                q_opt[item.get("n")] = item.get("v", {})

    rows = []
    for sym, side, ltp, op, hi, lo, vwap, vol, chg_pct, clv, m in triggered_candidates:
        if side == "BULLISH_CE":
            opt_fsym, trig_k, eod_opt = m["ce_fsym"], f"{m['ce_k']} CE", m["ce_eod"]
            est_delta = int(((ltp - lo) - (hi - ltp)) / (hi - lo) * vol)
            bias_lbl = "🚀 BULLISH SQUEEZE (BUY CE)"
        else:
            opt_fsym, trig_k, eod_opt = m["pe_fsym"], f"{m['pe_k']} PE", m["pe_eod"]
            est_delta = int(((ltp - lo) - (hi - ltp)) / (hi - lo) * vol)
            bias_lbl = "🔻 BEARISH SQUEEZE (BUY PE)"

        ov = q_opt.get(opt_fsym, {})
        opt_ltp = float(ov.get("lp", 0.0))
        if opt_ltp <= 0 or opt_ltp <= eod_opt:
            continue

        opt_jump_pct = round(((opt_ltp - eod_opt) / eod_opt) * 100.0, 1) if eod_opt > 0 else 0.0
        squeeze_score = round(abs(chg_pct) * 10 + opt_jump_pct * 0.5 + (clv * 20 if side == "BULLISH_CE" else (1 - clv) * 20), 1)

        # Pinpoint exact 5m bar when option crossed EOD Green Line
        trig_time = "09:15 IST"
        try:
            h_o = fy_model.history({
                "symbol": opt_fsym, "resolution": "5", "date_format": "1",
                "range_from": session_dt, "range_to": session_dt, "cont_flag": "1"
            }).get("candles", [])
            for c in h_o:
                if float(c[4]) > eod_opt:
                    trig_time = datetime.fromtimestamp(c[0], ist_tz).strftime("%H:%M IST")
                    break
        except Exception:
            pass

        # Setup Status & Anti-Chase Guard
        if opt_jump_pct > 25.0:
            setup_status = f"⚠️ Extended (+{opt_jump_pct:.0f}% — Wait Dip)"
        elif squeeze_score >= 100:
            setup_status = "🔥 PRIME (Score > 100)"
        else:
            setup_status = "✅ Active Entry Zone"

        rows.append({
            "Symbol": sym,
            "Setup_Status": setup_status,
            "Trigger_Time": trig_time,
            "Signal": bias_lbl,
            "Trigger_Strike": trig_k,
            "Spot_Move": f"{m['base_close']:.1f} → {ltp:.1f} ({chg_pct:+.2f}%)",
            "Spot_VWAP": round(vwap, 2),
            "OFA_Est_Delta": f"{est_delta:+,}",
            "Opt_Green_Line_Jump": f"₹{eod_opt} → ₹{opt_ltp} ({opt_jump_pct:+.1f}%)",
            "Lot_Size": m["lot_size"],
            "Squeeze_Score": squeeze_score,
            "_fyers_opt": opt_fsym,
            "_opt_ltp": opt_ltp
        })

    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(by="Squeeze_Score", ascending=False).reset_index(drop=True)
    return out

# ==============================================================================
# UI BLOCK: SEPARATE BOTTOM SECTION FOR 09:20 AM MARKET-WIDE SQUEEZE SCANNER
# ==============================================================================
st.divider()
st.subheader(f"🚨 09:20 AM Market-Wide Gamma Squeeze & OFA Auto-Scanner (Base EOD: {dt})")
st.caption(
    "Scans ALL ~200 F&O stocks in ~4 seconds right after the 09:15–09:20 AM candle closes to catch vertical moves "
    "like MCX (Spot > EOD Wall + Positive OFA Delta + Option > EOD Green Line)."
)

mw1, mw2, mw3, mw4 = st.columns([1.4, 1.3, 1.1, 1.2])
run_mw_btn = mw1.button("🚀 Scan All ~200 F&O Stocks Now", key=f"mw_gamma_btn_{dt}")
mw_sess_dt = mw2.date_input("Session Date", key=f"mw_gamma_dt_{dt}").strftime("%Y-%m-%d")
mw_min_chg = mw3.number_input("Min Spot Move %", min_value=0.3, max_value=5.0, value=1.0, step=0.25, key=f"mw_min_chg_{dt}")
mw_auto = mw4.checkbox("⏱️ Auto-Refresh 15s + Sound", value=False, key=f"mw_auto_{dt}")

mw_cache_key = f"mw_gamma_res_{dt}"
mw_seen_key = f"mw_gamma_seen_{dt}"
if mw_seen_key not in st.session_state:
    st.session_state[mw_seen_key] = set()

if run_mw_btn or mw_auto:
    cid_mw = st.session_state.get("fyers_client_id", "")
    tok_mw = st.session_state.get("fyers_access_token", "")
    if not cid_mw or not tok_mw:
        st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
    else:
        with st.spinner("Scanning all ~200 F&O stocks & option green lines via Fyers..."):
            try:
                from fyers_apiv3 import fyersModel
                fy_mw = fyersModel.FyersModel(client_id=cid_mw.strip(), is_async=False, token=tok_mw.strip(), log_path="")
                st.session_state[mw_cache_key] = scan_all_fo_gamma_squeezes_920am(
                    fy_mw, fo_df, eq_df, dt, mw_sess_dt, min_spot_chg=float(mw_min_chg)
                )
            except Exception as mw_ex:
                st.error(f"Market-Wide Gamma Scanner Error: {mw_ex}")

df_mw = st.session_state.get(mw_cache_key, pd.DataFrame())
if isinstance(df_mw, pd.DataFrame) and not df_mw.empty:
    new_alerts = []
    for _, r in df_mw.iterrows():
        uid = f"{r['Symbol']}_{r['Trigger_Strike']}"
        if uid not in st.session_state[mw_seen_key]:
            st.session_state[mw_seen_key].add(uid)
            new_alerts.append(f"{r['Symbol']} ({r['Trigger_Strike']})")

    if new_alerts:
        st.toast(f"🔥 GAMMA SQUEEZE ALERT: {', '.join(new_alerts)}", icon="🚀")
        st.components.v1.html(
            """<script>
            try {
                const ctx = new (window.AudioContext || window.webkitAudioContext)();
                const osc = ctx.createOscillator();
                osc.type = 'sine';
                osc.frequency.setValueAtTime(980, ctx.currentTime);
                osc.connect(ctx.destination);
                osc.start();
                osc.stop(ctx.currentTime + 0.4);
            } catch(e) {}
            </script>""",
            height=0
        )

    st.success(f"🔥 {len(df_mw)} Active Gamma Squeeze Setups Detected (Ranked by Squeeze Score)!")
    disp_mw = [c for c in df_mw.columns if not c.startswith("_")]
    st.dataframe(df_mw[disp_mw], use_container_width=True, hide_index=True)

    # 1-Click Fyers Option Buy Bar for Triggered Gamma Squeezes
    st.markdown("##### ⚡ 1-Click Option Buy Execution (Triggered Gamma Squeezes)")
    gx1, gx2, gx3, gx4 = st.columns([1.8, 1.0, 1.0, 1.4])
    g_labels = [f"{r['Symbol']} | {r['Trigger_Strike']} (Lot: {r['Lot_Size']} | LTP: ₹{r['_opt_ltp']})" for _, r in df_mw.iterrows()]
    g_idx = gx1.selectbox("Pick Squeeze Setup", range(len(g_labels)), format_func=lambda i: g_labels[i], key=f"mw_ord_sel_{dt}")
    g_pick = df_mw.iloc[g_idx]
    g_lots = gx2.number_input("Lots", min_value=1, max_value=50, value=1, step=1, key=f"mw_ord_lots_{dt}")
    g_mode = gx3.selectbox("Mode", ["🧪 Paper", "🚀 Live Fyers"], key=f"mw_ord_mode_{dt}")
    g_qty = int(g_lots) * int(g_pick["Lot_Size"])

    if gx4.button(f"🟢 BUY {g_qty} Qty ({g_pick['Trigger_Strike']})", key=f"mw_ord_btn_{dt}", use_container_width=True):
        if g_mode.startswith("🧪"):
            st.success(f"🧪 PAPER BUY LOGGED: {g_qty} Qty `{g_pick['_fyers_opt']}` @ ₹{g_pick['_opt_ltp']}")
        else:
            cid_o = st.session_state.get("fyers_client_id", "")
            tok_o = st.session_state.get("fyers_access_token", "")
            from fyers_apiv3 import fyersModel
            fy_o = fyersModel.FyersModel(client_id=cid_o.strip(), is_async=False, token=tok_o.strip(), log_path="")
            res_o = fy_o.place_order(data={
                "symbol": g_pick["_fyers_opt"], "qty": g_qty, "type": 2, "side": 1,
                "productType": "INTRADAY", "limitPrice": 0, "stopPrice": 0,
                "validity": "DAY", "disclosedQty": 0, "offlineOrder": False
            })
            if res_o.get("s") == "ok":
                st.success(f"🚀 LIVE ORDER PLACED! ID: {res_o.get('id')} | `{g_pick['_fyers_opt']}`")
            else:
                st.error(f"❌ Order Rejected: {res_o}")
elif run_mw_btn or mw_auto:
    st.info("No F&O stocks currently clearing their EOD Call/Put wall + Option green line.")

# ==============================================================================
# AUTOMATED PAPER TRADE LEDGER, AUTO-BUY ENGINE & EOD P&L AUDITOR
# ==============================================================================
import os

PAPER_CSV_PATH = "gamma_paper_trades.csv"

def load_paper_trades():
    if os.path.exists(PAPER_CSV_PATH):
        try:
            return pd.read_csv(PAPER_CSV_PATH)
        except Exception:
            pass
    return pd.DataFrame(columns=[
        "Session_Date", "Entry_Time", "Symbol", "Option_Strike", "Fyers_Option",
        "Lots", "Lot_Size", "Total_Qty", "Entry_Price", "SL_Price", "Target_Price",
        "Status", "Exit_Time", "Exit_Price", "PnL_Rs", "PnL_Pct"
    ])

def save_paper_trades(df_trades):
    df_trades.to_csv(PAPER_CSV_PATH, index=False)

st.divider()
st.subheader("📒 Paper Trade Ledger & End-of-Day (EOD) P&L Checker")
st.caption("Automatically logs new signals when 'Auto-Paper Buy' is checked (or click 'Log Paper Buy' manually), then evaluates Target / SL hits at EOD via Fyers 5m candles.")

# 1. Hands-Free Auto-Paper Trade Engine (Logs new qualified signals without clicking)
auto_pt_c1, auto_pt_c2, auto_pt_c3, auto_pt_c4 = st.columns([1.6, 0.8, 0.8, 0.8])
auto_paper_on = auto_pt_c1.checkbox(
    "🤖 Auto-Paper Buy New Signals (No Clicking)",
    value=False,
    key=f"auto_pt_chk_{dt}"
)
auto_only_prime = auto_pt_c2.checkbox("🔥 PRIME Only", value=True, key=f"auto_pt_prime_{dt}")
auto_sl_pct = auto_pt_c3.number_input("Auto SL %", min_value=5, max_value=50, value=25, step=5, key=f"auto_pt_sl_{dt}")
auto_tgt_pct = auto_pt_c4.number_input("Auto Tgt %", min_value=10, max_value=200, value=50, step=10, key=f"auto_pt_tgt_{dt}")

if auto_paper_on and isinstance(df_mw, pd.DataFrame) and not df_mw.empty:
    from datetime import datetime
    import pytz
    ist_now_auto = datetime.now(pytz.timezone("Asia/Kolkata"))
    df_ledger = load_paper_trades()

    existing_keys = set(
        zip(df_ledger["Session_Date"].astype(str), df_ledger["Fyers_Option"].astype(str))
    ) if not df_ledger.empty else set()

    new_auto_rows = []
    for _, r in df_mw.iterrows():
        status_txt = str(r.get("Setup_Status", ""))
        if "Extended" in status_txt:
            continue
        if auto_only_prime and "PRIME" not in status_txt:
            continue

        opt_sym = str(r["_fyers_opt"])
        if (str(mw_sess_dt), opt_sym) in existing_keys:
            continue

        entry_px = round(float(r["_opt_ltp"]), 2)
        if entry_px <= 0:
            continue

        lot_sz = int(r["Lot_Size"])
        new_auto_rows.append({
            "Session_Date": mw_sess_dt,
            "Entry_Time": ist_now_auto.strftime("%H:%M"),
            "Symbol": r["Symbol"],
            "Option_Strike": r["Trigger_Strike"],
            "Fyers_Option": opt_sym,
            "Lots": 1,
            "Lot_Size": lot_sz,
            "Total_Qty": lot_sz,
            "Entry_Price": entry_px,
            "SL_Price": round(entry_px * (1 - auto_sl_pct / 100.0), 2),
            "Target_Price": round(entry_px * (1 + auto_tgt_pct / 100.0), 2),
            "Status": "🟡 OPEN (AUTO)",
            "Exit_Time": "—",
            "Exit_Price": 0.0,
            "PnL_Rs": 0.0,
            "PnL_Pct": 0.0
        })
        existing_keys.add((str(mw_sess_dt), opt_sym))

    if new_auto_rows:
        df_ledger = pd.concat([df_ledger, pd.DataFrame(new_auto_rows)], ignore_index=True)
        save_paper_trades(df_ledger)
        st.toast(f"🤖 Auto-Paper Bought {len(new_auto_rows)} new signal(s)!", icon="📝")

# 2. Manual Paper Trade Entry Bar (Optional override for any specific stock)
if isinstance(df_mw, pd.DataFrame) and not df_mw.empty:
    pt1, pt2, pt3, pt4, pt5 = st.columns([1.8, 0.8, 0.9, 0.9, 1.3])
    pt_labels = [f"{r['Symbol']} | {r['Trigger_Strike']} (LTP: ₹{r['_opt_ltp']} | Lot: {r['Lot_Size']})" for _, r in df_mw.iterrows()]
    pt_idx = pt1.selectbox("Manual Paper Trade Pick", range(len(pt_labels)), format_func=lambda i: pt_labels[i], key=f"pt_sel_{dt}")
    pt_row = df_mw.iloc[pt_idx]

    pt_lots = pt2.number_input("Lots", min_value=1, max_value=50, value=1, step=1, key=f"pt_lots_{dt}")
    pt_sl_pct = pt3.number_input("SL %", min_value=5, max_value=50, value=25, step=5, key=f"pt_sl_{dt}")
    pt_tgt_pct = pt4.number_input("Target %", min_value=10, max_value=200, value=50, step=10, key=f"pt_tgt_{dt}")

    if pt5.button("📝 Log Paper Buy", key=f"pt_add_btn_{dt}", use_container_width=True):
        from datetime import datetime
        import pytz
        ist_now_pt = datetime.now(pytz.timezone("Asia/Kolkata"))
        entry_px = round(float(pt_row["_opt_ltp"]), 2)
        sl_px = round(entry_px * (1 - pt_sl_pct / 100.0), 2)
        tgt_px = round(entry_px * (1 + pt_tgt_pct / 100.0), 2)
        tot_q = int(pt_lots) * int(pt_row["Lot_Size"])

        df_ledger = load_paper_trades()
        new_trade = pd.DataFrame([{
            "Session_Date": mw_sess_dt,
            "Entry_Time": ist_now_pt.strftime("%H:%M"),
            "Symbol": pt_row["Symbol"],
            "Option_Strike": pt_row["Trigger_Strike"],
            "Fyers_Option": pt_row["_fyers_opt"],
            "Lots": int(pt_lots),
            "Lot_Size": int(pt_row["Lot_Size"]),
            "Total_Qty": tot_q,
            "Entry_Price": entry_px,
            "SL_Price": sl_px,
            "Target_Price": tgt_px,
            "Status": "🟡 OPEN",
            "Exit_Time": "—",
            "Exit_Price": 0.0,
            "PnL_Rs": 0.0,
            "PnL_Pct": 0.0
        }])
        df_ledger = pd.concat([df_ledger, new_trade], ignore_index=True)
        save_paper_trades(df_ledger)
        st.success(f"✅ Paper Trade Logged: {pt_row['Symbol']} {pt_row['Trigger_Strike']} ({tot_q} Qty) @ ₹{entry_px} | SL: ₹{sl_px} | Target: ₹{tgt_px}")

# 3. EOD Results Evaluator & Live MTM Updater
df_ledger = load_paper_trades()
if not df_ledger.empty:
    aud1, aud2, aud3 = st.columns([1.6, 1.4, 1.2])
    check_eod_btn = aud1.button("📊 Check Live MTM & EOD Results (Fyers 5m)", key=f"pt_eod_btn_{dt}")
    filter_sess = aud2.selectbox("Filter Date", ["All Dates"] + sorted(df_ledger["Session_Date"].astype(str).unique().tolist(), reverse=True), key=f"pt_filt_{dt}")
    clear_pt_btn = aud3.button("🗑️ Clear Paper History", key=f"pt_clr_{dt}")

    if clear_pt_btn and os.path.exists(PAPER_CSV_PATH):
        os.remove(PAPER_CSV_PATH)
        st.rerun()

    if check_eod_btn:
        cid_pt = st.session_state.get("fyers_client_id", "")
        tok_pt = st.session_state.get("fyers_access_token", "")
        if not cid_pt or not tok_pt:
            st.warning("⚠️ Enter your Fyers App ID & Access Token in the sidebar to evaluate EOD results.")
        else:
            from fyers_apiv3 import fyersModel
            from datetime import datetime
            import pytz
            ist_tz = pytz.timezone("Asia/Kolkata")
            fy_pt = fyersModel.FyersModel(client_id=cid_pt.strip(), is_async=False, token=tok_pt.strip(), log_path="")

            for idx_t, tr in df_ledger.iterrows():
                sess_d = str(tr["Session_Date"])
                opt_s = str(tr["Fyers_Option"])
                ent_t = str(tr["Entry_Time"])
                ent_p = float(tr["Entry_Price"])
                sl_p = float(tr["SL_Price"])
                tgt_p = float(tr["Target_Price"])
                qty_t = int(tr["Total_Qty"])

                h_res = fy_pt.history({
                    "symbol": opt_s, "resolution": "5", "date_format": "1",
                    "range_from": sess_d, "range_to": sess_d, "cont_flag": "1"
                }).get("candles", [])
                if not h_res:
                    continue

                hit_status, exit_t, exit_p = "🟡 OPEN", "—", float(h_res[-1][4])
                for c in h_res:
                    bar_t = datetime.fromtimestamp(c[0], ist_tz).strftime("%H:%M")
                    if bar_t < ent_t:
                        continue
                    bar_hi, bar_lo, bar_cl = float(c[2]), float(c[3]), float(c[4])
                    if bar_lo <= sl_p:
                        hit_status, exit_t, exit_p = "❌ SL HIT", f"{bar_t} IST", sl_p
                        break
                    elif bar_hi >= tgt_p:
                        hit_status, exit_t, exit_p = "✅ TARGET HIT", f"{bar_t} IST", tgt_p
                        break
                    elif bar_t >= "15:20":
                        hit_status, exit_t, exit_p = "🏁 EOD EXIT (3:25 PM)", f"{bar_t} IST", bar_cl
                        break

                pnl_rs = round((exit_p - ent_p) * qty_t, 2)
                pnl_pct = round(((exit_p - ent_p) / ent_p) * 100.0, 1) if ent_p > 0 else 0.0

                df_ledger.at[idx_t, "Status"] = hit_status
                df_ledger.at[idx_t, "Exit_Time"] = exit_t
                df_ledger.at[idx_t, "Exit_Price"] = round(exit_p, 2)
                df_ledger.at[idx_t, "PnL_Rs"] = pnl_rs
                df_ledger.at[idx_t, "PnL_Pct"] = pnl_pct

            save_paper_trades(df_ledger)
            st.success("✅ Updated all paper trades with Fyers 5-minute intraday & EOD outcomes!")

    view_ledger = df_ledger if filter_sess == "All Dates" else df_ledger[df_ledger["Session_Date"].astype(str) == filter_sess]
    if not view_ledger.empty:
        tot_pnl = view_ledger["PnL_Rs"].sum()
        wins = (view_ledger["PnL_Rs"] > 0).sum()
        win_rate = round((wins / len(view_ledger)) * 100, 1)

        m1, m2, m3 = st.columns(3)
        m1.metric("Total Paper Trades", len(view_ledger))
        m2.metric("Win Rate", f"{win_rate}%", f"{wins} Wins / {len(view_ledger) - wins} Losses")
        m3.metric("Net Paper P&L (₹)", f"₹{tot_pnl:+,.2f}")

        st.dataframe(view_ledger, use_container_width=True, hide_index=True)
        st.download_button(
            "📥 Download Paper Trade Journal (.csv)",
            data=view_ledger.to_csv(index=False).encode("utf-8"),
            file_name=f"gamma_paper_journal_{filter_sess}.csv",
            mime="text/csv",
            key=f"pt_dl_{dt}"
        )
else:
    st.info("No paper trades logged yet. Check '🤖 Auto-Paper Buy New Signals' above or click '📝 Log Paper Buy' on any signal.")

if mw_auto:
    import time
    time.sleep(15)
    st.rerun()
