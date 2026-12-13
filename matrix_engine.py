import io
import math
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

def get_fyers_spot_candle(cid, tok, exch, sym, t_date):
    if not FYERS_OK or not cid or not tok:
        return None
    try:
        fyers = fyersModel.FyersModel(client_id=cid, token=tok, is_async=False, log_path="")
        s_map = {"NIFTY": "NSE:NIFTY50-INDEX", "BANKNIFTY": "NSE:NIFTYBANK-INDEX", "FINNIFTY": "NSE:FINNIFTY-INDEX", "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX"}
        spot_tkr = "BSE:SENSEX-INDEX" if (exch == "BSE" or sym == "SENSEX") else s_map.get(sym, f"NSE:{sym}-EQ")
        d_to, d_from = t_date.strftime("%Y-%m-%d"), (t_date - dt.timedelta(days=7)).strftime("%Y-%m-%d")
        r = fyers.history(data={"symbol": spot_tkr, "resolution": "D", "date_format": "1", "range_from": d_from, "range_to": d_to, "cont_flag": "1"})
        if r.get("s") != "ok" or not r.get("candles"):
            return None
        cs = r["candles"]
        ch = next((row for row in cs if dt.datetime.fromtimestamp(row[0], tz=dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d") == d_to), cs[-1])
        return {"Open": float(ch[1]), "High": float(ch[2]), "Low": float(ch[3]), "Close": float(ch[4])}
    except Exception:
        return None

def fetch_fyers_date(cid, tok, exch, sym, exp_code, t_date, base, step):
    sc = get_fyers_spot_candle(cid, tok, exch, sym, t_date)
    if not sc:
        raise ValueError(f"No Spot data from Fyers for {sym} on {t_date}.")
    fyers = fyersModel.FyersModel(client_id=cid, token=tok, is_async=False, log_path="")
    d_to, d_from = t_date.strftime("%Y-%m-%d"), (t_date - dt.timedelta(days=7)).strftime("%Y-%m-%d")
    pfx = "BSE" if (exch == "BSE" or sym == "SENSEX") else "NSE"
    rows = []
    for otype, slist in [("CE", [base - 2*step, base - step, base]), ("PE", [base, base + step, base + 2*step])]:
        for sv in slist:
            r = fyers.history(data={"symbol": f"{pfx}:{sym}{exp_code}{int(sv)}{otype}", "resolution": "D", "date_format": "1", "range_from": d_from, "range_to": d_to, "cont_flag": "1"})
            if r.get("s") == "ok" and r.get("candles"):
                cs = r["candles"]
                ch, pc = cs[-1], (cs[-2][4] if len(cs) >= 2 else cs[-1][1])
                for i, row in enumerate(cs):
                    if dt.datetime.fromtimestamp(row[0], tz=dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d") == d_to:
                        ch, pc = row, (cs[i - 1][4] if i > 0 else row[1])
                        break
                chg = round(float(ch[4]) - float(pc), 2)
                rows.append({"Symbol": sym, "Expiry": exp_code, "OptionType": otype, "Strike": sv, "Open": float(ch[1]), "High": float(ch[2]), "Low": float(ch[3]), "Close": float(ch[4]), "PrevClose": float(pc), "LTP": float(ch[4]), "Change": chg, "PctChange": round((chg / float(pc)) * 100, 2) if pc else 0.0, "Volume": float(ch[5]), "Value": round((float(ch[4])*float(ch[5]))/1e5, 2)})
    if not rows:
        raise ValueError(f"No option candles found for expiry {exp_code} around strike {base}.")
    return sc, pd.DataFrame(rows)
def fetch_fyers_5min_candle(cid, tok, ticker, t_date, candidate_times):
    if not FYERS_OK or not cid or not tok:
        return None
    try:
        fyers = fyersModel.FyersModel(client_id=cid, token=tok, is_async=False, log_path="")
        d_str = t_date.strftime("%Y-%m-%d")
        r = fyers.history(data={"symbol": ticker, "resolution": "5", "date_format": "1", "range_from": d_str, "range_to": d_str, "cont_flag": "1"})
        if r.get("s") != "ok" or not r.get("candles"):
            return None
        ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
        by_time = {}
        for row in r["candles"]:
            c_t = dt.datetime.fromtimestamp(row[0], tz=ist).strftime("%H:%M")
            by_time[c_t] = {"Open": float(row[1]), "High": float(row[2]), "Low": float(row[3]), "Close": float(row[4]), "Time": c_t}
        return next((by_time[t] for t in candidate_times if t in by_time), None)
    except Exception:
        return None

def build_sqrt_66_table(candle_dict):
    r_ohlc, r_sqrt, r_66, r_final = {"Item": "OHLC"}, {"Item": "Sqrt"}, {"Item": "66.66%"}, {"Item": "Level"}
    for col in ["Open", "High", "Low", "Close"]:
        val = float(candle_dict[col])
        sq = math.sqrt(val) if val > 0 else 0.0
        f66 = sq * 0.6666
        r_ohlc[col], r_sqrt[col], r_66[col], r_final[col] = round(val, 2), round(sq, 4), round(f66, 4), round((val - f66) if col == "Low" else (val + f66), 2)
    return pd.DataFrame([r_ohlc, r_sqrt, r_66, r_final])

def build_excel(sym, d_str, spot, ce_df, pe_df, base, c5_spot=None, c5_ce=None, c5_pe=None):
    wb = Workbook()
    ws = wb.active
    ws.title = f"{sym}_Matrix"
    bf, ct = Font(bold=True, size=10), Alignment(horizontal="center", vertical="center")
    hf, gf = PatternFill("solid", fgColor="D9E1F2"), PatternFill("solid", fgColor="A9D08E")
    bd = Border(left=Side("thin"), right=Side("thin"), top=Side("thin"), bottom=Side("thin"))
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
    ce_o, ce_h, ce_l, ce_c = float(ace["Open"]), float(ace["High"]), float(ace["Low"]), float(ace["Close"])
    pe_o, pe_h, pe_l, pe_c = float(ape["Open"]), float(ape["High"]), float(ape["Low"]), float(ape["Close"])
    ssum = round(ce_c + pe_c, 2)
    ws.cell(16, 3, base).font = bf; ws.cell(17, 1, "HIGH").font = bf; ws.cell(18, 1, "LOW").font = bf
    ws.cell(18, 2, ce_h); ws.cell(19, 2, ce_l); ws.cell(20, 2, round(ce_h+ce_l, 2)); ws.cell(21, 2, round((ce_h+ce_l)/2, 3)).font = bf
    ws.cell(18, 3, pe_h); ws.cell(19, 3, pe_l); ws.cell(20, 3, round(pe_h+pe_l, 2)); ws.cell(21, 3, round((pe_h+pe_l)/2, 3)).font = bf
    ws.cell(18, 6, ce_c); ws.cell(19, 6, pe_c); ws.cell(20, 6, ssum).font = bf; ws.cell(21, 6, round(ssum/2, 3)).font = bf
    cup, pdn = round(base + ce_c, 2), round(base - pe_c, 2)
    ws.cell(24, 6, base); ws.cell(24, 7, ce_c); ws.cell(24, 8, cup).font = bf
    ws.cell(25, 6, base); ws.cell(25, 7, pe_c); ws.cell(25, 8, pdn).font = bf
    ws.cell(26, 8, round(cup + pdn, 2)); ws.cell(27, 8, round((cup + pdn)/2, 2)).font = bf
    bup, bdn = round(base + ssum, 2), round(base - ssum, 2)
    ws.cell(30, 6, base); ws.cell(30, 7, ssum); ws.cell(30, 8, bup).font = bf
    ws.cell(31, 6, base); ws.cell(31, 7, ssum); ws.cell(31, 8, bdn).font = bf
    ws.cell(32, 8, round(bup + bdn, 2)); ws.cell(33, 8, round((bup + bdn)/2, 2)).font = bf
    o, h, l, c = spot["Open"], spot["High"], spot["Low"], spot["Close"]
    for idx, (lbl, vals) in enumerate({"OH": [o, h, round(o+h, 2), round((o+h)/2, 2)], "OL": [o, l, round(o+l, 2), round((o+l)/2, 2)], "OC": [o, c, round(o+c, 2), round((o+c)/2, 2)], "H L": [h, l, round(h+l, 2), round((h+l)/2, 2)]}.items(), 10):
        ws.cell(16, idx, lbl).font = bf
        for ro, v in enumerate(vals, 17):
            ws.cell(ro, idx, v)
    ws.cell(24, 10, "RES").font = bf; ws.cell(24, 12, "SUP").font = bf
    for idx_r, (r_lbl, s_lbl, c_v, p_v) in enumerate([("O-R", "O-S", round(base+ce_o, 2), round(base-pe_o, 2)), ("H-R", "H-S", round(base+ce_h, 2), round(base-pe_h, 2)), ("L-R", "L-S", round(base+ce_l, 2), round(base-pe_l, 2)), ("C-R", "C-S", round(base+ce_c, 2), round(base-pe_c, 2))], 25):
        ws.cell(idx_r, 10, r_lbl).font = bf; ws.cell(idx_r, 11, c_v); ws.cell(idx_r, 12, s_lbl).font = bf; ws.cell(idx_r, 13, p_v)
    for sc, title_txt, cd in [(1, f"{sym} SPOT ({c5_spot['Time'] if c5_spot else '15:25'})", c5_spot), (6, f"{base} CE ({c5_ce['Time'] if c5_ce else '15:40'})", c5_ce), (11, f"{base} PE ({c5_pe['Time'] if c5_pe else '15:40'})", c5_pe)]:
        if cd:
            ws.cell(36, sc, title_txt).font = bf
            for ci, ht in enumerate(["Item", "Open", "High", "Low", "Close"], sc):
                cell = ws.cell(37, ci, ht)
                cell.font, cell.fill, cell.border, cell.alignment = bf, hf, bd, ct
            for ri, (_, rd) in enumerate(build_sqrt_66_table(cd).iterrows(), 38):
                for ci, ck in enumerate(["Item", "Open", "High", "Low", "Close"], sc):
                    cell = ws.cell(ri, ci, rd[ck])
                    cell.border, cell.alignment = bd, ct
                    if ri in (38, 41):
                        cell.font = bf
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def build_pine_data_string(sym, base, ce_df, pe_df, c5_spot=None, c5_ce=None, c5_pe=None):
    ace = first_item(ce_df[ce_df["Strike"] == base].to_dict("records"))
    ape = first_item(pe_df[pe_df["Strike"] == base].to_dict("records"))
    cc, pc = float(ace["Close"]), float(ape["Close"])
    ss = round(cc + pc, 2)
    ss_mid = round(ss / 2, 3)
    cr_ce, cr_pe = round(base + cc, 2), round(base - pc, 2)
    cr_mid = round((cr_ce + cr_pe) / 2, 2)
    bep_ce, bep_pe = round(base + ss, 2), round(base - ss, 2)

    def get_derived_4(cd):
        if not cd:
            return [0.0, 0.0, 0.0, 0.0]
        df66 = build_sqrt_66_table(cd)
        lv = df66[df66["Item"] == "Level"].to_dict("records")[0]
        return [round(float(lv["Open"]), 2), round(float(lv["High"]), 2), round(float(lv["Low"]), 2), round(float(lv["Close"]), 2)]

    sp_66, ce_66, pe_66 = get_derived_4(c5_spot), get_derived_4(c5_ce), get_derived_4(c5_pe)
    pe_c = [round(float(x), 2) for x in pe_df["Close"].tolist()] + [0.0, 0.0, 0.0]
    ce_c = [round(float(x), 2) for x in ce_df["Close"].tolist()] + [0.0, 0.0, 0.0]

    return ",".join([
        f"SYM={sym}", f"STRIKE={base}",
        f"CR_MID={cr_mid}", f"CR_CE={cr_ce}", f"CR_PE={cr_pe}",
        f"BEP_CE={bep_ce}", f"BEP_PE={bep_pe}",
        f"SP_O={sp_66[0]}", f"SP_H={sp_66[1]}", f"SP_L={sp_66[2]}", f"SP_C={sp_66[3]}",
        f"SS_MID={ss_mid}",
        f"PE_C1={pe_c[0]}", f"PE_C2={pe_c[1]}", f"PE_C3={pe_c[2]}",
        f"PE_HI={round(float(ape['High']), 2)}", f"PE_LO={round(float(ape['Low']), 2)}",
        f"CE_O={ce_66[0]}", f"CE_H={ce_66[1]}", f"CE_L={ce_66[2]}", f"CE_C={ce_66[3]}",
        f"CE_C1={ce_c[0]}", f"CE_C2={ce_c[1]}", f"CE_C3={ce_c[2]}",
        f"CE_HI={round(float(ace['High']), 2)}", f"CE_LO={round(float(ace['Low']), 2)}",
        f"PE_O={pe_66[0]}", f"PE_H={pe_66[1]}", f"PE_L={pe_66[2]}", f"PE_C={pe_66[3]}",
    ])

def build_coupled_pine_string(sym, base, ce_df, pe_df):
    """Packs Base CE/PE + 3 Coupled Opposite Strikes (Close, High, Low) into a single TradingView string."""
    ce_sorted = ce_df.sort_values("Strike", ascending=False).to_dict("records") # [Base, Base-Step, Base-2*Step]
    pe_sorted = pe_df.sort_values("Strike", ascending=True).to_dict("records")  # [Base, Base+Step, Base+2*Step]

    while len(ce_sorted) < 3:
        ce_sorted.append({"Strike": 0, "Open": 0, "High": 0, "Low": 0, "Close": 0})
    while len(pe_sorted) < 3:
        pe_sorted.append({"Strike": 0, "Open": 0, "High": 0, "Low": 0, "Close": 0})

    parts = [f"SYM={sym}", f"BASE={base}"]
    for i, r in enumerate(ce_sorted[:3]):
        parts.extend([
            f"CE{i}_S={int(r['Strike'])}",
            f"CE{i}_C={round(float(r['Close']), 2)}",
            f"CE{i}_H={round(float(r['High']), 2)}",
            f"CE{i}_L={round(float(r['Low']), 2)}",
        ])
    for i, r in enumerate(pe_sorted[:3]):
        parts.extend([
            f"PE{i}_S={int(r['Strike'])}",
            f"PE{i}_C={round(float(r['Close']), 2)}",
            f"PE{i}_H={round(float(r['High']), 2)}",
            f"PE{i}_L={round(float(r['Low']), 2)}",
        ])
    return ",".join(parts)
