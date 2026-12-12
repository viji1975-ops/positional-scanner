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

st.set_page_config(page_title="NSE & BSE Option Matrix", layout="wide")


# ==============================================================================
# 1. DATA PARSERS (UDiFF BHAVCOPY & FYERS HISTORICAL / QUOTES API)
# ==============================================================================
@st.cache_data(show_spinner=False)
def load_udiff_bhavcopy(uploaded_file):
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
    df["Symbol"] = df["Symbol"].astype(str).str.strip().replace({"BSX": "SENSEX"})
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


def fetch_fyers_by_date(client_id, access_token, exchange, symbol, expiry_code, target_date, manual_strike, strike_step):
    """Fetches daily OHLC for Spot and 6 Option Strikes for the selected Date via Fyers History API."""
    fyers = fyersModel.FyersModel(client_id=client_id, token=access_token, is_async=False, log_path="")
    date_iso = target_date.strftime("%Y-%m-%d")
    prev_iso = (target_date - dt.timedelta(days=7)).strftime("%Y-%m-%d")

    def get_day_candle(ticker):
        payload = {
            "symbol": ticker,
            "resolution": "D",
            "date_format": "1",
            "range_from": prev_iso,
            "range_to": date_iso,
            "cont_flag": "1"
        }
        resp = fyers.history(data=payload)
        if resp.get("s") != "ok" or not resp.get("candles"):
            return None
        candles = resp["candles"]
        # Find exact date candle or take latest up to target_date
        chosen = candles[-1]
        prev_c = candles[-2][4] if len(candles) >= 2 else chosen[1]
        for idx_c, c_row in enumerate(candles):
            c_date = dt.datetime.fromtimestamp(c_row[0], tz=dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d")
            if c_date == date_iso:
                chosen = c_row
                prev_c = candles[idx_c - 1][4] if idx_c > 0 else c_row[1]
                break
        return {
            "Open": float(chosen[1]),
            "High": float(chosen[2]),
            "Low": float(chosen[3]),
            "Close": float(chosen[4]),
            "PrevClose": float(prev_c),
            "Volume": float(chosen[5]),
        }

    spot_ticker = format_fyers_spot_symbol(exchange, symbol)
    spot_candle = get_day_candle(spot_ticker)
    if not spot_candle:
        raise ValueError(f"No Spot data returned by Fyers for {spot_ticker} on {date_iso}.")

    spot_ohlc = {
        "Open": spot_candle["Open"],
        "High": spot_candle["High"],
        "Low": spot_candle["Low"],
        "Close": spot_candle["Close"],
    }

    ce_strikes = [manual_strike - 2 * strike_step, manual_strike - strike_step, manual_strike]
    pe_strikes = [manual_strike, manual_strike + strike_step, manual_strike + 2 * strike_step]

    rows = []
    for opt_type, s_list in [("CE", ce_strikes), ("PE", pe_strikes)]:
        tickers = build_fyers_option_symbols(exchange, symbol, expiry_code, s_list, opt_type)
        for st_val, tkr in zip(s_list, tickers):
            c_data = get_day_candle(tkr)
            if c_data:
                chg = round(c_data["Close"] - c_data["PrevClose"], 2)
                pct = round((chg / c_data["PrevClose"]) * 100, 2) if c_data["PrevClose"] else 0.0
                rows.append({
                    "Symbol": symbol,
                    "Expiry": expiry_code,
                    "OptionType": opt_type,
                    "Strike": st_val,
                    "Open": c_data["Open"],
                    "High": c_data["High"],
                    "Low": c_data["Low"],
                    "Close": c_data["Close"],
                    "PrevClose": c_data["PrevClose"],
                    "LTP": c_data["Close"],
                    "Change": chg,
                    "PctChange": pct,
                    "Volume": c_data["Volume"],
                    "Value": round((c_data["Close"] * c_data["Volume"]) / 1e5, 2),
                })

    if not rows:
        raise ValueError("No option candles found. Verify Expiry Code (e.g., 26D15 or 26DEC) and Base Strike.")

    return spot_ohlc, pd.DataFrame(rows)


# ==============================================================================
# 2. EXCEL EXPORTER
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
