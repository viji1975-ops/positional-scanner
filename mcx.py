import io
import zipfile
from urllib.parse import urlparse, parse_qs
from datetime import datetime
from zoneinfo import ZoneInfo
import streamlit as st
import pandas as pd
import numpy as np
import json
import os

IST = ZoneInfo("Asia/Kolkata")

try:
    from fyers_apiv3 import fyersModel
    FYERS_AVAILABLE = True
except ImportError:
    FYERS_AVAILABLE = False

# =====================================================================
# FYERS AUTHENTICATION & SYMBOL HELPERS
# =====================================================================
FYERS_SPOT_MAP = {
    "NIFTY": "NSE:NIFTY50-INDEX",
    "BANKNIFTY": "NSE:NIFTYBANK-INDEX",
    "FINNIFTY": "NSE:FINNIFTY-INDEX",
    "MIDCPNIFTY": "NSE:MIDCPNIFTY-INDEX",
    "NIFTYNXT50": "NSE:NIFTYNXT50-INDEX",
    "SENSEX": "BSE:SENSEX-INDEX",
    "BANKEX": "BSE:BANKEX-INDEX",
    "SENSEX50": "BSE:SENSEX50-INDEX",
}

MONTH_CODE_MAP = {
    1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6",
    7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D",
}


def build_fyers_login_url(client_id: str, secret_key: str, redirect_uri: str) -> str:
    if not FYERS_AVAILABLE or not client_id or not redirect_uri:
        return ""
    session = fyersModel.SessionModel(
        client_id=client_id.strip(),
        secret_key=secret_key.strip() if secret_key else "placeholder",
        redirect_uri=redirect_uri.strip(),
        response_type="code",
        grant_type="authorization_code",
    )
    return session.generate_authcode()


def generate_fyers_access_token(
    client_id: str, secret_key: str, redirect_uri: str, redirected_input: str
) -> tuple[bool, str]:
    if not FYERS_AVAILABLE:
        return False, "fyers-apiv3 package is not installed in requirements.txt."

    raw_val = redirected_input.strip()
    if not raw_val:
        return False, "Please paste the full redirected URL first."

    auth_code = ""
    if "auth_code=" in raw_val:
        parsed = urlparse(raw_val if "://" in raw_val else f"https://dummy.com?{raw_val.lstrip('?')}")
        qs = parse_qs(parsed.query)
        auth_code = qs.get("auth_code", [""])[0]
    else:
        auth_code = raw_val.split("&")[0]

    if not auth_code:
        return False, "Could not find 'auth_code' in the pasted URL."

    try:
        session = fyersModel.SessionModel(
            client_id=client_id.strip(),
            secret_key=secret_key.strip(),
            redirect_uri=redirect_uri.strip(),
            response_type="code",
            grant_type="authorization_code",
        )
        session.set_token(auth_code)
        resp = session.generate_token()
        if resp.get("s") == "ok" and resp.get("access_token"):
            return True, resp["access_token"]
        return False, f"Token error: {resp.get('message', resp)}"
    except Exception as e:
        return False, f"Exception: {e}"


def render_fyers_sidebar() -> tuple[str, str]:
    with st.sidebar:
        st.header("🔌 Fyers Broker Settings")

        client_id = st.text_input(
            "Fyers App ID (Client ID)",
            value=st.session_state.get("fyers_client_id", ""),
            placeholder="e.g., XXXXX-100",
            key="fyers_client_id_input",
        )
        st.session_state["fyers_client_id"] = client_id

        with st.expander("🔑 Generate Today's Fyers Access Token", expanded=True):
            secret_id = st.text_input(
                "Fyers Secret ID",
                type="password",
                value=st.session_state.get("fyers_secret_id", ""),
                key="fyers_secret_id_input",
            )
            st.session_state["fyers_secret_id"] = secret_id

            redirect_uri = st.text_input(
                "Redirect URI",
                value=st.session_state.get("fyers_redirect_uri", "https://127.0.0.1"),
                key="fyers_redirect_uri_input",
            )
            st.session_state["fyers_redirect_uri"] = redirect_uri

            if FYERS_AVAILABLE and client_id.strip() and redirect_uri.strip():
                login_url = build_fyers_login_url(client_id, secret_id, redirect_uri)
                st.markdown(f"**1.** [Click here to Login to Fyers]({login_url})")
            else:
                st.markdown("**1.** *Enter App ID & Redirect URI to enable Login Link*")

            redirected_url = st.text_input(
                "2. Paste full redirected URL here:",
                value="",
                placeholder="https://127.0.0...",
                key="fyers_redirected_url_input",
            )

            if st.button("Generate Access Token", width="stretch"):
                if not client_id.strip() or not secret_id.strip():
                    st.error("Please enter both Fyers App ID and Fyers Secret ID.")
                else:
                    ok, result = generate_fyers_access_token(
                        client_id, secret_id, redirect_uri, redirected_url
                    )
                    if ok:
                        st.session_state["fyers_generated_token"] = result
                        st.success("Access Token generated and active!")
                    else:
                        st.error(result)

        direct_token = st.text_input(
            "Or Paste Access Token Directly",
            type="password",
            value=st.session_state.get("fyers_generated_token", ""),
            key="fyers_direct_token_input",
        )

        active_token = direct_token.strip() or st.session_state.get("fyers_generated_token", "")
        if active_token:
            st.caption("🟢 Fyers Token Ready for Live Validation")
        elif not FYERS_AVAILABLE:
            st.caption("⚠️ Add `fyers-apiv3` to `requirements.txt` for live feed.")

        return client_id.strip(), active_token


