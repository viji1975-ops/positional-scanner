import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="09:15 5m Cross-Strike Pivot Calculator", layout="wide")

# --- INDEX MAPPING FOR FYERS API v3 ---
INDEX_SYMBOLS = {
    "NSE": {
        "NIFTY": ("NSE:NIFTY50-INDEX", "NSE:NIFTY"),
        "BANKNIFTY": ("NSE:NIFTYBANK-INDEX", "NSE:BANKNIFTY"),
        "FINNIFTY": ("NSE:FINNIFTY-INDEX", "NSE:FINNIFTY"),
        "MIDCPNIFTY": ("NSE:MIDCPNIFTY-INDEX", "NSE:MIDCPNIFTY"),
    },
    "BSE": {
        "SENSEX": ("BSE:SENSEX-INDEX", "BSE:SENSEX"),
        "BANKEX": ("BSE:BANKEX-INDEX", "BSE:BANKEX"),
    }
}

def get_0915_5m_candle(fyers, symbol, target_date_str):
    """Fetches the 09:15 AM 5-minute candle (OHLC) for a given symbol and date (YYYY-MM-DD)."""
    data = {
        "symbol": symbol,
        "resolution": "5",
        "date_format": "1",
        "range_from": target_date_str,
        "range_to": target_date_str,
        "cont_flag": "1"
    }
    res = fyers.history(data=data)
    if res.get("s") == "ok" and res.get("candles"):
        for c in res["candles"]:
            # c = [epoch_timestamp, open, high, low, close, volume]
            dt_ist = datetime.utcfromtimestamp(c[0]) + timedelta(hours=5, minutes=30)
            if dt_ist.hour == 9 and dt_ist.minute == 15:
                return {"open": c[1], "high": c[2], "low": c[3], "close": c[4]}
    return None

# --- SIDEBAR UI (MATCHING YOUR SCREENSHOT) ---
with st.sidebar:
    st.header("1. Date, Instrument & Strikes")
    selected_date = st.date_input("Select Trading Date", value=datetime(2026, 12, 10))
    date_str = selected_date.strftime("%Y-%m-%d")
    
    exchange = st.selectbox("Exchange", ["NSE", "BSE"])
    index_name = st.selectbox("Select Index", list(INDEX_SYMBOLS[exchange].keys()))
    
    st.divider()
    st.header("2. Fyers API v3 Feed")
    client_id = st.text_input("Fyers App ID (Client ID)", value="D2B1MP5NVR-100")
    access_token = st.text_input("Active Fyers Access Token", type="password")
    expiry_code = st.text_input("Fyers Expiry Code (e.g. 26D15 / 26DEC)", value="26D15")

    fyers = None
    spot_candle = None
    spot_sym, opt_prefix = INDEX_SYMBOLS[exchange][index_name]

    if client_id and access_token:
        fyers = fyersModel.FyersModel(client_id=client_id, token=access_token, is_async=False, log_path="")
        spot_candle = get_0915_5m_candle(fyers, spot_sym, date_str)

    # Display 09:15 AM 5m Close Box
    if spot_candle:
        spot_close = spot_candle["close"]
        st.info(f"**{index_name} 09:15 (5m) Close ({selected_date.strftime('%d-%b-%y')}):**\n### {spot_close:,.2f}")
    else:
        spot_close = 25945.35  # Default fallback from your example
        st.warning(f"Connect Fyers Token to fetch live 09:15 candle. Showing sample close: **{spot_close}**")

    st.divider()
    st.subheader("Enter 4 Strikes")
    step = 100 if index_name in ["BANKNIFTY", "SENSEX", "BANKEX"] else 50
    base_atm = int(round(spot_close / step) * step)

    col_s1, col_s2 = st.columns(2)
    with col_s1:
        strike_1 = st.number_input("Strike 1", value=base_atm, step=step)
        strike_3 = st.number_input("Strike 3", value=base_atm + (step * 2), step=step)
    with col_s2:
        strike_2 = st.number_input("Strike 2", value=base_atm + step, step=step)
        strike_4 = st.number_input("Strike 4", value=base_atm + (step * 3), step=step)

    strikes = [int(strike_1), int(strike_2), int(strike_3), int(strike_4)]

# --- MAIN DASHBOARD ---
st.title(f"{index_name} — 09:15 AM (5m) Cross-Strike Pivot Calculator")

results = []
export_parts = [f"SYM={index_name}", f"DATE={date_str}", f"SPOT_0915_C={spot_close}"]

for idx, strike in enumerate(strikes, start=1):
    ce_sym = f"{opt_prefix}{expiry_code}{strike}CE"
    pe_sym = f"{opt_prefix}{expiry_code}{strike}PE"

    if fyers and spot_candle:
        ce_c = get_0915_5m_candle(fyers, ce_sym, date_str)
        pe_c = get_0915_5m_candle(fyers, pe_sym, date_str)
    else:
        # Sample data for Strike 25950 on 10-Dec-2026
        if strike == 25950:
            ce_c = {"high": 219.95, "low": 133.90}
            pe_c = {"high": 219.40, "low": 138.95}
        else:
            ce_c, pe_c = None, None

    if ce_c and pe_c:
        ce_h, ce_l = ce_c["high"], ce_c["low"]
        pe_h, pe_l = pe_c["high"], pe_c["low"]
        avg_val = round((ce_h + ce_l + pe_h + pe_l) / 4.0, 2)
    else:
        ce_h = ce_l = pe_h = pe_l = avg_val = 0.0

    results.append({
        "Slot": f"Strike {idx}",
        "Strike": strike,
        "CE Symbol": ce_sym,
        "CE 09:15 High": ce_h,
        "CE 09:15 Low": ce_l,
        "PE Symbol": pe_sym,
        "PE 09:15 High": pe_h,
        "PE 09:15 Low": pe_l,
        "Calculated Pivot ((CE_H+CE_L+PE_H+PE_L)/4)": avg_val
    })

    export_parts.append(f"S{idx}={strike},P{idx}={avg_val}")

df = pd.DataFrame(results)
st.dataframe(df, use_container_width=True, hide_index=True)

# --- TRADINGVIEW EXPORT BOX (MATCHING YOUR 3RD SCREENSHOT) ---
st.subheader("TradingView Multi-Chart Pine Script Export (CE + PE)")
export_string = ",".join(export_parts)
st.code(export_string, language="text")
