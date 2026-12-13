import streamlit as st
import pandas as pd
import time
import calendar
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="09:15 5m Cross-Strike Pivot Calculator", layout="wide")

if "fyers_token" not in st.session_state:
    st.session_state.fyers_token = ""
if "cross_state" not in st.session_state:
    st.session_state.cross_state = {}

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

# Fyers Weekly Month Codes: Jan-Sep = 1-9, Oct = O, Nov = N, Dec = D
FYERS_WEEKLY_MONTH = {
    1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
    7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"
}

def get_last_weekday_of_month(year, month, target_weekday):
    """Returns the date of the last target_weekday (Mon=0..Sun=6) in a given year and month."""
    last_day = calendar.monthrange(year, month)[1]
    dt = datetime(year, month, last_day).date()
    while dt.weekday() != target_weekday:
        dt -= timedelta(days=1)
    return dt

def get_auto_fyers_expiry(selected_date, index_name):
    """Calculates Fyers expiry string automatically based on NSE (Tue) and BSE (Thu) rules."""
    # NSE expires on Tuesday (weekday=1), BSE expires on Thursday (weekday=3)
    target_wd = 1 if index_name in ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"] else 3
    is_weekly = index_name in ["NIFTY", "SENSEX"]

    if is_weekly:
        days_ahead = (target_wd - selected_date.weekday()) % 7
        exp_date = selected_date + timedelta(days=days_ahead)
        last_wd = get_last_weekday_of_month(exp_date.year, exp_date.month, target_wd)
        if exp_date == last_wd:
            return exp_date.strftime("%y%b").upper()
        yy = exp_date.strftime("%y")
        m_code = FYERS_WEEKLY_MONTH[exp_date.month]
        dd = exp_date.strftime("%d")
        return f"{yy}{m_code}{dd}"
    else:
        exp_date = get_last_weekday_of_month(selected_date.year, selected_date.month, target_wd)
        if selected_date > exp_date:
            next_month = selected_date.month + 1 if selected_date.month < 12 else 1
            next_year = selected_date.year if selected_date.month < 12 else selected_date.year + 1
            exp_date = get_last_weekday_of_month(next_year, next_month, target_wd)
        return exp_date.strftime("%y%b").upper()

def get_ist_now():
    return datetime.utcnow() + timedelta(hours=5, minutes=30)

def get_0915_5m_candle(fyers, symbol, target_date_str):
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
            dt_ist = datetime.utcfromtimestamp(c[0]) + timedelta(hours=5, minutes=30)
            if dt_ist.hour == 9 and dt_ist.minute == 15:
                return {"open": c[1], "high": c[2], "low": c[3], "close": c[4]}, None
        return None, "09:15 candle not found."
    return None, res.get("message", "API Error")

def get_live_ltps(fyers, symbols_list):
    ltp_map = {}
    if not symbols_list:
        return ltp_map
    res = fyers.quotes(data={"symbols": ",".join(symbols_list)})
    if res.get("s") == "ok" and res.get("d"):
        for item in res["d"]:
            sym = item.get("n")
            val = item.get("v", {})
            ltp = val.get("lp")
            if sym and ltp is not None:
                ltp_map[sym] = float(ltp)
    return ltp_map