def build_fyers_option_symbol(index_name: str, expiry_str: str, strike: float, opt_type: str) -> str:
    exchange = "BSE" if index_name in ["SENSEX", "BANKEX", "SENSEX50"] else "NSE"
    dt = datetime.strptime(expiry_str.strip(), "%Y-%m-%d")
    yy = dt.strftime("%y")
    mmm = dt.strftime("%b").upper()
    m_code = MONTH_CODE_MAP[dt.month]
    dd = dt.strftime("%d")
    strike_int = int(strike)

    if index_name in ["BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "BANKEX"]:
        return f"{exchange}:{index_name}{yy}{mmm}{strike_int}{opt_type}"
    return f"{exchange}:{index_name}{yy}{m_code}{dd}{strike_int}{opt_type}"


def fetch_fyers_live_status(
    client_id: str,
    access_token: str,
    index_name: str,
    expiry_str: str,
    atm_strike: float,
    eod_ce_close: float,
    eod_pe_close: float,
    eod_ce_oi: float,
    eod_pe_oi: float,
) -> dict:
    if not FYERS_AVAILABLE or not client_id or not access_token:
        return {"error": "Fyers SDK not installed or credentials missing."}

    spot_sym = FYERS_SPOT_MAP.get(index_name)
    if not spot_sym:
        return {"error": f"Spot symbol mapping not configured for {index_name}."}

    ce_sym = build_fyers_option_symbol(index_name, expiry_str, atm_strike, "CE")
    pe_sym = build_fyers_option_symbol(index_name, expiry_str, atm_strike, "PE")

    try:
        fyers = fyersModel.FyersModel(
            client_id=client_id.strip(),
            token=access_token.strip(),
            is_async=False,
            log_path="",
        )
        resp = fyers.quotes(data={"symbols": f"{spot_sym},{ce_sym},{pe_sym}"})
        if resp.get("s") != "ok":
            return {"error": f"Fyers API Error: {resp.get('message', resp)}"}

        parsed = {}
        opt_exchange_ts = 0
        for item in resp.get("d", []):
            sym = item.get("n", "")
            v = item.get("v", {})
            if sym != spot_sym and v.get("tt"):
                opt_exchange_ts = max(opt_exchange_ts, int(v.get("tt", 0)))
            parsed[sym] = {
                "ltp": float(v.get("lp", 0.0)),
                "oi": float(v.get("oi", 0.0)),
                "vol": float(v.get("volume", 0.0)),
            }

        if parsed.get(ce_sym, {}).get("ltp", 0.0) == 0.0:
            dt = datetime.strptime(expiry_str.strip(), "%Y-%m-%d")
            exch = "BSE" if index_name in ["SENSEX", "BANKEX", "SENSEX50"] else "NSE"
            alt_ce = f"{exch}:{index_name}{dt.strftime('%y')}{dt.strftime('%b').upper()}{int(atm_strike)}CE"
            alt_pe = f"{exch}:{index_name}{dt.strftime('%y')}{dt.strftime('%b').upper()}{int(atm_strike)}PE"
            resp2 = fyers.quotes(data={"symbols": f"{alt_ce},{alt_pe}"})
            for item in resp2.get("d", []):
                sym = item.get("n", "")
                v = item.get("v", {})
                if v.get("tt"):
                    opt_exchange_ts = max(opt_exchange_ts, int(v.get("tt", 0)))
                if sym == alt_ce:
                    parsed[ce_sym] = {
                        "ltp": float(v.get("lp", 0.0)),
                        "oi": float(v.get("oi", 0.0)),
                        "vol": float(v.get("volume", 0.0)),
                    }
                elif sym == alt_pe:
                    parsed[pe_sym] = {
                        "ltp": float(v.get("lp", 0.0)),
                        "oi": float(v.get("oi", 0.0)),
                        "vol": float(v.get("volume", 0.0)),
                    }

        now_ist = datetime.now(IST)
        fetch_time_ist = now_ist.strftime("%d-%b-%Y %I:%M:%S %p IST")

        live_spot = parsed.get(spot_sym, {}).get("ltp", 0.0)
        live_ce_ltp = parsed.get(ce_sym, {}).get("ltp", 0.0)
        live_pe_ltp = parsed.get(pe_sym, {}).get("ltp", 0.0)
        live_ce_oi = parsed.get(ce_sym, {}).get("oi", eod_ce_oi)
        live_pe_oi = parsed.get(pe_sym, {}).get("oi", eod_pe_oi)
        live_ce_vol = parsed.get(ce_sym, {}).get("vol", 0.0)
        live_pe_vol = parsed.get(pe_sym, {}).get("vol", 0.0)

        is_weekend = now_ist.weekday() >= 5
        mins_since_midnight = now_ist.hour * 60 + now_ist.minute
        outside_market_hours = mins_since_midnight < (9 * 60 + 15) or mins_since_midnight > (15 * 60 + 30)
        no_live_volume = (live_ce_vol + live_pe_vol) == 0

        if opt_exchange_ts > 0:
            exch_dt_ist = datetime.fromtimestamp(opt_exchange_ts, tz=IST)
            if exch_dt_ist.hour == 5 and exch_dt_ist.minute == 30 and exch_dt_ist.second == 0:
                exch_time_str = "Last Session EOD Close"
                is_market_closed = True
            else:
                exch_time_str = exch_dt_ist.strftime("%d-%b-%Y %I:%M:%S %p IST")
                is_market_closed = (exch_dt_ist.date() < now_ist.date()) or no_live_volume
        else:
            exch_time_str = (
                fetch_time_ist
                if not (is_weekend or outside_market_hours or no_live_volume)
                else "Last Session EOD Close"
            )
            is_market_closed = is_weekend or outside_market_hours or no_live_volume

        return {
            "spot_sym": spot_sym,
            "ce_sym": ce_sym,
            "pe_sym": pe_sym,
            "live_spot": live_spot,
            "live_ce_ltp": live_ce_ltp,
            "live_pe_ltp": live_pe_ltp,
            "live_ce_oi": live_ce_oi,
            "live_pe_oi": live_pe_oi,
            "ce_oi_diff": live_ce_oi - eod_ce_oi,
            "pe_oi_diff": live_pe_oi - eod_pe_oi,
            "ce_ltp_diff": live_ce_ltp - eod_ce_close,
            "pe_ltp_diff": live_pe_ltp - eod_pe_close,
            "fetch_time_ist": fetch_time_ist,
            "exch_time_ist": exch_time_str,
            "is_market_closed": is_market_closed,
        }
    except Exception as e:
        return {"error": str(e)}


def _build_stock_excel_bytes(stock_plans: list[dict], stk_date: str, set_label: str) -> bytes:
    """Builds a multi-sheet Excel workbook (.xlsx) for F&O Stock Action Plans."""
    output = io.BytesIO()
    summary_rows = []
    for p in stock_plans:
        summary_rows.append({
            "Stock": p["index"],
            "EOD_Date": stk_date,
            "Expiry": p["expiry"],
            "EOD_Spot": round(p["spot"], 2),
            "ATM_Strike": p["atm_strike"],
            "ATM_Straddle_Pts": round(p["straddle_prem"], 2),
            "PCR": p["pcr"],
            "Max_Pain": p["max_pain"],
            "Regime": p["regime"],
            "Primary_Bias": p["primary_bias"],
            "Chop_Zone_Low": round(p["naked_pe_be"], 2),
            "Chop_Zone_High": round(p["naked_ce_be"], 2),
            "Spot_Buy_Above": round(p["naked_ce_be"], 2),
            "Buy_CE_Above": round(p["atm_ce_close"], 2),
            "CE_Target_1_Trap": round(p["upper_straddle_trap"], 2),
            "CE_Target_2_Wall": round(p["ultimate_ce_wall"], 2),
            "Spot_Sell_Below": round(p["naked_pe_be"], 2),
            "Buy_PE_Above": round(p["atm_pe_close"], 2),
            "PE_Target_1_Trap": round(p["lower_straddle_trap"], 2),
            "PE_Target_2_Floor": round(p["ultimate_pe_wall"], 2),
        })

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame(summary_rows).to_excel(writer, sheet_name=f"{set_label[:20]}_Summary", index=False)
        for p in stock_plans:
            p["cheat_sheet_df"].to_excel(writer, sheet_name=p["index"][:31], index=False)

    return output.getvalue()
def _find_exact_crossing_time(
    fyers,
    fut_sym: str,
    ce_sym: str,
    pe_sym: str,
    fut_buy: float,
    fut_sell: float,
    ce_buy: float,
    pe_buy: float,
    today_str: str,
) -> str:
    """Scans today's 1-minute candles from Fyers History API to find the exact first crossing time."""
    if not fut_sym:
        return ""
    try:
        hist_resp = fyers.history(data={
            "symbol": fut_sym,
            "resolution": "1",
            "date_format": "1",
            "range_from": today_str,
            "range_to": today_str,
            "cont_flag": "1",
        })
        candles = hist_resp.get("candles", []) if hist_resp.get("s") == "ok" else []
        for c in candles:
            # c = [epoch_ts, open, high, low, close, volume]
            ts, _, high_p, low_p, _, _ = c[0], c[1], c[2], c[3], c[4], c[5]
            if high_p > fut_buy or low_p < fut_sell:
                return datetime.fromtimestamp(ts, tz=IST).strftime("%I:%M %p IST")

        # If Spot/Futures hasn't crossed yet, check ATM CE/PE 1-minute candles
        for opt_sym, trigger_px in [(ce_sym, ce_buy), (pe_sym, pe_buy)]:
            if not opt_sym or trigger_px <= 0:
                continue
            opt_hist = fyers.history(data={
                "symbol": opt_sym,
                "resolution": "1",
                "date_format": "1",
                "range_from": today_str,
                "range_to": today_str,
                "cont_flag": "1",
            })
            opt_candles = opt_hist.get("candles", []) if opt_hist.get("s") == "ok" else []
            for c in opt_candles:
                ts, _, high_p, _, _, _ = c[0], c[1], c[2], c[3], c[4], c[5]
                if high_p > trigger_px:
                    return datetime.fromtimestamp(ts, tz=IST).strftime("%I:%M %p IST")
    except Exception:
        pass
    return ""

def fetch_fyers_stock_watchlist_live(
    client_id: str,
    access_token: str,
    stock_plans: list[dict],
) -> dict:
    """Fetches live/latest Equity Spot + ATM CE + ATM PE quotes & exact intraday crossing times for up to 10 stocks."""
    if not FYERS_AVAILABLE or not client_id or not access_token:
        return {"error": "Fyers SDK not installed or credentials missing."}
    if not stock_plans:
        return {"error": "No stocks selected in watchlist."}

    spot_symbols = []
    opt_symbols = []
    sym_map = {}

    for p in stock_plans:
        sym = p["index"]
        dt = datetime.strptime(p["expiry"].strip(), "%Y-%m-%d")
        yy_mmm = f"{dt.strftime('%y')}{dt.strftime('%b').upper()}"
        k_val = p["atm_strike"]
        k_str = str(int(k_val)) if float(k_val).is_integer() else f"{k_val:g}"

        spot_sym = f"NSE:{sym}-EQ"
        ce_sym = f"NSE:{sym}{yy_mmm}{k_str}CE"
        pe_sym = f"NSE:{sym}{yy_mmm}{k_str}PE"

        spot_symbols.append(spot_sym)
        opt_symbols.extend([ce_sym, pe_sym])
        sym_map[sym] = {"spot": spot_sym, "ce": ce_sym, "pe": pe_sym, "plan": p}

    try:
        fyers = fyersModel.FyersModel(
            client_id=client_id.strip(),
            token=access_token.strip(),
            is_async=False,
            log_path="",
        )

        # Fetch Equity Spots cleanly first so expired option symbols never block stock prices
        raw_quotes = {}
        resp_eq = fyers.quotes(data={"symbols": ",".join(dict.fromkeys(spot_symbols))})
        if resp_eq.get("s") != "ok":
            return {"error": f"Fyers API Error: {resp_eq.get('message', resp_eq)}"}

        for item in resp_eq.get("d", []):
            n = item.get("n", "")
            v = item.get("v", {})
            raw_quotes[n] = {
                "ltp": float(v.get("lp", 0.0)),
                "oi": float(v.get("oi", 0.0)),
                "vol": float(v.get("volume", 0.0)),
            }

        # Fetch Option quotes separately (best-effort if expiry is still active)
        opt_exchange_ts = 0
        if opt_symbols:
            resp_opt = fyers.quotes(data={"symbols": ",".join(dict.fromkeys(opt_symbols))})
            if resp_opt.get("s") == "ok":
                for item in resp_opt.get("d", []):
                    n = item.get("n", "")
                    v = item.get("v", {})
                    if v.get("tt"):
                        opt_exchange_ts = max(opt_exchange_ts, int(v.get("tt", 0)))
                    raw_quotes[n] = {
                        "ltp": float(v.get("lp", 0.0)),
                        "oi": float(v.get("oi", 0.0)),
                        "vol": float(v.get("volume", 0.0)),
                    }

        now_ist = datetime.now(IST)
        fetch_time_ist = now_ist.strftime("%d-%b-%Y %I:%M:%S %p IST")
        today_str = now_ist.strftime("%Y-%m-%d")
        is_weekend = now_ist.weekday() >= 5
        mins_since_midnight = now_ist.hour * 60 + now_ist.minute
        outside_hours = mins_since_midnight < (9 * 60 + 15) or mins_since_midnight > (15 * 60 + 30)

        results = {}
        total_opt_vol = 0.0
        for sym, info in sym_map.items():
            p = info["plan"]
            q_spot = raw_quotes.get(info["spot"], {})
            q_ce = raw_quotes.get(info["ce"], {})
            q_pe = raw_quotes.get(info["pe"], {})

            l_spot = q_spot.get("ltp", 0.0)
            l_ce = q_ce.get("ltp", 0.0)
            l_pe = q_pe.get("ltp", 0.0)
            total_opt_vol += q_ce.get("vol", 0.0) + q_pe.get("vol", 0.0)

            spot_buy = round(p["naked_ce_be"], 2)
            spot_sell = round(p["naked_pe_be"], 2)
            ce_buy = round(p["atm_ce_close"], 2)
            pe_buy = round(p["atm_pe_close"], 2)

            is_crossed_now = (
                (l_spot > spot_buy)
                or (0 < l_spot < spot_sell)
                or (l_ce > ce_buy and l_ce > 0)
                or (l_pe > pe_buy and l_pe > 0)
            )

            # Always scan today's 1-min intraday candles on weekdays (even after 3:30 PM close)
            exact_time = ""
            if is_crossed_now and not is_weekend:
                exact_time = _find_exact_crossing_time(
                    fyers=fyers,
                    fut_sym=info["spot"],
                    ce_sym=info["ce"],
                    pe_sym=info["pe"],
                    fut_buy=spot_buy,
                    fut_sell=spot_sell,
                    ce_buy=ce_buy,
                    pe_buy=pe_buy,
                    today_str=today_str,
                )

            results[sym] = {
                "live_spot": l_spot,
                "live_ce_ltp": l_ce,
                "live_pe_ltp": l_pe,
                "ce_oi_diff": q_ce.get("oi", p["atm_ce_oi"]) - p["atm_ce_oi"],
                "pe_oi_diff": q_pe.get("oi", p["atm_pe_oi"]) - p["atm_pe_oi"],
                "ce_ltp_diff": l_ce - p["atm_ce_close"],
                "pe_ltp_diff": l_pe - p["atm_pe_close"],
                "exact_crossed_time": exact_time,
            }

        no_vol = total_opt_vol == 0
        if opt_exchange_ts > 0:
            exch_dt_ist = datetime.fromtimestamp(opt_exchange_ts, tz=IST)
            if exch_dt_ist.hour == 5 and exch_dt_ist.minute == 30 and exch_dt_ist.second == 0:
                exch_time_str = "Last Session EOD Close"
                is_closed = True
            else:
                exch_time_str = exch_dt_ist.strftime("%d-%b-%Y %I:%M:%S %p IST")
                is_closed = (exch_dt_ist.date() < now_ist.date()) or no_vol
        else:
            exch_time_str = fetch_time_ist if not (is_weekend or outside_hours or no_vol) else "Last Session EOD Close"
            is_closed = is_weekend or outside_hours or no_vol

        return {
            "stocks": results,
            "fetch_time_ist": fetch_time_ist,
            "exch_time_ist": exch_time_str,
            "is_market_closed": is_closed,
        }
    except Exception as e:
        return {"error": str(e)}

# =====================================================================
# CORE EOD ANALYTICS ENGINE
# =====================================================================
def classify_activity(chg_pct: float, oi_chg: float) -> str:
    if chg_pct > 0 and oi_chg > 0:
        return "Option Buying"
    elif chg_pct <= 0 and oi_chg > 0:
        return "Option Writing"
    elif chg_pct > 0 and oi_chg <= 0:
        return "Short Covering"
    else:
        return "Long Unwinding"


def compute_max_pain(df_exp: pd.DataFrame) -> float:
    strikes = sorted(df_exp["Strike"].dropna().unique())
    if not strikes:
        return 0.0

    ce_series = df_exp[df_exp["Option_Type"] == "CE"].groupby("Strike")["OI"].sum()
    pe_series = df_exp[df_exp["Option_Type"] == "PE"].groupby("Strike")["OI"].sum()

    min_pain = float("inf")
    max_pain_strike = strikes[len(strikes) // 2]

    for test_strike in strikes:
        ce_loss = sum(max(0.0, test_strike - k) * ce_series.get(k, 0.0) for k in strikes)
        pe_loss = sum(max(0.0, k - test_strike) * pe_series.get(k, 0.0) for k in strikes)
        total_pain = ce_loss + pe_loss
        if total_pain < min_pain:
            min_pain = total_pain
            max_pain_strike = test_strike

    return float(max_pain_strike)


import gc

def read_csv_or_zip(uploaded_file) -> list[pd.DataFrame]:
    dfs = []
    name = uploaded_file.name.lower()

    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(uploaded_file.read())) as zf:
            for inner_name in zf.namelist():
                if inner_name.lower().endswith(".csv") and not inner_name.startswith("__MACOSX"):
                    with zf.open(inner_name) as f:
                        dfs.append(pd.read_csv(f, low_memory=False))
    elif name.endswith(".csv"):
        dfs.append(pd.read_csv(uploaded_file, low_memory=False))

    return dfs


def _optimize_df_memory(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    for col in ["Instrument", "Trade_Date", "Index", "Expiry", "Option_Type", "Activity"]:
        if col in df.columns:
            df[col] = df[col].astype("category")
    for col in ["Strike", "Close", "Chg%", "Spot", "Cr"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float32")
    for col in ["Volume", "OI", "OI_Chg"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype("int64")
    return df


@st.cache_data(max_entries=2, show_spinner="Parsing NSE/BSE Bhavcopy...")
def parse_bhavcopy_files(uploaded_files) -> pd.DataFrame:
    frames = []

    for up_file in uploaded_files:
        up_file.seek(0)
        raw_list = read_csv_or_zip(up_file)
        for raw in raw_list:
            if "FinInstrmTp" not in raw.columns or "OptnTp" not in raw.columns:
                continue

            inst_col = raw["FinInstrmTp"].astype(str).str.strip()
            sub = raw[inst_col.isin(["IDO", "STO"])].copy()
            if sub.empty:
                continue

            prev_close = pd.to_numeric(sub["PrvsClsgPric"], errors="coerce").replace(0, np.nan)
            close_price = pd.to_numeric(sub["ClsPric"], errors="coerce").fillna(0.0)
            chg_pct = ((close_price - prev_close) / prev_close * 100).fillna(0.0)
            vol = pd.to_numeric(sub["TtlTradgVol"], errors="coerce").fillna(0)

            if "TtlTrfVal" in sub.columns:
                trf_val = pd.to_numeric(sub["TtlTrfVal"], errors="coerce").fillna(0.0)
                cr_val = np.where(trf_val > 0, trf_val / 1e7, (close_price * vol) / 1e7)
            else:
                cr_val = (close_price * vol) / 1e7

            trade_dt = (
                sub["TradDt"].astype(str).str.strip()
                if "TradDt" in sub.columns
                else "Latest"
            )

            mapped = pd.DataFrame({
                "Instrument": sub["FinInstrmTp"].astype(str).str.strip(),
                "Trade_Date": trade_dt,
                "Index": sub["TckrSymb"].astype(str).str.strip(),
                "Expiry": sub["XpryDt"].astype(str).str.strip(),
                "Strike": pd.to_numeric(sub["StrkPric"], errors="coerce"),
                "Option_Type": sub["OptnTp"].astype(str).str.strip(),
                "Close": close_price,
                "Chg%": chg_pct.round(4),
                "Volume": vol,
                "OI": pd.to_numeric(sub["OpnIntrst"], errors="coerce").fillna(0),
                "OI_Chg": pd.to_numeric(sub["ChngInOpnIntrst"], errors="coerce").fillna(0),
                "Spot": pd.to_numeric(sub["UndrlygPric"], errors="coerce").fillna(0.0),
                "Cr": np.round(cr_val, 2),
            })

            mapped = mapped.dropna(subset=["Strike"])
            mapped["Activity"] = np.where(
                (mapped["Chg%"] > 0) & (mapped["OI_Chg"] > 0), "Option Buying",
                np.where(
                    (mapped["Chg%"] <= 0) & (mapped["OI_Chg"] > 0), "Option Writing",
                    np.where((mapped["Chg%"] > 0) & (mapped["OI_Chg"] <= 0), "Short Covering", "Long Unwinding")
                )
            )
            frames.append(_optimize_df_memory(mapped))
            del sub, mapped

        del raw_list
        gc.collect()

    if not frames:
        return pd.DataFrame()

    combined = pd.concat(frames, ignore_index=True)
    del frames
    combined = combined.drop_duplicates(
        subset=["Instrument", "Trade_Date", "Index", "Expiry", "Strike", "Option_Type"]
    )
    combined = _optimize_df_memory(combined)
    gc.collect()
    return combined


MCX_TARGET_SYMBOLS = ["CRUDEOIL", "CRUDEOILM", "NATURALGAS", "GOLD", "GOLDM", "SILVER", "SILVERM"]


@st.cache_data(max_entries=2, show_spinner="Parsing MCX Bhavcopy...")
def parse_mcx_bhavcopy_files(uploaded_files) -> pd.DataFrame:
    """
    Universal parser for MCX Bhavcopy (.csv or .zip):
    Supports BOTH SEBI UDiFF format (TckrSymb, FinInstrmTp) AND Legacy MCX format (Symbol, Instrument Name).
    Maps exact-month Futures price first, falling back to the nearest active Futures contract
    (e.g., for bi-monthly GOLD/SILVER contracts where option and futures expiry months differ).
    """
    frames = []

    for up_file in uploaded_files:
        up_file.seek(0)
        raw_list = read_csv_or_zip(up_file)
        for raw in raw_list:
            cols = set(raw.columns)

            # ---------------------------------------------------------
            # CASE A: SEBI UDiFF MCX FORMAT
            # ---------------------------------------------------------
            if "TckrSymb" in cols and "FinInstrmTp" in cols:
                df_u = raw.copy()
                df_u["TckrSymb"] = df_u["TckrSymb"].astype(str).str.strip().str.upper()
                df_u = df_u[df_u["TckrSymb"].isin(MCX_TARGET_SYMBOLS)].copy()
                if df_u.empty:
                    continue

                df_u["FinInstrmTp"] = df_u["FinInstrmTp"].astype(str).str.strip().str.upper()
                df_u["XpryDt"] = df_u["XpryDt"].astype(str).str.strip()
                df_u["TradDt"] = df_u["TradDt"].astype(str).str.strip() if "TradDt" in cols else "Latest"

                fut_rows = df_u[df_u["FinInstrmTp"].isin(["FUTCOM", "FU", "IDF", "STF"])].copy()
                fut_exact_map = {}
                fut_nearest_map = {}

                if not fut_rows.empty:
                    fut_rows["ClsPric_num"] = pd.to_numeric(fut_rows["ClsPric"], errors="coerce").fillna(0.0)
                    fut_valid = fut_rows[fut_rows["ClsPric_num"] > 0].sort_values(by="XpryDt")

                    for _, fr in fut_valid.iterrows():
                        exact_key = (fr["TradDt"], fr["TckrSymb"], fr["XpryDt"][:7])
                        fut_exact_map[exact_key] = float(fr["ClsPric_num"])

                        near_key = (fr["TradDt"], fr["TckrSymb"])
                        if near_key not in fut_nearest_map and fr["XpryDt"] >= fr["TradDt"]:
                            fut_nearest_map[near_key] = float(fr["ClsPric_num"])

                    # Fallback if all futures rows had XpryDt < TradDt
                    for _, fr in fut_valid.iterrows():
                        near_key = (fr["TradDt"], fr["TckrSymb"])
                        if near_key not in fut_nearest_map:
                            fut_nearest_map[near_key] = float(fr["ClsPric_num"])

                opt_rows = df_u[df_u["FinInstrmTp"].isin(["OPF", "OPTCOM", "OP", "IDO", "STO"])].copy()
                if opt_rows.empty:
                    continue

                prev_close = pd.to_numeric(opt_rows["PrvsClsgPric"], errors="coerce").replace(0, np.nan)
                close_price = pd.to_numeric(opt_rows["ClsPric"], errors="coerce").fillna(0.0)
                chg_pct = ((close_price - prev_close) / prev_close * 100).fillna(0.0)
                vol = pd.to_numeric(opt_rows["TtlTradgVol"], errors="coerce").fillna(0)

                if "TtlTrfVal" in cols:
                    trf_val = pd.to_numeric(opt_rows["TtlTrfVal"], errors="coerce").fillna(0.0)
                    cr_val = np.where(trf_val > 0, trf_val / 1e7, (close_price * vol) / 1e7)
                else:
                    cr_val = (close_price * vol) / 1e7

                raw_spot = (
                    pd.to_numeric(opt_rows["UndrlygPric"], errors="coerce").fillna(0.0)
                    if "UndrlygPric" in cols
                    else pd.Series(0.0, index=opt_rows.index)
                )
                resolved_spots = []
                for idx_r, row in opt_rows.iterrows():
                    sp = float(raw_spot.loc[idx_r])
                    if sp <= 0:
                        sp = fut_exact_map.get(
                            (row["TradDt"], row["TckrSymb"], row["XpryDt"][:7]),
                            fut_nearest_map.get((row["TradDt"], row["TckrSymb"]), 0.0),
                        )
                    resolved_spots.append(sp)

                mapped = pd.DataFrame({
                    "Instrument": "MCX",
                    "Trade_Date": opt_rows["TradDt"].values,
                    "Index": opt_rows["TckrSymb"].values,
                    "Expiry": opt_rows["XpryDt"].values,
                    "Strike": pd.to_numeric(opt_rows["StrkPric"], errors="coerce").values,
                    "Option_Type": opt_rows["OptnTp"].astype(str).str.strip().str.upper().values,
                    "Close": close_price.values,
                    "Chg%": chg_pct.round(4).values,
                    "Volume": vol.values,
                    "OI": pd.to_numeric(opt_rows["OpnIntrst"], errors="coerce").fillna(0).values,
                    "OI_Chg": pd.to_numeric(opt_rows["ChngInOpnIntrst"], errors="coerce").fillna(0).values,
                    "Spot": resolved_spots,
                    "Cr": np.round(cr_val, 2),
                })

            # ---------------------------------------------------------
            # CASE B: LEGACY MCX BHAVCOPY FORMAT (Symbol, Instrument Name)
            # ---------------------------------------------------------
            elif "Symbol" in cols and "Instrument Name" in cols:
                df_l = raw.copy()
                df_l["Symbol"] = df_l["Symbol"].astype(str).str.strip().str.upper()
                df_l = df_l[df_l["Symbol"].isin(MCX_TARGET_SYMBOLS)].copy()
                if df_l.empty:
                    continue

                df_l["Instrument Name"] = df_l["Instrument Name"].astype(str).str.strip().str.upper()
                trade_dt_col = "Date" if "Date" in cols else ("Trade Date" if "Trade Date" in cols else None)
                if trade_dt_col:
                    df_l["Norm_TradeDt"] = pd.to_datetime(df_l[trade_dt_col], errors="coerce").dt.strftime("%Y-%m-%d").fillna("Latest")
                else:
                    df_l["Norm_TradeDt"] = "Latest"

                df_l["Norm_Expiry"] = (
                    pd.to_datetime(df_l["Expiry Date"], format="mixed", errors="coerce")
                    .dt.strftime("%Y-%m-%d")
                    .fillna(df_l["Expiry Date"].astype(str))
                )

                fut_rows = df_l[df_l["Instrument Name"] == "FUTCOM"].copy()
                fut_exact_map = {}
                fut_nearest_map = {}

                if not fut_rows.empty:
                    fut_rows["Close_num"] = pd.to_numeric(fut_rows["Close"], errors="coerce").fillna(0.0)
                    fut_valid = fut_rows[fut_rows["Close_num"] > 0].sort_values(by="Norm_Expiry")

                    for _, fr in fut_valid.iterrows():
                        exact_key = (fr["Norm_TradeDt"], fr["Symbol"], fr["Norm_Expiry"][:7])
                        fut_exact_map[exact_key] = float(fr["Close_num"])

                        near_key = (fr["Norm_TradeDt"], fr["Symbol"])
                        if near_key not in fut_nearest_map and fr["Norm_Expiry"] >= fr["Norm_TradeDt"]:
                            fut_nearest_map[near_key] = float(fr["Close_num"])

                    for _, fr in fut_valid.iterrows():
                        near_key = (fr["Norm_TradeDt"], fr["Symbol"])
                        if near_key not in fut_nearest_map:
                            fut_nearest_map[near_key] = float(fr["Close_num"])

                opt_rows = df_l[df_l["Instrument Name"].isin(["OPTFUT", "OPTCOM"])].copy()
                if opt_rows.empty:
                    continue

                prev_col = "Previous Close" if "Previous Close" in cols else ("Prev. Close" if "Prev. Close" in cols else None)
                close_price = pd.to_numeric(opt_rows["Close"], errors="coerce").fillna(0.0)
                if prev_col:
                    prev_close = pd.to_numeric(opt_rows[prev_col], errors="coerce").replace(0, np.nan)
                    chg_pct = ((close_price - prev_close) / prev_close * 100).fillna(0.0)
                else:
                    chg_pct = pd.Series(0.0, index=opt_rows.index)

                vol_col = "Volume(Lots)" if "Volume(Lots)" in cols else ("Volume" if "Volume" in cols else None)
                oi_col = "Open Interest(Lots)" if "Open Interest(Lots)" in cols else ("Open Interest" if "Open Interest" in cols else None)
                oichg_col = "Change in OI(Lots)" if "Change in OI(Lots)" in cols else ("Change in OI" if "Change in OI" in cols else None)
                val_col = "Value(Lacs)" if "Value(Lacs)" in cols else None

                vol = pd.to_numeric(opt_rows[vol_col], errors="coerce").fillna(0) if vol_col else pd.Series(0, index=opt_rows.index)
                oi = pd.to_numeric(opt_rows[oi_col], errors="coerce").fillna(0) if oi_col else pd.Series(0, index=opt_rows.index)
                oi_chg = pd.to_numeric(opt_rows[oichg_col], errors="coerce").fillna(0) if oichg_col else pd.Series(0, index=opt_rows.index)

                if val_col:
                    cr_val = pd.to_numeric(opt_rows[val_col], errors="coerce").fillna(0.0) / 100.0
                else:
                    cr_val = (close_price * vol) / 1e7

                resolved_spots = [
                    fut_exact_map.get(
                        (r["Norm_TradeDt"], r["Symbol"], r["Norm_Expiry"][:7]),
                        fut_nearest_map.get((r["Norm_TradeDt"], r["Symbol"]), 0.0),
                    )
                    for _, r in opt_rows.iterrows()
                ]

                mapped = pd.DataFrame({
                    "Instrument": "MCX",
                    "Trade_Date": opt_rows["Norm_TradeDt"].values,
                    "Index": opt_rows["Symbol"].values,
                    "Expiry": opt_rows["Norm_Expiry"].values,
                    "Strike": pd.to_numeric(opt_rows["Strike Price"], errors="coerce").values,
                    "Option_Type": opt_rows["Option Type"].astype(str).str.strip().str.upper().values,
                    "Close": close_price.values,
                    "Chg%": chg_pct.round(4).values,
                    "Volume": vol.values,
                    "OI": oi.values,
                    "OI_Chg": oi_chg.values,
                    "Spot": resolved_spots,
                    "Cr": np.round(cr_val, 2),
                })
            else:
                continue

            mapped = mapped.dropna(subset=["Strike"])
            mapped["Activity"] = np.where(
                (mapped["Chg%"] > 0) & (mapped["OI_Chg"] > 0), "Option Buying",
                np.where(
                    (mapped["Chg%"] <= 0) & (mapped["OI_Chg"] > 0), "Option Writing",
                    np.where((mapped["Chg%"] > 0) & (mapped["OI_Chg"] <= 0), "Short Covering", "Long Unwinding")
                )
            )
            frames.append(_optimize_df_memory(mapped))

        del raw_list
        gc.collect()

    if not frames:
        return pd.DataFrame()

    combined = pd.concat(frames, ignore_index=True)
    del frames
    combined = combined.drop_duplicates(
        subset=["Instrument", "Trade_Date", "Index", "Expiry", "Strike", "Option_Type"]
    )
    combined = _optimize_df_memory(combined)
    gc.collect()
    return combined

def filter_strike_window(sub: pd.DataFrame, strike_window: str) -> tuple[pd.DataFrame, float, float]:
    spot = float(sub["Spot"].iloc[0]) if sub["Spot"].iloc[0] > 0 else float(sub["Strike"].median())
    strikes = sorted(sub["Strike"].unique())
    atm_strike = float(min(strikes, key=lambda x: abs(x - spot)))

    if strike_window == "All Strikes" or not strikes:
        return sub, spot, atm_strike

    n_strikes = int(strike_window.replace("±", "").split()[0])
    atm_idx = strikes.index(atm_strike)
    low_idx = max(0, atm_idx - n_strikes)
    high_idx = min(len(strikes) - 1, atm_idx + n_strikes)
    allowed_strikes = set(strikes[low_idx : high_idx + 1])

    filtered = sub[sub["Strike"].isin(allowed_strikes)].copy()
    return filtered, spot, atm_strike


def analyze_index_action_plan(
    df: pd.DataFrame, index_name: str, selected_expiry: str, strike_window: str
) -> dict:
    raw_sub = df[(df["Index"] == index_name) & (df["Expiry"] == selected_expiry)].copy()
    if raw_sub.empty:
        return {}

    sub, spot, atm_strike = filter_strike_window(raw_sub, strike_window)
    strikes = sorted(sub["Strike"].unique())
    strike_step = float(np.median(np.diff(strikes))) if len(strikes) > 1 else 50.0

    atm_ce_rows = sub[(sub["Strike"] == atm_strike) & (sub["Option_Type"] == "CE")]
    atm_pe_rows = sub[(sub["Strike"] == atm_strike) & (sub["Option_Type"] == "PE")]

    atm_ce_close = float(atm_ce_rows["Close"].iloc[0]) if not atm_ce_rows.empty else 0.0
    atm_pe_close = float(atm_pe_rows["Close"].iloc[0]) if not atm_pe_rows.empty else 0.0
    atm_ce_act = str(atm_ce_rows["Activity"].iloc[0]) if not atm_ce_rows.empty else "N/A"
    atm_pe_act = str(atm_pe_rows["Activity"].iloc[0]) if not atm_pe_rows.empty else "N/A"
    atm_ce_oi = float(atm_ce_rows["OI"].iloc[0]) if not atm_ce_rows.empty else 0.0
    atm_pe_oi = float(atm_pe_rows["OI"].iloc[0]) if not atm_pe_rows.empty else 0.0

    straddle_prem = atm_ce_close + atm_pe_close
    naked_ce_be = atm_strike + atm_ce_close
    naked_pe_be = atm_strike - atm_pe_close
    upper_straddle_trap = atm_strike + straddle_prem
    lower_straddle_trap = atm_strike - straddle_prem

    top10_turn = sub.sort_values(by="Cr", ascending=False).head(10)
    top_turn_row = top10_turn.iloc[0]
    top_turn_label = f"{int(top_turn_row['Strike'])} {top_turn_row['Option_Type']}"
    top_turn_cr = float(top_turn_row["Cr"])
    top_turn_close = float(top_turn_row["Close"])

    itm_ce_writing = top10_turn[
        (top10_turn["Option_Type"] == "CE")
        & (top10_turn["Strike"] <= spot - strike_step)
        & (top10_turn["Activity"] == "Option Writing")
    ]
    itm_pe_writing = top10_turn[
        (top10_turn["Option_Type"] == "PE")
        & (top10_turn["Strike"] >= spot + strike_step)
        & (top10_turn["Activity"] == "Option Writing")
    ]

    ce_all = sub[sub["Option_Type"] == "CE"]
    pe_all = sub[sub["Option_Type"] == "PE"]
    total_ce_oi = float(ce_all["OI"].sum())
    total_pe_oi = float(pe_all["OI"].sum())
    pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 0.0

    net_ce_oi_chg = float(ce_all["OI_Chg"].sum())
    net_pe_oi_chg = float(pe_all["OI_Chg"].sum())

    strongest_ce_row = ce_all.sort_values(by="OI", ascending=False).iloc[0] if not ce_all.empty else None
    strongest_pe_row = pe_all.sort_values(by="OI", ascending=False).iloc[0] if not pe_all.empty else None
    max_pain = compute_max_pain(sub)

    otm_ce_walls = ce_all[ce_all["Strike"] > naked_ce_be].sort_values(by="OI", ascending=False)
    ultimate_ce_wall = float(otm_ce_walls["Strike"].iloc[0]) if not otm_ce_walls.empty else upper_straddle_trap

    otm_pe_walls = pe_all[pe_all["Strike"] < naked_pe_be].sort_values(by="OI", ascending=False)
    ultimate_pe_wall = float(otm_pe_walls["Strike"].iloc[0]) if not otm_pe_walls.empty else lower_straddle_trap

    total_vol = float(sub["Volume"].sum())
    if total_vol < 500:
        regime = "ILLIQUID — DO NOT TRADE"
        primary_bias = "AVOID (Zero/Thin Liquidity & Wide Spreads)"
    elif atm_ce_act == "Option Writing" and atm_pe_act == "Option Writing":
        regime = "TRAP / RANGEBOUND (Double-Sided Writing — Avoid 9:15 AM Buy)"
        if not itm_ce_writing.empty and itm_pe_writing.empty:
            primary_bias = "PE Breakdown Favored (Institutions Writing ITM Calls)"
        elif not itm_pe_writing.empty and itm_ce_writing.empty:
            primary_bias = "CE Breakout Favored (Institutions Writing ITM Puts)"
        elif pcr < 0.85:
            primary_bias = "Slight Downside / Capped Upside (Low PCR + Call Wall)"
        elif pcr > 1.15:
            primary_bias = "Buy-on-Dips / Upside Squeeze Favored (Strong Put Floor)"
        else:
            primary_bias = "Neutral Straddle Pin — Trade Only Outside Breakevens"
    elif atm_ce_act in ["Option Buying", "Short Covering"] and atm_pe_act == "Option Writing":
        regime = "PERFECT UPSIDE SETUP (CE Momentum + PE Floor)"
        primary_bias = "STRONG CE BUY"
    elif atm_pe_act in ["Option Buying", "Short Covering"] and atm_ce_act == "Option Writing":
        regime = "PERFECT DOWNSIDE SETUP (PE Momentum + CE Ceiling)"
        primary_bias = "STRONG PE BUY"
    else:
        regime = "MIXED / TRANSITIONAL"
        primary_bias = "Wait for ATM Breakeven Confirmation"

    ce_wall_desc = (
        f"Ultimate Call Wall ({int(strongest_ce_row['Strike'])} CE: {strongest_ce_row['OI']/1e5:.2f}L OI)"
        if strongest_ce_row is not None
        else "Upper Resistance"
    )
    pe_wall_desc = (
        f"Major Outer Put Floor ({int(strongest_pe_row['Strike'])} PE: {strongest_pe_row['OI']/1e5:.2f}L OI)"
        if strongest_pe_row is not None
        else "Lower Support"
    )

    cheat_sheet = [
        {"Level": round(ultimate_ce_wall, 2), "Source Chart": "Chart 3 (OI Drill-Down)", "Role & Institutional Meaning": ce_wall_desc},
        {"Level": round(upper_straddle_trap, 2), "Source Chart": f"Chart 1 ({int(atm_strike)} Straddle)", "Role & Institutional Meaning": f"Upper Full Straddle Trap ({int(atm_strike)} + {straddle_prem:.2f})"},
        {"Level": round(naked_ce_be, 2), "Source Chart": f"Chart 1 & 2 ({int(atm_strike)} CE)", "Role & Institutional Meaning": f"CE Buy Breakout Level ({int(atm_strike)} CE Writer Breakeven)"},
        {"Level": round(max_pain, 2), "Source Chart": "Chart 1, 2 & 3", "Role & Institutional Meaning": f"Max Pain Anchor (Spot: {spot:.2f} | ATM: {int(atm_strike)})"},
        {"Level": round(float(top_turn_row["Strike"]), 2), "Source Chart": f"Chart 2 (₹{top_turn_cr:,.0f} Cr)", "Role & Institutional Meaning": f"Highest Turnover Strike ({top_turn_label} @ ₹{top_turn_close:.2f})"},
        {"Level": round(naked_pe_be, 2), "Source Chart": f"Chart 1 ({int(atm_strike)} PE Close)", "Role & Institutional Meaning": f"PE Buy Breakdown Level ({int(atm_strike)} PE Writer Breakeven)"},
        {"Level": round(lower_straddle_trap, 2), "Source Chart": f"Chart 1 ({int(atm_strike)} Straddle)", "Role & Institutional Meaning": f"Lower Full Straddle Trap ({int(atm_strike)} - {straddle_prem:.2f})"},
        {"Level": round(ultimate_pe_wall, 2), "Source Chart": "Chart 3 (OI Drill-Down)", "Role & Institutional Meaning": pe_wall_desc},
    ]

    cheat_sheet_df = (
        pd.DataFrame(cheat_sheet)
        .drop_duplicates(subset=["Level", "Role & Institutional Meaning"])
        .sort_values(by="Level", ascending=False)
        .reset_index(drop=True)
    )

    return {
        "index": index_name,
        "expiry": selected_expiry,
        "spot": spot,
        "atm_strike": atm_strike,
        "strike_step": strike_step,
        "atm_ce_close": atm_ce_close,
        "atm_pe_close": atm_pe_close,
        "atm_ce_act": atm_ce_act,
        "atm_pe_act": atm_pe_act,
        "atm_ce_oi": atm_ce_oi,
        "atm_pe_oi": atm_pe_oi,
        "straddle_prem": straddle_prem,
        "naked_ce_be": naked_ce_be,
        "naked_pe_be": naked_pe_be,
        "upper_straddle_trap": upper_straddle_trap,
        "lower_straddle_trap": lower_straddle_trap,
        "max_pain": max_pain,
        "pcr": pcr,
        "net_ce_oi_chg": net_ce_oi_chg,
        "net_pe_oi_chg": net_pe_oi_chg,
        "top_turn_label": top_turn_label,
        "top_turn_cr": top_turn_cr,
        "itm_ce_strikes": sorted([int(s) for s in itm_ce_writing["Strike"].tolist()]),
        "itm_pe_strikes": sorted([int(s) for s in itm_pe_writing["Strike"].tolist()]),
        "regime": regime,
        "primary_bias": primary_bias,
        "cheat_sheet_df": cheat_sheet_df,
        "ultimate_ce_wall": ultimate_ce_wall,
        "ultimate_pe_wall": ultimate_pe_wall,
        "strongest_ce_row": strongest_ce_row,
        "strongest_pe_row": strongest_pe_row,
        "filtered_sub": sub,
        "raw_sub": raw_sub,
    }
# =====================================================================
# TAB 1 COMPONENTS: LIVE VALIDATOR, OI CHARTS & MULTI-DAY COMPARISON
# =====================================================================
def render_live_fyers_validator(plan: dict, client_id: str, access_token: str):
    st.markdown("#### ⚡ Live Market vs. EOD Plan Validator (Fyers API v3)")

    if not client_id or not access_token:
        st.info(
            "Generate or paste your **Fyers Access Token** in the left sidebar to validate "
            "whether today's live market is confirming or invalidating these EOD levels."
        )
        return

    col_btn, col_info = st.columns([1, 3])
    with col_btn:
        refresh_live = st.button("🔄 Fetch Live Fyers Quotes", type="primary", width="stretch")
    with col_info:
        st.caption(
            f"Monitors Live Spot + ATM `{int(plan['atm_strike'])} CE` (EOD: ₹{plan['atm_ce_close']:.2f}) & "
            f"`{int(plan['atm_strike'])} PE` (EOD: ₹{plan['atm_pe_close']:.2f}) against EOD Breakevens."
        )

    if refresh_live or f"live_cache_{plan['index']}" in st.session_state:
        if refresh_live:
            live = fetch_fyers_live_status(
                client_id=client_id,
                access_token=access_token,
                index_name=plan["index"],
                expiry_str=plan["expiry"],
                atm_strike=plan["atm_strike"],
                eod_ce_close=plan["atm_ce_close"],
                eod_pe_close=plan["atm_pe_close"],
                eod_ce_oi=plan["atm_ce_oi"],
                eod_pe_oi=plan["atm_pe_oi"],
            )
            st.session_state[f"live_cache_{plan['index']}"] = live
        else:
            live = st.session_state[f"live_cache_{plan['index']}"]

        if "error" in live:
            st.error(live["error"])
            return

        if live.get("is_market_closed"):
            st.warning(
                f"⏸️ **Market Closed / Holiday ({live['fetch_time_ist']}):** Live trading is inactive "
                f"(`0` today option volume). Values below reflect **{live['exch_time_ist']}**."
            )
        else:
            st.caption(f"🟢 **Live Exchange Tick:** `{live['exch_time_ist']}` | **Checked:** `{live['fetch_time_ist']}`")

        l_spot = live["live_spot"]
        l_ce = live["live_ce_ltp"]
        l_pe = live["live_pe_ltp"]
        ce_oi_diff = live["ce_oi_diff"]
        pe_oi_diff = live["pe_oi_diff"]
        occurred_at = live["exch_time_ist"]

        m1, m2, m3, m4 = st.columns(4)
        m1.metric(
            f"{plan['index']} Spot",
            f"{l_spot:,.2f}",
            f"{l_spot - plan['spot']:+,.2f} vs Selected EOD",
        )
        m2.metric(
            f"{int(plan['atm_strike'])} CE",
            f"₹{l_ce:,.2f}",
            f"{live['ce_ltp_diff']:+.2f} | OI: {ce_oi_diff/1e5:+.2f}L",
        )
        m3.metric(
            f"{int(plan['atm_strike'])} PE",
            f"₹{l_pe:,.2f}",
            f"{live['pe_ltp_diff']:+.2f} | OI: {pe_oi_diff/1e5:+.2f}L",
        )

        state_key = f"signal_log_{plan['index']}"
        if l_spot > plan["naked_ce_be"]:
            if l_ce > plan["atm_ce_close"] and ce_oi_diff < 0:
                sig_type = "BUY_CE"
                if st.session_state.get(state_key, {}).get("type") != sig_type:
                    st.session_state[state_key] = {"type": sig_type, "time": occurred_at}
                first_seen = st.session_state[state_key]["time"]

                verdict = f"🟢 ACTION: BUY CE NOW (Occurred: {first_seen})"
                detail = f"Spot ({l_spot:,.2f}) broke above EOD CE Breakeven ({plan['naked_ce_be']:,.2f}) AND Call OI dropped ({ce_oi_diff/1e5:+.2f}L). Even if EOD favored PE, FLIP TO CE."
                m4.metric("Verdict", "BUY CE", first_seen)
                st.success(f"**{verdict}**\n\n{detail}")
            else:
                verdict = f"⚠️ CAUTION: SPOT ABOVE CE BREAKEVEN, WAITING FOR OI UNWINDING ({occurred_at})"
                detail = f"Spot ({l_spot:,.2f}) crossed {plan['naked_ce_be']:,.2f}, but Call OI has not dropped yet ({ce_oi_diff/1e5:+.2f}L). Wait for CE OI to turn negative before buying CE."
                m4.metric("Verdict", "WAIT CE", "OI Not Dropping")
                st.warning(f"**{verdict}**\n\n{detail}")

        elif l_spot < plan["naked_pe_be"]:
            if l_pe > plan["atm_pe_close"] and pe_oi_diff < 0:
                sig_type = "BUY_PE"
                if st.session_state.get(state_key, {}).get("type") != sig_type:
                    st.session_state[state_key] = {"type": sig_type, "time": occurred_at}
                first_seen = st.session_state[state_key]["time"]

                verdict = f"🔴 ACTION: BUY PE NOW (Occurred: {first_seen})"
                detail = f"Spot ({l_spot:,.2f}) broke below EOD PE Breakeven ({plan['naked_pe_be']:,.2f}) AND Put OI dropped ({pe_oi_diff/1e5:+.2f}L). Even if EOD favored CE, FLIP TO PE."
                m4.metric("Verdict", "BUY PE", first_seen)
                st.error(f"**{verdict}**\n\n{detail}")
            else:
                verdict = f"⚠️ CAUTION: SPOT BELOW PE BREAKEVEN, WAITING FOR PUT UNWINDING ({occurred_at})"
                detail = f"Spot ({l_spot:,.2f}) broke {plan['naked_pe_be']:,.2f}, but Put OI has not dropped yet ({pe_oi_diff/1e5:+.2f}L). Wait for PE OI to turn negative before buying PE."
                m4.metric("Verdict", "WAIT PE", "OI Not Dropping")
                st.warning(f"**{verdict}**\n\n{detail}")

        else:
            st.session_state[state_key] = {"type": "NO_TRADE", "time": occurred_at}
            verdict = f"⛔ ACTION: STAY OUT — INSIDE EOD CHOP ZONE ({occurred_at})"
            detail = f"Spot ({l_spot:,.2f}) is inside {plan['naked_pe_be']:,.2f} – {plan['naked_ce_be']:,.2f}. Option writers are winning theta decay—do not buy CE or PE yet."
            m4.metric("Verdict", "NO TRADE", "Inside Chop Zone")
            st.info(f"**{verdict}**\n\n{detail}")


def render_oi_charts(sub_df: pd.DataFrame, atm_strike: float, index_name: str, strike_window: str):
    st.markdown(f"#### 📊 Visual OI & Intraday OI Shift ({index_name} — {strike_window})")

    chart_df = sub_df.copy()
    if strike_window == "All Strikes":
        strikes = sorted(chart_df["Strike"].unique())
        if atm_strike in strikes:
            idx = strikes.index(atm_strike)
            allowed = set(strikes[max(0, idx - 10) : min(len(strikes), idx + 11)])
            chart_df = chart_df[chart_df["Strike"].isin(allowed)]

    piv_oi = (
        chart_df.pivot_table(index="Strike", columns="Option_Type", values="OI", aggfunc="sum")
        .fillna(0)
        / 1e5
    )
    piv_oi.index = piv_oi.index.astype(int).astype(str)
    piv_oi = piv_oi.rename(columns={"CE": "Call OI (L)", "PE": "Put OI (L)"})

    piv_chg = (
        chart_df.pivot_table(index="Strike", columns="Option_Type", values="OI_Chg", aggfunc="sum")
        .fillna(0)
        / 1e5
    )
    piv_chg.index = piv_chg.index.astype(int).astype(str)
    piv_chg = piv_chg.rename(columns={"CE": "Call OI Chg (L)", "PE": "Put OI Chg (L)"})

    col_c1, col_c2 = st.columns(2)

    with col_c1:
        st.caption("**Total Open Interest (in Lakhs)**")
        cols_oi = [c for c in ["Call OI (L)", "Put OI (L)"] if c in piv_oi.columns]
        st.bar_chart(
            piv_oi[cols_oi],
            color=["#ef5350", "#26a69a"][: len(cols_oi)],
            stack=False,
            height=320,
        )

    with col_c2:
        st.caption("**Intraday OI Change (in Lakhs)**")
        cols_chg = [c for c in ["Call OI Chg (L)", "Put OI Chg (L)"] if c in piv_chg.columns]
        st.bar_chart(
            piv_chg[cols_chg],
            color=["#ff7043", "#66bb6a"][: len(cols_chg)],
            stack=False,
            height=320,
        )


def render_multiday_comparison(
    df: pd.DataFrame, index_name: str, selected_expiry: str, curr_date: str, prev_date: str, strike_window: str
):
    curr_raw = df[(df["Trade_Date"] == curr_date) & (df["Index"] == index_name) & (df["Expiry"] == selected_expiry)].copy()
    prev_raw = df[(df["Trade_Date"] == prev_date) & (df["Index"] == index_name) & (df["Expiry"] == selected_expiry)].copy()

    if curr_raw.empty or prev_raw.empty:
        st.info(f"Contract expiry `{selected_expiry}` is not present on both `{prev_date}` and `{curr_date}`.")
        return

    curr_sub, curr_spot, atm_strike = filter_strike_window(curr_raw, strike_window)
    prev_sub = prev_raw[prev_raw["Strike"].isin(curr_sub["Strike"].unique())].copy()

    prev_spot = float(prev_raw["Spot"].iloc[0]) if prev_raw["Spot"].iloc[0] > 0 else curr_spot
    spot_diff = curr_spot - prev_spot

    st.markdown(
        f"**Spot Shift (`{prev_date}` → `{curr_date}`):** `{prev_spot:,.2f}` → **`{curr_spot:,.2f}`** (`{spot_diff:+,.2f} pts`)"
    )

    merged = pd.merge(
        prev_sub[["Strike", "Option_Type", "Close", "OI"]],
        curr_sub[["Strike", "Option_Type", "Close", "OI", "Activity"]],
        on=["Strike", "Option_Type"],
        suffixes=("_Prev", "_Curr"),
    )

    if merged.empty:
        st.info("No overlapping strikes found between the two dates.")
        return

    merged["Price_Diff"] = (merged["Close_Curr"] - merged["Close_Prev"]).round(2)
    merged["OI_Shift_Lakh"] = ((merged["OI_Curr"] - merged["OI_Prev"]) / 1e5).round(2)
    merged["Prev_OI_Lakh"] = (merged["OI_Prev"] / 1e5).round(2)
    merged["Curr_OI_Lakh"] = (merged["OI_Curr"] / 1e5).round(2)

    merged["Abs_Shift"] = merged["OI_Shift_Lakh"].abs()
    top_shifts = (
        merged.sort_values(by="Abs_Shift", ascending=False)
        .head(12)
        .sort_values(by=["Strike", "Option_Type"], ascending=[False, True])
    )

    display_df = top_shifts[[
        "Strike", "Option_Type", "Close_Prev", "Close_Curr", "Price_Diff",
        "Prev_OI_Lakh", "Curr_OI_Lakh", "OI_Shift_Lakh", "Activity"
    ]].rename(columns={
        "Option_Type": "Type",
        "Close_Prev": f"Close ({prev_date})",
        "Close_Curr": f"Close ({curr_date})",
        "Price_Diff": "Prem Chg",
        "Prev_OI_Lakh": f"OI ({prev_date}) L",
        "Curr_OI_Lakh": f"OI ({curr_date}) L",
        "OI_Shift_Lakh": "Multi-Day OI Shift (L)",
    })

    st.dataframe(display_df, width="stretch", hide_index=True)


# =====================================================================
# TAB 2: DEDICATED DEEP STUDY SHEET (ALL 5 INSTITUTIONAL MODULES)
# =====================================================================
def render_deep_study_sheet(
    df_all: pd.DataFrame,
    df_date: pd.DataFrame,
    plan: dict,
    selected_date: str,
    strike_window: str,
):
    idx_name = plan["index"]
    expiry = plan["expiry"]
    spot = plan["spot"]
    atm = plan["atm_strike"]
    step = plan["strike_step"]
    sub = plan["filtered_sub"]
    raw_sub = plan["raw_sub"]

    st.markdown(f"### 📚 Complete Institutional Study Sheet — `{idx_name}` (EOD: `{selected_date}` | Expiry: `{expiry}`)")
    st.caption(
        "Structured study breakdown covering Activity Rules, Straddle/Trap Zones, Top-10 Rupee Turnover, "
        "Strike-Level OI Additions (≥ 5%), and Post-EOD Outcome Review."
    )

    # MODULE 1
    with st.expander("📘 Module 1: Ideal 'Activity' Combinations & Reference Rules for Option Buyers", expanded=True):
        c_act1, c_act2 = st.columns([1.15, 1])
        with c_act1:
            st.markdown("#### The 4 Core Institutional Activity Terms")
            ref_terms = pd.DataFrame([
                {"Activity Term": "Option Buying (Long Buildup)", "Price (Chg%)": "Positive (+)", "OI (OI_Chg)": "Positive (+)", "Institutional Action": "Aggressive buyers entering fresh contracts expecting directional move."},
                {"Activity Term": "Option Writing (Short Buildup)", "Price (Chg%)": "Negative (-)", "OI (OI_Chg)": "Positive (+)", "Institutional Action": "Sellers dumping options for premium, building ceiling (CE) or floor (PE)."},
                {"Activity Term": "Short Covering", "Price (Chg%)": "Positive (+)", "OI (OI_Chg)": "Negative (-)", "Institutional Action": "Trapped option sellers buying back shorts at a loss, fueling sharp spikes."},
                {"Activity Term": "Long Unwinding", "Price (Chg%)": "Negative (-)", "OI (OI_Chg)": "Negative (-)", "Institutional Action": "Option buyers booking profits or cutting losses, reducing open contracts."},
            ])
            st.dataframe(ref_terms, width="stretch", hide_index=True)

        with c_act2:
            st.markdown("#### High-Probability CE & PE Combinations")
            st.success(
                "**A. Perfect Upside Setup (Best for Buying CE)**\n"
                "- **Standalone:** `Option Buying` or `Short Covering` in ATM/OTM CE.\n"
                "- **CE + PE Combo:** **CE Short Covering** (`Price +`, `OI -`) **+** **PE Option Writing** (`Price -`, `OI +`)."
            )
            st.error(
                "**B. Perfect Downside Setup (Best for Buying PE)**\n"
                "- **Standalone:** `Option Buying` or `Short Covering` in ATM/OTM PE.\n"
                "- **CE + PE Combo:** **PE Short Covering** (`Price +`, `OI -`) **+** **CE Option Writing** (`Price -`, `OI +`)."
            )
            st.warning(
                "**C. The Trap Setup (Avoid Buying)**\n"
                "- **CE Option Writing + PE Option Writing:** Both premiums drop while OI rises. Writers pin the index for theta decay."
            )

    # MODULE 2
    with st.expander(f"📐 Module 2: {idx_name} Battleground & Straddle / Trap Zone Matrix (`{int(atm)}` ATM)", expanded=True):
        near_strikes = [atm - step, atm, atm + step]
        bg_rows = []
        for k in near_strikes:
            ce_r = raw_sub[(raw_sub["Strike"] == k) & (raw_sub["Option_Type"] == "CE")]
            pe_r = raw_sub[(raw_sub["Strike"] == k) & (raw_sub["Option_Type"] == "PE")]
            if not ce_r.empty and not pe_r.empty:
                c_cls = float(ce_r["Close"].iloc[0])
                p_cls = float(pe_r["Close"].iloc[0])
                c_oi = float(ce_r["OI"].iloc[0]) / 1e5
                p_oi = float(pe_r["OI"].iloc[0]) / 1e5
                c_chg = float(ce_r["OI_Chg"].iloc[0]) / 1e5
                p_chg = float(pe_r["OI_Chg"].iloc[0]) / 1e5
                bg_rows.append({
                    "Strike": int(k),
                    "Role": "ATM Anchor" if k == atm else ("Lower Step" if k < atm else "Upper Step"),
                    "CE Close": round(c_cls, 2),
                    "CE Total OI (L)": round(c_oi, 2),
                    "CE OI Chg (L)": round(c_chg, 2),
                    "CE Activity": ce_r["Activity"].iloc[0],
                    "PE Close": round(p_cls, 2),
                    "PE Total OI (L)": round(p_oi, 2),
                    "PE OI Chg (L)": round(p_chg, 2),
                    "PE Activity": pe_r["Activity"].iloc[0],
                    "Straddle Range": f"{k - (c_cls + p_cls):,.1f} – {k + (c_cls + p_cls):,.1f}",
                })

        if bg_rows:
            st.markdown(f"**1. Immediate 3-Strike Battleground Around Spot (`{spot:,.2f}`)**")
            st.dataframe(pd.DataFrame(bg_rows), width="stretch", hide_index=True)

        st.markdown(f"**2. Exact Writer Breakeven & Trap Zones for `{int(atm)}` Strike (`Straddle: {plan['straddle_prem']:.2f} pts`)**")
        trap_matrix = pd.DataFrame([
            {
                "Zone Type": "Upper Straddle Trap (Full Squeeze)",
                "Formula": f"{int(atm)} + {plan['straddle_prem']:.2f}",
                "Exact Level": round(plan["upper_straddle_trap"], 2),
                "Market Significance Next Session": "Straddle writers hit max loss; triggers aggressive Call short-covering.",
            },
            {
                "Zone Type": "Naked Call Writer Breakeven",
                "Formula": f"{int(atm)} + {plan['atm_ce_close']:.2f}",
                "Exact Level": round(plan["naked_ce_be"], 2),
                "Market Significance Next Session": f"Standalone {int(atm)} CE writers start losing money above here (CE Buy Trigger).",
            },
            {
                "Zone Type": "Anchor Strike (ATM / Max Pain)",
                "Formula": "—",
                "Exact Level": int(atm),
                "Market Significance Next Session": f"Maximum theta-decay pin zone (EOD Spot: {spot:,.2f} | Max Pain: {int(plan['max_pain'])}).",
            },
            {
                "Zone Type": "Naked Put Writer Breakeven",
                "Formula": f"{int(atm)} - {plan['atm_pe_close']:.2f}",
                "Exact Level": round(plan["naked_pe_be"], 2),
                "Market Significance Next Session": f"Standalone {int(atm)} PE writers enter loss below here (PE Buy Trigger).",
            },
            {
                "Zone Type": "Lower Straddle Trap (Full Squeeze)",
                "Formula": f"{int(atm)} - {plan['straddle_prem']:.2f}",
                "Exact Level": round(plan["lower_straddle_trap"], 2),
                "Market Significance Next Session": "Straddle writers hit max loss; triggers Put writer panic unwinding.",
            },
        ])
        st.dataframe(trap_matrix, width="stretch", hide_index=True)

    # MODULE 3
    with st.expander(f"💰 Module 3: Top-10 {idx_name} Contracts by Institutional Turnover (`Cr`)", expanded=True):
        top10_turn = sub.sort_values(by="Cr", ascending=False).head(10).copy()
        if not top10_turn.empty:
            t_ce_chg = top10_turn[top10_turn["Option_Type"] == "CE"]["OI_Chg"].sum()
            t_pe_chg = top10_turn[top10_turn["Option_Type"] == "PE"]["OI_Chg"].sum()
            chg_pcr = round(t_pe_chg / t_ce_chg, 2) if t_ce_chg > 0 else 0.0
            writing_cnt = int((top10_turn["Activity"] == "Option Writing").sum())

            m_t1, m_t2, m_t3 = st.columns(3)
            m_t1.metric("Top-10 Option Writing Share", f"{writing_cnt} / 10 Contracts")
            m_t2.metric("Top-10 Fresh OI Shift (`Chg PCR`)", f"{chg_pcr}", f"PE: {t_pe_chg/1e5:+.2f}L vs CE: {t_ce_chg/1e5:+.2f}L")
            m_t3.metric("Highest Rupee Turnover", plan["top_turn_label"], f"₹{plan['top_turn_cr']:,.2f} Cr")

            def assign_turn_role(row):
                k = row["Strike"]
                opt = row["Option_Type"]
                act = row["Activity"]
                if opt == "CE" and k <= spot - step and act == "Option Writing":
                    return "⚠️ Deep ITM Call Writing (Caps upside; favors PE breakdown)"
                if opt == "PE" and k >= spot + step and act == "Option Writing":
                    return "🚀 Deep ITM Put Writing (Strong floor; favors CE breakout)"
                if k == atm and opt == "CE":
                    return "Primary ATM Overhead Resistance"
                if k == atm and opt == "PE":
                    return "Primary ATM Pivot Floor"
                if opt == "CE":
                    return "Overhead Call Resistance / Squeeze Wall"
                return "Downside Put Support / Defense Floor"

            top10_display = pd.DataFrame({
                "Strike & Type": top10_turn["Strike"].astype(int).astype(str) + " " + top10_turn["Option_Type"].astype(str),
                "Close": top10_turn["Close"].round(2),
                "Chg%": top10_turn["Chg%"].round(2),
                "Turnover (Cr)": top10_turn["Cr"].round(2),
                "Total OI (L)": (top10_turn["OI"] / 1e5).round(2),
                "Fresh OI_Chg (L)": (top10_turn["OI_Chg"] / 1e5).round(2),
                "Activity": top10_turn["Activity"],
                "Institutional Role": top10_turn.apply(assign_turn_role, axis=1),
            })
            st.dataframe(top10_display, width="stretch", hide_index=True)

            ce_squeeze_strikes = top10_turn[top10_turn["Option_Type"] == "CE"]
            pe_break_strikes = top10_turn[top10_turn["Option_Type"] == "PE"]
            ce_sq_oi = ce_squeeze_strikes["OI_Chg"].sum() / 1e5
            pe_br_oi = pe_break_strikes["OI_Chg"].sum() / 1e5
            st.info(
                f"**Hidden Clues from Top-10 Turnover:**\n"
                f"- **Upside Squeeze Fuel (`> {int(atm)}`):** Top-10 CE contracts hold **{ce_sq_oi:+.2f} Lakh** fresh Call OI. "
                f"A sustained breakout above **`{plan['naked_ce_be']:,.2f}`** traps these Call writers simultaneously.\n"
                f"- **Downside Breakdown Fuel (`< {int(atm)}`):** Top-10 PE contracts hold **{pe_br_oi:+.2f} Lakh** fresh Put OI. "
                f"A break below **`{plan['naked_pe_be']:,.2f}`** forces Put-writer unwinding."
            )

    # MODULE 4
    with st.expander(f"🧱 Module 4: Strike-Level OI Drill-Down (`OI_ACTION >= 5%` Addition — Top 10 Fresh Additions)", expanded=True):
        drill = sub.copy()
        drill["Prev_OI"] = drill["OI"] - drill["OI_Chg"]
        drill["OI_CHG_%"] = np.where(
            drill["Prev_OI"] > 0, (drill["OI_Chg"] / drill["Prev_OI"]) * 100, 0.0
        )
        drill_add = drill[drill["OI_CHG_%"] >= 5.0].sort_values(by="OI_Chg", ascending=False).head(10).copy()

        s_ce_txt = (
            f"{int(plan['strongest_ce_row']['Strike'])} CE ({plan['strongest_ce_row']['OI']/1e5:.2f}L OI)"
            if plan["strongest_ce_row"] is not None else "N/A"
        )
        s_pe_txt = (
            f"{int(plan['strongest_pe_row']['Strike'])} PE ({plan['strongest_pe_row']['OI']/1e5:.2f}L OI)"
            if plan["strongest_pe_row"] is not None else "N/A"
        )

        macro_tbl = pd.DataFrame([
            {"Metric": "Institutional Bias", "Value": f"{plan['regime'].split('(')[0].strip()} (PCR: {plan['pcr']})", "Institutional Interpretation": "PCR < 0.85 caps upside rallies; PCR > 1.15 builds buy-on-dips support."},
            {"Metric": "Max Pain Strike", "Value": f"{int(plan['max_pain'])} (Spot: {spot:,.2f})", "Institutional Interpretation": "Equilibrium strike where option writers achieve maximum net profit."},
            {"Metric": "Strongest Put Floor", "Value": f"{s_pe_txt} | Net PE Chg: {plan['net_pe_oi_chg']/1e5:+.2f}L", "Institutional Interpretation": "Primary downside support defense across the selected window."},
            {"Metric": "Strongest Call Wall", "Value": f"{s_ce_txt} | Net CE Chg: {plan['net_ce_oi_chg']/1e5:+.2f}L", "Institutional Interpretation": "Primary positional resistance ceiling across the selected window."},
        ])
        st.dataframe(macro_tbl, width="stretch", hide_index=True)

        if not drill_add.empty:
            def classify_oi_action(pct):
                return "Massive Addition" if pct >= 25.0 else "Addition"

            def assign_strategic_purpose(row):
                k = row["Strike"]
                opt = row["Option_Type"]
                cls = row["Close"]
                if cls < 5.0:
                    return f"Deep OTM hedge / margin-benefit wing (₹{cls:.2f})"
                if k == atm and opt == "CE":
                    return "Immediate ATM resistance wall"
                if k == atm and opt == "PE":
                    return "ATM Put anchor floor"
                if opt == "PE" and k < atm:
                    return "Downside support staircase / cushion"
                if opt == "CE" and k > atm:
                    return "Overhead Call resistance wall"
                return "In-the-money positional adjustment"

            drill_display = pd.DataFrame({
                "Rank": range(1, len(drill_add) + 1),
                "Strike & Type": drill_add["Strike"].astype(int).astype(str) + " " + drill_add["Option_Type"].astype(str),
                "Close": drill_add["Close"].round(2),
                "Prev OI (L)": (drill_add["Prev_OI"] / 1e5).round(2),
                "Total OI (L)": (drill_add["OI"] / 1e5).round(2),
                "Fresh CHG_IN_OI": drill_add["OI_Chg"].astype(int),
                "OI_CHG_%": drill_add["OI_CHG_%"].round(2).astype(str) + "%",
                "OI_ACTION": drill_add["OI_CHG_%"].apply(classify_oi_action),
                "Strategic Purpose": drill_add.apply(assign_strategic_purpose, axis=1),
            })
            st.dataframe(drill_display, width="stretch", hide_index=True)

    # MODULE 5
    with st.expander(f"📝 Module 5: Post-EOD Outcome Review — How `{selected_date}` Levels Played Out", expanded=True):
        later_dates = sorted([d for d in df_all["Trade_Date"].unique() if d > selected_date])
        live_cache = st.session_state.get(f"live_cache_{idx_name}", {})

        if later_dates:
            next_dt = later_dates[0]
            next_sub = df_all[
                (df_all["Trade_Date"] == next_dt)
                & (df_all["Index"] == idx_name)
                & (df_all["Expiry"] == expiry)
            ]
            if not next_sub.empty:
                next_spot = float(next_sub["Spot"].iloc[0])
                move_pts = next_spot - spot
                if next_spot > plan["naked_ce_be"]:
                    outcome = f"🟢 **Upside Breakout Confirmed on `{next_dt}`:** Spot rallied `{move_pts:+,.2f} pts` to **`{next_spot:,.2f}`**, breaking above EOD CE Breakeven (`{plan['naked_ce_be']:,.2f}`) and trapping Call writers."
                elif next_spot < plan["naked_pe_be"]:
                    outcome = f"🔴 **Downside Breakdown Confirmed on `{next_dt}`:** Spot fell `{move_pts:+,.2f} pts` to **`{next_spot:,.2f}`**, slicing below EOD PE Breakeven (`{plan['naked_pe_be']:,.2f}`) and forcing Put-writer unwinding."
                else:
                    outcome = f"⛔ **Rangebound Pin Held on `{next_dt}`:** Spot settled at **`{next_spot:,.2f}`** (`{move_pts:+,.2f} pts`), staying inside the EOD No-Trade Chop Zone (`{plan['naked_pe_be']:,.2f}` – `{plan['naked_ce_be']:,.2f}`)."
                st.markdown(outcome)
        elif live_cache and "live_spot" in live_cache:
            l_spot = live_cache["live_spot"]
            move_pts = l_spot - spot
            st.markdown(
                f"⚡ **Live Fyers Comparison (`{live_cache['exch_time_ist']}`):** "
                f"Spot moved from EOD `{spot:,.2f}` to **`{l_spot:,.2f}`** (`{move_pts:+,.2f} pts`) "
                f"against EOD Breakevens (`{plan['naked_pe_be']:,.2f}` – `{plan['naked_ce_be']:,.2f}`)."
            )
        else:
            msg_latest = (
                f"`{selected_date}` is the latest EOD file loaded. Upload the next session's Bhavcopy or click "
                "**Fetch Live Fyers Quotes** in Tab 1 to automatically log how these levels played out."
            )
            st.info(msg_latest)


# =====================================================================
# F&O STOCKS 3-CARD ACTION PLAN
# =====================================================================
def render_stock_options_action_plan(df_all: pd.DataFrame, client_id: str = "", access_token: str = ""):
    """Renders 3-Card Action Plan + Live Watch Crossed Status for F&O Stocks."""
    df_sto = df_all[df_all["Instrument"] == "STO"].copy()
    if df_sto.empty:
        return

    st.markdown("---")
    show_stocks = st.toggle(
        "📈 Toggle F&O Stocks Action Plan & Live Watch (Preferred Watchlists + Basket)",
        value=False,
        key="toggle_stock_action_plan",
    )
    if not show_stocks:
        return

    st.subheader("📈 F&O Stocks — Institutional Option Buying Action Plan & Live Watch")

    trade_dates = sorted(df_sto["Trade_Date"].unique(), reverse=True)
    c_dt, c_mode, c_win = st.columns([1, 2.2, 1])

    with c_dt:
        stk_date = st.selectbox("Select Stock EOD Date:", options=trade_dates, index=0, key="stk_eod_date")

    df_stk_dt = df_sto[df_sto["Trade_Date"] == stk_date].copy()

    liq_rank = df_stk_dt.groupby("Index")["Cr"].sum().sort_values(ascending=False)
    all_stocks_sorted = list(liq_rank.index)

    with c_mode:
        filter_mode = st.radio(
            "Select Stock Basket Mode:",
            options=[
                "1) Most Liquid Stocks (Top 15)",
                "2) Entire F&O Basket",
                "3) Custom Stocks (5 to 10)",
                "4) Preferred Watchlist (Set 1 & Set 2: 8–10)",
            ],
            horizontal=True,
            key="stk_filter_mode",
        )

    with c_win:
        stk_window = st.selectbox(
            "Strike Window:",
            options=["±5 Strikes", "±10 Strikes", "All Strikes"],
            index=0,
            key="stk_strike_window",
        )

    only_actionable = False
    active_set_label = "Basket"

    if filter_mode.startswith("1)"):
        selected_stocks = all_stocks_sorted[:15]
        active_set_label = "Top_15_Liquid"
    elif filter_mode.startswith("2)"):
        only_actionable = st.checkbox(
            "Show only stocks with active CE/PE Momentum Setup (hide pure traps)",
            value=False,
            key="stk_entire_filter",
        )
        selected_stocks = all_stocks_sorted
        active_set_label = "Entire_FnO"
    elif filter_mode.startswith("3)"):
        default_custom = all_stocks_sorted[:8]
        selected_stocks = st.multiselect(
            "Pick 5 to 10 F&O Stocks:",
            options=sorted(all_stocks_sorted),
            default=default_custom,
            max_selections=10,
            key="stk_custom_multi",
        )
        active_set_label = "Custom_Stocks"
    else:
        wl_file = "preferred_watchlists.json"
        fallback_set1 = [
            "DIVISLAB", "RELIANCE", "HAL", "BOSCHLTD", "HDFCBANK",
            "ICICIBANK", "SBIN", "BSE", "INFY", "MARUTI",
        ]
        fallback_set2 = [
            "BAJFINANCE", "M&M", "SUNPHARMA", "TATASTEEL", "HINDUNILVR",
            "KOTAKBANK", "NTPC", "ADANIENT", "PERSISTENT", "OFSS",
        ]

        # Load saved sets once into session_state
        if "saved_wl_sets" not in st.session_state:
            loaded_sets = {"set1": fallback_set1, "set2": fallback_set2}
            if os.path.exists(wl_file):
                try:
                    with open(wl_file, "r", encoding="utf-8") as f:
                        disk_data = json.load(f)
                        if isinstance(disk_data.get("set1"), list) and disk_data["set1"]:
                            loaded_sets["set1"] = disk_data["set1"]
                        if isinstance(disk_data.get("set2"), list) and disk_data["set2"]:
                            loaded_sets["set2"] = disk_data["set2"]
                except Exception:
                    pass
            st.session_state["saved_wl_sets"] = loaded_sets

        def _persist_watchlists():
            try:
                with open(wl_file, "w", encoding="utf-8") as f:
                    json.dump(st.session_state["saved_wl_sets"], f, indent=2)
            except Exception:
                pass

        wl_set = st.radio(
            "Choose Preferred Watchlist Set:",
            options=["Set 1 (8–10 Stocks)", "Set 2 (8–10 Stocks)"],
            horizontal=True,
            key="stk_pref_set_choice",
        )

        avail_set = set(all_stocks_sorted)
        if wl_set.startswith("Set 1"):
            valid_default_1 = [s for s in st.session_state["saved_wl_sets"]["set1"] if s in avail_set][:10]
            if not valid_default_1:
                valid_default_1 = all_stocks_sorted[:10]

            selected_stocks = st.multiselect(
                "Preferred Watchlist — Set 1 (Pick 8 to 10 F&O Stocks — Auto-Saved):",
                options=sorted(all_stocks_sorted),
                default=valid_default_1,
                max_selections=10,
                key="stk_pref_set1_multi",
            )
            if selected_stocks and selected_stocks != st.session_state["saved_wl_sets"]["set1"]:
                st.session_state["saved_wl_sets"]["set1"] = list(selected_stocks)
                _persist_watchlists()
            active_set_label = "Watchlist_Set_1"
        else:
            valid_default_2 = [s for s in st.session_state["saved_wl_sets"]["set2"] if s in avail_set][:10]
            if not valid_default_2:
                valid_default_2 = all_stocks_sorted[10:20] or all_stocks_sorted[:10]

            selected_stocks = st.multiselect(
                "Preferred Watchlist — Set 2 (Pick 8 to 10 F&O Stocks — Auto-Saved):",
                options=sorted(all_stocks_sorted),
                default=valid_default_2,
                max_selections=10,
                key="stk_pref_set2_multi",
            )
            if selected_stocks and selected_stocks != st.session_state["saved_wl_sets"]["set2"]:
                st.session_state["saved_wl_sets"]["set2"] = list(selected_stocks)
                _persist_watchlists()
            active_set_label = "Watchlist_Set_2"

    if not selected_stocks:
        st.info("Select at least one F&O stock above to view its Action Plan & Live Watch.")
        return

    today_ist_str = datetime.now(IST).strftime("%Y-%m-%d")

    computed_plans = []
    for sym in selected_stocks:
        sym_expiries = sorted(df_stk_dt[df_stk_dt["Index"] == sym]["Expiry"].unique())
        if not sym_expiries:
            continue

        # Automatically pick nearest active expiry (>= today IST); fallback to latest if all expired
        active_expiries = [e for e in sym_expiries if str(e).strip() >= today_ist_str]
        nearest_exp = active_expiries[0] if active_expiries else sym_expiries[-1]

        plan = analyze_index_action_plan(df_stk_dt, sym, nearest_exp, stk_window)
        if not plan:
            continue
        if filter_mode.startswith("2)") and only_actionable:
            if "TRAP" in plan["regime"] or "ILLIQUID" in plan["regime"]:
                continue
        computed_plans.append(plan)

    if not computed_plans:
        st.info("No matching stock option setups found for the selected filter.")
        return

    col_hdr_info, col_hdr_dl = st.columns([2.6, 1.4])
    with col_hdr_info:
        st.caption(f"Loaded **{len(computed_plans)}** stock(s) for EOD **`{stk_date}`** ({active_set_label.replace('_', ' ')}).")
    with col_hdr_dl:
        stk_excel_bytes = _build_stock_excel_bytes(computed_plans, stk_date, active_set_label)
        st.download_button(
            label=f"📥 Download {active_set_label.replace('_', ' ')} Plan (Excel .xlsx)",
            data=stk_excel_bytes,
            file_name=f"FnO_Stocks_{active_set_label}_{stk_date}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )

    tab_stk_cards, tab_stk_live = st.tabs([
        f"📋 All {len(computed_plans)} Action Plan Cards",
        f"⚡ Live Watch (All {len(computed_plans)} Crossed Status)",
    ])

    # -----------------------------------------------------------------
    # TAB 1: 3-CARD ACTION PLAN LAYOUT
    # -----------------------------------------------------------------
    with tab_stk_cards:
        for plan in computed_plans:
            sym = plan["index"]
            nearest_exp = plan["expiry"]

            st.markdown(
                f"#### 🔹 `{sym}` | EOD Spot: **`{plan['spot']:,.2f}`** | Exp: `{nearest_exp}` | "
                f"ATM: `{plan['atm_strike']:g}` | Regime: **{plan['regime']}** (`{plan['primary_bias']}`)"
            )

            col_chop, col_ce, col_pe = st.columns(3)

            with col_chop:
                st.markdown("##### ⛔ 1. No-Trade Chop Zone")
                st.info(
                    f"**Zone:** `{plan['naked_pe_be']:,.2f}` to `{plan['naked_ce_be']:,.2f}`\n\n"
                    f"- Spot is pinned near **Max Pain (`{plan['max_pain']:,.2f}`)**.\n"
                    f"- ATM `{plan['atm_strike']:g} CE` (`{plan['atm_ce_close']:.2f}`) & "
                    f"`PE` (`{plan['atm_pe_close']:.2f}`) decay rapidly inside this band.\n"
                    f"- **Rule:** Do NOT buy options at 09:15 AM inside this corridor."
                )

            with col_ce:
                st.markdown("##### 🟢 2. When to Buy CE (Upside)")
                st.success(
                    f"**Entry Trigger:** Spot sustains above **`{plan['naked_ce_be']:,.2f}`**\n\n"
                    f"- **Confirmation:** `{plan['atm_strike']:g} CE` breaks above **`{plan['atm_ce_close']:.2f}`** "
                    f"and OI (`{plan['atm_ce_oi']/1e5:.2f}L`) drops (**Short Covering**).\n"
                    f"- **Target 1:** `{plan['upper_straddle_trap']:,.2f}` (Full Straddle Trap)\n"
                    f"- **Target 2:** `{plan['ultimate_ce_wall']:,.2f}` (Major Call Wall)"
                )

            with col_pe:
                st.markdown("##### 🔴 3. When to Buy PE (Downside)")
                st.error(
                    f"**Entry Trigger:** Spot breaks below **`{plan['naked_pe_be']:,.2f}`**\n\n"
                    f"- **Confirmation:** `{plan['atm_strike']:g} PE` breaks above **`{plan['atm_pe_close']:.2f}`** "
                    f"and OI (`{plan['atm_pe_oi']/1e5:.2f}L`) unwinds.\n"
                    f"- **Target 1:** `{plan['lower_straddle_trap']:,.2f}` (Full Straddle Trap)\n"
                    f"- **Target 2:** `{plan['ultimate_pe_wall']:,.2f}` (Major Put Floor)"
                )

    # -----------------------------------------------------------------
    # TAB 2: LIVE WATCH TABLE (MATCHING MCX LIVE WATCH TAB)
    # -----------------------------------------------------------------
    with tab_stk_live:
        if len(computed_plans) > 15:
            st.info(
                "Switch to **3) Custom Stocks (5 to 10)** or **4) Preferred Watchlist (Set 1 & Set 2: 8–10)** "
                "above to fetch live Fyers quotes for up to 10 stocks at once."
            )
            return

        cache_key = f"stk_live_cache_{active_set_label}"
        c_lbtn, c_linfo = st.columns([1.4, 2.6])
        with c_lbtn:
            run_stk_live = st.button(
                f"🔄 Fetch Live Quotes ({active_set_label.replace('_', ' ')})",
                type="primary",
                width="stretch",
                key=f"btn_stk_live_{active_set_label}",
            )
        with c_linfo:
            if not client_id or not access_token:
                st.caption("🔑 Enter/Generate your **Fyers Access Token** in the left sidebar to check live breakout status.")
            else:
                st.caption(f"Checks Live Spot + ATM CE & ATM PE across all {len(computed_plans)} stocks and logs exact IST crossing times.")

        if run_stk_live:
            if not client_id or not access_token:
                st.error("Please generate or paste your Fyers Access Token in the left sidebar first.")
            else:
                st.session_state[cache_key] = fetch_fyers_stock_watchlist_live(
                    client_id, access_token, computed_plans
                )

        live_wl = st.session_state.get(cache_key)
        if live_wl and "error" in live_wl:
            st.error(live_wl["error"])
            live_wl = None

        if live_wl:
            if live_wl.get("is_market_closed"):
                st.warning(
                    f"⏸️ **Market Closed / Holiday ({live_wl['fetch_time_ist']}):** "
                    f"Showing **{live_wl['exch_time_ist']}** values."
                )
            else:
                st.caption(
                    f"🟢 **Live Stock Feed:** `{live_wl['exch_time_ist']}` | "
                    f"**Checked:** `{live_wl['fetch_time_ist']}`"
                )

        cross_log_key = f"stk_cross_times_{stk_date}_{active_set_label}"
        if cross_log_key not in st.session_state:
            st.session_state[cross_log_key] = {}

        stocks_dict = live_wl.get("stocks", {}) if live_wl else {}
        tick_time = live_wl.get("exch_time_ist", "") if live_wl else ""
        watch_rows = []

        for p in computed_plans:
            sym = p["index"]
            k_str = f"{p['atm_strike']:g}"
            spot_buy = round(p["naked_ce_be"], 2)
            spot_sell = round(p["naked_pe_be"], 2)
            ce_buy = round(p["atm_ce_close"], 2)
            pe_buy = round(p["atm_pe_close"], 2)

            sq = stocks_dict.get(sym)
            if sq and sq["live_spot"] > 0:
                l_spot = round(sq["live_spot"], 2)
                l_ce = round(sq["live_ce_ltp"], 2)
                l_pe = round(sq["live_pe_ltp"], 2)
                ce_oi_d = sq["ce_oi_diff"]
                pe_oi_d = sq["pe_oi_diff"]

                spot_crossed_up = l_spot > spot_buy
                spot_crossed_dn = l_spot < spot_sell
                ce_crossed = l_ce > ce_buy and l_ce > 0
                pe_crossed = l_pe > pe_buy and l_pe > 0

                if spot_crossed_up and ce_crossed:
                    sig_code = "BUY_CE_CONFIRMED"
                    status = "🟢 BUY CE CROSSED (CONFIRMED)"
                elif spot_crossed_dn and pe_crossed:
                    sig_code = "BUY_PE_CONFIRMED"
                    status = "🔴 BUY PE CROSSED (CONFIRMED)"
                elif spot_crossed_up:
                    sig_code = "SPOT_BUY_CROSSED"
                    status = "⚠️ SPOT BUY CROSSED (Wait CE)"
                elif spot_crossed_dn:
                    sig_code = "SPOT_SELL_CROSSED"
                    status = "⚠️ SPOT SELL CROSSED (Wait PE)"
                elif ce_crossed:
                    sig_code = "CE_LEVEL_CROSSED"
                    status = "🟡 CE LEVEL CROSSED (Spot Inside)"
                elif pe_crossed:
                    sig_code = "PE_LEVEL_CROSSED"
                    status = "🟡 PE LEVEL CROSSED (Spot Inside)"
                else:
                    sig_code = "NONE"
                    status = "⛔ NOT CROSSED (Inside Chop)"

                if sig_code != "NONE":
                    exact_t = sq.get("exact_crossed_time", "")
                    if exact_t:
                        crossed_time_str = exact_t
                    else:
                        prev_entry = st.session_state[cross_log_key].get(sym)
                        if not prev_entry or prev_entry.get("sig") != sig_code:
                            short_t = tick_time.split(" ", 1)[1] if " " in tick_time else tick_time
                            st.session_state[cross_log_key][sym] = {"sig": sig_code, "time": short_t}
                        crossed_time_str = st.session_state[cross_log_key][sym]["time"]
                else:
                    st.session_state[cross_log_key].pop(sym, None)
                    crossed_time_str = "—"

                live_spot_str = f"{l_spot:,.2f} ({l_spot - p['spot']:+,.2f})"
                live_ce_str = f"₹{l_ce:,.2f} ({'✅' if ce_crossed else '❌'})"
                live_pe_str = f"₹{l_pe:,.2f} ({'✅' if pe_crossed else '❌'})"
                oi_flow_str = f"CE: {ce_oi_d/1e5:+.2f}L | PE: {pe_oi_d/1e5:+.2f}L"
            else:
                live_spot_str = "Click Fetch Live"
                live_ce_str = "—"
                live_pe_str = "—"
                oi_flow_str = "—"
                status = "⏳ Awaiting Live Check"
                crossed_time_str = "—"

            watch_rows.append({
                "Stock": sym,
                "Expiry": p["expiry"],
                "ATM": k_str,
                "EOD Spot": round(p["spot"], 2),
                "Spot Buy Above": spot_buy,
                "Spot Sell Below": spot_sell,
                "Live Spot": live_spot_str,
                "Buy CE Above": ce_buy,
                "Live CE": live_ce_str,
                "Buy PE Above": pe_buy,
                "Live PE": live_pe_str,
                "Live OI Chg": oi_flow_str,
                "Live Crossed Status": status,
                "Crossed Time": crossed_time_str,
            })

        stk_watch_df = pd.DataFrame(watch_rows)
        st.dataframe(stk_watch_df, width="stretch", hide_index=True)

        stk_live_buf = io.BytesIO()
        with pd.ExcelWriter(stk_live_buf, engine="openpyxl") as writer:
            stk_watch_df.to_excel(writer, sheet_name="Stocks_Live_Watch", index=False)
        st.download_button(
            label=f"📥 Download {active_set_label.replace('_', ' ')} Live Watch (Excel .xlsx)",
            data=stk_live_buf.getvalue(),
            file_name=f"FnO_Stocks_Live_Watch_{active_set_label}_{stk_date}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
def _build_mcx_excel_bytes(mcx_plans: list[dict], mcx_date: str) -> bytes:
    """Builds a multi-sheet Excel workbook (.xlsx) for all 7 MCX commodities."""
    output = io.BytesIO()
    summary_rows = []
    for p in mcx_plans:
        summary_rows.append({
            "Commodity": p["index"],
            "EOD_Date": mcx_date,
            "Nearest_Expiry": p["expiry"],
            "EOD_Futures_Close": round(p["spot"], 2),
            "ATM_Strike": p["atm_strike"],
            "ATM_Straddle_Pts": round(p["straddle_prem"], 2),
            "PCR": p["pcr"],
            "Max_Pain": p["max_pain"],
            "Regime": p["regime"],
            "Primary_Bias": p["primary_bias"],
            "Chop_Zone_Low": round(p["naked_pe_be"], 2),
            "Chop_Zone_High": round(p["naked_ce_be"], 2),
            "Fut_Buy_Above": round(p["naked_ce_be"], 2),
            "Buy_CE_Above": round(p["atm_ce_close"], 2),
            "CE_Target_1_Trap": round(p["upper_straddle_trap"], 2),
            "CE_Target_2_Wall": round(p["ultimate_ce_wall"], 2),
            "Fut_Sell_Below": round(p["naked_pe_be"], 2),
            "Buy_PE_Above": round(p["atm_pe_close"], 2),
            "PE_Target_1_Trap": round(p["lower_straddle_trap"], 2),
            "PE_Target_2_Floor": round(p["ultimate_pe_wall"], 2),
        })

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame(summary_rows).to_excel(writer, sheet_name="All_7_Summary", index=False)
        for p in mcx_plans:
            p["cheat_sheet_df"].to_excel(writer, sheet_name=p["index"][:31], index=False)

    return output.getvalue()

def fetch_fyers_mcx_all_live(
    client_id: str,
    access_token: str,
    mcx_plans: list[dict],
) -> dict:
    """Fetches live Futures + ATM CE/PE quotes & exact intraday crossing times for all 7 MCX commodities."""
    if not FYERS_AVAILABLE or not client_id or not access_token:
        return {"error": "Fyers SDK not installed or credentials missing."}
    if not mcx_plans:
        return {"error": "No MCX plans available."}

    symbols = []
    sym_map = {}

    for p in mcx_plans:
        symbol = p["index"]
        dt = datetime.strptime(p["expiry"].strip(), "%Y-%m-%d")
        yy_mmm = f"{dt.strftime('%y')}{dt.strftime('%b').upper()}"
        k_val = p["atm_strike"]
        k_str = str(int(k_val)) if float(k_val).is_integer() else f"{k_val:g}"

        fut_candidates = []
        for offset in (0, 1, 2, 3):
            m_tot = dt.month - 1 + offset
            y_off = dt.year + (m_tot // 12)
            m_off = (m_tot % 12) + 1
            cand_dt = dt.replace(year=y_off, month=m_off, day=1)
            cand_sym = f"MCX:{symbol}{cand_dt.strftime('%y')}{cand_dt.strftime('%b').upper()}FUT"
            if cand_sym not in fut_candidates:
                fut_candidates.append(cand_sym)

        ce_sym = f"MCX:{symbol}{yy_mmm}{k_str}CE"
        pe_sym = f"MCX:{symbol}{yy_mmm}{k_str}PE"

        symbols.extend(fut_candidates + [ce_sym, pe_sym])
        sym_map[symbol] = {
            "futs": fut_candidates,
            "ce": ce_sym,
            "pe": pe_sym,
            "plan": p,
        }

    unique_symbols = list(dict.fromkeys(symbols))

    try:
        fyers = fyersModel.FyersModel(
            client_id=client_id.strip(),
            token=access_token.strip(),
            is_async=False,
            log_path="",
        )
        resp = fyers.quotes(data={"symbols": ",".join(unique_symbols)})
        if resp.get("s") != "ok":
            return {"error": f"Fyers MCX API Error: {resp.get('message', resp)}"}

        parsed = {}
        for item in resp.get("d", []):
            n = item.get("n", "")
            v = item.get("v", {})
            parsed[n] = {
                "ltp": float(v.get("lp", 0.0)),
                "oi": float(v.get("oi", 0.0)),
                "vol": float(v.get("volume", 0.0)),
            }

        now_ist = datetime.now(IST)
        fetch_time_ist = now_ist.strftime("%d-%b-%Y %I:%M:%S %p IST")
        today_str = now_ist.strftime("%Y-%m-%d")

        is_weekend = now_ist.weekday() >= 5
        mins = now_ist.hour * 60 + now_ist.minute
        outside_mcx = mins < (9 * 60) or mins > (23 * 60 + 30)

        quotes_out = {}
        any_live_spot = False
        for symbol, info in sym_map.items():
            p = info["plan"]
            l_spot = 0.0
            active_fut_sym = ""
            for f_sym in info["futs"]:
                val = parsed.get(f_sym, {}).get("ltp", 0.0)
                if val > 0:
                    l_spot = val
                    active_fut_sym = f_sym
                    break
            if l_spot > 0:
                any_live_spot = True

            q_ce = parsed.get(info["ce"], {})
            q_pe = parsed.get(info["pe"], {})
            l_ce = q_ce.get("ltp", 0.0)
            l_pe = q_pe.get("ltp", 0.0)

            fut_buy = round(p["naked_ce_be"], 2)
            fut_sell = round(p["naked_pe_be"], 2)
            ce_buy = round(p["atm_ce_close"], 2)
            pe_buy = round(p["atm_pe_close"], 2)

            is_crossed_now = (
                (l_spot > fut_buy)
                or (0 < l_spot < fut_sell)
                or (l_ce > ce_buy and l_ce > 0)
                or (l_pe > pe_buy and l_pe > 0)
            )

            exact_time = ""
            if is_crossed_now and not is_weekend:
                exact_time = _find_exact_crossing_time(
                    fyers=fyers,
                    fut_sym=active_fut_sym,
                    ce_sym=info["ce"],
                    pe_sym=info["pe"],
                    fut_buy=fut_buy,
                    fut_sell=fut_sell,
                    ce_buy=ce_buy,
                    pe_buy=pe_buy,
                    today_str=today_str,
                )

            quotes_out[symbol] = {
                "live_spot": l_spot,
                "live_ce_ltp": l_ce,
                "live_pe_ltp": l_pe,
                "ce_oi_diff": q_ce.get("oi", p["atm_ce_oi"]) - p["atm_ce_oi"],
                "pe_oi_diff": q_pe.get("oi", p["atm_pe_oi"]) - p["atm_pe_oi"],
                "ce_ltp_diff": l_ce - p["atm_ce_close"],
                "pe_ltp_diff": l_pe - p["atm_pe_close"],
                "exact_crossed_time": exact_time,
            }

        if is_weekend or outside_mcx or not any_live_spot:
            is_closed = True
            exch_time_str = "Last Session EOD Close"
        else:
            is_closed = False
            exch_time_str = fetch_time_ist

        return {
            "quotes": quotes_out,
            "fetch_time_ist": fetch_time_ist,
            "exch_time_ist": exch_time_str,
            "is_market_closed": is_closed,
        }
    except Exception as e:
        return {"error": str(e)}

# =====================================================================
# MCX COMMODITIES ACTION PLAN + LIVE WATCH (ALL 7)
# =====================================================================
def render_mcx_action_plan(df_mcx: pd.DataFrame, client_id: str = "", access_token: str = ""):
    if df_mcx.empty:
        return

    st.markdown("---")
    show_mcx = st.toggle(
        "🛢️ Toggle MCX Commodities Action Plan (All 7 Commodities + Live Watch)",
        value=True,
        key="toggle_mcx_action_plan",
    )
    if not show_mcx:
        return

    st.subheader("🛢️ MCX Commodities — Institutional Option Buying Action Plan (All 7)")

    trade_dates = sorted(df_mcx["Trade_Date"].unique(), reverse=True)
    col_dt, col_win, col_dl = st.columns([1.2, 1.2, 1.6])
    with col_dt:
        mcx_date = st.selectbox("Select MCX EOD Date:", options=trade_dates, index=0, key="mcx_eod_date")
    with col_win:
        mcx_window = st.selectbox(
            "Strike Range Filter:",
            options=["±5 Strikes", "±10 Strikes", "All Strikes"],
            index=1,
            key="mcx_win_sel",
        )

    df_dt = df_mcx[df_mcx["Trade_Date"] == mcx_date].copy()
    avail_mcx = [s for s in MCX_TARGET_SYMBOLS if s in df_dt["Index"].unique()]
    if not avail_mcx:
        st.info("No rows found for CRUDEOIL, CRUDEOILM, NATURALGAS, GOLD, GOLDM, SILVER, or SILVERM.")
        return

    mcx_plans = []
    for sym in avail_mcx:
        sym_expiries = sorted(df_dt[df_dt["Index"] == sym]["Expiry"].unique())
        if not sym_expiries:
            continue
        plan = analyze_index_action_plan(df_dt, sym, sym_expiries[0], mcx_window)
        if plan:
            mcx_plans.append(plan)

    if not mcx_plans:
        return

    with col_dl:
        st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
        excel_bytes = _build_mcx_excel_bytes(mcx_plans, mcx_date)
        st.download_button(
            label="📥 Download All 7 MCX Plan (Excel .xlsx)",
            data=excel_bytes,
            file_name=f"MCX_7_Commodities_Action_Plan_{mcx_date}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )

    tab_cards, tab_live_watch, tab_charts = st.tabs([
        "📋 All 7 Action Plan Cards",
        "⚡ Live Watch (All 7 Crossed Status)",
        "📊 OI Charts & Level Cheat-Sheet",
    ])

    with tab_cards:
        for plan in mcx_plans:
            sym = plan["index"]
            st.markdown(
                f"#### 🔹 `{sym}` | EOD Spot: **`{plan['spot']:,.2f}`** | Exp: `{plan['expiry']}` | "
                f"ATM: `{plan['atm_strike']:g}` | Regime: **{plan['regime']}** (`{plan['primary_bias']}`)"
            )

            col_chop, col_ce, col_pe = st.columns(3)
            with col_chop:
                st.markdown("##### ⛔ 1. No-Trade Chop Zone")
                st.info(
                    f"**Zone:** `{plan['naked_pe_be']:,.2f}` to `{plan['naked_ce_be']:,.2f}`\n\n"
                    f"- Spot is pinned near **Max Pain (`{plan['max_pain']:,.2f}`)**.\n"
                    f"- ATM `{plan['atm_strike']:g} CE` (`{plan['atm_ce_close']:.2f}`) & "
                    f"`PE` (`{plan['atm_pe_close']:.2f}`) decay rapidly inside this band.\n"
                    f"- **Rule:** Do NOT buy options inside this corridor."
                )

            with col_ce:
                st.markdown("##### 🟢 2. When to Buy CE (Upside)")
                st.success(
                    f"**Entry Trigger:** Futures sustains above **`{plan['naked_ce_be']:,.2f}`**\n\n"
                    f"- **Confirmation:** `{plan['atm_strike']:g} CE` breaks above **`{plan['atm_ce_close']:.2f}`** "
                    f"and OI (`{plan['atm_ce_oi']:,.0f}`) drops (**Short Covering**).\n"
                    f"- **Target 1:** `{plan['upper_straddle_trap']:,.2f}` (Full Straddle Trap)\n"
                    f"- **Target 2:** `{plan['ultimate_ce_wall']:,.2f}` (Major Call Wall)"
                )

            with col_pe:
                st.markdown("##### 🔴 3. When to Buy PE (Downside)")
                st.error(
                    f"**Entry Trigger:** Futures breaks below **`{plan['naked_pe_be']:,.2f}`**\n\n"
                    f"- **Confirmation:** `{plan['atm_strike']:g} PE` breaks above **`{plan['atm_pe_close']:.2f}`** "
                    f"and OI (`{plan['atm_pe_oi']:,.0f}`) unwinds.\n"
                    f"- **Target 1:** `{plan['lower_straddle_trap']:,.2f}` (Full Straddle Trap)\n"
                    f"- **Target 2:** `{plan['ultimate_pe_wall']:,.2f}` (Major Put Floor)"
                )

    with tab_live_watch:
        c_lbtn, c_linfo = st.columns([1.3, 2.7])
        with c_lbtn:
            run_all_mcx = st.button(
                "🔄 Fetch Live Quotes (All 7 MCX)",
                type="primary",
                width="stretch",
                key="btn_mcx_live_watch_all7",
            )
        with c_linfo:
            if not client_id or not access_token:
                st.caption("🔑 Enter/Generate your **Fyers Access Token** in the left sidebar to check live breakout status across all 7 commodities.")
            else:
                st.caption("Checks Live Futures + ATM CE & ATM PE across all 7 MCX commodities and logs exact IST crossing times.")

        if run_all_mcx:
            if not client_id or not access_token:
                st.error("Please generate or paste your Fyers Access Token in the left sidebar first.")
            else:
                st.session_state["mcx_all7_live_cache"] = fetch_fyers_mcx_all_live(
                    client_id, access_token, mcx_plans
                )

        live_all = st.session_state.get("mcx_all7_live_cache")
        if live_all and "error" in live_all:
            st.error(live_all["error"])
            live_all = None

        if live_all:
            if live_all.get("is_market_closed"):
                st.warning(f"⏸️ **MCX Closed / Holiday ({live_all['fetch_time_ist']}):** Showing **{live_all['exch_time_ist']}** values.")
            else:
                st.caption(f"🟢 **Live MCX Feed:** `{live_all['exch_time_ist']}` | **Checked:** `{live_all['fetch_time_ist']}`")

        cross_log_key = f"mcx_cross_times_{mcx_date}"
        if cross_log_key not in st.session_state:
            st.session_state[cross_log_key] = {}

        watch_rows = []
        quotes_dict = live_all.get("quotes", {}) if live_all else {}
        tick_time = live_all.get("exch_time_ist", "") if live_all else ""

        for p in mcx_plans:
            sym = p["index"]
            k_str = f"{p['atm_strike']:g}"
            fut_buy = round(p["naked_ce_be"], 2)
            fut_sell = round(p["naked_pe_be"], 2)
            ce_buy = round(p["atm_ce_close"], 2)
            pe_buy = round(p["atm_pe_close"], 2)

            q = quotes_dict.get(sym)
            if q and q["live_spot"] > 0:
                l_fut = round(q["live_spot"], 2)
                l_ce = round(q["live_ce_ltp"], 2)
                l_pe = round(q["live_pe_ltp"], 2)
                ce_oi_d = q["ce_oi_diff"]
                pe_oi_d = q["pe_oi_diff"]

                fut_crossed_up = l_fut > fut_buy
                fut_crossed_dn = l_fut < fut_sell
                ce_crossed = l_ce > ce_buy and l_ce > 0
                pe_crossed = l_pe > pe_buy and l_pe > 0

                if fut_crossed_up and ce_crossed:
                    sig_code = "BUY_CE_CONFIRMED"
                    status = "🟢 BUY CE CROSSED (CONFIRMED)"
                elif fut_crossed_dn and pe_crossed:
                    sig_code = "BUY_PE_CONFIRMED"
                    status = "🔴 BUY PE CROSSED (CONFIRMED)"
                elif fut_crossed_up:
                    sig_code = "FUT_BUY_CROSSED"
                    status = "⚠️ FUT BUY CROSSED (Wait CE)"
                elif fut_crossed_dn:
                    sig_code = "FUT_SELL_CROSSED"
                    status = "⚠️ FUT SELL CROSSED (Wait PE)"
                elif ce_crossed:
                    sig_code = "CE_LEVEL_CROSSED"
                    status = "🟡 CE LEVEL CROSSED (Fut Inside)"
                elif pe_crossed:
                    sig_code = "PE_LEVEL_CROSSED"
                    status = "🟡 PE LEVEL CROSSED (Fut Inside)"
                else:
                    sig_code = "NONE"
                    status = "⛔ NOT CROSSED (Inside Chop)"

                if sig_code != "NONE":
                    exact_t = q.get("exact_crossed_time", "")
                    if exact_t:
                        crossed_time_str = exact_t
                    else:
                        prev_entry = st.session_state[cross_log_key].get(sym)
                        if not prev_entry or prev_entry.get("sig") != sig_code:
                            short_t = tick_time.split(" ", 1)[1] if " " in tick_time else tick_time
                            st.session_state[cross_log_key][sym] = {"sig": sig_code, "time": short_t}
                        crossed_time_str = st.session_state[cross_log_key][sym]["time"]
                else:
                    st.session_state[cross_log_key].pop(sym, None)
                    crossed_time_str = "—"

                live_fut_str = f"{l_fut:,.2f} ({l_fut - p['spot']:+,.2f})"
                live_ce_str = f"₹{l_ce:,.2f} ({'✅' if ce_crossed else '❌'})"
                live_pe_str = f"₹{l_pe:,.2f} ({'✅' if pe_crossed else '❌'})"
                oi_flow_str = f"CE: {ce_oi_d:+,.0f} | PE: {pe_oi_d:+,.0f}"
            else:
                live_fut_str = "Click Fetch Live"
                live_ce_str = "—"
                live_pe_str = "—"
                oi_flow_str = "—"
                status = "⏳ Awaiting Live Check"
                crossed_time_str = "—"

            watch_rows.append({
                "Commodity": sym,
                "Expiry": p["expiry"],
                "ATM": k_str,
                "EOD Fut": round(p["spot"], 2),
                "Fut Buy Above": fut_buy,
                "Fut Sell Below": fut_sell,
                "Live Futures": live_fut_str,
                "Buy CE Above": ce_buy,
                "Live CE": live_ce_str,
                "Buy PE Above": pe_buy,
                "Live PE": live_pe_str,
                "Live OI Chg": oi_flow_str,
                "Live Crossed Status": status,
                "Crossed Time": crossed_time_str,
            })

        watch_df = pd.DataFrame(watch_rows)
        st.dataframe(watch_df, width="stretch", hide_index=True)

        live_excel_buf = io.BytesIO()
        with pd.ExcelWriter(live_excel_buf, engine="openpyxl") as writer:
            watch_df.to_excel(writer, sheet_name="MCX_Live_Watch", index=False)
        st.download_button(
            label="📥 Download Live Watch Table (Excel .xlsx)",
            data=live_excel_buf.getvalue(),
            file_name=f"MCX_Live_Watch_{mcx_date}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    with tab_charts:
        chart_sym = st.radio(
            "Select Commodity for OI Charts & Level Cheat-Sheet:",
            options=[p["index"] for p in mcx_plans],
            horizontal=True,
            key="mcx_chart_sym_radio",
        )
        sel_plan = next(p for p in mcx_plans if p["index"] == chart_sym)
        render_oi_charts(sel_plan["filtered_sub"], sel_plan["atm_strike"], chart_sym, mcx_window)
        st.dataframe(sel_plan["cheat_sheet_df"], width="stretch", hide_index=True)

# =====================================================================
# MAIN RENDERER
# =====================================================================
def render_combined_action_plan(df: pd.DataFrame, client_id: str = "", access_token: str = ""):
    st.markdown("---")
    show_plan = st.toggle(
        "🎯 Toggle Complete Option Buying Action Plan (CE/PE Levels, Traps & Study Sheet)",
        value=True,
        key="toggle_master_action_plan",
    )

    if not show_plan:
        return

    st.subheader("🧭 Unified Institutional Action Plan (Activity + Turnover + OI Walls)")

    trade_dates = sorted(df["Trade_Date"].unique(), reverse=True)
    col_dt, col_exp, col_win = st.columns(3)
    with col_dt:
        selected_date = st.selectbox("Select EOD Trade Date:", options=trade_dates, index=0)

    df_date = df[df["Trade_Date"] == selected_date].copy()

    priority_indices = ["NIFTY", "BANKNIFTY", "SENSEX"]
    available_indices = list(df_date["Index"].unique())
    ordered_indices = [i for i in priority_indices if i in available_indices] + [
        i for i in sorted(available_indices) if i not in priority_indices
    ]

    selected_idx = st.radio(
        "Select Index to View Complete Action Plan:",
        options=ordered_indices,
        horizontal=True,
        key="action_plan_index_selector",
    )

    expiries = sorted(df_date[df_date["Index"] == selected_idx]["Expiry"].unique())
    with col_exp:
        selected_expiry = st.selectbox("Select Expiry Date:", options=expiries, index=0)

    with col_win:
        strike_window = st.selectbox(
            "Strike Range Filter (Around ATM):",
            options=["All Strikes", "±5 Strikes", "±10 Strikes", "±15 Strikes"],
            index=2,
        )

    plan = analyze_index_action_plan(df_date, selected_idx, selected_expiry, strike_window)
    if not plan:
        st.info(f"No option chain rows available for {selected_idx}.")
        return

    tab_action, tab_study = st.tabs([
        f"🎯 {selected_idx} Live & EOD Action Plan",
        f"📚 {selected_idx} Deep Study Sheet (All 5 Modules)",
    ])

    with tab_action:
        render_live_fyers_validator(plan, client_id, access_token)
        st.markdown("---")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            label=f"{plan['index']} EOD Spot (Exp: {plan['expiry']})",
            value=f"{plan['spot']:,.2f}",
            delta=f"Max Pain: {int(plan['max_pain'])} ({strike_window})",
        )
        c2.metric(
            label=f"ATM {int(plan['atm_strike'])} Straddle",
            value=f"{plan['straddle_prem']:.2f} pts",
            delta=f"PCR: {plan['pcr']}",
        )
        c3.metric(
            label="CE Breakout Trigger",
            value=f"> {plan['naked_ce_be']:,.2f}",
            delta=f"ATM CE: {plan['atm_ce_act']}",
        )
        c4.metric(
            label="PE Breakdown Trigger",
            value=f"< {plan['naked_pe_be']:,.2f}",
            delta=f"ATM PE: {plan['atm_pe_act']}",
        )

        if "ILLIQUID" in plan["regime"]:
            st.error(f"**EOD Regime:** {plan['regime']} — **{plan['primary_bias']}**")
        else:
            if "TRAP" in plan["regime"]:
                st.warning(f"**EOD Regime:** {plan['regime']} | **EOD Edge:** {plan['primary_bias']}")
            else:
                st.success(f"**EOD Regime:** {plan['regime']} | **EOD Edge:** {plan['primary_bias']}")

            col_chop, col_ce, col_pe = st.columns(3)

            with col_chop:
                st.markdown("#### ⛔ 1. No-Trade Chop Zone")
                st.info(
                    f"**Zone:** `{plan['naked_pe_be']:,.2f}` to `{plan['naked_ce_be']:,.2f}`\n\n"
                    f"- Spot is pinned near **Max Pain (`{int(plan['max_pain'])}`)**.\n"
                    f"- ATM `{int(plan['atm_strike'])} CE` (`{plan['atm_ce_close']:.2f}`) & "
                    f"`PE` (`{plan['atm_pe_close']:.2f}`) decay rapidly inside this band.\n"
                    f"- **Rule:** Do NOT buy options at 09:15 AM inside this corridor."
                )

            with col_ce:
                st.markdown("#### 🟢 2. When to Buy CE (Upside)")
                st.success(
                    f"**Entry Trigger:** Spot sustains above **`{plan['naked_ce_be']:,.2f}`**\n\n"
                    f"- **Confirmation:** `{int(plan['atm_strike'])} CE` breaks above **`{plan['atm_ce_close']:.2f}`** "
                    f"and OI (`{plan['atm_ce_oi']/1e5:.2f}L`) drops (**Short Covering**).\n"
                    f"- **Target 1:** `{plan['upper_straddle_trap']:,.2f}` (Full Straddle Trap)\n"
                    f"- **Target 2:** `{plan['ultimate_ce_wall']:,.2f}` (Major Call Wall)"
                )

            with col_pe:
                st.markdown("#### 🔴 3. When to Buy PE (Downside)")
                st.error(
                    f"**Entry Trigger:** Spot breaks below **`{plan['naked_pe_be']:,.2f}`**\n\n"
                    f"- **Confirmation:** `{int(plan['atm_strike'])} PE` breaks above **`{plan['atm_pe_close']:.2f}`** "
                    f"and OI (`{plan['atm_pe_oi']/1e5:.2f}L`) unwinds.\n"
                    f"- **Target 1:** `{plan['lower_straddle_trap']:,.2f}` (Full Straddle Trap)\n"
                    f"- **Target 2:** `{plan['ultimate_pe_wall']:,.2f}` (Major Put Floor)"
                )

            with st.expander("🔍 View Hidden Institutional Clues (Turnover & Net OI Flow)", expanded=True):
                clue_lines = [
                    f"- **Highest Rupee Turnover Strike:** `{plan['top_turn_label']}` with **₹{plan['top_turn_cr']:,.2f} Cr** turnover.",
                    f"- **Net Intraday OI Shift ({strike_window}):** Net PE OI Change = **`{plan['net_pe_oi_chg']:+,.0f}`** vs. Net CE OI Change = **`{plan['net_ce_oi_chg']:+,.0f}`**.",
                ]
                if plan["itm_ce_strikes"]:
                    clue_lines.append(
                        f"- ⚠️ **Deep ITM Call Writing Detected** at `{plan['itm_ce_strikes']}`: "
                        "Institutions sold Calls in-the-money, signaling upside is heavily capped and favoring PE breakdowns."
                    )
                if plan["itm_pe_strikes"]:
                    clue_lines.append(
                        f"- 🚀 **Deep ITM Put Writing Detected** at `{plan['itm_pe_strikes']}`: "
                        "Institutions sold Puts in-the-money, signaling aggressive downside defense and favoring CE breakouts."
                    )
                if not plan["itm_ce_strikes"] and not plan["itm_pe_strikes"]:
                    clue_lines.append(
                        "- **Balanced OTM/ATM Writing:** No aggressive deep ITM option writing detected in Top-10 turnover strikes."
                    )
                st.markdown("\n".join(clue_lines))

            render_oi_charts(plan["filtered_sub"], plan["atm_strike"], plan["index"], strike_window)

            other_dates = [d for d in trade_dates if d != selected_date]
            if other_dates:
                with st.expander("📊 Multi-Day EOD OI & Premium Shift Comparison", expanded=True):
                    prev_date = st.selectbox(
                        f"Compare `{selected_date}` Against Baseline EOD Date:",
                        options=other_dates,
                        index=0,
                        key="multiday_baseline_date",
                    )
                    render_multiday_comparison(
                        df, selected_idx, selected_expiry, selected_date, prev_date, strike_window
                    )

            col_tbl_hdr, col_tbl_dl = st.columns([3, 1])
            with col_tbl_hdr:
                st.markdown(f"#### 📋 Master Cheat-Sheet of Important {plan['index']} Levels ({strike_window})")
            with col_tbl_dl:
                csv_data = plan["cheat_sheet_df"].to_csv(index=False).encode("utf-8")
                st.download_button(
                    label="📥 Download Cheat-Sheet CSV",
                    data=csv_data,
                    file_name=f"{plan['index']}_Action_Plan_{selected_date}.csv",
                    mime="text/csv",
                )

            st.dataframe(
                plan["cheat_sheet_df"],
                width="stretch",
                hide_index=True,
            )

    with tab_study:
        render_deep_study_sheet(df, df_date, plan, selected_date, strike_window)


# =====================================================================
# STANDALONE RUNNER
# =====================================================================
if __name__ == "__main__":
    st.set_page_config(page_title="Institutional Option Action Plan", layout="wide")
    st.title("📊 Institutional Option Buying Action Plan + Live Fyers Validator")

    fyers_client_id, fyers_access_token = render_fyers_sidebar()

    col_bse, col_nse, col_mcx = st.columns(3)
    with col_bse:
        bse_files = st.file_uploader(
            "1. Upload BSE Bhavcopy (.csv/.zip)",
            type=["csv", "zip"],
            accept_multiple_files=True,
            key="bse_uploader",
        )
    with col_nse:
        nse_files = st.file_uploader(
            "2. Upload NSE Bhavcopy Equity & F&O (.csv/.zip)",
            type=["csv", "zip"],
            accept_multiple_files=True,
            key="nse_uploader",
        )
    with col_mcx:
        mcx_files = st.file_uploader(
            "3. Upload MCX Bhavcopy (.csv/.zip)",
            type=["csv", "zip"],
            accept_multiple_files=True,
            key="mcx_uploader",
        )

    nse_bse_files = (bse_files or []) + (nse_files or [])
    df_combined = parse_bhavcopy_files(nse_bse_files) if nse_bse_files else pd.DataFrame()
    df_mcx = parse_mcx_bhavcopy_files(mcx_files) if mcx_files else pd.DataFrame()

    if not df_combined.empty or not df_mcx.empty:
        if not df_combined.empty:
            df_ido = df_combined[df_combined["Instrument"] == "IDO"].copy()
            sto_count = df_combined[df_combined["Instrument"] == "STO"]["Index"].nunique()
            st.success(
                f"Loaded {len(df_combined):,} NSE/BSE contracts ({df_ido['Index'].nunique()} indices + {sto_count} F&O stocks)."
            )
            if not df_ido.empty:
                render_combined_action_plan(df_ido, fyers_client_id, fyers_access_token)
            render_stock_options_action_plan(df_combined, fyers_client_id, fyers_access_token)

        if not df_mcx.empty:
            st.success(
                f"Loaded {len(df_mcx):,} MCX option contracts across {df_mcx['Index'].nunique()} commodities."
            )
            render_mcx_action_plan(df_mcx, fyers_client_id, fyers_access_token)
    else:
        st.info("👆 Upload your BSE, NSE, and/or MCX Bhavcopy (.csv or .zip) files above to generate the Action Plan.")
