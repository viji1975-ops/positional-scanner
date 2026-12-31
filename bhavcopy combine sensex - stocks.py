import gc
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
    "TradDt", "TckrSymb", "SctySrs", "ISIN", "FinInstrmTp", "FinInstrmNm", "XpryDt", "StrkPric", "OptnTp",
    "OpnPric", "HghPric", "LwPric", "ClsPric", "PrvsClsgPric", "TtlTradgVol", "TtlTrfVal",
    "OpnIntrst", "ChngInOpnIntrst", "NewBrdLotQty"
]

def optimize_df_memory(df):
    for col in df.select_dtypes(include=["float64"]).columns:
        df[col] = pd.to_numeric(df[col], downcast="float")
    for col in df.select_dtypes(include=["int64"]).columns:
        df[col] = pd.to_numeric(df[col], downcast="integer")
    for col in ["TckrSymb", "FinInstrmTp", "OptnTp", "SctySrs", "TradDt", "XpryDt"]:
        if col in df.columns:
            df[col] = df[col].astype("category")
    return df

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

@st.cache_data(max_entries=1, ttl=3600, show_spinner=False)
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
                    df = df[df["FinInstrmTp"].astype(str).isin(["STF", "STO", "IDF", "IDO"])].copy()
                df["TckrSymb"] = df["TckrSymb"].astype(str).str.strip().str.upper()
                df = df[df["TckrSymb"] == "SENSEX"].copy()
                df["Src"] = "BSE"
                fo_list.append(df)
            else:
                df["Src"] = "BSE"
                if "SctySrs" in df.columns:
                    srs = df["SctySrs"].astype(str).str.strip()
                    df = df[srs.isin(["A", "B", "X", "T", "EQ", "BE"])].copy()
                eq_list.append(df)

    for name, raw in nse_blobs:
        for df in read_upload(pd.io.common.BytesIO(raw), name):
            has_fo = "OptnTp" in df.columns or (
                "FinInstrmTp" in df.columns and
                df["FinInstrmTp"].astype(str).isin(["STF", "STO", "IDF", "IDO"]).any()
            )
            if has_fo:
                if "FinInstrmTp" in df.columns:
                    df = df[df["FinInstrmTp"].astype(str).isin(["STF", "STO", "IDF", "IDO"])].copy()
                fo_list.append(df)
            else:
                df["Src"] = "NSE"
                if "SctySrs" in df.columns:
                    df = df[df["SctySrs"].astype(str).str.strip().isin(["EQ", "BE"])].copy()
                eq_list.append(df)

    fo_df = pd.concat(fo_list, ignore_index=True) if fo_list else pd.DataFrame()
    del fo_list
    if not fo_df.empty:
        fo_df["FinInstrmTp"] = fo_df["FinInstrmTp"].astype(str).str.strip()
        fo_df["TckrSymb"] = fo_df["TckrSymb"].astype(str).str.strip().str.upper()
        if "OptnTp" in fo_df.columns:
            fo_df["OptnTp"] = fo_df["OptnTp"].astype(str).str.strip()
        fo_df["TradDt"] = pd.to_datetime(fo_df["TradDt"], format="mixed").dt.strftime("%Y-%m-%d")
        fo_df["XpryDt"] = pd.to_datetime(fo_df["XpryDt"], format="mixed").dt.strftime("%Y-%m-%d")
        fo_df = optimize_df_memory(fo_df)

    if eq_list:
        raw_eq = pd.concat(eq_list, ignore_index=True)
        del eq_list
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
        del raw_eq
        eq_df = optimize_df_memory(eq_df)
    elif not fo_df.empty:
        fut_fallback = fo_df[fo_df["FinInstrmTp"].isin(["STF", "IDF"])].copy()
        if fut_fallback.empty:
            fut_fallback = fo_df.copy()
        fut_fallback = fut_fallback.sort_values(["TradDt", "TckrSymb", "XpryDt"]).drop_duplicates(["TradDt", "TckrSymb"])
        eq_df = pd.DataFrame({
            "TradDt": fut_fallback["TradDt"].astype(str).values,
            "Sym": fut_fallback["TckrSymb"].astype(str).values,
            "High": pd.to_numeric(fut_fallback["HghPric"], errors="coerce").fillna(0.0).astype("float32").values,
            "Low": pd.to_numeric(fut_fallback["LwPric"], errors="coerce").fillna(0.0).astype("float32").values,
            "Close": pd.to_numeric(fut_fallback["ClsPric"], errors="coerce").fillna(0.0).astype("float32").values,
            "Prev": pd.to_numeric(fut_fallback["PrvsClsgPric"], errors="coerce").fillna(0.0).astype("float32").values,
            "Vol": pd.to_numeric(fut_fallback["TtlTradgVol"], errors="coerce").fillna(0.0).astype("float32").values,
            "Val": pd.to_numeric(fut_fallback["TtlTrfVal"], errors="coerce").fillna(0.0).astype("float32").values,
            "Exch": "NSE+BSE-FO"
        })
        del fut_fallback
    else:
        eq_df = pd.DataFrame()

    gc.collect()
    return eq_df, fo_df


@st.cache_data(max_entries=2, ttl=1800, show_spinner=False)
def analyze_institutional_radar(fo_df, target_dt, is_index=False):
    """Detects abnormal Futures OI buildup, Fut OHOL + OI spikes, and Option Writing Walls."""
    if fo_df is None or fo_df.empty or "FinInstrmTp" not in fo_df.columns:
        return pd.DataFrame(), 0, {}

    inst_fut = "IDF" if is_index else "STF"
    inst_opt = "IDO" if is_index else "STO"

    df = fo_df[fo_df["TradDt"].astype(str) <= target_dt].copy()
    df["TradDt"] = df["TradDt"].astype(str)
    df["XpryDt"] = df["XpryDt"].astype(str)
    df["TckrSymb"] = df["TckrSymb"].astype(str).str.strip().str.upper()

    num_cols = ("OpnPric", "HghPric", "LwPric", "ClsPric", "PrvsClsgPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol", "StrkPric")
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    all_dates = sorted(df["TradDt"].unique())
    fut_df = df[(df["FinInstrmTp"] == inst_fut) & (df["XpryDt"] >= df["TradDt"])].copy()
    if fut_df.empty:
        return pd.DataFrame(), len(all_dates), {}

    fut_df = fut_df.sort_values(["TckrSymb", "TradDt", "XpryDt"]).drop_duplicates(subset=["TckrSymb", "TradDt"], keep="first")

    opt_latest = df[(df["TradDt"] == target_dt) & (df["FinInstrmTp"] == inst_opt) & (df["XpryDt"] > target_dt)].copy()
    if not opt_latest.empty:
        nearest_exp_map = opt_latest.groupby("TckrSymb")["XpryDt"].min().to_dict()
        opt_latest = opt_latest[opt_latest["XpryDt"] == opt_latest["TckrSymb"].map(nearest_exp_map)]

    results = []
    footprint_lookup = {}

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
                    call_wall = (
                        f"{int(top_ce['StrkPric'])} CE "
                        f"[₹{ce_prev:.2f} → ₹{ce_cls:.2f}] "
                        f"(+{int(top_ce['ChngInOpnIntrst']):,})"
                    )
            if not pe_opts.empty:
                top_pe = pe_opts.loc[pe_opts["ChngInOpnIntrst"].idxmax()]
                if top_pe["ChngInOpnIntrst"] > 0:
                    pe_prev = float(top_pe.get("PrvsClsgPric", 0.0))
                    pe_cls = float(top_pe.get("ClsPric", 0.0))
                    put_wall = (
                        f"{int(top_pe['StrkPric'])} PE "
                        f"[₹{pe_prev:.2f} → ₹{pe_cls:.2f}] "
                        f"(+{int(top_pe['ChngInOpnIntrst']):,})"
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

    df_out = pd.DataFrame(results)
    if not df_out.empty:
        df_out = df_out.sort_values(by=["_score", "_oi_spike"], ascending=[False, False]).drop(columns=["_score", "_oi_spike"])
    del df, fut_df, opt_latest
    gc.collect()
    return df_out, len(all_dates), footprint_lookup


def render_institutional_radar_section(fo_df, target_dt, is_index=False, key_prefix="inst"):
    """Renders Tier-1 High-Probability Footprints & All Unusual Institutional Activity tables."""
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

    df_inst, days_loaded, fp_lookup = analyze_institutional_radar(fo_df, target_dt, is_index=is_index)
    if fp_lookup:
        existing_fp = st.session_state.get("bhav_footprints", {})
        existing_fp.update(fp_lookup)
        st.session_state["bhav_footprints"] = existing_fp

    if df_inst.empty:
        st.info(f"No institutional OI/Volume data found for {seg_title} on {target_dt} (requires 3+ uploaded trading days).")
        return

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

    if not df_high_prob.empty:
        st.markdown(f"#### 🎯 High-Probability Institutional Footprints ({len(df_high_prob)} Tier-1 Setups)")
        styled_hp = (
            df_high_prob.style
            .map(style_inst, subset=["Institutional Footprint"])
            .map(style_conf, subset=["Scanner Confluence"])
            .map(lambda v: "color: #00e676; font-weight: bold;" if "Open=Low" in str(v) else ("color: #ff5252; font-weight: bold;" if "Open=High" in str(v) else ""), subset=["Fut OHOL"])
        )
        st.dataframe(styled_hp, width="stretch", hide_index=True)

    st.markdown("#### 📋 All Filtered Institutional Activity")
    styled_inst = (
        df_display_all.style
        .map(style_inst, subset=["Institutional Footprint"])
        .map(style_conf, subset=["Scanner Confluence"])
        .map(lambda v: "color: #00e676; font-weight: bold;" if "Open=Low" in str(v) else ("color: #ff5252; font-weight: bold;" if "Open=High" in str(v) else ""), subset=["Fut OHOL"])
    )
    st.dataframe(styled_inst, width="stretch", hide_index=True)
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

    opts["XpryDt"] = opts["XpryDt"].astype(str)
    valid_exps = opts[opts["XpryDt"] > trade_dt]["XpryDt"] if trade_dt else opts["XpryDt"]
    exp = valid_exps.min() if not valid_exps.empty else opts["XpryDt"].min()
    sub = opts[opts["XpryDt"] == exp].sort_values("StrkPric").reset_index(drop=True)
    all_e = day_fo[(day_fo["TckrSymb"].astype(str).str.strip() == sym) & (day_fo["XpryDt"].astype(str) == exp)]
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
    is_index = sym in ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "SENSEX"]
    gamma_window = 2 if is_index else 4
    dist_pct = abs(spot - raw_wall) / spot if spot > 0 else 1.0
    dte = (pd.to_datetime(exp) - pd.to_datetime(trade_dt)).days if trade_dt else 99
    gamma_flag = f"⚡ Gamma Blast Watch ({dte}d)" if (dte <= gamma_window and dist_pct <= 0.015) else (f"🎯 Near OI Wall ({dist_pct*100:.1f}%)" if dist_pct <= 0.015 else "—")
    target_px = round((2 * ((high_px + low_px + spot) / 3.0) - (low_px if opt_tp == "CE" else high_px)), 2) if (high_px is not None and low_px is not None) else np.nan
    return {"At-The-Money": fmt(sub.loc[atm_i]), "1-Step Out-Of-The-Money": fmt(sub.loc[otm_i]), "Highest OI Buildup Strike": f"{fmt(sub.loc[oi_i])} ({int(sub.loc[oi_i]['ChngInOpnIntrst']):+,} OI)", "OI_Wall": f"{wall_strike} {opt_tp}", "Gamma_Watch": gamma_flag, "PCR": pcr, "Next_Target": target_px}


