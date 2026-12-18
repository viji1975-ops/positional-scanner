import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="Multi-Index EOD Straddle Scanner", layout="wide")
st.title("📊 Multi-Index Exchange EOD Close & Straddle Regime Scanner")

if "fyers_access_token" not in st.session_state:
    st.session_state["fyers_access_token"] = ""

# ==========================================
# 1. SIDEBAR: FYERS BROKER SETTINGS & TOKEN GENERATOR
# ==========================================
with st.sidebar:
    st.header("🔌 Fyers Broker Settings")
    client_id = st.text_input("Fyers App ID (Client ID)", value="D2B1MP5NVR-100")

    with st.expander("🔑 Generate Today's Fyers Access Token", expanded=False):
        secret_key = st.text_input("Fyers Secret ID", type="password")
        redirect_uri = st.text_input("Redirect URI", value="https://127.0.0.1")

        if client_id and redirect_uri:
            session = fyersModel.SessionModel(
                client_id=client_id,
                secret_key=secret_key,
                redirect_uri=redirect_uri,
                response_type="code",
                grant_type="authorization_code"
            )
            login_url = session.generate_authcode()
            st.link_button("1. Open Fyers Login Page", login_url, use_container_width=True)

        auth_input = st.text_input(
            "2. Paste Redirected URL or Auth Code",
            placeholder="Paste full https://127.0.0... URL"
        )
        if st.button("Generate Access Token", use_container_width=True):
            if not secret_key or not auth_input:
                st.error("Enter Secret ID and paste the Redirected URL / Auth Code.")
            else:
                # Extract auth_code if full URL was pasted
                raw_code = auth_input.strip()
                if "auth_code=" in raw_code:
                    parsed = urlparse(raw_code)
                    raw_code = parse_qs(parsed.query).get("auth_code", [""])[0]

                session.set_token(raw_code)
                token_resp = session.generate_token()
                if token_resp.get("s") == "ok" and "access_token" in token_resp:
                    st.session_state["fyers_access_token"] = token_resp["access_token"]
                    st.success("✅ Access Token generated & loaded!")
                else:
                    st.error(f"Token error: {token_resp.get('message', token_resp)}")

    manual_token = st.text_input(
        "Or Paste Access Token Directly",
        value=st.session_state["fyers_access_token"],
        type="password"
    )
    if manual_token:
        st.session_state["fyers_access_token"] = manual_token
    access_token = st.session_state["fyers_access_token"]

    st.divider()
    st.header("⚙️ Scanner Settings")
    selected_indices = st.multiselect(
        "Select Indices to Scan",
        ["NIFTY", "BANKNIFTY", "SENSEX"],
        default=["NIFTY", "BANKNIFTY", "SENSEX"]
    )
    strikes_range = st.slider("ATM ± Strikes to Scan", min_value=3, max_value=12, value=8)
    exp_thresh_pct = st.number_input("Min Straddle Expansion % (Buy Zone)", value=1.5, step=0.5)
    pre_prox_pct = st.number_input("Pre-Breakout Proximity % Below EOD", value=1.5, step=0.5)
    only_actionable = st.checkbox("Show Only Actionable Setups (Hide Decay)", value=False)

# Index Configuration (Exchange, Spot Symbol, Strike Step, Weekly/Monthly Expiry Weekday)
INDEX_META = {
    "NIFTY":     {"exch": "NSE", "spot": "NSE:NIFTY50-INDEX",   "step": 50,  "expiry_type": "weekly",  "weekday": 1},
    "BANKNIFTY": {"exch": "NSE", "spot": "NSE:NIFTYBANK-INDEX", "step": 100, "expiry_type": "monthly", "weekday": 1},
    "SENSEX":    {"exch": "BSE", "spot": "BSE:SENSEX-INDEX",    "step": 100, "expiry_type": "weekly",  "weekday": 3},
}

MONTH_CODES = {1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6", 7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"}
MONTH_NAMES = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

