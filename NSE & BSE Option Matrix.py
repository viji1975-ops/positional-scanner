import io
import zipfile
import datetime as dt
import pandas as pd
import streamlit as st
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

try:
    from fyers_apiv3 import fyersModel
    FYERS_AVAILABLE = True
except ImportError:
    FYERS_AVAILABLE = False

st.set_page_config(page_title="NSE & BSE Option Matrix (Fyers + Bhavcopy)", layout="wide")


# ==============================================================================
# 1. DATA PARSERS (UDiFF BHAVCOPY CSV/ZIP & FYERS API v3)
# ==============================================================================
@st.cache_data(show_spinner=False)
def load_udiff_bhavcopy(uploaded_file):
    """Parses NSE or BSE UDiFF F&O Bhavcopy (.csv or .zip)."""
    name = uploaded_file.name.lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(uploaded_file) as z:
            csv_names = [f for f in z.namelist() if f.lower().endswith(".csv")]
            with z.open(csv_names[0]) as f:
                df = pd.read_csv(f, low_memory=False)
    else:
        df = pd.read_csv(uploaded_file, low_memory=False)

    df.columns = [c.strip() for c in df.columns]

    if "OptnTp" in df.columns:
        df = df[df["OptnTp"].isin(["CE", "PE"])].copy()

    col_map = {
        "TckrSymb": "Symbol",
        "XpryDt": "Expiry",
        "StrkPric": "Strike",
        "OptnTp": "OptionType",
        "OpnPric": "Open",
        "HghPric": "High",
        "LwPric": "Low",
        "ClsPric": "Close",
        "PrvsClsgPric": "PrevClose",
        "LastPric": "LTP",
        "TtlTradgVol": "Volume",
        "TtlTrfVal": "Value",
        "UndrlygPric": "UnderlyingClose",
        "TradDt": "TradeDate"
    }
    df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})

    df["Symbol"] = df["Symbol"].astype(str).str.strip()
    df["Symbol"] = df["Symbol"].replace({"BSX": "SENSEX"})
    df["Strike"] = pd.to_numeric(df["Strike"], errors="coerce")
    for num_col in ["Open", "High", "Low", "Close", "PrevClose", "LTP", "Volume", "Value", "UnderlyingClose"]:
        if num_col in df.columns:
            df[num_col] = pd.to_numeric(df[num_col], errors="coerce").fillna(0.0)

    if "LTP" not in df.columns or (df["LTP"] == 0).all():
        df["LTP"] = df["Close"]

    df["Change"] = (df["LTP"] - df["PrevClose"]).round(2)
    df["PctChange"] = df.apply(
        lambda r: round((r["Change"] / r["PrevClose"]) * 100, 2) if r["PrevClose"] else 0.0, axis=1
    )
    return df


@st.cache_data(show_spinner=False)
def load_nse_index_csv(uploaded_file):
    """Parses NSE daily index EOD CSV (ind_close_all_DDMMYYYY.csv) for exact Index OHLC."""
    df = pd.read_csv(uploaded_file)
    df.columns = [c.strip() for c in df.columns]
    return df


def format_fyers_spot_symbol(exchange, symbol):
    sym = symbol.upper().strip()
    if exchange == "BSE" or sym == "SENSEX":
        return "BSE:SENSEX-INDEX"
    index_map = {
        "NIFTY": "NSE:NIFTY50-INDEX",
        "NIFTY 50": "NSE:NIFTY50-INDEX",
        "BANKNIFTY": "NSE:NIFTYBANK-INDEX",
        "FINNIFTY": "NSE:FINNIFTY-INDEX",
        "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX",
    }
    return index_map.get(sym, f"NSE:{sym}-EQ")


def build_fyers_option_symbols(exchange, symbol, expiry_code, strikes, opt_type):
    sym = symbol.upper().strip()
    prefix = "BSE" if (exchange == "BSE" or sym == "SENSEX") else "NSE"
    return [f"{prefix}:{sym}{expiry_code}{int(st_val)}{opt_type}" for st_val in strikes]


def fetch_fyers_matrix_data(client_id, access_token, exchange, symbol, expiry_code, manual_strike, strike_step):
    fyers = fyersModel.FyersModel(client_id=client_id, token=access_token, is_async=False, log_path="")

    spot_ticker = format_fyers_spot_symbol(exchange, symbol)
    spot_resp = fyers.quotes(data={"symbols": spot_ticker})
    if spot_resp.get("s") != "ok" or not spot_resp.get("d"):
        raise ValueError(f"Fyers Spot Error: {spot_resp}")

    v = spot_resp["d"][0]["v"]
    spot_ohlc = {
        "Open": float(v.get("open_price", 0)),
        "High": float(v.get("high_price", 0)),
        "Low": float(v.get("low_price", 0)),
        "Close": float(v.get("lp", 0)),
    }

    ce_strikes = [manual_strike - 2 * strike_step, manual_strike - strike_step, manual_strike]
    pe_strikes = [manual_strike, manual_strike + strike_step, manual_strike + 2 * strike_step]

    ce_tickers = build_fyers_option_symbols(exchange, symbol, expiry_code, ce_strikes, "CE")
    pe_tickers = build_fyers_option_symbols(exchange, symbol, expiry_code, pe_strikes, "PE")
    all_tickers = ce_tickers + pe_tickers

    opt_resp = fyers.quotes(data={"symbols": ",".join(all_tickers)})
    if opt_resp.get("s") != "ok":
        raise ValueError(f"Fyers Option Quotes Error: {opt_resp}")

    rows = []
    for item in opt_resp.get("d", []):
        full_sym = item.get("n", "")
        ov = item.get("v", {})
        opt_type = "CE" if full_sym.endswith("CE") else "PE"
        matched_strike = None
        for s_val in (ce_strikes if opt_type == "CE" else pe_strikes):
            if f"{int(s_val)}{opt_type}" in full_sym:
                matched_strike = s_val
                break
        ltp = float(ov.get("lp", 0))
        prev_c = float(ov.get("prev_close_price", 0))
        chg = round(ltp - prev_c, 2)
        pct = round((chg / prev_c) * 100, 2) if prev_c else 0.0
        rows.append({
            "Symbol": symbol,
            "Expiry": expiry_code,
            "OptionType": opt_type,
            "Strike": matched_strike,
            "Open": float(ov.get("open_price", 0)),
            "High": float(ov.get("high_price", 0)),
            "Low": float(ov.get("low_price", 0)),
            "Close": ltp,
            "PrevClose": prev_c,
            "LTP": ltp,
            "Change": chg,
            "PctChange": pct,
            "Volume": float(ov.get("volume", 0)),
            "Value": round((ltp * float(ov.get("volume", 0))) / 1e5, 2),
        })

    return spot_ohlc, pd.DataFrame(rows)