def scan_option_chain_breakouts(d_fo, d_eq, trade_dt, min_turnover_cr=100.0, top_n=20):
    if d_fo.empty or "OptnTp" not in d_fo.columns:
        return pd.DataFrame()
    sto = d_fo[(d_fo["XpryDt"].astype(str) > trade_dt) & (d_fo["OptnTp"].isin(["CE", "PE"])) & (d_fo.get("FinInstrmTp", "STO") == "STO")].copy()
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

        near_exp = str(grp["XpryDt"].min())
        sub = grp[grp["XpryDt"].astype(str) == near_exp]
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
    opts = day_fo[(day_fo["TckrSymb"].astype(str).str.strip() == sym) & (day_fo["OptnTp"].isin(["CE", "PE"])) & (day_fo["XpryDt"].astype(str) > trade_dt)].copy()
    if opts.empty:
        return None
    exp = str(opts["XpryDt"].min())
    sub = opts[opts["XpryDt"].astype(str) == exp].copy()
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
        p_sub = prev_fo[(prev_fo["TckrSymb"].astype(str).str.strip() == sym) & (prev_fo["XpryDt"].astype(str) == exp) & (prev_fo["OptnTp"].isin(["CE", "PE"]))]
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
    exp = str(strad_row["Expiry"])
    w_shift = str(strad_row["OI_Wall_Shift (T-1 → T)"])
    sq_txt = str(strad_row["Writer_Squeeze_Trap"])
    exp_rng = str(strad_row["Expected_Range"])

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

    sq_strike, sq_pct = 0.0, 0.0
    if has_ce_sq or has_pe_sq:
        try:
            after_colon = sq_txt.split(":")[1].strip()
            sq_strike = float(after_colon.split()[0])
            pct_str = after_colon.split("(+")[1].split("%")[0]
            sq_pct = float(pct_str)
        except Exception:
            pass

    if (has_pe_sq and (res_up or sup_up)) or (has_ce_sq and (sup_dn or res_dn)):
        return {
            "Conviction": "⛔ Conflicting / No-Trade",
            "Bias_Action": "AVOID / WAIT",
            "Symbol": sym,
            "Spot": round(spot, 2),
            "Squeeze_&_Wall": f"{sq_txt if sq_txt != '—' else ''} | {w_shift}".strip(" |"),
            "Tradable_Strike": "—",
            "Key_Spot_Trigger": 0.0,
            "Fyers_Opt_Sym": "",
            "EOD_Opt_Close": 0.0,
            "Trigger_Condition": "Mixed Squeeze vs OI Wall Shift — Skip",
            "Expected_Mid": "—",
            "Lot_Size": 500,
            "_rank": 0
        }

    if has_ce_sq or res_up or sup_up:
        direction = "CE"
        bias_lbl = "🟢 Buy CE"
    elif has_pe_sq or sup_dn or res_dn:
        direction = "PE"
        bias_lbl = "🔴 Buy PE"
    else:
        return None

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

    sub_o = active_fo_day[
        (active_fo_day["TckrSymb"].astype(str).str.strip() == sym) &
        (active_fo_day["XpryDt"].astype(str) == exp) &
        (active_fo_day["OptnTp"].astype(str) == direction)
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
    all_exps = sorted(active_fo_day[active_fo_day["TckrSymb"].astype(str).str.strip() == sym]["XpryDt"].astype(str).unique())
    fyers_opt_sym = format_fyers_option_symbol(sym, exp, chosen_row["StrkPric"], direction, all_exps)

    lot_sz = 500
    for lcol in ["NewBrdLotQty", "BrdLotQty", "MinLotQty"]:
        if lcol in chosen_row and pd.notna(chosen_row[lcol]) and int(chosen_row[lcol]) > 0:
            lot_sz = int(chosen_row[lcol])
            break

    pdh = float(eq_day_row["High"]) if eq_day_row is not None else spot
    pdl = float(eq_day_row["Low"]) if eq_day_row is not None else spot
    if direction == "CE":
        key_lvl = round(max(pdh, res_curr if (res_curr > 0 and spot >= res_curr * 0.98) else pdh), 2)
        trig_txt = f"Spot > {key_lvl} (PDH/Wall) + Opt > 9:30 ORH & VWAP"
    else:
        key_lvl = round(min(pdl, sq_strike if (sq_strike > 0 and sq_strike <= spot) else pdl), 2)
        trig_txt = f"Spot < {key_lvl} (PDL/Trap) + Opt > 9:30 ORH & VWAP"
# ==============================================================================
# AUTOMATED INDEX EOD TRAP & FYERS EXECUTION HELPERS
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
    exch = "BSE" if sym in ("SENSEX", "BANKEX") else "NSE"
    dt_exp = pd.to_datetime(expiry_str)
    yy = dt_exp.strftime("%y")
    k_str = str(int(strike)) if float(strike).is_integer() else str(round(float(strike), 2))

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
    dt_exp = pd.to_datetime(expiry_str)
    yymmdd = dt_exp.strftime("%y%m%d")
    k_str = str(int(strike)) if float(strike).is_integer() else str(round(float(strike), 2))
    if sym == "SENSEX":
        return f"BSE:BSX{yymmdd}C{k_str}", f"BSE:BSX{yymmdd}P{k_str}"
    exch = "BSE" if sym == "BANKEX" else "NSE"
    return f"{exch}:{sym}{yymmdd}C{k_str}", f"{exch}:{sym}{yymmdd}P{k_str}"

def build_tv_multi_index_export(active_fo, near_idx_df, selected_strikes_dict):
    wl_lines, fyers_rows, pine_entries = [], [], []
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

        all_exps = sorted(sub["XpryDt"].astype(str).dropna().unique())
        near_exp = all_exps[0]
        sub = sub[sub["XpryDt"].astype(str) == near_exp].copy()

        dt_exp = pd.to_datetime(near_exp)
        same_month_exps = [e for e in all_exps if pd.to_datetime(e).year == dt_exp.year and pd.to_datetime(e).month == dt_exp.month]
        is_monthly = (near_exp == max(same_month_exps)) and (dt_exp.day >= 22)

        exch_fy = "BSE" if idx_sym in ("SENSEX", "BANKEX") else "NSE"
        yy = dt_exp.strftime("%y")
        exp_code = f"{yy}{dt_exp.strftime('%b').upper()}" if is_monthly else f"{yy}{fyers_m_codes[dt_exp.month]}{dt_exp.strftime('%d')}"

        sub["Strk_Float"] = pd.to_numeric(sub["StrkPric"], errors="coerce").round(2)
        target_floats = [round(float(x), 2) for x in strikes]
        sub = sub[sub["Strk_Float"].isin(target_floats)].sort_values(["Strk_Float", "OptnTp"])
        if sub.empty:
            continue

        sub["Chg%"] = np.where(sub["PrvsClsgPric"] > 0, ((sub["ClsPric"] - sub["PrvsClsgPric"]) / sub["PrvsClsgPric"]) * 100, 0.0)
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
            pine_entries.append(f"{idx_sym}_{k_val}_{str(r['OptnTp']).strip()}:{round(float(r['ClsPric']), 2)}:{int(r['ChngInOpnIntrst'])}:{r['Act_Tag']}")

    fyers_csv = ",".join([r["Symbol"] for r in fyers_rows]) if fyers_rows else ""
    return "\n".join(wl_lines), fyers_csv, ",".join(pine_entries)

# ==============================================================================
# 3:00 PM – 3:30 PM BTST INSTITUTIONAL SELLER-TRAP SCANNER (INDICES)
# ==============================================================================
def run_315pm_btst_trap_scanner(fy_model, active_fo, near_idx_df, base_dt, replay_date=None, enforce_ema_vwap=True, full_fo_df=None):
    from datetime import datetime
    import pytz

    ist_tz = pytz.timezone("Asia/Kolkata")
    ist_now = datetime.now(ist_tz)
    target_session_dt = replay_date if replay_date else ist_now.strftime("%Y-%m-%d")
    is_replay = bool(replay_date)

    target_indices = [i for i in ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX"] if i in near_idx_df["TckrSymb"].astype(str).values]
    if not target_indices:
        return pd.DataFrame()

    spot_syms = [INDEX_SPOT_FYERS[i] for i in target_indices if i in INDEX_SPOT_FYERS]
    spot_live_map = {}

    if not is_replay:
        q_spot = fy_model.quotes({"symbols": ",".join(spot_syms)})
        if q_spot.get("s") == "ok":
            for item in q_spot.get("d", []):
                v = item.get("v", {})
                spot_live_map[item.get("n")] = {"lp": float(v.get("lp", 0.0)), "atp": float(v.get("atp", 0.0))}
    else:
        for idx_s in target_indices:
            fs_sp = INDEX_SPOT_FYERS.get(idx_s)
            if not fs_sp:
                continue
            h_sp = fy_model.history({
                "symbol": fs_sp, "resolution": "5", "date_format": "1",
                "range_from": target_session_dt, "range_to": target_session_dt, "cont_flag": "1"
            }).get("candles", [])
            c_315 = [c for c in h_sp if datetime.fromtimestamp(c[0], ist_tz).strftime("%H:%M") <= "15:10"] or h_sp
            if c_315:
                typ_vwap = sum((float(x[2]) + float(x[3]) + float(x[4])) / 3.0 for x in c_315) / len(c_315)
                spot_live_map[fs_sp] = {"lp": float(c_315[-1][4]), "atp": round(typ_vwap, 2)}

    bnf_data = spot_live_map.get("NSE:NIFTYBANK-INDEX", {})
    bnf_lp, bnf_atp = bnf_data.get("lp", 0.0), bnf_data.get("atp", 0.0)
    bnf_prev = float(near_idx_df.loc[near_idx_df["TckrSymb"].astype(str) == "BANKNIFTY", "ClsPric"].iloc[0]) if "BANKNIFTY" in near_idx_df["TckrSymb"].astype(str).values else 0.0
    bnf_weak = (bnf_lp > 0 and bnf_prev > 0 and bnf_lp < bnf_prev) or (bnf_lp > 0 and bnf_atp > 0 and bnf_lp < bnf_atp)
    bnf_strong = (bnf_lp > 0 and bnf_prev > 0 and bnf_lp > bnf_prev) and (bnf_atp <= 0 or bnf_lp >= bnf_atp)

    def eval_option_trend_315(opt_fsym, fallback_ltp, dte_days=2):
        px_315, ema20_val, vwap_val, trend_ok, fade_flag, absorb_flag = fallback_ltp, 0.0, 0.0, False, False, False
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
                    day_hi, day_lo = float(highs.max()), float(lows.min())
                    fade_flag = (px_315 < day_hi * 0.80) and (float(closes.iloc[-1]) < float(closes.iloc[-3]))
                    absorb_flag = (px_315 > day_lo * 1.08) and (float(closes.iloc[-1]) >= float(closes.iloc[-3]))
        except Exception:
            pass
        return px_315, ema20_val, vwap_val, trend_ok, fade_flag, absorb_flag

    hist_bhav_day = full_fo_df[full_fo_df["TradDt"].astype(str) == target_session_dt].copy() if (is_replay and full_fo_df is not None and not full_fo_df.empty) else pd.DataFrame()

    results = []
    for idx_sym in target_indices:
        fsym_spot = INDEX_SPOT_FYERS.get(idx_sym)
        live_spot = spot_live_map.get(fsym_spot, {}).get("lp", 0.0)
        if live_spot <= 0:
            continue

        sub_eod = active_fo[
            (active_fo["FinInstrmTp"] == "IDO") &
            (active_fo["TckrSymb"].astype(str).str.strip() == idx_sym) &
            (active_fo["OptnTp"].isin(["CE", "PE"]))
        ].copy()
        if sub_eod.empty:
            continue

        valid_exps = sorted([e for e in sub_eod["XpryDt"].astype(str).unique() if e > target_session_dt])
        if not valid_exps:
            continue
        near_exp = valid_exps[0]
        dte_days = int((pd.to_datetime(near_exp) - pd.to_datetime(target_session_dt)).days)

        sub_eod = sub_eod[sub_eod["XpryDt"].astype(str) == near_exp].copy()
        sub_eod["Strk_F"] = pd.to_numeric(sub_eod["StrkPric"], errors="coerce").round(2)
        all_exps_sym = sorted(active_fo[active_fo["TckrSymb"].astype(str).str.strip() == idx_sym]["XpryDt"].astype(str).unique())

        sub_hist_oi = pd.DataFrame()
        if not hist_bhav_day.empty:
            sub_hist_oi = hist_bhav_day[
                (hist_bhav_day["FinInstrmTp"] == "IDO") &
                (hist_bhav_day["TckrSymb"].astype(str).str.strip() == idx_sym) &
                (hist_bhav_day["XpryDt"].astype(str) == near_exp) &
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

        merged = pd.merge(sub_eod[["Strk_F", "OptnTp", "ClsPric", "OpnIntrst", "TtlTrfVal"]], df_live_oc, on=["Strk_F", "OptnTp"], how="inner")
        if merged.empty:
            continue

        merged["EOD_Close"] = pd.to_numeric(merged["ClsPric"], errors="coerce").fillna(0.0)
        merged["EOD_OI"] = pd.to_numeric(merged["OpnIntrst"], errors="coerce").fillna(0.0)
        merged["OI_Diff_vs_EOD"] = merged["Live_OI"] - merged["EOD_OI"]
        merged["Live_Turnover_Est"] = merged["Live_LTP"] * merged["Live_Vol"]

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

        _, _, _, _, late_ce_fade, _ = eval_option_trend_315(top_ce["Fyers_Sym"], float(top_ce["Live_LTP"]), dte_days)
        _, _, _, _, late_pe_fade, _ = eval_option_trend_315(top_pe["Fyers_Sym"], float(top_pe["Live_LTP"]), dte_days)
        pe_315_px, pe_ema20, pe_vwap, pe_trend_ok, _, late_pe_absorb = eval_option_trend_315(top_pe_write["Fyers_Sym"], float(top_pe_write["Live_LTP"]), dte_days)
        ce_w_315_px, ce_ema20, ce_vwap, ce_trend_ok, _, late_ce_absorb = eval_option_trend_315(top_ce_write["Fyers_Sym"], float(top_ce_write["Live_LTP"]), dte_days)

        fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)
        spot_buffer_to_pe = round(live_spot - float(top_pe_write["Strk_F"]), 2)
        spot_buffer_to_ce = round(float(top_ce_write["Strk_F"]) - live_spot, 2)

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

        if bear_score >= bull_score:
            trap_score, reasons = bear_score, bear_reasons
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
            trap_score, reasons = bull_score, bull_reasons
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
# 3:00 PM – 3:30 PM F&O STOCKS BTST SELLER-TRAP SCANNER
# ==============================================================================
def run_315pm_stock_btst_scanner(fy_model, d_fo_base, d_eq_base, base_dt, top_n=10, replay_date=None, enforce_ema_vwap=True, full_fo_df=None):
    from datetime import datetime
    import pytz

    ist_tz = pytz.timezone("Asia/Kolkata")
    ist_now = datetime.now(ist_tz)
    target_session_dt = replay_date if replay_date else ist_now.strftime("%Y-%m-%d")
    is_replay = bool(replay_date)

    if d_fo_base is None or d_fo_base.empty or "FinInstrmTp" not in d_fo_base.columns:
        return pd.DataFrame()

    sto_base = d_fo_base[
        (d_fo_base["FinInstrmTp"].astype(str).str.strip() == "STO") &
        (d_fo_base["OptnTp"].astype(str).str.strip().isin(["CE", "PE"])) &
        (d_fo_base["XpryDt"].astype(str) > target_session_dt)
    ].copy()
    if sto_base.empty:
        return pd.DataFrame()

    sto_base["Sym"] = sto_base["TckrSymb"].astype(str).str.strip().str.upper()
    sto_base["TtlTrfVal"] = pd.to_numeric(sto_base["TtlTrfVal"], errors="coerce").fillna(0.0)
    top_syms = sto_base.groupby("Sym")["TtlTrfVal"].sum().nlargest(top_n).index.tolist()
    if not top_syms:
        return pd.DataFrame()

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
            c_315 = [c for c in h_sp if datetime.fromtimestamp(c[0], ist_tz).strftime("%H:%M") <= "15:10"] or h_sp
            if c_315:
                typ_vwap = sum((float(x[2]) + float(x[3]) + float(x[4])) / 3.0 for x in c_315) / len(c_315)
                spot_map[s] = {"lp": float(c_315[-1][4]), "atp": round(typ_vwap, 2)}

    hist_bhav_day = full_fo_df[full_fo_df["TradDt"].astype(str) == target_session_dt].copy() if (is_replay and full_fo_df is not None and not full_fo_df.empty) else pd.DataFrame()

    def eval_stk_opt_315(opt_fsym, fallback_ltp, dte_days):
        px_315, ema20_val, vwap_val, trend_ok, fade_flag, absorb_flag = fallback_ltp, 0.0, 0.0, False, False, False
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

    stock_candidates, batch_opt_syms = {}, []
    for sym in top_syms:
        sp_info = spot_map.get(sym, {})
        live_spot = sp_info.get("lp", 0.0)
        if live_spot <= 0:
            continue
        sub_s = sto_base[sto_base["Sym"] == sym].copy()
        valid_exps = sorted([e for e in sub_s["XpryDt"].astype(str).unique() if e > target_session_dt])
        if not valid_exps:
            continue
        near_exp = valid_exps[0]
        dte_days = int((pd.to_datetime(near_exp) - pd.to_datetime(target_session_dt)).days)
        sub_s = sub_s[sub_s["XpryDt"].astype(str) == near_exp].copy()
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

        top_ce_r = ce_sub.sort_values(["EOD_OIChg", "TtlTrfVal"], ascending=False).iloc[0]
        top_pe_r = pe_sub.sort_values(["EOD_OIChg", "TtlTrfVal"], ascending=False).iloc[0]
        all_exps_s = sorted(d_fo_base[d_fo_base["TckrSymb"].astype(str).str.strip() == sym]["XpryDt"].astype(str).unique())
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

    opt_live_quotes = {}
    if batch_opt_syms:
        q_opt = fy_model.quotes({"symbols": ",".join(list(dict.fromkeys(batch_opt_syms)))})
        if q_opt.get("s") == "ok":
            for item in q_opt.get("d", []):
                v = item.get("v", {})
                opt_live_quotes[item.get("n")] = {"lp": float(v.get("lp", 0.0)), "oi": float(v.get("oi", 0.0))}

    results = []
    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)

    for sym, info in stock_candidates.items():
        live_spot, spot_vwap, near_exp, dte_days = info["live_spot"], info["spot_vwap"], info["expiry"], info["dte"]
        ce_r, pe_r, ce_fsym, pe_fsym = info["ce_row"], info["pe_row"], info["ce_fsym"], info["pe_fsym"]
        ce_oi_diff, pe_oi_diff = float(ce_r["EOD_OIChg"]), float(pe_r["EOD_OIChg"])

        if is_replay and not hist_bhav_day.empty:
            h_sub = hist_bhav_day[(hist_bhav_day["TckrSymb"].astype(str).str.strip() == sym) & (hist_bhav_day["XpryDt"].astype(str) == near_exp)].copy()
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
            bull_reasons.append("Spot < VWAP")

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
    sub = active_fo[
        (active_fo["FinInstrmTp"] == "IDO") &
        (active_fo["TckrSymb"].astype(str).str.strip() == idx_sym) &
        (active_fo["XpryDt"].astype(str) == exp_dt) &
        (active_fo["OptnTp"].isin(["CE", "PE"]))
    ].copy()
    if sub.empty:
        return None

    sub["Strk_Clean"] = sub["StrkPric"].apply(lambda x: int(x) if float(x).is_integer() else round(float(x), 2))
    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)

    ce_all = sub[sub["OptnTp"] == "CE"]
    pe_all = sub[sub["OptnTp"] == "PE"]
    if ce_all.empty or pe_all.empty:
        return None
    ce_wall_full = fmt_k(ce_all.loc[ce_all["OpnIntrst"].idxmax(), "StrkPric"])
    pe_wall_full = fmt_k(pe_all.loc[pe_all["OpnIntrst"].idxmax(), "StrkPric"])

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

    all_exps = sorted(active_fo[active_fo["TckrSymb"].astype(str).str.strip() == idx_sym]["XpryDt"].astype(str).unique())
    if idx_sym in ("SENSEX", "BANKEX") and "FinInstrmNm" in top_ce and pd.notna(top_ce["FinInstrmNm"]):
        ce_fsym = f"BSE:{str(top_ce['FinInstrmNm']).strip()}"
        pe_fsym = f"BSE:{str(top_pe['FinInstrmNm']).strip()}"
    else:
        ce_fsym = format_fyers_option_symbol(idx_sym, exp_dt, top_ce["StrkPric"], "CE", all_exps)
        pe_fsym = format_fyers_option_symbol(idx_sym, exp_dt, top_pe["StrkPric"], "PE", all_exps)

    return {
        "idx": idx_sym, "expiry": exp_dt,
        "ce_strike": fmt_k(top_ce["StrkPric"]), "ce_eod_close": round(float(top_ce["ClsPric"]), 2),
        "ce_oi_chg": int(top_ce["ChngInOpnIntrst"]), "ce_writing": bool(top_ce["Is_Writing"]), "ce_fsym": ce_fsym,
        "pe_strike": fmt_k(top_pe["StrkPric"]), "pe_eod_close": round(float(top_pe["ClsPric"]), 2),
        "pe_oi_chg": int(top_pe["ChngInOpnIntrst"]), "pe_writing": bool(top_pe["Is_Writing"]), "pe_fsym": pe_fsym,
        "ce_wall": ce_wall_full, "pe_wall": pe_wall_full,
    }


