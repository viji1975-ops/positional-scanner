import calendar
import datetime as dt
from urllib.parse import urlparse, parse_qs

import pandas as pd
import streamlit as st
from fyers_apiv3 import fyersModel

# ==========================================
# 1. PAGE CONFIG & SESSION STATE
# ==========================================
st.set_page_config(
    page_title="Fyers Index Option Scanner (NIFTY / BANKNIFTY / SENSEX)",
    page_icon="📈",
    layout="wide",
)

if "access_token" not in st.session_state:
    st.session_state["access_token"] = ""
if "fyers_client" not in st.session_state:
    st.session_state["fyers_client"] = None


# ==========================================
# 2. EXPIRY & FYERS SYMBOL HELPERS
# ==========================================
INDEX_CONFIG = {
    "NIFTY": {
        "spot_symbol": "NSE:NIFTY50-INDEX",
        "exchange": "NSE",
        "step": 50,
        "lot_size": 75,
        "expiry_type": "WEEKLY_TUE",
    },
    "BANKNIFTY": {
        "spot_symbol": "NSE:NIFTYBANK-INDEX",
        "exchange": "NSE",
        "step": 100,
        "lot_size": 30,
        "expiry_type": "MONTHLY_TUE",
    },
    "SENSEX": {
        "spot_symbol": "BSE:SENSEX-INDEX",
        "exchange": "BSE",
        "step": 100,
        "lot_size": 20,
        "expiry_type": "WEEKLY_THU",
    },
}


def get_last_weekday_of_month(year: int, month: int, target_weekday: int) -> dt.date:
    """Return the last target_weekday (0=Mon..6=Sun) of the given month."""
    last_day = calendar.monthrange(year, month)[1]
    d = dt.date(year, month, last_day)
    while d.weekday() != target_weekday:
        d -= dt.timedelta(days=1)
    return d


def get_next_expiry(expiry_type: str, ref_date: dt.date = None) -> tuple[dt.date, bool]:
    """
    Calculate upcoming expiry date and whether it uses monthly symbology.
    - WEEKLY_TUE (NIFTY): Every Tuesday; monthly tag if last Tuesday of month.
    - MONTHLY_TUE (BANKNIFTY): Last Tuesday of the month; always monthly tag.
    - WEEKLY_THU (SENSEX): Every Thursday; monthly tag if last Thursday of month.
    """
    today = ref_date or dt.date.today()

    if expiry_type == "WEEKLY_TUE":
        days_ahead = (1 - today.weekday()) % 7
        exp = today + dt.timedelta(days=days_ahead)
        is_monthly = exp == get_last_weekday_of_month(exp.year, exp.month, 1)
        return exp, is_monthly

    if expiry_type == "MONTHLY_TUE":
        exp = get_last_weekday_of_month(today.year, today.month, 1)
        if exp < today:
            next_month = today.month + 1 if today.month < 12 else 1
            next_year = today.year if today.month < 12 else today.year + 1
            exp = get_last_weekday_of_month(next_year, next_month, 1)
        return exp, True

    if expiry_type == "WEEKLY_THU":
        days_ahead = (3 - today.weekday()) % 7
        exp = today + dt.timedelta(days=days_ahead)
        is_monthly = exp == get_last_weekday_of_month(exp.year, exp.month, 3)
        return exp, is_monthly

    raise ValueError(f"Unsupported expiry_type: {expiry_type}")


def format_fyers_option_symbol(
    index_name: str, expiry_date: dt.date, is_monthly: bool, strike: int, opt_type: str
) -> str:
    """
    Build Fyers v3 option symbol:
    - Monthly: {EX}:{INDEX}{YY}{MMM}{STRIKE}{CE/PE} -> e.g. NSE:BANKNIFTY26DEC63000CE
    - Weekly:  {EX}:{INDEX}{YY}{M}{DD}{STRIKE}{CE/PE} -> e.g. BSE:SENSEX26D2483500CE
    """
    ex = INDEX_CONFIG[index_name]["exchange"]
    yy = expiry_date.strftime("%y")
    if is_monthly:
        mmm = expiry_date.strftime("%b").upper()
        tag = f"{yy}{mmm}"
    else:
        month_map = {10: "O", 11: "N", 12: "D"}
        m_code = month_map.get(expiry_date.month, str(expiry_date.month))
        tag = f"{yy}{m_code}{expiry_date.day:02d}"
    return f"{ex}:{index_name}{tag}{int(strike)}{opt_type}"