def get_next_expiry_code(idx_name: str, cfg: dict) -> tuple[str, str]:
    today = datetime.now().date()
    if cfg["expiry_type"] == "weekly":
        days_ahead = (cfg["weekday"] - today.weekday()) % 7
        exp_date = today + timedelta(days=days_ahead)
        next_week = exp_date + timedelta(days=7)
        if next_week.month != exp_date.month:
            code = f"{exp_date.strftime('%y')}{MONTH_NAMES[exp_date.month - 1]}"
        else:
            code = f"{exp_date.strftime('%y')}{MONTH_CODES[exp_date.month]}{exp_date.strftime('%d')}"
        return code, exp_date.strftime("%d-%b-%Y")
    else:
        year, month = today.year, today.month
        while True:
            next_m = datetime(year + (month // 12), (month % 12) + 1, 1).date()
            last_day = next_m - timedelta(days=1)
            offset = (last_day.weekday() - cfg["weekday"]) % 7
            exp_date = last_day - timedelta(days=offset)
            if exp_date >= today:
                code = f"{exp_date.strftime('%y')}{MONTH_NAMES[exp_date.month - 1]}"
                return code, exp_date.strftime("%d-%b-%Y")
            month += 1
            if month > 12:
                month = 1
                year += 1
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

def classify_regime(ce_eod, ce_ltp, pe_eod, pe_ltp, exp_thresh, pre_prox):
    eod_strad = ce_eod + pe_eod
    live_strad = ce_ltp + pe_ltp
    if eod_strad <= 0 or ce_eod <= 0 or pe_eod <= 0:
        return "NO DATA", 0.0, 0.0, 0.0

    ce_pct = ((ce_ltp - ce_eod) / ce_eod) * 100.0
    pe_pct = ((pe_ltp - pe_eod) / pe_eod) * 100.0
    strad_pct = ((live_strad - eod_strad) / eod_strad) * 100.0

    is_exp = strad_pct > exp_thresh
    ce_above = ce_ltp > ce_eod
    pe_above = pe_ltp > pe_eod
    ce_near = (ce_ltp <= ce_eod) and (ce_ltp >= ce_eod * (1.0 - pre_prox / 100.0))
    pe_near = (pe_ltp <= pe_eod) and (pe_ltp >= pe_eod * (1.0 - pre_prox / 100.0))

    if is_exp and ce_above and not pe_above:
        regime = "🟢 BUY CE ZONE"
    elif is_exp and pe_above and not ce_above:
        regime = "🔴 BUY PE ZONE"
    elif is_exp:
        regime = "🔵 IV SPIKE / BOTH"
    elif strad_pct > 0.0 and (ce_near or (ce_above and not is_exp)) and not pe_above:
        regime = "🟡 PRE-CE WATCH"
    elif strad_pct > 0.0 and (pe_near or (pe_above and not is_exp)) and not ce_above:
        regime = "🟡 PRE-PE WATCH"
    else:
        regime = "⚪ DECAY / NO-TRADE"

    return regime, round(ce_pct, 2), round(pe_pct, 2), round(strad_pct, 2)

def find_regime_flip_time(fyers, ce_sym: str, pe_sym: str, ce_eod: float, pe_eod: float, current_regime: str, exp_thresh: float, pre_prox: float) -> str:
    """Fetches today's 5-min candles for CE & PE to find the exact IST timestamp when current_regime began."""
    today_str = datetime.now(IST).strftime("%Y-%m-%d")
    common_req = {"resolution": "5", "date_format": "1", "range_from": today_str, "range_to": today_str, "cont_flag": "1"}

    ce_hist = fyers.history({**common_req, "symbol": ce_sym})
    pe_hist = fyers.history({**common_req, "symbol": pe_sym})
    if ce_hist.get("s") != "ok" or pe_hist.get("s") != "ok":
        return "—"

    ce_map = {c[0]: c[4] for c in ce_hist.get("candles", [])}
    pe_map = {c[0]: c[4] for c in pe_hist.get("candles", [])}
    common_ts = sorted(set(ce_map.keys()) & set(pe_map.keys()))
    if not common_ts:
        return "—"

    last_flip_ts = common_ts[0]
    prev_reg = None
    for ts in common_ts:
        reg, _, _, _ = classify_regime(ce_eod, ce_map[ts], pe_eod, pe_map[ts], exp_thresh, pre_prox)
        if reg != prev_reg:
            last_flip_ts = ts
            prev_reg = reg

    return datetime.fromtimestamp(last_flip_ts, tz=IST).strftime("%H:%M IST")

def scan_index(fyers, idx_name: str, n_strikes: int, exp_thresh: float, pre_prox: float):
    cfg = INDEX_META[idx_name]
    spot_resp = fyers.quotes({"symbols": cfg["spot"]})
    if spot_resp.get("s") != "ok":
        st.error(f"Error fetching {idx_name} spot: {spot_resp}")
        return pd.DataFrame()

    spot_ltp = spot_resp["d"][0]["v"]["lp"]
    atm_strike = round(spot_ltp / cfg["step"]) * cfg["step"]
    exp_code, exp_label = get_next_expiry_code(idx_name, cfg)

    strikes = [atm_strike + i * cfg["step"] for i in range(-n_strikes, n_strikes + 1)]
    symbols = []
    for k in strikes:
        symbols.append(f"{cfg['exch']}:{idx_name}{exp_code}{k}CE")
        symbols.append(f"{cfg['exch']}:{idx_name}{exp_code}{k}PE")

    quote_map = {}
    for i in range(0, len(symbols), 50):
        batch = ",".join(symbols[i:i + 50])
        resp = fyers.quotes({"symbols": batch})
        if resp.get("s") == "ok":
            for item in resp["d"]:
                v = item["v"]
                quote_map[item["n"]] = {"ltp": v.get("lp", 0.0), "eod": v.get("prev_close_price", 0.0)}

    rows = []
    for k in strikes:
        ce_sym = f"{cfg['exch']}:{idx_name}{exp_code}{k}CE"
        pe_sym = f"{cfg['exch']}:{idx_name}{exp_code}{k}PE"
        ce_d = quote_map.get(ce_sym, {"ltp": 0.0, "eod": 0.0})
        pe_d = quote_map.get(pe_sym, {"ltp": 0.0, "eod": 0.0})

        regime, ce_pct, pe_pct, strad_pct = classify_regime(
            ce_d["eod"], ce_d["ltp"], pe_d["eod"], pe_d["ltp"], exp_thresh, pre_prox
        )
        flip_time = "—"
        if "DECAY" not in regime and "NO DATA" not in regime:
            flip_time = find_regime_flip_time(
                fyers, ce_sym, pe_sym, ce_d["eod"], pe_d["eod"], regime, exp_thresh, pre_prox
            )

        rows.append({
            "Index": idx_name,
            "Expiry": exp_label,
            "Spot": round(spot_ltp, 2),
            "Strike": k,
            "Tag": "ATM" if k == atm_strike else "ITM/OTM",
            "CE EOD": ce_d["eod"],
            "CE LTP": ce_d["ltp"],
            "CE %": ce_pct,
            "PE EOD": pe_d["eod"],
            "PE LTP": pe_d["ltp"],
            "PE %": pe_pct,
            "EOD Straddle": round(ce_d["eod"] + pe_d["eod"], 2),
            "Live Straddle": round(ce_d["ltp"] + pe_d["ltp"], 2),
            "Straddle %": strad_pct,
            "Regime Signal": regime,
            "Signal Time (IST)": flip_time,
            "TV Symbol (CE)": f"{cfg['exch']}:{idx_name}{exp_code}C{k}",
            "TV Symbol (PE)": f"{cfg['exch']}:{idx_name}{exp_code}P{k}",
        })
    return pd.DataFrame(rows)

# ==========================================
# 3. EXECUTION & DISPLAY
# ==========================================
if st.button("🚀 Run Multi-Index Scan Now", type="primary"):
    if not client_id or not access_token:
        st.warning("Please enter your Fyers App ID and Access Token in the sidebar.")
    else:
        fyers = fyersModel.FyersModel(client_id=client_id, is_async=False, token=access_token, log_path="")
        all_dfs = []
        with st.spinner("Scanning strikes & fetching 5-min flip timestamps..."):
            for idx in selected_indices:
                df_idx = scan_index(fyers, idx, strikes_range, exp_thresh_pct, pre_prox_pct)
                if not df_idx.empty:
                    all_dfs.append(df_idx)

        if all_dfs:
            master_df = pd.concat(all_dfs, ignore_index=True)
            if only_actionable:
                master_df = master_df[~master_df["Regime Signal"].str.contains("DECAY")]

            c1, c2, c3 = st.columns(3)
            c1.metric("🟢 Buy CE Strikes", len(master_df[master_df["Regime Signal"].str.contains("BUY CE")]))
            c2.metric("🔴 Buy PE Strikes", len(master_df[master_df["Regime Signal"].str.contains("BUY PE")]))
            c3.metric("🟡 Pre-Breakout Watch", len(master_df[master_df["Regime Signal"].str.contains("PRE-")]))

            st.dataframe(master_df, use_container_width=True, hide_index=True)