def evaluate_index_playbook(trap_info, ce_ltp, pe_ltp, ce_15m_close=None, pe_15m_close=None):
    ce_line, pe_line = trap_info["ce_eod_close"], trap_info["pe_eod_close"]
    ce_above, pe_above = ce_ltp > ce_line, pe_ltp > pe_line

    if ce_above and not pe_above:
        regime = "🟢 BULLISH SQUEEZE (CE Above EOD Line | PE Below EOD Line)"
        action, target_sym, strike_lbl = "BUY_CE", trap_info["ce_fsym"], f"{trap_info['ce_strike']} CE"
        eod_line, live_px = ce_line, ce_ltp
        c15_ok = (ce_15m_close is not None and ce_15m_close > ce_line)
    elif pe_above and not ce_above:
        regime = "🔴 BEARISH BREAKDOWN (PE Above EOD Line | CE Below EOD Line)"
        action, target_sym, strike_lbl = "BUY_PE", trap_info["pe_fsym"], f"{trap_info['pe_strike']} PE"
        eod_line, live_px = pe_line, pe_ltp
        c15_ok = (pe_15m_close is not None and pe_15m_close > pe_line)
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

    dist_pct = ((live_px - eod_line) / eod_line * 100) if eod_line > 0 else 0.0
    return {
        "regime": regime, "action": action, "strike_lbl": strike_lbl, "target_sym": target_sym,
        "eod_line": eod_line, "live_px": round(live_px, 2), "dist_pct": round(dist_pct, 2),
        "c15_ok": c15_ok,
        "entry_zone": f"₹{round(eod_line * 1.02, 2)} – ₹{round(eod_line * 1.12, 2)} (Retest near ₹{eod_line})",
        "stop_loss": round(eod_line * 0.96, 2),
        "target_1": round(eod_line * 1.30, 2),
        "target_2": round(eod_line * 1.50, 2),
        "chase_guard": dist_pct > 35.0
    }