with st.sidebar:
    st.header("1. Date, Instrument & Strikes")
    selected_date = st.date_input("Select Trading Date", value=datetime(2026, 12, 11))
    date_str = selected_date.strftime("%Y-%m-%d")

    exchange = st.selectbox("Exchange", ["NSE", "BSE"])
    index_name = st.selectbox("Select Index", list(INDEX_SYMBOLS[exchange].keys()))

    spot_box_placeholder = st.empty()
    strikes_container = st.container()

    st.divider()
    st.header("2. Data Feed")
    client_id = st.text_input("Fyers App ID (Client ID)", value="D2B1MP5NVR-100")

    with st.expander("Generate Today's Fyers Access Token"):
        secret_key = st.text_input("Fyers Secret Key", type="password", key="fyers_secret")
        redirect_uri = st.text_input("Redirect URI (Must match Fyers Dashboard)", value="https://fyers.in")

        if client_id and secret_key and redirect_uri:
            session = fyersModel.SessionModel(
                client_id=client_id,
                secret_key=secret_key,
                redirect_uri=redirect_uri,
                response_type="code",
                grant_type="authorization_code"
            )
            auth_url = session.generate_authcode()
            st.markdown(f"[1. Click here to Login & Get Auth Code]({auth_url})")

            redirected_input = st.text_input("2. Paste Full Redirected URL (or auth_code) here")
            if st.button("Generate & Save Token"):
                try:
                    if "auth_code=" in redirected_input:
                        parsed = urlparse(redirected_input)
                        auth_code = parse_qs(parsed.query)["auth_code"][0]
                    else:
                        auth_code = redirected_input.strip()

                    session.set_token(auth_code)
                    token_res = session.generate_token()
                    if token_res.get("s") == "ok" and "access_token" in token_res:
                        st.session_state.fyers_token = token_res["access_token"]
                        st.success("Access Token generated and loaded!")
                    else:
                        st.error(f"Token Error: {token_res.get('message', token_res)}")
                except Exception as e:
                    st.error(f"Failed to parse URL/Code: {e}")

    access_token = st.text_input("Active Fyers Access Token", value=st.session_state.fyers_token, type="password")
    if access_token != st.session_state.fyers_token:
        st.session_state.fyers_token = access_token

    # Auto-calculate Fyers expiry code dynamically when date or index changes
    auto_expiry = get_auto_fyers_expiry(selected_date, index_name)
    expiry_key = f"exp_{date_str}_{index_name}"
    expiry_code = st.text_input(
        "Fyers Expiry Code (Auto-Detected / Editable)",
        value=auto_expiry,
        key=expiry_key
    )

    load_btn = st.button("Load Data for Selected Date", type="primary", use_container_width=True)
    auto_refresh = st.checkbox("Auto-Refresh Live LTP & Alerts (Every 10s)", value=False)

    fyers = None
    spot_candle = None
    api_err = None
    spot_sym, opt_prefix = INDEX_SYMBOLS[exchange][index_name]

    if client_id and access_token:
        fyers = fyersModel.FyersModel(client_id=client_id, token=access_token, is_async=False, log_path="")
        spot_candle, api_err = get_0915_5m_candle(fyers, spot_sym, date_str)

    with spot_box_placeholder.container():
        if spot_candle:
            spot_close = spot_candle["close"]
            st.info(f"**{index_name} 09:15 (5m) Close ({selected_date.strftime('%d-%b-%y')}):**\n### {spot_close:,.2f}")
        else:
            spot_close = 83589.96 if index_name == "SENSEX" else 25945.35
            if api_err:
                st.error(f"Fyers API Message: {api_err}")
            st.warning(f"Sample 09:15 close: **{spot_close:,.2f}**")

    with strikes_container:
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

def get_historical_crossovers(fyers, ce_sym, pe_sym, target_date_str, pivot_val):
    """Scans intraday 1m candles on target_date_str after 09:20 IST to find actual crossover times."""
    if not fyers or pivot_val <= 0:
        return "No Pivot Data", "Awaiting Crossover", 0.0, 0.0

    ce_res = fyers.history(data={
        "symbol": ce_sym, "resolution": "1", "date_format": "1",
        "range_from": target_date_str, "range_to": target_date_str, "cont_flag": "1"
    })
    pe_res = fyers.history(data={
        "symbol": pe_sym, "resolution": "1", "date_format": "1",
        "range_from": target_date_str, "range_to": target_date_str, "cont_flag": "1"
    })

    if ce_res.get("s") != "ok" or pe_res.get("s") != "ok":
        return "Candle History Unavailable", "Awaiting Crossover", 0.0, 0.0

    ce_candles = ce_res.get("candles", [])
    pe_candles = pe_res.get("candles", [])
    if not ce_candles or not pe_candles:
        return "No Intraday Candles", "Awaiting Crossover", 0.0, 0.0

    ce_last_close = ce_candles[-1][4]
    pe_last_close = pe_candles[-1][4]

    last_ce_alert = None
    prev_ce_side = None
    for c in ce_candles:
        dt_ist = datetime.utcfromtimestamp(c[0]) + timedelta(hours=5, minutes=30)
        if dt_ist.hour == 9 and dt_ist.minute < 20:
            continue
        t_str = dt_ist.strftime("%H:%M")
        close_p = c[4]
        curr_side = "ABOVE" if close_p > pivot_val else "BELOW"
        if prev_ce_side is None:
            prev_ce_side = curr_side
            last_ce_alert = f"CE {curr_side.title()} ({t_str})"
        elif curr_side != prev_ce_side:
            prev_ce_side = curr_side
            last_ce_alert = f"CE Crossed {curr_side.title()} ({t_str})"

    last_pe_alert = None
    prev_pe_side = None
    for c in pe_candles:
        dt_ist = datetime.utcfromtimestamp(c[0]) + timedelta(hours=5, minutes=30)
        if dt_ist.hour == 9 and dt_ist.minute < 20:
            continue
        t_str = dt_ist.strftime("%H:%M")
        close_p = c[4]
        curr_side = "ABOVE" if close_p > pivot_val else "BELOW"
        if prev_pe_side is None:
            prev_pe_side = curr_side
            last_pe_alert = f"PE {curr_side.title()} ({t_str})"
        elif curr_side != prev_pe_side:
            prev_pe_side = curr_side
            last_pe_alert = f"PE Crossed {curr_side.title()} ({t_str})"

    alert_parts = [x for x in [last_ce_alert, last_pe_alert] if x]
    alert_text = " | ".join(alert_parts) if alert_parts else "No Cross After 09:20"

    if ce_last_close > pivot_val and pe_last_close < pivot_val:
        sig = "Crossover Done - Bullish"
    elif pe_last_close > pivot_val and ce_last_close < pivot_val:
        sig = "Crossover Done - Bearish"
    else:
        sig = "No Crossover (Both Same Side)"

    return alert_text, sig, ce_last_close, pe_last_close