def round_to_strike(price: float, step: int) -> int:
    return int(round(price / step) * step)


# ==========================================
# 3. SIDEBAR: FYERS BROKER SETTINGS & TOKEN GENERATOR
# ==========================================
with st.sidebar:
    st.markdown("## 🔌 Fyers Broker Settings")

    app_id = st.text_input(
        "Fyers App ID (Client ID)",
        value="D2B1MP5NVR-100",
        help="Format: XXXXXXXXXX-100",
    )

    with st.expander("🔑 Generate Today's Fyers Access Token", expanded=True):
        secret_key = st.text_input(
            "Fyers Secret ID",
            type="password",
            placeholder="Enter your Fyers App Secret",
        )
        redirect_uri = st.text_input(
            "Redirect URI",
            value="https://127.0.0.1",
        )

        # Build Login URL dynamically when App ID & Redirect URI are present
        if app_id.strip() and redirect_uri.strip():
            try:
                auth_session = fyersModel.SessionModel(
                    client_id=app_id.strip(),
                    secret_key=secret_key.strip() or "TEMP_SECRET",
                    redirect_uri=redirect_uri.strip(),
                    response_type="code",
                    grant_type="authorization_code",
                )
                login_url = auth_session.generate_authcode()
                st.markdown(f"**1.** [Click here to Login to Fyers]({login_url})")
            except Exception as e:
                st.warning(f"Could not build login URL: {e}")

        redirected_url = st.text_input(
            "2. Paste full redirected URL here:",
            placeholder="https://127.0.0...",
        )

        if st.button("Generate Access Token", use_container_width=True):
            if not app_id.strip() or not secret_key.strip() or not redirected_url.strip():
                st.error("Please fill in App ID, Secret ID, and the Redirected URL.")
            else:
                try:
                    parsed = urlparse(redirected_url.strip())
                    query_params = parse_qs(parsed.query)
                    if "auth_code" not in query_params:
                        st.error("No `auth_code` parameter found in the pasted URL.")
                    else:
                        auth_code = query_params["auth_code"][0]
                        token_session = fyersModel.SessionModel(
                            client_id=app_id.strip(),
                            secret_key=secret_key.strip(),
                            redirect_uri=redirect_uri.strip(),
                            response_type="code",
                            grant_type="authorization_code",
                        )
                        token_session.set_token(auth_code)
                        resp = token_session.generate_token()

                        if resp.get("s") == "ok" and "access_token" in resp:
                            st.session_state["access_token"] = resp["access_token"]
                            st.success("Access Token generated and saved!")
                        else:
                            st.error(f"Token generation failed: {resp}")
                except Exception as exc:
                    st.error(f"Error parsing URL or generating token: {exc}")

    manual_token = st.text_input(
        "Or Paste Access Token Directly",
        value=st.session_state["access_token"],
        type="password",
    )
    if manual_token.strip():
        st.session_state["access_token"] = manual_token.strip()

    if st.session_state["access_token"]:
        st.session_state["fyers_client"] = fyersModel.FyersModel(
            client_id=app_id.strip(),
            token=st.session_state["access_token"],
            is_async=False,
            log_path="",
        )
        st.caption("🟢 Fyers Client Initialized")
    else:
        st.caption("🔴 Waiting for Access Token")


# ==========================================
# 4. MAIN DASHBOARD: INDEX EXPIRY & OPTION CHAIN
# ==========================================
st.title("📊 Fyers Index Option Scanner (NIFTY • BANKNIFTY • SENSEX)")