def rank_top_fo_stocks(active_fo, top_n=8, eq_ref_df=None):
    if active_fo is None or active_fo.empty:
        return pd.DataFrame(), {}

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

    sto = active_fo[(active_fo["FinInstrmTp"] == "STO") & (active_fo["OptnTp"].isin(["CE", "PE"]))].copy()
    if sto.empty:
        return pd.DataFrame(), {}

    sto["Sym"] = sto["TckrSymb"].astype(str).str.strip()
    sto["XpryDt"] = sto["XpryDt"].astype(str)
    sto["Chg%"] = np.where(sto["PrvsClsgPric"] > 0, ((sto["ClsPric"] - sto["PrvsClsgPric"]) / sto["PrvsClsgPric"]) * 100, 0.0)
    sto["Is_Writing"] = (sto["Chg%"] < 0) & (sto["ChngInOpnIntrst"] > 0)

    near_exps = sto.groupby("Sym")["XpryDt"].min().reset_index().rename(columns={"XpryDt": "NearExp"})
    sto = sto.merge(near_exps, on="Sym")
    sto = sto[sto["XpryDt"] == sto["NearExp"]].copy()

    sto["True_Spot"] = sto["Sym"].map(spot_lookup).fillna(sto.get("UndrlygPric", 0.0)).astype(float)
    sto = sto[(sto["True_Spot"] > 0) & (sto["StrkPric"] >= sto["True_Spot"] * 0.96) & (sto["StrkPric"] <= sto["True_Spot"] * 1.04)].copy()

    lot_col = next((c for c in ["NewBrdLotQty", "BrdLotQty", "MinLotQty"] if c in sto.columns), None)
    rows, trap_map = [], {}
    fmt_k = lambda v: int(v) if float(v).is_integer() else round(float(v), 2)

    for sym, grp in sto.groupby("Sym"):
        tot_val_cr = grp["TtlTrfVal"].sum() / 1e7 if "TtlTrfVal" in grp.columns else 0.0
        net_otm_oi_chg = int(grp["ChngInOpnIntrst"].sum())
        if net_otm_oi_chg <= 0:
            continue

        ce_g, pe_g = grp[grp["OptnTp"] == "CE"], grp[grp["OptnTp"] == "PE"]
        if ce_g.empty or pe_g.empty:
            continue

        ce_wr, pe_wr = ce_g[ce_g["Is_Writing"]], pe_g[pe_g["Is_Writing"]]
        top_ce = (ce_wr if not ce_wr.empty else ce_g).sort_values("ChngInOpnIntrst", ascending=False).iloc[0]
        top_pe = (pe_wr if not pe_wr.empty else pe_g).sort_values("ChngInOpnIntrst", ascending=False).iloc[0]

        lot_qty = int(top_ce[lot_col]) if (lot_col and pd.notna(top_ce[lot_col]) and int(top_ce[lot_col]) > 0) else 500
        exp_str = str(top_ce["NearExp"])
        all_exps = sorted(active_fo[active_fo["TckrSymb"].astype(str).str.strip() == sym]["XpryDt"].astype(str).unique())
        ce_fsym = format_fyers_option_symbol(sym, exp_str, top_ce["StrkPric"], "CE", all_exps)
        pe_fsym = format_fyers_option_symbol(sym, exp_str, top_pe["StrkPric"], "PE", all_exps)

        spot_v = round(float(top_ce["True_Spot"]), 2)
        score = round((tot_val_cr * 0.4) + (net_otm_oi_chg / max(lot_qty, 1)) * 0.6, 1)

        rows.append({
            "Stock": sym, "Expiry": exp_str, "Spot": spot_v, "Lot_Size": lot_qty,
            "Turnover_Cr": round(tot_val_cr, 1), "Net_ATM_OI_Chg": net_otm_oi_chg,
            "CE_Trap_Strike": f"{fmt_k(top_ce['StrkPric'])} CE @ ₹{round(float(top_ce['ClsPric']), 2)}",
            "PE_Trap_Strike": f"{fmt_k(top_pe['StrkPric'])} PE @ ₹{round(float(top_pe['ClsPric']), 2)}",
            "Score": score
        })
        trap_map[sym] = {
            "idx": sym, "expiry": exp_str, "lot_size": lot_qty,
            "ce_strike": fmt_k(top_ce["StrkPric"]), "ce_eod_close": round(float(top_ce["ClsPric"]), 2),
            "ce_oi_chg": int(top_ce["ChngInOpnIntrst"]), "ce_fsym": ce_fsym,
            "pe_strike": fmt_k(top_pe["StrkPric"]), "pe_eod_close": round(float(top_pe["ClsPric"]), 2),
            "pe_oi_chg": int(top_pe["ChngInOpnIntrst"]), "pe_fsym": pe_fsym,
        }

    if not rows:
        return pd.DataFrame(), {}
    ranked_df = pd.DataFrame(rows).sort_values(["Turnover_Cr", "Score"], ascending=False).head(top_n).reset_index(drop=True)
    return ranked_df, trap_map