st.title(f"{index_name} — 09:15 AM (5m) Cross-Strike Pivot Calculator")

all_opt_symbols = []
for strike in strikes:
    all_opt_symbols.append(f"{opt_prefix}{expiry_code}{strike}CE")
    all_opt_symbols.append(f"{opt_prefix}{expiry_code}{strike}PE")

live_ltps = get_live_ltps(fyers, all_opt_symbols) if (fyers and spot_candle) else {}
is_today = (selected_date == get_ist_now().date())

results = []
export_parts = [f"SYM={index_name}", f"DATE={date_str}", f"SPOT_0915_C={spot_close}"]

for idx, strike in enumerate(strikes, start=1):
    ce_sym = f"{opt_prefix}{expiry_code}{strike}CE"
    pe_sym = f"{opt_prefix}{expiry_code}{strike}PE"

    if fyers and spot_candle:
        ce_c, _ = get_0915_5m_candle(fyers, ce_sym, date_str)
        pe_c, _ = get_0915_5m_candle(fyers, pe_sym, date_str)
    else:
        ce_c, pe_c = None, None

    if ce_c and pe_c:
        ce_h, ce_l = ce_c["high"], ce_c["low"]
        pe_h, pe_l = pe_c["high"], pe_c["low"]
        avg_val = round((ce_h + ce_l + pe_h + pe_l) / 4.0, 2)
    else:
        ce_h = ce_l = pe_h = pe_l = avg_val = 0.0

    alert_text, signal_status, hist_ce_close, hist_pe_close = get_historical_crossovers(
        fyers, ce_sym, pe_sym, date_str, avg_val
    )

    ce_ltp = live_ltps.get(ce_sym, 0.0) if is_today else hist_ce_close
    pe_ltp = live_ltps.get(pe_sym, 0.0) if is_today else hist_pe_close

    if is_today and avg_val > 0 and ce_ltp > 0 and pe_ltp > 0:
        live_time = get_ist_now().strftime("%H:%M:%S")
        ce_live_side = "Above" if ce_ltp > avg_val else "Below"
        pe_live_side = "Above" if pe_ltp > avg_val else "Below"

        if f"CE {ce_live_side}" not in alert_text and f"CE Crossed {ce_live_side}" not in alert_text:
            alert_text = f"CE Crossed {ce_live_side} ({live_time}) | PE {pe_live_side}"
        elif f"PE {pe_live_side}" not in alert_text and f"PE Crossed {pe_live_side}" not in alert_text:
            alert_text = f"PE Crossed {pe_live_side} ({live_time}) | CE {ce_live_side}"

        if ce_ltp > avg_val and pe_ltp < avg_val:
            signal_status = "Crossover Done - Bullish"
        elif pe_ltp > avg_val and ce_ltp < avg_val:
            signal_status = "Crossover Done - Bearish"
        else:
            signal_status = "No Crossover (Both Same Side)"

    results.append({
        "Strike": strike,
        "CE H / L": f"{ce_h:.2f} / {ce_l:.2f}",
        "PE H / L": f"{pe_h:.2f} / {pe_l:.2f}",
        "Calc Pivot": avg_val,
        "CE LTP/Close": ce_ltp,
        "PE LTP/Close": pe_ltp,
        "Pivot Alert (Time)": alert_text,
        "Crossover Signal": signal_status
    })

    export_parts.append(f"S{idx}={strike},P{idx}={avg_val}")

df = pd.DataFrame(results)

def style_signals(val):
    if val == "Crossover Done - Bullish":
        return "background-color: rgba(0, 200, 83, 0.25); color: #00E676; font-weight: bold;"
    elif val == "Crossover Done - Bearish":
        return "background-color: rgba(255, 82, 82, 0.25); color: #FF5252; font-weight: bold;"
    return ""

styled_df = df.style.map(style_signals, subset=["Crossover Signal"]).format({
    "Calc Pivot": "{:.2f}",
    "CE LTP/Close": "{:.2f}",
    "PE LTP/Close": "{:.2f}"
})

st.dataframe(styled_df, use_container_width=True, hide_index=True)

st.subheader("TradingView Multi-Chart Pine Script Export (CE + PE)")
export_string = ",".join(export_parts)
st.code(export_string, language="text")

if auto_refresh and is_today:
    time.sleep(10)
    st.rerun()