col_idx, col_strikes, col_btn = st.columns([2, 1, 1])
with col_idx:
    selected_index = st.selectbox("Select Index", list(INDEX_CONFIG.keys()), index=0)
with col_strikes:
    strike_count = st.number_input("Strikes Above/Below ATM", min_value=2, max_value=15, value=5)
with col_btn:
    st.markdown("<br>", unsafe_allow_html=True)
    fetch_clicked = st.button("🔄 Fetch Live Option Chain", type="primary", use_container_width=True)

cfg = INDEX_CONFIG[selected_index]
exp_date, is_monthly_exp = get_next_expiry(cfg["expiry_type"])
exp_label = "Monthly" if is_monthly_exp else "Weekly"

m1, m2, m3, m4 = st.columns(4)
m1.metric("Index", selected_index)
m2.metric("Next Expiry Date", f"{exp_date.strftime('%d-%b-%Y')} ({exp_date.strftime('%a')})")
m3.metric("Contract Type", exp_label)
m4.metric("Strike Step / Lot Size", f"{cfg['step']} pts / {cfg['lot_size']} qty")

st.divider()

if fetch_clicked:
    fyers = st.session_state.get("fyers_client")
    if not fyers:
        st.warning("Please generate or paste your Fyers Access Token in the left sidebar first.")
    else:
        with st.spinner(f"Fetching live {selected_index} spot and option chain..."):
            try:
                # 1. Fetch Live Spot Price
                quote_resp = fyers.quotes({"symbols": cfg["spot_symbol"]})
                if quote_resp.get("s") != "ok":
                    st.error(f"Spot quote error: {quote_resp}")
                    st.stop()

                spot_ltp = quote_resp["d"][0]["v"]["lp"]
                atm_strike = round_to_strike(spot_ltp, cfg["step"])
                st.success(f"**{selected_index} Live Spot:** {spot_ltp:,.2f}  |  **ATM Strike:** {atm_strike}")

                # 2. Build Strike List & Fyers Symbols
                strikes = [
                    atm_strike + (i * cfg["step"])
                    for i in range(-int(strike_count), int(strike_count) + 1)
                ]
                ce_symbols = [
                    format_fyers_option_symbol(selected_index, exp_date, is_monthly_exp, s, "CE")
                    for s in strikes
                ]
                pe_symbols = [
                    format_fyers_option_symbol(selected_index, exp_date, is_monthly_exp, s, "PE")
                    for s in strikes
                ]

                all_symbols = ",".join(ce_symbols + pe_symbols)
                opt_resp = fyers.quotes({"symbols": all_symbols})

                if opt_resp.get("s") != "ok":
                    st.error(f"Option quotes error: {opt_resp}")
                    st.stop()

                quote_map = {item["n"]: item["v"] for item in opt_resp.get("d", [])}

                # 3. Assemble Option Chain Table
                rows = []
                for s, ce_sym, pe_sym in zip(strikes, ce_symbols, pe_symbols):
                    ce_v = quote_map.get(ce_sym, {})
                    pe_v = quote_map.get(pe_sym, {})
                    rows.append({
                        "CE Symbol": ce_sym,
                        "CE Volume": ce_v.get("volume", 0),
                        "CE Chg%": ce_v.get("chp", 0.0),
                        "CE LTP": ce_v.get("lp", 0.0),
                        "STRIKE": s,
                        "PE LTP": pe_v.get("lp", 0.0),
                        "PE Chg%": pe_v.get("chp", 0.0),
                        "PE Volume": pe_v.get("volume", 0),
                        "PE Symbol": pe_sym,
                    })

                df_chain = pd.DataFrame(rows)
                st.dataframe(
                    df_chain.style.apply(
                        lambda r: ["background-color: #1f3a52; font-weight: bold" if r["STRIKE"] == atm_strike else "" for _ in r],
                        axis=1,
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

            except Exception as e:
                st.error(f"API Request Failed: {e}")
