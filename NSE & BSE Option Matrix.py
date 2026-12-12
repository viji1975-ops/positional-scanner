import io
import zipfile
import datetime as dt
import pandas as pd
import streamlit as st
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

try:
    from fyers_apiv3 import fyersModel
    FYERS_OK = True
except Exception:
    FYERS_OK = False

st.set_page_config(page_title="NSE & BSE Option Matrix", layout="wide")

def first_item(seq, default=0.0):
    return next(iter(seq), default) if seq is not None else default

@st.cache_data(show_spinner=False)
def load_bhavcopy(file):
    if file.name.lower().endswith(".zip"):
        with zipfile.ZipFile(file) as z:
            csv_name = first_item([f for f in z.namelist() if f.lower().endswith(".csv")])
            with z.open(csv_name) as f:
                df = pd.read_csv(f, low_memory=False)
    else:
        df = pd.read_csv(file, low_memory=False)
    df.columns = [c.strip() for c in df.columns]
    if "OptnTp" in df.columns:
        df = df[df["OptnTp"].isin(["CE", "PE"])].copy()
    cmap = {
        "TckrSymb": "Symbol", "XpryDt": "Expiry", "StrkPric": "Strike",
        "OptnTp": "OptionType", "OpnPric": "Open", "HghPric": "High",
        "LwPric": "Low", "ClsPric": "Close", "PrvsClsgPric": "PrevClose",
        "LastPric": "LTP", "TtlTradgVol": "Volume", "TtlTrfVal": "Value",
        "UndrlygPric": "UnderlyingClose", "TradDt": "TradeDate"
    }
    df = df.rename(columns={k: v for k, v in cmap.items() if k in df.columns})
    df["Symbol"] = df["Symbol"].astype(str).str.strip().replace({"BSX": "SENSEX"})
    df["Strike"] = pd.to_numeric(df["Strike"], errors="coerce")
    for col in ["Open", "High", "Low", "Close", "PrevClose", "LTP", "Volume", "Value", "UnderlyingClose"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    if "LTP" not in df.columns or (df["LTP"] == 0).all():
        df["LTP"] = df["Close"]
    df["Change"] = (df["LTP"] - df["PrevClose"]).round(2)
    df["PctChange"] = df.apply(lambda r: round((r["Change"] / r["PrevClose"]) * 100, 2) if r["PrevClose"] else 0.0, axis=1)
    return df

def fyers_spot_sym(exch, sym):
    s = sym.upper().strip()
    if exch == "BSE" or s == "SENSEX":
        return "BSE:SENSEX-INDEX"
    m = {"NIFTY": "NSE:NIFTY50-INDEX", "BANKNIFTY": "NSE:NIFTYBANK-INDEX", "FINNIFTY": "NSE:FINNIFTY-INDEX", "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX"}
    return m.get(s, f"NSE:{s}-EQ")

def fetch_fyers_date(cid, tok, exch, sym, exp_code, t_date, base, step):
    fyers = fyersModel.FyersModel(client_id=cid, token=tok, is_async=False, log_path="")
    d_to = t_date.strftime("%Y-%m-%d")
    d_from = (t_date - dt.timedelta(days=7)).strftime("%Y-%m-%d")

    def candle(tkr):
        r = fyers.history(data={"symbol": tkr, "resolution": "D", "date_format": "1", "range_from": d_from, "range_to": d_to, "cont_flag": "1"})
        if r.get("s") != "ok" or not r.get("candles"):
            return None
        cs = r["candles"]
        ch = cs[-1]
        pc = cs[-2][4] if len(cs) >= 2 else ch[1]
        for i, row in enumerate(cs):
            cd = dt.datetime.fromtimestamp(row[0], tz=dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d")
            if cd == d_to:
                ch = row
                pc = cs[i - 1][4] if i > 0 else row[1]
                break
        return {"Open": float(ch[1]), "High": float(ch[2]), "Low": float(ch[3]), "Close": float(ch[4]), "PrevClose": float(pc), "Volume": float(ch[5])}

    sc = candle(fyers_spot_sym(exch, sym))
    if not sc:
        raise ValueError(f"No Spot data from Fyers for {sym} on {d_to}.")
    spot = {"Open": sc["Open"], "High": sc["High"], "Low": sc["Low"], "Close": sc["Close"]}
    pfx = "BSE" if (exch == "BSE" or sym == "SENSEX") else "NSE"
    rows = []
    for otype, slist in [("CE", [base - 2*step, base - step, base]), ("PE", [base, base + step, base + 2*step])]:
        for sv in slist:
            cd = candle(f"{pfx}:{sym}{exp_code}{int(sv)}{otype}")
            if cd:
                chg = round(cd["Close"] - cd["PrevClose"], 2)
                pct = round((chg / cd["PrevClose"]) * 100, 2) if cd["PrevClose"] else 0.0
                rows.append({
                    "Symbol": sym, "Expiry": exp_code, "OptionType": otype, "Strike": sv,
                    "Open": cd["Open"], "High": cd["High"], "Low": cd["Low"], "Close": cd["Close"],
                    "PrevClose": cd["PrevClose"], "LTP": cd["Close"], "Change": chg, "PctChange": pct,
                    "Volume": cd["Volume"], "Value": round((cd["Close"] * cd["Volume"]) / 1e5, 2)
                })
    if not rows:
        raise ValueError("No option candles found. Verify Expiry Code (e.g., 26D15) and Base Strike.")
    return spot, pd.DataFrame(rows)

def build_excel(sym, d_str, spot, ce_df, pe_df, base):
    wb = Workbook()
    ws = wb.active
    ws.title = f"{sym}_Matrix"
    bf = Font(bold=True, size=10)
    hf = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    gf = PatternFill(start_color="A9D08E", end_color="A9D08E", fill_type="solid")
    bd = Border(left=Side(style="thin"), right=Side(style="thin"), top=Side(style="thin"), bottom=Side(style="thin"))
    ct = Alignment(horizontal="center", vertical="center")
    ws["A1"], ws["C1"], ws["D1"] = sym, "DATE", d_str
    for i, h in enumerate(["Date", "Open", "High", "Low", "Close"], 1):
        ws.cell(3, i, h).font = bf
    for i, v in enumerate([d_str, spot["Open"], spot["High"], spot["Low"], spot["Close"]], 1):
        ws.cell(4, i, v)
    sb = ws.cell(4, 7, base)
    sb.font, sb.fill, sb.border, sb.alignment = bf, gf, bd, ct
    cols = ["Expiry", "OptionType", "Strike", "Open", "High", "Low", "Close", "PrevClose", "LTP", "Change", "PctChange", "Volume", "Value"]
    hdrs = ["Expiry Date", "Option Type", "Strike Price", "OPEN", "HIGH", "LOW", "CLOSE", "PREV. CLOSE", "LTP", "CHANGE", "%CHANGE", "VOLUME", "VALUE"]
    for sr, dfb in [(6, ce_df), (11, pe_df)]:
        for ci, ht in enumerate(hdrs, 1):
            c = ws.cell(sr, ci, ht)
            c.font, c.fill, c.border, c.alignment = bf, hf, bd, ct
        for ro, (_, r) in enumerate(dfb.iterrows(), 1):
            for ci, ck in enumerate(cols, 1):
                c = ws.cell(sr + ro, ci, r.get(ck, 0))
                c.border, c.alignment = bd, ct
    ace = first_item(ce_df[ce_df["Strike"] == base].to_dict("records"))
    ape = first_item(pe_df[pe_df["Strike"] == base].to_dict("records"))
    ce_h, ce_l, ce_c = float(ace["High"]), float(ace["Low"]), float(ace["Close"])
    pe_h, pe_l, pe_c = float(ape["High"]), float(ape["Low"]), float(ape["Close"])
    ssum = round(ce_c + pe_c, 2)
    ws.cell(16, 3, base).font = bf
    ws.cell(17, 1, "HIGH").font = bf
    ws.cell(18, 1, "LOW").font = bf
    ws.cell(17, 2, "CE").font = bf
    ws.cell(17, 3, "PE").font = bf
    ws.cell(18, 2, ce_h)
    ws.cell(19, 2, ce_l)
    ws.cell(20, 2, round(ce_h + ce_l, 2))
    ws.cell(21, 2, round((ce_h + ce_l) / 2, 3)).font = bf
    ws.cell(18, 3, pe_h)
    ws.cell(19, 3, pe_l)
    ws.cell(20, 3, round(pe_h + pe_l, 2))
    ws.cell(21, 3, round((pe_h + pe_l) / 2, 3)).font = bf
    ws.cell(16, 6, "MID POINT").font = bf
    ws.cell(18, 6, ce_c)
    ws.cell(19, 6, pe_c)
    ws.cell(20, 6, ssum).font = bf
    ws.cell(21, 6, round(ssum / 2, 3)).font = bf
    cup, pdn = round(base + ce_c, 2), round(base - pe_c, 2)
    ws.cell(24, 5, "CE")
    ws.cell(24, 6, base)
    ws.cell(24, 7, ce_c)
    ws.cell(24, 8, cup).font = bf
    ws.cell(25, 5, "PE")
    ws.cell(25, 6, base)
    ws.cell(25, 7, pe_c)
    ws.cell(25, 8, pdn).font = bf
    ws.cell(26, 8, round(cup + pdn, 2))
    ws.cell(27, 8, round((cup + pdn) / 2, 2)).font = bf
    bup, bdn = round(base + ssum, 2), round(base - ssum, 2)
    ws.cell(30, 5, "CE")
    ws.cell(30, 6, base)
    ws.cell(30, 7, ssum)
    ws.cell(30, 8, bup).font = bf
    ws.cell(31, 5, "PE")
    ws.cell(31, 6, base)
    ws.cell(31, 7, ssum)
    ws.cell(31, 8, bdn).font = bf
    ws.cell(32, 8, round(bup + bdn, 2))
    ws.cell(32, 9, "BEP").font = bf
    ws.cell(33, 8, round((bup + bdn) / 2, 2)).font = bf
    o, h, l, c = spot["Open"], spot["High"], spot["Low"], spot["Close"]
    spot_pairs = {
        "OH": [o, h, round(o + h, 2), round((o + h) / 2, 2)],
        "OL": [o, l, round(o + l, 2), round((o + l) / 2, 2)],
        "OC": [o, c, round(o + c, 2), round((o + c) / 2, 2)],
        "H L": [h, l, round(h + l, 2), round((h + l) / 2, 2)]
    }
    for idx, (lbl, vals) in enumerate(spot_pairs.items(), 10):
        ws.cell(16, idx, lbl).font = bf
        for ro, v in enumerate(vals, 17):
            ws.cell(ro, idx, v)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf

# ==============================================================================
# FLAT UI FLOW (NO DEEP INDENTATION)
# ==============================================================================
st.title("NSE & BSE EOD Option Matrix")
st.sidebar.header("1. Date, Instrument & Strike")
s_date = st.sidebar.date_input("Select Trading Date", value=dt.date(2026, 12, 11))
d_str = s_date.strftime("%d-%b-%y")
exch = st.sidebar.selectbox("Exchange", ["NSE", "BSE"])
seg = st.sidebar.radio("Segment", ["Indices", "F&O Stocks"], horizontal=True)

if seg == "Indices":
    idx_list = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"] if exch == "NSE" else ["SENSEX", "BANKEX"]
    sym = st.sidebar.selectbox("Select Index", idx_list)
else:
    sym = st.sidebar.text_input("F&O Stock Symbol", value="RELIANCE").upper().strip()

base = int(st.sidebar.number_input("Base Strike (Manual)", value=25900, step=50))
step = int(st.sidebar.number_input("Strike Distance (Step)", value=100, step=5))

st.sidebar.divider()
mode = st.sidebar.radio("2. Data Feed", ["Fyers API v3 (Auto by Date)", "EOD Bhavcopy CSV / ZIP"])
spot, opt_df, exp_sel = None, None, ""

if mode == "Fyers API v3 (Auto by Date)":
    cid = st.sidebar.text_input("Fyers App ID")
    tok = st.sidebar.text_input("Fyers Access Token", type="password")