# ==============================================================================
# 2. EXCEL EXPORTER (MATCHING YOUR SPREADSHEET LAYOUT)
# ==============================================================================
def generate_formatted_excel(symbol, date_str, spot_ohlc, ce_df, pe_df, manual_strike):
    wb = Workbook()
    ws = wb.active
    ws.title = f"{symbol}_Matrix"

    bold_font = Font(bold=True, size=10)
    header_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    green_fill = PatternFill(start_color="A9D08E", end_color="A9D08E", fill_type="solid")
    thin = Side(border_style="thin", color="000000")
    box_border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")

    ws["A1"] = symbol
    ws["A1"].font = bold_font
    ws["C1"] = "DATE"
    ws["C1"].font = bold_font
    ws["D1"] = date_str

    spot_headers = ["Date", "Open", "High", "Low", "Close"]
    for idx, h_text in enumerate(spot_headers, start=1):
        cell = ws.cell(row=3, column=idx, value=h_text)
        cell.font = bold_font
        cell.alignment = center

    spot_vals = [date_str, spot_ohlc["Open"], spot_ohlc["High"], spot_ohlc["Low"], spot_ohlc["Close"]]
    for idx, val in enumerate(spot_vals, start=1):
        cell = ws.cell(row=4, column=idx, value=val)
        cell.alignment = center

    strike_box = ws.cell(row=4, column=7, value=manual_strike)
    strike_box.font = Font(bold=True, size=11)
    strike_box.fill = green_fill
    strike_box.border = box_border
    strike_box.alignment = center

    opt_cols = ["Expiry", "OptionType", "Strike", "Open", "High", "Low", "Close", "PrevClose", "LTP", "Change", "PctChange", "Volume", "Value"]
    opt_headers = ["Expiry Date", "Option Type", "Strike Price", "OPEN", "HIGH", "LOW", "CLOSE", "PREV. CLOSE", "LTP", "CHANGE", "%CHANGE", "VOLUME", "VALUE"]

    def write_option_block(start_row, df_block):
        for c_idx, h_text in enumerate(opt_headers, start=1):
            c = ws.cell(row=start_row, column=c_idx, value=h_text)
            c.font = bold_font
            c.fill = header_fill
            c.border = box_border
            c.alignment = center
        for r_offset, (_, row) in enumerate(df_block.iterrows(), start=1):
            for c_idx, col_key in enumerate(opt_cols, start=1):
                c = ws.cell(row=start_row + r_offset, column=c_idx, value=row.get(col_key, 0))
                c.border = box_border
                c.alignment = center

    write_option_block(6, ce_df)
    write_option_block(11, pe_df)

    atm_ce = ce_df[ce_df["Strike"] == manual_strike].iloc[0]
    atm_pe = pe_df[pe_df["Strike"] == manual_strike].iloc[0]

    ws.cell(row=16, column=3, value=manual_strike).font = bold_font
    ws.cell(row=17, column=1, value="HIGH").font = bold_font
    ws.cell(row=18, column=1, value="LOW").font = bold_font
    ws.cell(row=17, column=2, value="CE").font = bold_font
    ws.cell(row=17, column=3, value="PE").font = bold_font

    ce_h, ce_l = float(atm_ce["High"]), float(atm_ce["Low"])
    pe_h, pe_l = float(atm_pe["High"]), float(atm_pe["Low"])
    ws.cell(row=18, column=2, value=ce_h)
    ws.cell(row=19, column=2, value=ce_l)
    ws.cell(row=20, column=2, value=round(ce_h + ce_l, 2))
    ws.cell(row=21, column=2, value=round((ce_h + ce_l) / 2, 3)).font = bold_font

    ws.cell(row=18, column=3, value=pe_h)
    ws.cell(row=19, column=3, value=pe_l)
    ws.cell(row=20, column=3, value=round(pe_h + pe_l, 2))
    ws.cell(row=21, column=3, value=round((pe_h + pe_l) / 2, 3)).font = bold_font

    ce_c, pe_c = float(atm_ce["Close"]), float(atm_pe["Close"])
    straddle_sum = round(ce_c + pe_c, 2)
    straddle_mid = round(straddle_sum / 2, 3)

    ws.cell(row=16, column=6, value="MID POINT").font = bold_font
    ws.cell(row=17, column=5, value=f"{manual_strike} CE CLOSE").font = bold_font
    ws.cell(row=18, column=5, value=f"{manual_strike} PE CLOSE").font = bold_font