def run_live_morning_scanner(fy_model, eq_df, fo_df, latest_dt, sec_map):
    from datetime import datetime
    import pytz

    ist = pytz.timezone("Asia/Kolkata")
    now = datetime.now(ist)
    cur_mins = now.hour * 60 + now.minute
    open_mins, close_mins = 9 * 60 + 15, 15 * 60 + 30
    mins_elapsed = 375 if (cur_mins < open_mins or cur_mins >= close_mins) else max(cur_mins - open_mins, 5)
    expected_vol_fraction = min(max((mins_elapsed / 375.0) * 1.6, 0.04), 1.0)

    base_eq = eq_df[eq_df["TradDt"].astype(str) == latest_dt].copy()
    if base_eq.empty or fo_df.empty:
        return pd.DataFrame()

    is_fo_fallback = (base_eq["Exch"] == "NSE+BSE-FO").any()
    fut_sub = fo_df[(fo_df["TradDt"].astype(str) == latest_dt) & (fo_df["FinInstrmTp"] == "STF") & (fo_df["XpryDt"].astype(str) > latest_dt)].copy()
    fut_sub = fut_sub.sort_values("XpryDt").drop_duplicates("TckrSymb")
    fo_syms = sorted(fut_sub["TckrSymb"].astype(str).unique())

    lot_map, fut_sym_map = {}, {}
    for _, r in fut_sub.iterrows():
        s = str(r["TckrSymb"])
        dt_e = pd.to_datetime(str(r["XpryDt"]))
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
    day_opts = fo_df[(fo_df["TradDt"].astype(str) == latest_dt) & (fo_df["FinInstrmTp"] == "STO") & (fo_df["XpryDt"].astype(str) > latest_dt)].copy()

    raw_rows = []
    for sym in fo_syms:
        sv = live_data.get(f"NSE:{sym}-EQ", {})
        fv = live_data.get(fut_sym_map[sym], {})
        ltp, atp, raw_vol, fut_ltp = float(sv.get("lp", 0.0)), float(sv.get("atp", 0.0)), float(sv.get("volume", 0.0)), float(fv.get("lp", 0.0))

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
            sub_o = day_opts[(day_opts["TckrSymb"].astype(str) == sym) & (day_opts["OptnTp"].astype(str) == opt_side)]
            strike_pick, fyers_opt_sym, eod_opt_close = "—", "", 0.0
            if not sub_o.empty:
                near_e = str(sub_o["XpryDt"].min())
                sub_e = sub_o[sub_o["XpryDt"].astype(str) == near_e]
                atm_r = sub_e.iloc[(sub_e["StrkPric"] - ltp).abs().argsort()[:1]].iloc[0]
                k_val = int(atm_r["StrkPric"]) if float(atm_r["StrkPric"]).is_integer() else atm_r["StrkPric"]
                strike_pick = f"{k_val} {opt_side}"
                eod_opt_close = round(float(atm_r["ClsPric"]), 2)
                all_exps_s = sorted(sub_o["XpryDt"].astype(str).unique())
                fyers_opt_sym = format_fyers_option_symbol(sym, near_e, atm_r["StrkPric"], opt_side, all_exps_s)

            raw_rows.append({
                "Sym": sym, "Sector": sec_map.get(sym, "Other"),
                "Direction": "BULL" if chg_pct > 0 else "BEAR",
                "Live_LTP": round(ltp, 2), "Chg%": round(chg_pct, 2),
                "Proj_Vol_Spike": round(proj_vol_spike, 2), "Fut_Flow_Signal": fut_sig,
                "VWAP_Aligned": "✅ Above VWAP" if (chg_pct > 0 and vwap_ok) else ("✅ Below VWAP" if vwap_ok else "⚠️ Extended"),
                "Prev_Day_Break": "🚀 PDH Break" if (chg_pct > 0 and pdh_break) else ("🔻 PDL Break" if pdh_break else "Inside Range"),
                "ATM_Option_Pick": strike_pick, "EOD_Opt_Close": eod_opt_close,
                "Lot_Size": lot_sz, "Fyers_Opt_Sym": fyers_opt_sym,
                "_base_score": (min(proj_vol_spike, 6.0) * 5.0) + (15.0 if pdh_break else 0.0) + (10.0 if vwap_ok else 0.0) + fut_pts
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
# ==============================================================================
# MAIN UI: FILE UPLOADERS & SEGMENT SCANNERS
# ==============================================================================
c1, c2, c3 = st.columns(3)

bse_files = c1.file_uploader("1. Upload BSE Bhavcopy (.csv/.zip)", type=["csv", "zip"], accept_multiple_files=True)
nse_files = c2.file_uploader("2. Upload NSE Bhavcopy Equity & F&O (.csv/.zip)", type=["csv", "zip"], accept_multiple_files=True)
sec_file = c3.file_uploader("3. Optional Sector CSV", type=["csv"])

if sec_file:
    sec_df = pd.read_csv(sec_file)
    sec_map = dict(zip(sec_df["TckrSymb"], sec_df["Sector"]))
    del sec_df
else:
    sec_map = SECTORS

if bse_files or nse_files:
    eq_df, fo_df = load_all(
        tuple((f.name, f.getvalue()) for f in bse_files),
        tuple((f.name, f.getvalue()) for f in nse_files)
    )
    st.caption(f"Loaded {len(eq_df)} Equity/Spot rows & {len(fo_df)} F&O rows across {fo_df['TradDt'].nunique() if not fo_df.empty else 0} days.")

    if not eq_df.empty:
        eq_df = eq_df.sort_values(["Sym", "TradDt"]).copy()
        eq_df["TradDt"] = eq_df["TradDt"].astype(str)
        eq_df["Sym"] = eq_df["Sym"].astype(str)
        eq_df["Chg%"] = ((eq_df["Close"] - eq_df["Prev"]) / eq_df["Prev"]) * 100
        eq_df["Vol_Spike"] = eq_df["Vol"] / eq_df.groupby("Sym")["Vol"].transform(lambda x: x.rolling(5, min_periods=1).mean())
        eq_df["Cr"] = eq_df["Val"] / 1e7
        eq_df["CLV"] = np.where((eq_df["High"] - eq_df["Low"]) > 0, (eq_df["Close"] - eq_df["Low"]) / (eq_df["High"] - eq_df["Low"]), 0.5)
        eq_df["Sector"] = eq_df["Sym"].map(sec_map).fillna("Other / F&O")

        dt = st.selectbox("📅 Select Date", sorted(eq_df["TradDt"].unique(), reverse=True))
        d_eq = eq_df[eq_df["TradDt"] == dt].copy()
        d_fo = fo_df[fo_df["TradDt"].astype(str) == dt].copy() if not fo_df.empty else pd.DataFrame()
        if not d_fo.empty:
            d_fo["TradDt"] = d_fo["TradDt"].astype(str)
            d_fo["XpryDt"] = d_fo["XpryDt"].astype(str)

        all_dts_sorted = sorted(eq_df["TradDt"].unique())
        prev_dt = all_dts_sorted[all_dts_sorted.index(dt) - 1] if all_dts_sorted.index(dt) > 0 else None
        prev_fo = fo_df[fo_df["TradDt"].astype(str) == prev_dt].copy() if (prev_dt and not fo_df.empty) else pd.DataFrame()
        if not prev_fo.empty:
            prev_fo["TradDt"] = prev_fo["TradDt"].astype(str)
            prev_fo["XpryDt"] = prev_fo["XpryDt"].astype(str)

        segment = st.radio(
            "🧭 Select Market Segment",
            ["📊 Stocks", "🏛️ Indices (NIFTY / BANKNIFTY / FINNIFTY / MIDCPNIFTY / SENSEX)"],
            horizontal=True
        )

        # ======================================================================
        # SEGMENT 1: INDICES SCANNER
        # ======================================================================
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
                    st.dataframe(near_idx[cols_f].rename(columns=ren_f), width="stretch", hide_index=True)

                    # 9:15 AM MORNING OPEN TRIGGER, ENTRY, STOP-LOSS & TARGET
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
                        width="stretch", hide_index=True, key=f"morning_open_editor_{dt}"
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
                            width="stretch", hide_index=True
                        )

                    st.success("🟢 Index CALL (CE) Strikes, OI Walls & Gamma Watch (Next Active Expiry)")
                    ce_rows = [{"Index": r["TckrSymb"], "Close": r["ClsPric"], "Chg%": round(r["Chg%"], 2), "OI_Signal": r["OI_Signal"], **get_strikes(active_fo, r["TckrSymb"], r["ClsPric"], "CE", r["HghPric"], r["LwPric"], dt)} for _, r in near_idx.iterrows()]
                    st.dataframe(pd.DataFrame(ce_rows), width="stretch", hide_index=True)

                    st.error("🔴 Index PUT (PE) Strikes, OI Walls & Gamma Watch (Next Active Expiry)")
                    pe_rows = [{"Index": r["TckrSymb"], "Close": r["ClsPric"], "Chg%": round(r["Chg%"], 2), "OI_Signal": r["OI_Signal"], **get_strikes(active_fo, r["TckrSymb"], r["ClsPric"], "PE", r["HghPric"], r["LwPric"], dt)} for _, r in near_idx.iterrows()]
                    st.dataframe(pd.DataFrame(pe_rows), width="stretch", hide_index=True)

                    st.divider()
                    st.subheader(f"🔎 Inspect Specific Index Strikes ({dt})")
                    sel_idx = st.selectbox("Select Index to Inspect Option Chain Strikes", near_idx["TckrSymb"].tolist(), key=f"idx_pick_{dt}")
                    idx_opts = active_fo[(active_fo["FinInstrmTp"] == "IDO") & (active_fo["TckrSymb"].astype(str).str.strip() == sel_idx) & (active_fo["OptnTp"].isin(["CE", "PE"]))].copy()

                    near_exp_i, picked_strikes = "", []
                    spot_val = float(near_idx.loc[near_idx["TckrSymb"] == sel_idx, "ClsPric"].iloc[0])

                    if not idx_opts.empty:
                        avail_exps = sorted(idx_opts["XpryDt"].unique())
                        near_exp_i = st.selectbox(f"Select Expiry for {sel_idx}", options=avail_exps, index=0, key=f"exp_pick_{sel_idx}_{dt}")
                        chain = idx_opts[idx_opts["XpryDt"] == near_exp_i].copy()
                        chain["Strk_Int"] = chain["StrkPric"].apply(lambda x: int(x) if float(x).is_integer() else round(float(x), 2))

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
                            st.dataframe(sub_chain[cols_c].rename(columns=ren_c), width="stretch", hide_index=True)

                            if sel_idx in ("NIFTY", "BANKNIFTY", "SENSEX") and not sub_chain.empty:
                                st.session_state[f"saved_strikes_{dt}_{sel_idx}"] = sorted(sub_chain["Strk_Int"].unique().tolist())

                    # TRADINGVIEW 2-CHART LAYOUT + AUTO-SYNCED WATCHLIST & PINE EXPORT
                    st.divider()
                    st.subheader("📺 TradingView 2-Chart Multi-Index Export (NIFTY • BANKNIFTY • SENSEX)")
                    tv_target_indices = [i for i in ["NIFTY", "BANKNIFTY", "SENSEX"] if i in near_idx["TckrSymb"].values]
                    tv_cols = st.columns(max(len(tv_target_indices), 1))
                    tv_selections = {}

                    for col_ui, idx_name in zip(tv_cols, tv_target_indices):
                        idx_sub = active_fo[(active_fo["FinInstrmTp"] == "IDO") & (active_fo["TckrSymb"].astype(str).str.strip() == idx_name) & (active_fo["OptnTp"].isin(["CE", "PE"]))].copy()
                        if not idx_sub.empty:
                            n_exp = idx_sub["XpryDt"].min()
                            idx_sub = idx_sub[idx_sub["XpryDt"] == n_exp].copy()
                            avail_k = sorted([int(x) if float(x).is_integer() else round(float(x), 2) for x in idx_sub["StrkPric"].unique()])
                            sp_v = float(near_idx.loc[near_idx["TckrSymb"] == idx_name, "ClsPric"].iloc[0])
                            saved_k = st.session_state.get(f"saved_strikes_{dt}_{idx_name}", [])
                            valid_saved = [k for k in saved_k if k in avail_k]
                            auto_def = valid_saved if valid_saved else sorted(sorted(avail_k, key=lambda s: abs(float(s) - sp_v))[:3])
                            tv_selections[idx_name] = col_ui.multiselect(
                                f"{idx_name} Strikes ({n_exp})",
                                options=avail_k, default=auto_def,
                                key=f"tv_auto_{idx_name}_{dt}_{hash(tuple(auto_def))}"
                            )

                    tv_wl_txt, fy_wl_csv, tv_pine_str = build_tv_multi_index_export(active_fo, near_idx, tv_selections)
                    if tv_pine_str:
                        st.code(tv_pine_str, language="text")
                        dl_c1, dl_c2 = st.columns(2)
                        dl_c1.download_button("📥 Download TradingView Watchlist (.txt)", data=tv_wl_txt.encode("utf-8"), file_name=f"TV_Options_Watchlist_{dt}.txt", mime="text/plain", key=f"tv_wl_dl_{dt}")
                        dl_c2.download_button("📥 Download FYERS Web Watchlist (.csv)", data=fy_wl_csv.encode("utf-8"), file_name=f"FYERS_Options_Watchlist_{dt}.csv", mime="text/csv", key=f"fy_wl_dl_{dt}")

                    # AUTOMATED INDEX EOD TRAP PLAYBOOK & FYERS EXECUTION ENGINE
                    if near_exp_i:
                        st.divider()
                        st.subheader(f"🤖 Automated Index EOD Trap Playbook & Live Execution ({sel_idx} | {near_exp_i})")
                        trap_scope = st.radio(
                            "🎯 Strike Selection Scope for EOD Seller Trap Detection",
                            ["🎯 Selected Strikes (from Table Above)", "📐 ATM Zone (±1.5% of Spot)"],
                            horizontal=True, key=f"trap_scope_{sel_idx}_{near_exp_i}_{dt}"
                        )
                        scope_code = "selected" if trap_scope.startswith("🎯") else "atm"
                        trap_data = extract_index_eod_traps(active_fo, sel_idx, near_exp_i, spot_px=spot_val, allowed_strikes=picked_strikes, scope_mode=scope_code)

                        if trap_data:
                            t_c1, t_c2, t_c3, t_c4 = st.columns(4)
                            t_c1.metric("Top CE Seller Trap", f"{trap_data['ce_strike']} CE @ ₹{trap_data['ce_eod_close']}", f"OI Chg: {trap_data['ce_oi_chg']:+,}")
                            t_c2.metric("Top PE Seller Trap", f"{trap_data['pe_strike']} PE @ ₹{trap_data['pe_eod_close']}", f"OI Chg: {trap_data['pe_oi_chg']:+,}")
                            t_c3.metric("Major PE Floor Wall", f"{trap_data['pe_wall']} PE")
                            t_c4.metric("Major CE Ceiling Wall", f"{trap_data['ce_wall']} CE")

                    # 3:00 PM – 3:30 PM BTST SELLER-TRAP SCANNER (LIVE + REPLAY)
                    st.divider()
                    st.subheader(f"🕒 3:00 PM – 3:30 PM BTST Seller-Trap Scanner (Base EOD: {dt} vs Fyers)")
                    btst_c1, btst_c2, btst_c3 = st.columns([1.2, 1.3, 1.4])
                    run_btst_btn = btst_c1.button("🚨 Scan 3:15 PM Traps Now", key=f"btst_315_btn_{dt}")
                    use_replay = btst_c2.checkbox("⏪ After-Hours 15:15 IST Replay", value=True, key=f"btst_replay_chk_{dt}")
                    enforce_ema = btst_c3.checkbox("📈 Require Opt > 20-EMA & VWAP", value=True, key=f"btst_ema_chk_{dt}")

                    replay_dt_str = None
                    if use_replay:
                        from datetime import datetime
                        import pytz
                        default_rep = datetime.now(pytz.timezone("Asia/Kolkata")).date()
                        rep_date_obj = st.date_input("📅 Select Session Date to Replay at 15:15 IST", value=default_rep, key=f"btst_rep_date_{dt}")
                        replay_dt_str = rep_date_obj.strftime("%Y-%m-%d")

                    if run_btst_btn:
                        cid_b = st.session_state.get("fyers_client_id", "")
                        tok_b = st.session_state.get("fyers_access_token", "")
                        if not cid_b or not tok_b:
                            st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
                        else:
                            with st.spinner("Analyzing 3:15 PM Traps..."):
                                try:
                                    from fyers_apiv3 import fyersModel
                                    fy_btst = fyersModel.FyersModel(client_id=cid_b.strip(), is_async=False, token=tok_b.strip(), log_path="")
                                    df_btst = run_315pm_btst_trap_scanner(fy_btst, active_fo, near_idx, dt, replay_date=replay_dt_str if use_replay else None, enforce_ema_vwap=enforce_ema, full_fo_df=fo_df)
                                    if not df_btst.empty:
                                        st.dataframe(df_btst, width="stretch", hide_index=True)
                                    else:
                                        st.info("No candle/option chain data returned from Fyers for that date.")
                                except Exception as btst_ex:
                                    st.error(f"3:15 PM BTST Scanner Error: {btst_ex}")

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
                        st.dataframe(pd.DataFrame(idx_wall_rows), width="stretch", hide_index=True)

                    st.divider()
                    st.subheader(f"📐 Index ATM Straddle Expected Move, OI Wall Shift & Squeeze Alerts ({dt})")
                    idx_adv_rows = [res for _, r in near_idx.iterrows() if (res := build_straddle_and_shift(active_fo, prev_fo, r["TckrSymb"], float(r["ClsPric"]), dt)) is not None]
                    if idx_adv_rows:
                        idx_adv_df = pd.DataFrame(idx_adv_rows)
                        st.dataframe(idx_adv_df, width="stretch", hide_index=True)

                    if len(all_dts_sorted) > 1 and not fo_df.empty and "FinInstrmTp" in fo_df.columns:
                        st.divider()
                        first_dt_i, last_dt_i = all_dts_sorted[0], all_dts_sorted[-1]
                        st.subheader(f"📆 Full-Period Index Positional Trend ({first_dt_i} to {last_dt_i})")
                        all_idf = fo_df[fo_df["FinInstrmTp"] == "IDF"].copy()
                        all_idf["TradDt"] = all_idf["TradDt"].astype(str)
                        all_idf["XpryDt"] = all_idf["XpryDt"].astype(str)
                        all_idf["TckrSymb"] = all_idf["TckrSymb"].astype(str).str.strip()
                        near_all_idf = all_idf.sort_values(["TradDt", "TckrSymb", "XpryDt"]).drop_duplicates(["TradDt", "TckrSymb"], keep="first")
                        s_idx = near_all_idf[near_all_idf["TradDt"] == first_dt_i][["TckrSymb", "ClsPric"]].rename(columns={"TckrSymb": "Index", "ClsPric": "Start_Close"})
                        e_idx = near_all_idf[near_all_idf["TradDt"] == last_dt_i][["TckrSymb", "ClsPric"]].rename(columns={"TckrSymb": "Index", "ClsPric": "End_Close"})
                        v_idx = near_all_idf.groupby("TckrSymb", as_index=False)["TtlTradgVol"].mean().rename(columns={"TckrSymb": "Index", "TtlTradgVol": "Avg_Daily_Vol"})
                        idx_period = e_idx.merge(s_idx, on="Index").merge(v_idx, on="Index")
                        idx_period["Period_Return%"] = (((idx_period["End_Close"] - idx_period["Start_Close"]) / idx_period["Start_Close"]) * 100).round(2)
                        st.dataframe(idx_period.sort_values("Period_Return%", ascending=False), width="stretch", hide_index=True)

            render_institutional_radar_section(fo_df, dt, is_index=True, key_prefix="idx_radar")

            st.divider()
            st.header("📈 index1 — Indices Positional & Next-Day Option Scanner")
            idx1_strict = st.checkbox("🔥 Strict / High-Conviction Mode (index1)", value=False, key=f"idx1_strict_{dt}")
            idx1_fut, idx1_opt = compute_scanner_1_tables(fo_df, dt, is_index=True, strict_mode=idx1_strict)
            render_scanner_1_tabs(idx1_fut, idx1_opt, key_prefix=f"index1_{dt}", full_fo_df=fo_df)

        # ======================================================================
        # SEGMENT 2: STOCKS SCANNER
        # ======================================================================
        else:
            if not d_fo.empty and "FinInstrmTp" in d_fo.columns:
                futs = d_fo[d_fo["FinInstrmTp"] == "STF"].groupby("TckrSymb", as_index=False)["ChngInOpnIntrst"].sum()
                futs["TckrSymb"] = futs["TckrSymb"].astype(str)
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
            m_c1, m_c2 = st.columns([1.4, 1.6])
            run_morn_btn = m_c1.button("🚀 Scan All ~180 F&O Stocks Live", key=f"morn_scan_btn_{dt}")
            only_vwap_brk = m_c2.checkbox("🎯 Strict Filter (VWAP + PDH/PDL Break Only)", value=True, key=f"morn_strict_{dt}")

            m_cid = st.session_state.get("fyers_client_id", "")
            m_tok = st.session_state.get("fyers_access_token", "")
            cache_key = f"morn_scan_cache_{dt}"

            if run_morn_btn:
                if not m_cid or not m_tok:
                    st.warning("⚠️ Enter your Fyers App ID & Access Token in the left sidebar first.")
                else:
                    from fyers_apiv3 import fyersModel
                    fy_morn = fyersModel.FyersModel(client_id=m_cid.strip(), is_async=False, token=m_tok.strip(), log_path="")
                    st.session_state[cache_key] = run_live_morning_scanner(fy_morn, eq_df, fo_df, dt, sec_map)

            df_morn = st.session_state.get(cache_key, pd.DataFrame())
            if not df_morn.empty:
                sniper_morn = df_morn[df_morn["VWAP_Aligned"].str.startswith("✅") & (df_morn["Prev_Day_Break"] != "Inside Range")] if only_vwap_brk else df_morn
                top5_df = sniper_morn.head(5) if not sniper_morn.empty else df_morn.head(5)
                disp_cols = [c for c in top5_df.columns if c not in ("Fyers_Opt_Sym", "EOD_Opt_Close")]
                st.markdown("### 🏆 Top 5 Highest-Conviction Morning Picks (Best to Trade)")
                st.dataframe(top5_df[disp_cols], width="stretch", hide_index=True)

            st.subheader(f"🔥 Top 10 Gainers & Losers ({dt})")
            g_col, l_col = st.columns(2)
            g_col.dataframe(liq.nlargest(10, "Chg%")[["Sym", "Exch", "Close", "Chg%", "Vol_Spike", "OI_Signal"]], width="stretch", hide_index=True)
            l_col.dataframe(liq.nsmallest(10, "Chg%")[["Sym", "Exch", "Close", "Chg%", "Vol_Spike", "OI_Signal"]], width="stretch", hide_index=True)

            st.subheader("🏭 Sector Performance (Select a Sector Below to View Stocks)")
            sec_tbl = d_eq.groupby("Sector", as_index=False).agg(Avg_Chg=("Chg%", "mean"), Turnover_Cr=("Cr", "sum"), Adv=("Chg%", lambda x: (x > 0).sum()), Dec=("Chg%", lambda x: (x < 0).sum())).sort_values("Avg_Chg", ascending=False)
            sec_avg_map = dict(zip(sec_tbl["Sector"], sec_tbl["Avg_Chg"]))
            d_eq["Sec_Chg"] = d_eq["Sector"].map(sec_avg_map).fillna(0)
            d_eq["Sector_Check"] = np.where(((d_eq["Chg%"] > 0) & (d_eq["Sec_Chg"] >= 0.3)) | ((d_eq["Chg%"] < 0) & (d_eq["Sec_Chg"] <= -0.3)), "✅ Sector Aligned", "⚠️ Counter-Trend")

            st.dataframe(sec_tbl, width="stretch", hide_index=True)
            chosen = st.selectbox("🔍 Drill-Down: View Constituent Stocks in Sector", sec_tbl["Sector"].tolist(), index=0)
            st.dataframe(d_eq[d_eq["Sector"] == chosen].sort_values("Chg%", ascending=False)[["Sym", "Exch", "Close", "Chg%", "Vol_Spike", "Cr", "OI_Signal"]], width="stretch", hide_index=True)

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
                    st.dataframe(pd.concat([coil_bull[["Sym", "Close", "Chg%", "Range_Ratio", "Vol_Spike", "OI_Signal", "Sector_Check"]], pd.DataFrame([get_strikes(d_fo, r["Sym"], r["Close"], "CE", r["High"], r["Low"], dt) for _, r in coil_bull.iterrows()])], axis=1), width="stretch", hide_index=True)
                else:
                    st.info("No tight bullish coils detected today.")
            with c_b2:
                st.error("🔴 Early Bearish Coil (PE)")
                if not coil_bear.empty:
                    st.dataframe(pd.concat([coil_bear[["Sym", "Close", "Chg%", "Range_Ratio", "Vol_Spike", "OI_Signal", "Sector_Check"]], pd.DataFrame([get_strikes(d_fo, r["Sym"], r["Close"], "PE", r["High"], r["Low"], dt) for _, r in coil_bear.iterrows()])], axis=1), width="stretch", hide_index=True)
                else:
                    st.info("No tight bearish coils detected today.")

            st.markdown("### 🚀 Mode 2: Momentum Continuation")
            bull = liq[(liq["Chg%"] >= 1.5) & (liq["Vol_Spike"] >= 1.5) & (liq["CLV"] >= 0.75)].nlargest(8, "Vol_Spike").reset_index(drop=True)
            bear = liq[(liq["Chg%"] <= -1.5) & (liq["Vol_Spike"] >= 1.5) & (liq["CLV"] <= 0.25)].nlargest(8, "Vol_Spike").reset_index(drop=True)

            st.success("🟢 Momentum BUY (CE)")
            if not bull.empty:
                st.dataframe(pd.concat([bull[["Sym", "Close", "Chg%", "Vol_Spike", "OI_Signal", "Sector_Check"]], pd.DataFrame([get_strikes(d_fo, r["Sym"], r["Close"], "CE", r["High"], r["Low"], dt) for _, r in bull.iterrows()])], axis=1), width="stretch", hide_index=True)
            else:
                st.info("No bullish momentum breakouts detected today.")

            st.error("🔴 Momentum SELL (PE)")
            if not bear.empty:
                st.dataframe(pd.concat([bear[["Sym", "Close", "Chg%", "Vol_Spike", "OI_Signal", "Sector_Check"]], pd.DataFrame([get_strikes(d_fo, r["Sym"], r["Close"], "PE", r["High"], r["Low"], dt) for _, r in bear.iterrows()])], axis=1), width="stretch", hide_index=True)
            else:
                st.info("No bearish momentum breakdowns detected today.")

            st.markdown("### ⚡ Mode 3: Option-Chain Institutional Accumulation")
            opt_breakouts = scan_option_chain_breakouts(d_fo, d_eq, dt, min_turnover_cr=50.0, top_n=20)
            if not opt_breakouts.empty:
                st.dataframe(opt_breakouts, width="stretch", hide_index=True)

            if not d_fo.empty and "OptnTp" in d_fo.columns:
                active_stock_fo = d_fo[(d_fo["XpryDt"] > dt) & (d_fo["OptnTp"].isin(["CE", "PE"]))].copy()
                top_fo_syms = liq.nlargest(20, "Cr")["Sym"].tolist()

                st.divider()
                st.subheader(f"📐 F&O Stocks ATM Straddle Expected Move, OI Wall Shift & Squeeze Alerts ({dt})")
                scan_focus_syms = list(dict.fromkeys(coil_bull["Sym"].tolist() + coil_bear["Sym"].tolist() + bull["Sym"].tolist() + bear["Sym"].tolist() + top_fo_syms[:20]))
                stk_adv_rows = [res for sym in scan_focus_syms if len(sp_vals := d_eq.loc[d_eq["Sym"] == sym, "Close"].values) > 0 and (res := build_straddle_and_shift(active_stock_fo, prev_fo, sym, float(sp_vals[0]), dt)) is not None]
                if stk_adv_rows:
                    stk_adv_df = pd.DataFrame(stk_adv_rows)
                    st.dataframe(stk_adv_df, width="stretch", hide_index=True)

                    conv_rows = []
                    for _, s_r in stk_adv_df.iterrows():
                        eq_r_df = d_eq[d_eq["Sym"] == s_r["Symbol"]]
                        eq_r = eq_r_df.iloc[0] if not eq_r_df.empty else None
                        c_info = classify_straddle_conviction(s_r, active_stock_fo, eq_r, dt)
                        if c_info:
                            conv_rows.append(c_info)

                    if conv_rows:
                        conv_df = pd.DataFrame(conv_rows).sort_values(by=["_rank", "Symbol"], ascending=[False, True]).reset_index(drop=True)
                        hide_conflicts = st.checkbox("🚫 Hide Conflicting / No-Trade Setups", value=True, key=f"hide_conf_{dt}")
                        disp_conv = conv_df[conv_df["_rank"] > 0].copy() if hide_conflicts else conv_df.copy()
                        show_cols = [c for c in ["Conviction", "Bias_Action", "Symbol", "Spot", "Tradable_Strike", "Key_Spot_Trigger", "Squeeze_&_Wall", "Trigger_Condition"] if c in disp_conv.columns]
                        st.dataframe(disp_conv[show_cols], width="stretch", hide_index=True)

                        tradable_conv = conv_df[conv_df["_rank"] >= 2].copy()
                        if not tradable_conv.empty:
                            render_sq_order_bar(tradable_conv, dt)

            render_institutional_radar_section(fo_df, dt, is_index=False, key_prefix="stk_radar")

            st.divider()
            st.header("📈 stocks1 — F&O Stocks Positional & Next-Day Option Scanner")
            stk1_strict = st.checkbox("🔥 Strict / High-Conviction Mode (stocks1)", value=False, key=f"stk1_strict_{dt}")
            stk1_fut, stk1_opt = compute_scanner_1_tables(fo_df, dt, is_index=False, strict_mode=stk1_strict)
            render_scanner_1_tabs(stk1_fut, stk1_opt, key_prefix=f"stocks1_{dt}", full_fo_df=fo_df)

            # 3:00 PM – 3:30 PM F&O STOCKS BTST SELLER-TRAP SCANNER
            st.divider()
            st.subheader(f"🕒 3:00 PM – 3:30 PM F&O Stocks BTST Seller-Trap Scanner (Base EOD: {dt} vs Fyers)")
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
                stk_rep_obj = st.date_input("📅 Select Stock Session Date to Replay at 15:15 IST", value=def_stk_rep, key=f"stk_btst_rep_dt_{dt}")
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
                            fy_sb = fyersModel.FyersModel(client_id=cid_sb.strip(), is_async=False, token=tok_sb.strip(), log_path="")
                            df_stk_btst = run_315pm_stock_btst_scanner(fy_sb, d_fo, d_eq, dt, top_n=int(stk_top_n), replay_date=stk_rep_str if stk_use_replay else None, enforce_ema_vwap=stk_enforce_ema, full_fo_df=fo_df)
                            if not df_stk_btst.empty:
                                st.dataframe(df_stk_btst, width="stretch", hide_index=True)
                            else:
                                st.info("No F&O stock option setups returned for the selected date.")
                        except Exception as sb_ex:
                            st.error(f"Stock 3:15 PM BTST Scanner Error: {sb_ex}")

            # TOP 8 F&O STOCKS EOD TRAP SHORTLIST & LIVE BATCH EXECUTION ENGINE
            st.divider()
            st.subheader(f"🏆 Top 8 F&O Stock Seller Traps & Live Batch Scanner ({dt})")
            top_stocks_df, stock_trap_map = rank_top_fo_stocks(d_fo, top_n=8, eq_ref_df=d_eq)

            if top_stocks_df.empty:
                st.info("No F&O stock option data (`STO`) with positive ATM/OTM OI buildup found for this date.")
            else:
                st.dataframe(top_stocks_df, width="stretch", hide_index=True)

        gc.collect()
else:
    st.info("Upload files above to start.")
