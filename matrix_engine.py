import io
import zipfile
import datetime as dt
import pandas as pd
import requests
import streamlit as st
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

try:
    from fyers_apiv3 import fyersModel
    FYERS_OK = True
except Exception:
    FYERS_OK = False

def first_item(seq, default=0.0):
    return next(iter(seq), default) if seq is not None else default

@st.cache_data(show_spinner=False, ttl=3600)
def fetch_spot_ohlc_auto(exch, sym, t_date, fallback_close):
    """Fetches exact Spot Open, High, Low, Close from NSE Archives or Yahoo Finance."""
    s = sym.upper().strip()
    hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    # 1. Primary: Official NSE Daily Index EOD File for NSE Indices
    if exch == "NSE" and s in ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"]:
        nse_name_map = {
            "NIFTY": "Nifty 50",
            "BANKNIFTY": "Nifty Bank",
            "FINNIFTY": "Nifty Financial Services",
            "MIDCPNIFTY": "Nifty Midcap Select"
        }
        ddmmyyyy = t_date.strftime("%d%m%Y")
        nse_url = f"https://nseindia.com_{ddmmyyyy}.csv"
        try:
            resp = requests.get(nse_url, headers=hdrs, timeout=6)
            if resp.status_code == 200:
                idf = pd.read_csv(io.StringIO(resp.text))
                idf.columns = [c.strip() for c in idf.columns]
                target = nse_name_map[s].lower()
                row = idf[idf["Index Name"].astype(str).str.strip().str.lower() == target]
                if not row.empty:
                    r = row.iloc[0]
                    return {
                        "Open": round(float(r["Open Index Value"]), 2),
                        "High": round(float(r["High Index Value"]), 2),
                        "Low": round(float(r["Low Index Value"]), 2),
                        "Close": round(float(r["Closing Index Value"]), 2),
                    }
        except Exception:
            pass

    # 2. Fallback: Yahoo Finance Chart API (Covers SENSEX, Indices, and F&O Stocks)
    ymap = {
        "NIFTY": "%5ENSEI", "BANKNIFTY": "%5ENSEBANK", "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
        "MIDCPNIFTY": "NIFTY_MID_SELECT.NS", "SENSEX": "%5EBSESN", "BANKEX": "BSE-BANK.BO"
    }
    ytkr = ymap.get(s, f"{s}.BO" if exch == "BSE" else f"{s}.NS")
    p1 = int(dt.datetime.combine(t_date - dt.timedelta(days=5), dt.time.min).timestamp())
    p2 = int(dt.datetime.combine(t_date + dt.timedelta(days=2), dt.time.min).timestamp())
    y_url = f"https://yahoo.com{ytkr}?period1={p1}&period2={p2}&interval=1d"
    try:
        r = requests.get(y_url, headers=hdrs, timeout=6).json()
        res = r["chart"]["result"][0]
        ts_list = res["timestamp"]
        q = res["indicators"]["quote"][0]
        target_str = t_date.strftime("%Y-%m-%d")
        for i, ts in enumerate(ts_list):
            d_str = dt.datetime.fromtimestamp(ts, tz=dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d")
            if d_str == target_str and q["open"][i] is not None:
                return {
                    "Open": round(float(q["open"][i]), 2),
                    "High": round(float(q["high"][i]), 2),
                    "Low": round(float(q["low"][i]), 2),
                    "Close": round(float(q["close"][i]), 2),
                }
    except Exception:
        pass

    fc = round(float(fallback_close), 2)
    return {"Open": fc, "High": fc, "Low": fc, "Close": fc}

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
    cmap = {"TckrSymb": "Symbol", "XpryDt": "Expiry", "StrkPric": "Strike", "OptnTp": "OptionType",
            "OpnPric": "Open", "HghPric": "High", "LwPric": "Low", "ClsPric": "Close",
            "PrvsClsgPric": "PrevClose", "LastPric": "LTP", "TtlTradgVol": "Volume",
            "TtlTrfVal": "Value", "UndrlygPric": "UnderlyingClose", "TradDt": "TradeDate"}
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

def fetch_fyers_date(cid, tok, exch, sym, exp_code, t_date, base, step):
    fyers = fyersModel.FyersModel(client_id=cid, token=tok, is_async=False, log_path="")
    d_to, d_from = t_date.strftime("%Y-%m-%d"), (t_date - dt.timedelta(days=7)).strftime("%Y-%m-%d")
    def candle(tkr):
        r = fyers.history(data={"symbol": tkr, "resolution": "D", "date_format": "1", "range_from": d_from, "range_to": d_to, "cont_flag": "1"})
        if r.get("s") != "ok" or not r.get("candles"):
            return None
        cs = r["candles"]
        ch, pc = cs[-1], (cs[-2][4] if len(cs) >= 2 else cs[-1][1])
        for i, row in enumerate(cs):
            if dt.datetime.fromtimestamp(row[0], tz=dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d") == d_to:
                ch, pc = row, (cs[i - 1][4] if i > 0 else row[1])
                break
        return {"Open": float(ch[1]), "High": float(ch[2]), "Low": float(ch[3]), "Close": float(ch[4]), "PrevClose": float(pc), "Volume": float(ch[5])}
    s_map = {"NIFTY": "NSE:NIFTY50-INDEX", "BANKNIFTY": "NSE:NIFTYBANK-INDEX", "FINNIFTY": "NSE:FINNIFTY-INDEX", "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX"}
    spot_tkr = "BSE:SENSEX-INDEX" if (exch == "BSE" or sym == "SENSEX") else s_map.get(sym, f"NSE:{sym}-EQ")
    sc = candle(spot_tkr)
    if not sc:
        raise ValueError(f"No Spot data from Fyers for {spot_tkr} on {d_to}.")
    spot = {"Open": sc["Open"], "High": sc["High"], "Low": sc["Low"], "Close": sc["Close"]}
    pfx = "BSE" if (exch == "BSE" or sym == "SENSEX") else "NSE"
    rows = []
    for otype, slist in [("CE", [base - 2*step, base - step, base]), ("PE", [base, base + step, base + 2*step])]:
        for sv in slist:
            cd = candle(f"{pfx}:{sym}{exp_code}{int(sv)}{otype}")
            if cd:
                chg = round(cd["Close"] - cd["PrevClose"], 2)
                pct = round((chg / cd["PrevClose"]) * 100, 2) if cd["PrevClose"] else 0.0
                rows.append({"Symbol": sym, "Expiry": exp_code, "OptionType": otype, "Strike": sv, "Open": cd["Open"], "High": cd["High"], "Low": cd["Low"], "Close": cd["Close"], "PrevClose": cd["PrevClose"], "LTP": cd["Close"], "Change": chg, "PctChange": pct, "Volume": cd["Volume"], "Value": round((cd["Close"]*cd["Volume"])/1e5, 2)})
    if not rows:
        raise ValueError("No option candles found. Verify Expiry Code and Base Strike.")
    return spot, pd.DataFrame(rows)

def build_excel(sym, d_str, spot, ce_df, pe_df, base):
    wb = Workbook()
    ws = wb.active
    ws.title = f"{sym}_Matrix"
    bf, ct = Font(bold=True, size=10), Alignment(horizontal="center", vertical="center")
    hf = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    gf = PatternFill(start_color="A9D08E", end_color="A9D08E", fill_type="solid")
    bd = Border(left=Side(style="thin"), right=Side(style="thin"), top=Side(style="thin"), bottom=Side(style="thin"))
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
    ace, ape = first_item(ce_df[ce_df["Strike"] == base].to_dict("records")), first_item(pe_df[pe_df["Strike"] == base].to_dict("records"))
    ce_h, ce_l, ce_c = float(ace["High"]), float(ace["Low"]), float(ace["Close"])
    pe_h, pe_l, pe_c = float(ape["High"]), float(ape["Low"]), float(ape["Close"])
    ssum = round(ce_c + pe_c, 2)
    ws.cell(16, 3, base).font = bf; ws.cell(17, 1, "HIGH").font = bf; ws.cell(18, 1, "LOW").font = bf
    ws.cell(18, 2, ce_h); ws.cell(19, 2, ce_l); ws.cell(20, 2, round(ce_h+ce_l, 2)); ws.cell(21, 2, round((ce_h+ce_l)/2, 3)).font = bf
    ws.cell(18, 3, pe_h); ws.cell(19, 3, pe_l); ws.cell(20, 3, round(pe_h+pe_l, 2)); ws.cell(21, 3, round((pe_h+pe_l)/2, 3)).font = bf
