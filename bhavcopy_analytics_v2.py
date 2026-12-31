import datetime
import io
import zipfile
import pandas as pd
import pytz
import streamlit as st

IST = pytz.timezone("Asia/Kolkata")


def get_effective_cutoff_date(ref_dt):
    """
    Returns the active trading cutoff date in IST.
    - If today is past ref_dt (e.g., ref_dt is 08 Dec EOD and today is 09 Dec),
      expired contracts (08 Dec) are automatically skipped so 15 Dec becomes active.
    - On expiry day itself after 15:30 IST, rolls forward to the next trading day.
    """
    now_ist = datetime.datetime.now(IST)
    today_norm = pd.Timestamp(now_ist.date())
    if now_ist.hour > 15 or (now_ist.hour == 15 and now_ist.minute >= 30):
        effective_today = today_norm + pd.Timedelta(days=1)
    else:
        effective_today = today_norm
    return max(pd.Timestamp(ref_dt).normalize(), effective_today)


def get_active_expiries(master, ref_dt, skip_expired, is_backtest=False):
    exps = sorted(master[master["TradDt"] == ref_dt]["XpryDt"].dropna().unique())
    if not skip_expired:
        return exps
    cutoff = pd.Timestamp(ref_dt).normalize() if is_backtest else get_effective_cutoff_date(ref_dt)
    active = [e for e in exps if pd.Timestamp(e).normalize() >= cutoff]
    return active if active else exps


def _normalize_bhav_columns(df):
    """Normalizes both NSE and BSE UDiFF / Legacy Bhavcopy column names into a unified schema."""
    df.columns = df.columns.str.strip()
    col_map = {
        "TckrSymb": "TckrSymb",
        "FinInstrmTp": "FinInstrmTp",
        "TradDt": "TradDt",
        "XpryDt": "XpryDt",
        "StrkPric": "StrkPric",
        "OptnTp": "OptnTp",
        "ClsPric": "ClsPric",
        "OpnIntrst": "OpnIntrst",
        "ChngInOpnIntrst": "ChngInOpnIntrst",
        "UndrlygPric": "UndrlygPric",
        "SYMBOL": "TckrSymb",
        "INSTRUMENT": "FinInstrmTp",
        "TIMESTAMP": "TradDt",
        "EXPIRY_DT": "XpryDt",
        "STRIKE_PR": "StrkPric",
        "OPTION_TYP": "OptnTp",
        "CLOSE": "ClsPric",
        "OPEN_INT": "OpnIntrst",
        "CHG_IN_OI": "ChngInOpnIntrst",
    }
    renamed = {c: col_map[c] for c in df.columns if c in col_map}
    return df.rename(columns=renamed)


def read_bhav_file(f):
    f.seek(0)
    if f.name.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(f.read())) as zf:
            csvs = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not csvs:
                return None
            with zf.open(next(iter(csvs))) as c:
                return pd.read_csv(c, low_memory=False)
    return pd.read_csv(f, low_memory=False)


def _parse_bhav_dates(series):
    """Safely parses YYYY-MM-DD (ISO) without swapping month/day, while supporting DD-MM-YYYY / DD-MMM-YYYY."""
    s = series.astype(str).str.strip()
    iso_mask = s.str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}")
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    if iso_mask.any():
        out.loc[iso_mask] = pd.to_datetime(s.loc[iso_mask], format="mixed", yearfirst=True, errors="coerce")
    if (~iso_mask).any():
        out.loc[~iso_mask] = pd.to_datetime(s.loc[~iso_mask], format="mixed", dayfirst=True, errors="coerce")
    return out


def parse_bhav_master(files, syms):
    """
    Parses ALL uploaded NSE and BSE Bhavcopy files without dropping BSE when NSE is also present.
    Keeps the latest 25 trading dates per symbol group.
    """
    frames = []
    for f in files:
        try:
            df = read_bhav_file(f)
            if df is None or df.empty:
                continue
            df = _normalize_bhav_columns(df)
            req = {
                "TckrSymb", "FinInstrmTp", "TradDt", "XpryDt",
                "StrkPric", "OptnTp", "ClsPric", "OpnIntrst", "ChngInOpnIntrst",
            }
            if not req.issubset(set(df.columns)):
                continue

            df["TckrSymb"] = df["TckrSymb"].astype(str).str.strip().str.upper()
            df["FinInstrmTp"] = df["FinInstrmTp"].astype(str).str.strip().str.upper()
            df["OptnTp"] = df["OptnTp"].astype(str).str.strip().str.upper()

            sub = df[
                (df["TckrSymb"].isin([s.upper() for s in syms]))
                & (df["FinInstrmTp"].isin(["IDO", "OPTIDX", "IO"]))
                & (df["OptnTp"].isin(["CE", "PE"]))
            ].copy()

            if not sub.empty:
                frames.append(sub)
        except Exception as e:
            st.warning(f"Skipped {getattr(f, 'name', 'file')}: {e}")

    if not frames:
        return None

    master = pd.concat(frames, ignore_index=True)
    master["TradDt"] = _parse_bhav_dates(master["TradDt"])
    master["XpryDt"] = _parse_bhav_dates(master["XpryDt"])
    master = master.dropna(subset=["TradDt", "XpryDt"])

    for num_col in ["StrkPric", "ClsPric", "OpnIntrst", "ChngInOpnIntrst"]:
        master[num_col] = pd.to_numeric(master[num_col], errors="coerce").fillna(0.0)

    master = master.drop_duplicates(subset=["TradDt", "TckrSymb", "XpryDt", "StrkPric", "OptnTp"], keep="last")
    recent_dates = sorted(master["TradDt"].unique())[-25:]
    master = master[master["TradDt"].isin(recent_dates)].copy()
    return master


def compute_eod_surge_df(eod_df):
    """
    Unified EOD Surge calculation used across ALL dashboard tables so numbers always match.
    """
    df = eod_df.copy()
    pos_chg = df[df["ChngInOpnIntrst"] > 0]["ChngInOpnIntrst"]
    med_chg = pos_chg.median() if not pos_chg.empty else df["ChngInOpnIntrst"].abs().median()
    denom = med_chg if (pd.notna(med_chg) and med_chg > 0) else 1.0
    df["Surge_x"] = (df["ChngInOpnIntrst"] / denom).round(1)
    return df


def _style_spot_divider(df):
    """Highlights the 📍 SPOT divider row and color-codes the Status column."""
    def _row_style(row):
        styles = [""] * len(row)
        cols = list(row.index)
        if str(row.get("Strike", "")).startswith("📍"):
            return ["background-color: rgba(255, 193, 7, 0.22); font-weight: bold; color: #FFD54F;"] * len(row)
        if "Status" in cols:
            idx_st = cols.index("Status")
            st_val = str(row["Status"])
            if "TRAPPED" in st_val:
                styles[idx_st] = "color: #FF8A65; font-weight: bold;"
            elif "DEFENDING" in st_val:
                styles[idx_st] = "color: #66BB6A; font-weight: bold;"
            elif "BREAKING" in st_val:
                styles[idx_st] = "color: #EF5350; font-weight: bold;"
            elif "Breached" in st_val or "STATIC" in st_val:
                styles[idx_st] = "color: #FFEE58; font-weight: bold;"
        return styles
    return df.style.apply(_row_style, axis=1)


def render_live_institutional(lc_df, lot_size):
    st.divider()
    st.subheader(f"🏦 Live Institutional Footprint (Lot Size: {lot_size})")
    df = lc_df.copy()
    df["OI_Lots_Chg"] = (df["oich"] / lot_size).round(0)
    pe_lots = int(df[df["option_type"] == "PE"]["OI_Lots_Chg"].sum())
    ce_lots = int(df[df["option_type"] == "CE"]["OI_Lots_Chg"].sum())

    if pe_lots > ce_lots * 1.25:
        bias = "🟢 INSTITUTIONAL BULLISH (Heavy Put Writing)"
    elif ce_lots > pe_lots * 1.25:
        bias = "🔴 INSTITUTIONAL BEARISH (Heavy Call Writing)"
    else:
        bias = "🟡 NEUTRAL / STRADDLE WRITING"

    i1, i2, i3 = st.columns(3)
    i1.metric("Smart Money Intraday Bias", bias)
    i2.metric("Net Put (PE) Lots Added", f"{pe_lots:+,}")
    i3.metric("Net Call (CE) Lots Added", f"{ce_lots:+,}")

    inst_walls = df[df["OI_Lots_Chg"] >= 2500].sort_values(by="OI_Lots_Chg", ascending=False)
    inst_unwind = df[df["OI_Lots_Chg"] <= -2500].sort_values(by="OI_Lots_Chg")

    w1, w2 = st.columns(2)
    with w1:
        st.caption("🧱 Institutional Writing Walls (+2,500 Lots Added)")
        st.dataframe(
            inst_walls[["strike_price", "option_type", "ltp", "OI_Lots_Chg", "volume"]]
            if not inst_walls.empty
            else pd.DataFrame()
        )
    with w2:
        st.caption("🏃 Institutional Short Covering (-2,500 Lots Unwound)")
        st.dataframe(
            inst_unwind[["strike_price", "option_type", "ltp", "OI_Lots_Chg", "volume"]]
            if not inst_unwind.empty
            else pd.DataFrame()
        )


def render_participant_eod(part_file):
    try:
        part_file.seek(0)
        p_df = pd.read_csv(part_file, skiprows=1)
        p_df.columns = p_df.columns.str.strip()
        p_df["Client Type"] = p_df["Client Type"].astype(str).str.strip()
        fii = p_df[p_df["Client Type"] == "FII"].iloc[0]
        pro = p_df[p_df["Client Type"] == "Pro"].iloc[0]
        cli = p_df[p_df["Client Type"] == "Client"].iloc[0]

        f_long, f_short = float(fii["Future Index Long"]), float(fii["Future Index Short"])
        fii_pct = round((f_long / (f_long + f_short)) * 100, 1)
        fii_net = int(f_long - f_short)
        pro_net = int(float(pro["Future Index Long"]) - float(pro["Future Index Short"]))
        cli_net = int(float(cli["Future Index Long"]) - float(cli["Future Index Short"]))

        st.subheader("🏛️ EOD Participant-Wise Institutional Positioning (FII / Pro / Client)")
        p1, p2, p3, p4 = st.columns(4)
        p1.metric("FII Index Fut Long %", f"{fii_pct}%")
        p2.metric("FII Net Index Futures", f"{fii_net:+,}")
        p3.metric("Pro Desk Net Futures", f"{pro_net:+,}")
        p4.metric("Retail (Client) Net Futures", f"{cli_net:+,}")
    except Exception as e:
        st.warning(f"Could not parse Participant OI CSV: {e}")


def render_bhavcopy_section(master, idx, live_price, skip_expired, part_file=None):
    if part_file is not None:
        render_participant_eod(part_file)
        st.divider()

    avail_dates = sorted(master["TradDt"].unique(), reverse=True)
    c_dt, c_info = st.columns(2)
    with c_dt:
        ref_dt = st.selectbox(
            "⏮️ Select EOD Analysis / Backtest Date",
            avail_dates,
            format_func=lambda d: d.strftime("%d %b %Y") + (" (Latest)" if d == avail_dates[0] else " (Backtest)"),
        )

    is_backtest = ref_dt != avail_dates[0]
    hist_upto_dt = master[master["TradDt"] <= ref_dt].copy()
    future_dates = sorted([d for d in avail_dates if d > ref_dt])
    next_dt = next(iter(future_dates)) if future_dates else None

    with c_info:
        if next_dt is not None:
            st.info(
                f"🧪 **Backtest Mode Active:** Viewing EOD data as of **{ref_dt.strftime('%d %b %Y')}** "
                f"and verifying outcome on **{next_dt.strftime('%d %b %Y')}**."
            )
        else:
            st.success(f"📅 **Latest EOD Mode:** Analyzing **{ref_dt.strftime('%d %b %Y')}** against Live Spot (**{live_price}**).")

    daily_oi = hist_upto_dt.groupby(["TradDt", "OptnTp"])["OpnIntrst"].sum().unstack(fill_value=0)
    if "PE" in daily_oi.columns and "CE" in daily_oi.columns:
        daily_oi["PCR"] = (daily_oi["PE"] / daily_oi["CE"]).round(2)
        st.subheader(f"📈 {len(daily_oi)}-Day Rolling PCR History up to {ref_dt.strftime('%d %b')} ({idx})")
        st.line_chart(daily_oi["PCR"])

    exps = get_active_expiries(hist_upto_dt, ref_dt, skip_expired, is_backtest=is_backtest)
    chosen_exp = st.selectbox("Select Target Expiry", exps, format_func=lambda d: d.strftime("%d %b %Y"))
    exp_hist = hist_upto_dt[hist_upto_dt["XpryDt"] == chosen_exp].copy()
    ref_eod = exp_hist[exp_hist["TradDt"] == ref_dt]

    eval_price = live_price
    if next_dt is not None and "UndrlygPric" in master.columns:
        nxt_vals = master[(master["TradDt"] == next_dt) & (master["XpryDt"] == chosen_exp)]["UndrlygPric"].dropna()
        if not nxt_vals.empty:
            eval_price = float(next(iter(nxt_vals)))

    eod_inst = compute_eod_surge_df(ref_eod)
    eod_inst["OI_Surge_x"] = eod_inst["Surge_x"]
    eod_inst["Role"] = eod_inst["ClsPric"].apply(lambda p: "🧱 Active Wall" if p >= 10.0 else "🛡️ Margin Hedge")

    spikes = eod_inst[eod_inst["OI_Surge_x"] >= 3.0].sort_values(by="OI_Surge_x", ascending=False)
    if not spikes.empty:
        st.subheader(f"🏦 EOD Institutional Block OI Surges (>= 3.0x Median) — {ref_dt.strftime('%d %b')} (Exp: {chosen_exp.strftime('%d %b')})")
        hide_penny_eod = st.checkbox(
            "Filter Out Penny Margin Hedges (ClsPric < ₹10.0)",
            value=True,
            key=f"eod_hide_penny_{idx}",
        )
        disp_spikes = spikes[spikes["ClsPric"] >= 10.0] if hide_penny_eod else spikes
        st.dataframe(
            disp_spikes[["Role", "OptnTp", "StrkPric", "ClsPric", "OpnIntrst", "ChngInOpnIntrst", "OI_Surge_x"]].head(10),
            hide_index=True,
            use_container_width=True,
        )

    ce_hist = exp_hist[exp_hist["OptnTp"] == "CE"]
    pe_hist = exp_hist[exp_hist["OptnTp"] == "PE"]
    ce_ref = ref_eod[ref_eod["OptnTp"] == "CE"].set_index("StrkPric")
    pe_ref = ref_eod[ref_eod["OptnTp"] == "PE"].set_index("StrkPric")

    status_label = f"NextDay_({next_dt.strftime('%d-%b')})" if next_dt else "Live_Status"

    ce_sum = pd.DataFrame({
        "EOD_OI": ce_ref["OpnIntrst"],
        "MultiDay_Chg": ce_hist.groupby("StrkPric")["ChngInOpnIntrst"].sum(),
        "EOD_Cls": ce_ref["ClsPric"],
        "Avg_Prem": ce_hist.groupby("StrkPric")["ClsPric"].mean().round(2),
    }).dropna()
    ce_sum["Writer_BE"] = (ce_sum.index + ce_sum["Avg_Prem"]).round(1)
    ce_sum[status_label] = ce_sum["Writer_BE"].apply(lambda b: f"🚨 SQUEEZED (@{eval_price})" if eval_price > b else "✅ Safe")

    pe_sum = pd.DataFrame({
        "EOD_OI": pe_ref["OpnIntrst"],
        "MultiDay_Chg": pe_hist.groupby("StrkPric")["ChngInOpnIntrst"].sum(),
        "EOD_Cls": pe_ref["ClsPric"],
        "Avg_Prem": pe_hist.groupby("StrkPric")["ClsPric"].mean().round(2),
    }).dropna()
    pe_sum["Writer_BE"] = (pe_sum.index - pe_sum["Avg_Prem"]).round(1)
    pe_sum[status_label] = pe_sum["Writer_BE"].apply(lambda b: f"🚨 SQUEEZED (@{eval_price})" if eval_price < b else "✅ Safe")

    c1, c2 = st.columns(2)
    with c1:
        st.subheader(f"Call (CE) {ref_dt.strftime('%d %b')} EOD OI & Pain (Exp: {chosen_exp.strftime('%d %b')})")
        st.dataframe(ce_sum.sort_values(by="EOD_OI", ascending=False).head(12))
    with c2:
        st.subheader(f"Put (PE) {ref_dt.strftime('%d %b')} EOD OI & Pain (Exp: {chosen_exp.strftime('%d %b')})")
        st.dataframe(pe_sum.sort_values(by="EOD_OI", ascending=False).head(12))

def render_multi_index_radar(index_config, client_id, token):
    from fyers_apiv3 import fyersModel

    if "radar_snapshots" not in st.session_state:
        st.session_state["radar_snapshots"] = {}
    if "radar_event_tracker_v2" not in st.session_state:
        st.session_state["radar_event_tracker_v2"] = {}

    def _get_true_squeeze_time(fyers_client, fyers_sym, direction, trapped_strikes, fallback_time):
        try:
            today_iso = pd.Timestamp.now(tz=IST).strftime("%Y-%m-%d")
            h_res = fyers_client.history(data={
                "symbol": fyers_sym,
                "resolution": "5",
                "date_format": "1",
                "range_from": today_iso,
                "range_to": today_iso,
                "cont_flag": "1",
            })
            candles = h_res.get("candles", [])
            if candles and trapped_strikes:
                hdf = pd.DataFrame(candles, columns=["ts", "o", "h", "l", "c", "v"])
                hdf["dt"] = pd.to_datetime(hdf["ts"], unit="s", utc=True).dt.tz_convert(IST)
                hdf["prev_c"] = hdf["c"].shift(1)

                if direction == "CALL":
                    lvl = min(trapped_strikes)
                    # 1. Look for an actual upward cross from below/at strike to above strike
                    cross = hdf[(hdf["prev_c"] <= lvl) & (hdf["c"] > lvl)]
                    if not cross.empty:
                        return cross.iloc[-1]["dt"].strftime("%I:%M %p IST")
                    # 2. If spot stayed above strike all day, find the reversal candle after the morning low
                    low_idx = hdf["l"].idxmin()
                    post_low = hdf.loc[low_idx:]
                    if len(post_low) > 1:
                        rev = post_low[post_low["c"] > post_low["o"]]
                        if not rev.empty:
                            return rev.iloc[0]["dt"].strftime("%I:%M %p IST")
                elif direction == "PUT":
                    lvl = max(trapped_strikes)
                    # 1. Look for an actual downward cross from above/at strike to below strike
                    cross = hdf[(hdf["prev_c"] >= lvl) & (hdf["c"] < lvl)]
                    if not cross.empty:
                        return cross.iloc[-1]["dt"].strftime("%I:%M %p IST")
                    # 2. If spot stayed below strike all day, find the reversal candle after the morning high
                    high_idx = hdf["h"].idxmax()
                    post_high = hdf.loc[high_idx:]
                    if len(post_high) > 1:
                        rev = post_high[post_high["c"] < post_high["o"]]
                        if not rev.empty:
                            return rev.iloc[0]["dt"].strftime("%I:%M %p IST")
        except Exception:
            pass
        return fallback_time

    slots = ["Live Now", "09:30 AM", "10:30 AM", "11:00 AM", "11:30 AM", "01:30 PM", "02:30 PM"]
    c_slot, c_btn, c_view = st.columns(3)
    with c_slot:
        chosen_slot = st.selectbox("Select Time Slot to Capture / View", slots)
    with c_btn:
        st.write("")
        scan_clicked = st.button("📡 Scan & Save Selected Slot", use_container_width=True)
    with c_view:
        saved_keys = list(st.session_state["radar_snapshots"].keys())
        view_slot = st.selectbox("Compare Saved Time Slot", saved_keys if saved_keys else ["No snapshots saved yet"])

    if scan_clicked:
        fyers = fyersModel.FyersModel(client_id=client_id.strip(), token=token.strip(), is_async=False)
        rows = []
        squeeze_count = 0
        now_ist = datetime.datetime.now(IST)
        today_str = now_ist.strftime("%Y-%m-%d")
        now_time_str = now_ist.strftime("%I:%M %p IST")

        with st.spinner(f"Scanning all 7 indices & checking intraday breakout times for {chosen_slot}..."):
            for name, cfg in index_config.items():
                try:
                    q_res = fyers.quotes(data={"symbols": cfg["fyers"]})
                    spot = next(iter(q_res["d"]))["v"]["lp"] if q_res.get("s") == "ok" and q_res.get("d") else None
                    oc_res = fyers.optionchain(data={"symbol": cfg["fyers"], "strikecount": 10, "timestamp": ""})
                    chain = oc_res.get("data", {}).get("optionsChain", []) if oc_res.get("s") == "ok" else []
                    if not spot or not chain:
                        continue

                    df = pd.DataFrame(chain)
                    df = df[df["option_type"].isin(["CE", "PE"])].copy()
                    df["prev_oi"] = df["oi"] - df["oich"]
                    df["lots_chg"] = (df["oich"] / cfg["lot"]).round(0)

                    ce = df[df["option_type"] == "CE"].set_index("strike_price")
                    pe = df[df["option_type"] == "PE"].set_index("strike_price")

                    pcr = round(pe["oi"].sum() / ce["oi"].sum(), 2) if ce["oi"].sum() > 0 else 0
                    pe_lots, ce_lots = int(pe["lots_chg"].sum()), int(ce["lots_chg"].sum())

                    if pe_lots > ce_lots * 1.25:
                        bias = f"🟢 Bullish ({pe_lots - ce_lots:+,} net lots)"
                    elif ce_lots > pe_lots * 1.25:
                        bias = f"🔴 Bearish ({ce_lots - pe_lots:+,} net lots)"
                    else:
                        bias = "🟡 Neutral / Straddle"

                    trap_ce = ce[(ce["prev_oi"] > ce["prev_oi"].median()) & (ce.index < spot) & (ce["oich"] < 0)]
                    trap_pe = pe[(pe["prev_oi"] > pe["prev_oi"].median()) & (pe.index > spot) & (pe["oich"] < 0)]

                    atm = round(spot / cfg["step"]) * cfg["step"]
                    ev_key = f"{today_str}_{name}"
                    prev_ev = st.session_state["radar_event_tracker_v2"].get(ev_key, {"dir": "NONE", "count": 0})

                    if not trap_ce.empty:
                        trapped_list = [float(s) for s in trap_ce.index.tolist()]
                        sig = f"🚀 CALL SQUEEZE ({[int(s) for s in trapped_list[:2]]})"
                        strike = f"{int(atm - cfg['step'])} CE"
                        squeeze_count += 1
                        cnt = (prev_ev["count"] + 1) if prev_ev["dir"] == "CALL" else 1
                        f_time = _get_true_squeeze_time(fyers, cfg["fyers"], "CALL", trapped_list, now_time_str)
                        st.session_state["radar_event_tracker_v2"][ev_key] = {"dir": "CALL", "count": cnt}
                        occurrence_txt = f"🕒 {f_time} (Hit #{cnt})"
                    elif not trap_pe.empty and pcr < 0.85:
                        trapped_list = [float(s) for s in trap_pe.index.tolist()]
                        sig = f"🔻 PUT SQUEEZE ({[int(s) for s in trapped_list[:2]]})"
                        strike = f"{int(atm + cfg['step'])} PE"
                        squeeze_count += 1
                        cnt = (prev_ev["count"] + 1) if prev_ev["dir"] == "PUT" else 1
                        f_time = _get_true_squeeze_time(fyers, cfg["fyers"], "PUT", trapped_list, now_time_str)
                        st.session_state["radar_event_tracker_v2"][ev_key] = {"dir": "PUT", "count": cnt}
                        occurrence_txt = f"🕒 {f_time} (Hit #{cnt})"
                    else:
                        sig, strike, occurrence_txt = "⚖️ Range-Bound", "—", "—"
                        st.session_state["radar_event_tracker_v2"][ev_key] = {"dir": "NONE", "count": 0}

                    rows.append({
                        "Time Slot": chosen_slot,
                        "Index": name,
                        "Live Spot": spot,
                        "PCR": pcr,
                        "Institutional Footprint": bias,
                        "Squeeze Signal": sig,
                        "Best Strike": strike,
                        "Event Occurrence": occurrence_txt,
                    })
                except Exception:
                    pass

        if rows:
            st.session_state["radar_snapshots"][chosen_slot] = (pd.DataFrame(rows), squeeze_count)
            view_slot = chosen_slot

    if view_slot in st.session_state["radar_snapshots"]:
        snap_df, sq_cnt = st.session_state["radar_snapshots"][view_slot]
        if sq_cnt >= 3:
            st.success(f"🔥 SYNCHRONIZED MARKET BREAKOUT ({view_slot}): {sq_cnt} of {len(snap_df)} indices in active squeeze!")
        st.dataframe(snap_df, use_container_width=True)

        all_snaps = pd.concat([next(iter(v)) for v in st.session_state["radar_snapshots"].values()], ignore_index=True)
        st.download_button(
            "📥 Export All Saved Time-Slot Snapshots (CSV)",
            data=all_snaps.to_csv(index=False).encode("utf-8"),
            file_name=f"multi_index_snapshots_{datetime.date.today()}.csv",
            mime="text/csv",
        )

def render_eod_vs_live_blocks(master, ce_live, pe_live, live_price, lot_size, skip_expired, idx="INDEX"):
    if master is None:
        return

    avail_dates = sorted(master["TradDt"].unique(), reverse=True)
    st.divider()

    run_mode = st.radio(
        "Select Engine Mode:",
        [
            "⚡ Live Market Mode",
            "⏪ Historical EOD Backtest (Any Past Date • Auto-Expiry)",
            "🕒 Intraday Replay (09:15 AM – 03:40 PM Saved Snapshots)",
        ],
        horizontal=True,
        key=f"blocks_run_mode_{idx}",
    )

    if run_mode.startswith("⚡"):
        if ce_live.empty:
            st.info("Connect **Fyers Live** in sidebar or switch to **Historical EOD Backtest** above.")
            return
        latest_dt = avail_dates[0]
        active_exps = get_active_expiries(master, latest_dt, skip_expired, is_backtest=False)
        if not active_exps:
            return
        near_exp = active_exps[0]
        eod = master[(master["TradDt"] == latest_dt) & (master["XpryDt"] == near_exp)].copy()
        header_txt = f"{latest_dt.strftime('%d %b')} EOD → Live Market (Exp: {near_exp.strftime('%d %b')})"

    elif run_mode.startswith("⏪"):
        if len(avail_dates) < 2:
            st.warning("Upload at least **2 days of Bhavcopy files** to run Historical EOD Backtest.")
            return
        bt_dt = st.selectbox(
            "Select Backtest EOD Signal Date (Expiry Adjusts Automatically):",
            avail_dates[1:],
            format_func=lambda d: d.strftime("%d %b %Y"),
            key=f"blocks_bt_dt_{idx}",
        )
        next_dates = sorted([d for d in avail_dates if d > bt_dt])
        eval_dt = next_dates[0]

        active_exps = get_active_expiries(master, bt_dt, skip_expired, is_backtest=True)
        if not active_exps:
            return
        near_exp = active_exps[0]

        eod = master[(master["TradDt"] == bt_dt) & (master["XpryDt"] == near_exp)].copy()
        nxt = master[(master["TradDt"] == eval_dt) & (master["XpryDt"] == near_exp)].copy()
        if eod.empty or nxt.empty:
            st.warning(f"No matching next-day Bhavcopy data found for expiry {near_exp.strftime('%d %b')}.")
            return

        nxt_ce = nxt[nxt["OptnTp"] == "CE"].set_index("StrkPric")
        nxt_pe = nxt[nxt["OptnTp"] == "PE"].set_index("StrkPric")
        ce_live = pd.DataFrame({"ltp": nxt_ce["ClsPric"], "oich": nxt_ce["ChngInOpnIntrst"], "oi": nxt_ce["OpnIntrst"]})
        pe_live = pd.DataFrame({"ltp": nxt_pe["ClsPric"], "oich": nxt_pe["ChngInOpnIntrst"], "oi": nxt_pe["OpnIntrst"]})

        prev_eod_spot = (
            float(eod["UndrlygPric"].dropna().iloc[0])
            if ("UndrlygPric" in eod.columns and not eod["UndrlygPric"].dropna().empty)
            else float(eod["StrkPric"].median())
        )
        default_spot = (
            float(nxt["UndrlygPric"].dropna().iloc[0])
            if ("UndrlygPric" in nxt.columns and not nxt["UndrlygPric"].dropna().empty)
            else float(nxt["StrkPric"].median())
        )

        st.markdown(f"**🎯 Opening Gap Scenario Simulator (Baseline {bt_dt.strftime('%d %b')} Close: `{prev_eod_spot}`)**")
        gap_step = 50.0 if idx in ["NIFTY", "FINNIFTY"] else (25.0 if idx == "MIDCPNIFTY" else 100.0)
        gap_mode = st.radio(
            "Select Opening Gap Scenario:",
            [
                "📊 Actual Next-Day Close",
                f"🚀 Moderate Gap-Up (+{int(gap_step * 2)} pts)",
                f"🔥 Big Gap-Up (+{int(gap_step * 4)} pts)",
                f"🔻 Moderate Gap-Down (-{int(gap_step * 2)} pts)",
                f"💥 Big Gap-Down (-{int(gap_step * 4)} pts)",
                "✏️ Custom Gap (pts)",
            ],
            horizontal=True,
            key=f"bt_gap_mode_{idx}",
        )

        if gap_mode.startswith("📊"):
            live_price = default_spot
        elif gap_mode.startswith("🚀"):
            live_price = round(prev_eod_spot + (gap_step * 2), 2)
        elif gap_mode.startswith("🔥"):
            live_price = round(prev_eod_spot + (gap_step * 4), 2)
        elif gap_mode.startswith("🔻"):
            live_price = round(prev_eod_spot - (gap_step * 2), 2)
        elif gap_mode.startswith("💥"):
            live_price = round(prev_eod_spot - (gap_step * 4), 2)
        else:
            custom_gap = st.number_input(
                "Enter Custom Opening Gap in Points (+ for Gap-Up, - for Gap-Down):",
                value=0.0,
                step=gap_step,
                key=f"bt_custom_gap_pts_{idx}",
            )
            live_price = round(prev_eod_spot + custom_gap, 2)

        gap_diff = round(live_price - prev_eod_spot, 2)
        gap_pct = round((gap_diff / prev_eod_spot) * 100, 2) if prev_eod_spot > 0 else 0.0

        eod_surge_tmp = compute_eod_surge_df(eod)
        active_eod_walls = eod_surge_tmp[(eod_surge_tmp["Surge_x"] >= 3.0) & (eod_surge_tmp["ClsPric"] >= 10.0)]
        trapped_ce_gap = sorted(active_eod_walls[(active_eod_walls["OptnTp"] == "CE") & (active_eod_walls["StrkPric"] < live_price)]["StrkPric"].astype(int).tolist())
        trapped_pe_gap = sorted(active_eod_walls[(active_eod_walls["OptnTp"] == "PE") & (active_eod_walls["StrkPric"] > live_price)]["StrkPric"].astype(int).tolist(), reverse=True)

        if gap_pct >= 0.25 and trapped_ce_gap:
            st.success(
                f"🚀 **GAP-UP SQUEEZE SCENARIO ({gap_diff:+.1f} pts / {gap_pct:+.2f}% → Spot: {live_price})**\n\n"
                f"• **Walls Trapped at Open:** `{trapped_ce_gap}` CE writers start underwater immediately.\n"
                f"• **Backtest Check:** Verify below if those strikes show negative `Live Lots Chg` (short-covering follow-through) vs. positive `Live Lots Chg` (gap-fill fade)."
            )
        elif gap_pct <= -0.25 and trapped_pe_gap:
            st.error(
                f"🔻 **GAP-DOWN TRAP SCENARIO ({gap_diff:+.1f} pts / {gap_pct:+.2f}% → Spot: {live_price})**\n\n"
                f"• **Walls Trapped at Open:** `{trapped_pe_gap}` PE writers start underwater immediately.\n"
                f"• **Backtest Check:** Verify below if those strikes show negative `Live Lots Chg` (panic liquidation) vs. positive `Live Lots Chg` (dip-buying recovery)."
            )
        else:
            st.info(
                f"⚖️ **FLAT / CONTAINED SCENARIO ({gap_diff:+.1f} pts / {gap_pct:+.2f}% → Spot: {live_price})**\n\n"
                f"• Price stays within ±0.25% of baseline close — favors **Iron Condor / Range-Bound** strategies unless a wall breaks intraday."
            )
        header_txt = f"BACKTEST: {bt_dt.strftime('%d %b')} EOD → {eval_dt.strftime('%d %b')} ({gap_mode.split(' ', 1)[1]} | Spot: {live_price})"

        with st.expander(f"📊 Multi-Day EOD Wall Breakout & Gap Win-Rate Summary ({idx} — All Uploaded Dates)", expanded=True):
            chron_dates = sorted(avail_dates)
            summary_records = []

            for i in range(len(chron_dates) - 1):
                d1 = chron_dates[i]
                d2 = chron_dates[i + 1]
                exps_d1 = get_active_expiries(master, d1, skip_expired, is_backtest=True)
                if not exps_d1:
                    continue
                exp_target = exps_d1[0]

                df1 = master[(master["TradDt"] == d1) & (master["XpryDt"] == exp_target)].copy()
                df2 = master[(master["TradDt"] == d2) & (master["XpryDt"] == exp_target)].copy()
                if df1.empty or df2.empty:
                    continue

                s1_vals = df1["UndrlygPric"].dropna() if "UndrlygPric" in df1.columns else pd.Series(dtype=float)
                s2_vals = df2["UndrlygPric"].dropna() if "UndrlygPric" in df2.columns else pd.Series(dtype=float)
                if s1_vals.empty or s2_vals.empty:
                    continue

                spot_d1 = float(s1_vals.iloc[0])
                spot_d2 = float(s2_vals.iloc[0])
                move_pts = round(spot_d2 - spot_d1, 2)
                move_pct = round((move_pts / spot_d1) * 100, 2) if spot_d1 > 0 else 0.0

                df1_s = compute_eod_surge_df(df1)
                walls_d1 = df1_s[(df1_s["Surge_x"] >= 3.0) & (df1_s["ClsPric"] >= 10.0) & (df1_s["ChngInOpnIntrst"] > 0)]

                ce_w = walls_d1[(walls_d1["OptnTp"] == "CE") & (walls_d1["StrkPric"] >= spot_d1)].sort_values("StrkPric")
                pe_w = walls_d1[(walls_d1["OptnTp"] == "PE") & (walls_d1["StrkPric"] <= spot_d1)].sort_values("StrkPric", ascending=False)

                near_ce = float(ce_w["StrkPric"].iloc[0]) if not ce_w.empty else None
                near_pe = float(pe_w["StrkPric"].iloc[0]) if not pe_w.empty else None

                ce_d2_chg = int(df2[(df2["OptnTp"] == "CE") & (df2["StrkPric"] == near_ce)]["ChngInOpnIntrst"].sum()) if near_ce else 0
                pe_d2_chg = int(df2[(df2["OptnTp"] == "PE") & (df2["StrkPric"] == near_pe)]["ChngInOpnIntrst"].sum()) if near_pe else 0

                if move_pct >= 0.25:
                    direction = "🚀 Bullish Move"
                    wall_broke = (near_ce is not None) and (spot_d2 > near_ce) and (ce_d2_chg < 0)
                    outcome = "✅ Follow-Through (CE Wall Unwound)" if wall_broke else ("🟡 Contained Below CE Wall" if (near_ce and spot_d2 <= near_ce) else "⚠️ Broke CE Without Unwind")
                elif move_pct <= -0.25:
                    direction = "🔻 Bearish Move"
                    wall_broke = (near_pe is not None) and (spot_d2 < near_pe) and (pe_d2_chg < 0)
                    outcome = "✅ Follow-Through (PE Wall Unwound)" if wall_broke else ("🟡 Contained Above PE Wall" if (near_pe and spot_d2 >= near_pe) else "⚠️ Broke PE Without Unwind")
                else:
                    direction = "⚖️ Sideways / Range"
                    stayed_in = (near_pe is None or spot_d2 >= near_pe) and (near_ce is None or spot_d2 <= near_ce)
                    outcome = "✅ Iron Condor Win (Walls Held)" if stayed_in else "⚠️ Wall Breached on Flat Close"

                summary_records.append({
                    "EOD Signal Date": d1.strftime("%d %b %Y"),
                    "Outcome Date": d2.strftime("%d %b %Y"),
                    "Expiry": exp_target.strftime("%d %b"),
                    "Prev Close": spot_d1,
                    "Next Close": spot_d2,
                    "Net Move": f"{move_pts:+.1f} ({move_pct:+.2f}%)",
                    "Direction": direction,
                    "Nearest Walls (PE / CE)": f"{int(near_pe) if near_pe else '—'} / {int(near_ce) if near_ce else '—'}",
                    "Scanner Verdict": outcome,
                })

            if summary_records:
                sum_df = pd.DataFrame(summary_records)
                bull_days = sum_df[sum_df["Direction"].str.startswith("🚀")]
                bear_days = sum_df[sum_df["Direction"].str.startswith("🔻")]
                flat_days = sum_df[sum_df["Direction"].str.startswith("⚖️")]

                bull_wins = int(bull_days["Scanner Verdict"].str.startswith("✅").sum())
                bear_wins = int(bear_days["Scanner Verdict"].str.startswith("✅").sum())
                flat_wins = int(flat_days["Scanner Verdict"].str.startswith("✅").sum())

                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Total Backtest Pairs", len(sum_df))
                m2.metric(
                    "Bullish Follow-Through",
                    f"{round((bull_wins / len(bull_days)) * 100)}%" if len(bull_days) else "N/A",
                    f"{bull_wins}/{len(bull_days)} days",
                )
                m3.metric(
                    "Bearish Follow-Through",
                    f"{round((bear_wins / len(bear_days)) * 100)}%" if len(bear_days) else "N/A",
                    f"{bear_wins}/{len(bear_days)} days",
                )
                m4.metric(
                    "Range / Iron Condor Win",
                    f"{round((flat_wins / len(flat_days)) * 100)}%" if len(flat_days) else "N/A",
                    f"{flat_wins}/{len(flat_days)} days",
                )

                st.dataframe(sum_df.iloc[::-1], hide_index=True, use_container_width=True)
            else:
                st.info("Need at least 2 consecutive trading days with valid Underlying Prices in Bhavcopy to compute win-rate statistics.")

    else:
        timeline = st.session_state.setdefault("intraday_timeline", {})

        up_snap = st.file_uploader(
            "📂 Restore Saved Intraday Replay CSV (Optional):",
            type=["csv"],
            key=f"up_intraday_csv_{idx}",
        )
        if up_snap is not None:
            try:
                sdf = pd.read_csv(up_snap)
                for (d_key, t_lbl), grp in sdf.groupby(["day_key", "time_slot"]):
                    timeline.setdefault(d_key, {})[t_lbl] = {
                        "spot": float(grp["spot"].iloc[0]),
                        "ce": grp[grp["opt"] == "CE"].set_index("strike")[["ltp", "oich", "oi"]],
                        "pe": grp[grp["opt"] == "PE"].set_index("strike")[["ltp", "oich", "oi"]],
                    }
            except Exception as e:
                st.warning(f"Could not restore snapshot CSV: {e}")

        all_rows = []
        for d_key, slots_dict in timeline.items():
            for t_lbl, snap_obj in slots_dict.items():
                for opt_tp, tbl_df in [("CE", snap_obj["ce"]), ("PE", snap_obj["pe"])]:
                    for strk_val, row_vals in tbl_df.iterrows():
                        all_rows.append({
                            "day_key": d_key,
                            "time_slot": t_lbl,
                            "spot": snap_obj["spot"],
                            "opt": opt_tp,
                            "strike": strk_val,
                            "ltp": row_vals.get("ltp", 0.0),
                            "oich": row_vals.get("oich", 0),
                            "oi": row_vals.get("oi", 0),
                        })
        if all_rows:
            st.download_button(
                "💾 Download Recorded 09:15–03:40 Snapshots (CSV Backup)",
                data=pd.DataFrame(all_rows).to_csv(index=False).encode("utf-8"),
                file_name=f"intraday_replay_{idx}_{datetime.date.today()}.csv",
                mime="text/csv",
                key=f"dl_intraday_csv_{idx}",
            )

        idx_keys = sorted([k for k in timeline.keys() if k.startswith(f"{idx}_")], reverse=True)
        if not idx_keys:
            st.info("No intraday snapshots recorded yet. Keep Fyers Live connected between **09:15 AM and 03:40 PM IST** or upload a saved CSV above.")
            return
        sel_day = st.selectbox("Select Recorded Trading Day:", idx_keys, key=f"replay_day_{idx}")
        slots = list(timeline[sel_day].keys())
        if not slots:
            st.info(f"No snapshots recorded yet inside **{sel_day}** (recording runs automatically between **09:15 AM and 03:40 PM IST**).")
            return
        sel_time = slots[0] if len(slots) == 1 else st.select_slider(
            "Select Intraday Time (09:15 AM – 03:40 PM IST):", options=slots, value=slots[-1], key=f"replay_time_{idx}"
        )

        snap = timeline[sel_day][sel_time]
        ce_live, pe_live, live_price = snap["ce"], snap["pe"], snap["spot"]
        latest_dt = avail_dates[0]
        active_exps = get_active_expiries(master, latest_dt, skip_expired, is_backtest=False)
        if not active_exps:
            return
        near_exp = active_exps[0]
        eod = master[(master["TradDt"] == latest_dt) & (master["XpryDt"] == near_exp)].copy()
        header_txt = f"INTRADAY REPLAY ({sel_day} @ {sel_time} | Spot: {live_price} | Exp: {near_exp.strftime('%d %b')})"

    if eod.empty:
        return

    st.subheader(f"🧱 EOD Institutional Blocks vs. Market ({header_txt})")
    eod = compute_eod_surge_df(eod)
    blocks = eod[(eod["Surge_x"] >= 3.0) & (eod["ChngInOpnIntrst"] > 0)].sort_values(by="Surge_x", ascending=False)
    if blocks.empty:
        return

    # Reordered 3-Column Filter Header (prevents NameError and keeps all block controls together)
    fc1, fc2, fc3 = st.columns(3)
    with fc1:
        min_cls = st.number_input(
            "Min EOD Closing Price (₹):", min_value=0.0, value=10.0, step=1.0, key=f"blocks_min_cls_{idx}"
        )
    with fc2:
        max_dist = st.number_input(
            "Max Distance from Spot (pts):", min_value=100, value=600, step=50, key=f"blocks_max_dist_{idx}"
        )
    with fc3:
        min_unwind_lots = st.number_input(
            "Min Trapped Unwind for Buy Alert (Lots):",
            min_value=100,
            value=1000,
            step=250,
            key=f"min_unwind_buy_{idx}",
        )

    blocks = blocks[(blocks["ClsPric"] >= min_cls) & ((blocks["StrkPric"] - live_price).abs() <= max_dist)].copy()

    trapped_rows = []
    ceiling_rows = []
    cheat_sheet_rows = []

    for _, r in blocks.iterrows():
        strike = float(r["StrkPric"])
        opt = str(r["OptnTp"]).strip()
        surge = r["Surge_x"]
        eod_cls = round(float(r["ClsPric"]), 2)
        live_tbl = ce_live if opt == "CE" else pe_live

        if strike in live_tbl.index:
            live_lots = int(round(live_tbl.loc[strike, "oich"] / lot_size))
            live_ltp = round(float(live_tbl.loc[strike, "ltp"]), 2) if "ltp" in live_tbl.columns else eod_cls
        else:
            live_lots = 0
            live_ltp = eod_cls

        ltp_diff = round(live_ltp - eod_cls, 2)
        ltp_cmp = "LTP > EOD Cls" if live_ltp > eod_cls else ("LTP < EOD Cls" if live_ltp < eod_cls else "LTP == EOD Cls")
        lots_sign = "Positive (+)" if live_lots > 0 else ("Negative (-)" if live_lots < 0 else "Flat (0)")
        is_crossed = (opt == "CE" and strike < live_price) or (opt == "PE" and strike > live_price)
        squeeze_score = round(ltp_diff * (-live_lots / 1000.0), 1) if is_crossed else 0.0

        if opt == "CE" and strike < live_price:
            status = (
                "🏃 TRAPPED & UNWINDING (Fuel)"
                if (live_lots < 0 or live_ltp > eod_cls)
                else "⚠️ Breached (Writers Holding / Decay)"
            )
            trapped_rows.append({
                "Strike": f"{int(strike)} CE",
                "EOD Cls": f"₹{eod_cls}",
                "Live LTP": f"₹{live_ltp} ({ltp_diff:+.2f})",
                "EOD Surge": f"{surge}x",
                "Live Lots Chg": f"{live_lots:+,}",
                "Squeeze Score": squeeze_score,
                "Status": status,
            })
        elif opt == "CE" and strike >= live_price:
            if live_lots >= 2500:
                status = "🛡️ DEFENDING CEILING (Book Profit)"
            elif live_lots <= -2500:
                status = "🚀 BREAKING OUT (Unwinding)"
            else:
                status = "⚪ STATIC (No Live Lots)"
            ceiling_rows.append({
                "Strike": f"{int(strike)} CE",
                "EOD Cls": f"₹{eod_cls}",
                "Live LTP": f"₹{live_ltp} ({ltp_diff:+.2f})",
                "EOD Surge": f"{surge}x",
                "Live Lots Chg": f"{live_lots:+,}",
                "Status": status,
            })
        elif opt == "PE" and strike > live_price:
            status = (
                "🏃 TRAPPED & UNWINDING (Drop Fuel)"
                if (live_lots < 0 or live_ltp > eod_cls)
                else "⚠️ Breached (Writers Holding / Decay)"
            )
            trapped_rows.append({
                "Strike": f"{int(strike)} PE",
                "EOD Cls": f"₹{eod_cls}",
                "Live LTP": f"₹{live_ltp} ({ltp_diff:+.2f})",
                "EOD Surge": f"{surge}x",
                "Live Lots Chg": f"{live_lots:+,}",
                "Squeeze Score": squeeze_score,
                "Status": status,
            })
        elif opt == "PE" and strike <= live_price:
            if live_lots >= 2500:
                status = "🛡️ DEFENDING FLOOR (Buy Support)"
            elif live_lots <= -2500:
                status = "🔻 BREAKING DOWN (Unwinding)"
            else:
                status = "⚪ STATIC (No Live Lots)"
            ceiling_rows.append({
                "Strike": f"{int(strike)} PE",
                "EOD Cls": f"₹{eod_cls}",
                "Live LTP": f"₹{live_ltp} ({ltp_diff:+.2f})",
                "EOD Surge": f"{surge}x",
                "Live Lots Chg": f"{live_lots:+,}",
                "Status": status,
            })

        if not is_crossed and opt == "CE":
            panel = "Right Panel (Defending Ceiling)"
            if live_lots > 0 and live_ltp <= eod_cls:
                meaning = "Wall Holding: Call writers are adding shorts and winning."
                action = f"Sell Call Spread ({int(strike)} CE) or sell rallies near strike."
            elif live_lots < 0 and live_ltp > eod_cls:
                meaning = "Ceiling Retreating: Call writers unwinding before spot arrives."
                action = f"Exit Put trades; prepare Bull Call Spread above {int(strike)}."
            else:
                meaning = "Ceiling Contested: Mixed OI/premium reaction."
                action = f"Watch {int(strike)} CE for +2,500 lots defense."
        elif not is_crossed and opt == "PE":
            panel = "Right Panel (Defending Floor)"
            if live_lots > 0 and live_ltp <= eod_cls:
                meaning = "Floor Holding: Put writers are adding shorts and winning."
                action = f"Sell Put Spread ({int(strike)} PE) or buy dips near strike."
            elif live_lots < 0 and live_ltp > eod_cls:
                meaning = "Floor Weakening: Put writers unwinding before spot arrives."
                action = f"Exit Call trades; prepare Bear Put Spread below {int(strike)}."
            else:
                meaning = "Floor Contested: Mixed OI/premium reaction."
                action = f"Watch {int(strike)} PE for +2,500 lots defense."
        else:
            panel = "Left Panel (Breached)"
            if live_lots >= 0 and live_ltp > eod_cls:
                meaning = "Trap Deepening: Sellers are averaging down on losers."
                action = "Wait. Volatility is building; do not fade the move."
            elif live_lots < 0 and live_ltp > eod_cls:
                meaning = "Squeeze Active: Trapped writers are panic-covering."
                action = f"Buy {'CE' if opt == 'CE' else 'PE'} immediately in breakout direction."
            else:
                meaning = "Breached but Premium Decaying: Spot stalling near strike."
                action = "Hold spread; watch for fresh unwinding."

        cheat_sheet_rows.append({
            "Strike": f"{int(strike)} {opt}",
            "Dashboard Panel": panel,
            "Live Lots Chg": f"{live_lots:+,} ({lots_sign})",
            "Live LTP vs. EOD Cls": f"₹{live_ltp} vs ₹{eod_cls} ({ltp_cmp})",
            "Live Calculation Meaning": meaning,
            "Actionable Live Trade": action,
        })

    sorted_ceiling_rows = sorted(
        ceiling_rows,
        key=lambda x: float(x["Strike"].split()[0]),
        reverse=True,
    )
    if sorted_ceiling_rows:
        spot_marker_top = {
            "Strike": f"📍 {round(live_price, 2)} SPOT",
            "EOD Cls": "—",
            "Live LTP": "—",
            "EOD Surge": "—",
            "Live Lots Chg": "—",
            "Status": "⚡ CURRENT MARKET LEVEL",
        }
        ce_part_top = [r for r in sorted_ceiling_rows if r["Strike"].endswith("CE")]
        pe_part_top = [r for r in sorted_ceiling_rows if r["Strike"].endswith("PE")]
        ladder_ceiling_rows = ce_part_top + [spot_marker_top] + pe_part_top
    else:
        ladder_ceiling_rows = []

    # ==============================================================================
    # 🎯 HIGH-PROBABILITY CE / PE / SIDEWAYS ALIGNMENT ENGINE (LINE-BY-LINE)
    # ==============================================================================
    step_pts = 50.0 if idx in ["NIFTY", "FINNIFTY"] else (25.0 if idx == "MIDCPNIFTY" else 100.0)
    runway_pts = int(step_pts * 3)  # Checks 3 strikes (e.g., 150 pts in NIFTY) for clear runway

    def _extract_lots(row_dict):
        return int(str(row_dict["Live Lots Chg"]).split(" ")[0].replace(",", "").replace("+", ""))

    def _extract_ltp_diff(row_dict):
        s = str(row_dict["Live LTP"])
        if "(" in s and ")" in s:
            return float(s.split("(")[1].split(")")[0].replace("+", ""))
        return 0.0

    def _extract_strike(row_dict):
        return float(str(row_dict["Strike"]).split(" ")[0])

    # 1. Left Table Conditions (Trapped EOD Blocks)
    ce_trapped_unwinding = [
        r for r in trapped_rows
        if r["Strike"].endswith("CE")
        and _extract_lots(r) <= -min_unwind_lots
        and _extract_ltp_diff(r) > 0
    ]
    pe_trapped_unwinding = [
        r for r in trapped_rows
        if r["Strike"].endswith("PE")
        and _extract_lots(r) <= -min_unwind_lots
        and _extract_ltp_diff(r) > 0
    ]

    # 2. Right Table Conditions (Active Walls Defending & Runway Blockers)
    pe_defending_floors = [
        r for r in ceiling_rows
        if r["Strike"].endswith("PE")
        and _extract_lots(r) >= 2500
        and _extract_ltp_diff(r) < 0
    ]
    ce_defending_ceilings = [
        r for r in ceiling_rows
        if r["Strike"].endswith("CE")
        and _extract_lots(r) >= 2500
        and _extract_ltp_diff(r) < 0
    ]
    overhead_ce_blockers = [
        r for r in ceiling_rows
        if r["Strike"].endswith("CE")
        and _extract_lots(r) >= 2500
        and live_price < _extract_strike(r) <= (live_price + runway_pts)
    ]
    lower_pe_blockers = [
        r for r in ceiling_rows
        if r["Strike"].endswith("PE")
        and _extract_lots(r) >= 2500
        and (live_price - runway_pts) <= _extract_strike(r) < live_price
    ]


    # 3. Evaluate All 3 Regimes (CE Buy, PE Buy, Sideways/Decay)
    ce_cond_1 = len(ce_trapped_unwinding) > 0
    ce_cond_2 = len(pe_defending_floors) > 0
    ce_cond_3 = len(overhead_ce_blockers) == 0
    high_prob_ce = ce_cond_1 and ce_cond_2 and ce_cond_3

    pe_cond_1 = len(pe_trapped_unwinding) > 0
    pe_cond_2 = len(ce_defending_ceilings) > 0
    pe_cond_3 = len(lower_pe_blockers) == 0
    high_prob_pe = pe_cond_1 and pe_cond_2 and pe_cond_3

    sw_cond_1 = (not ce_cond_1) and (not pe_cond_1)
    sw_cond_2 = (len(ce_defending_ceilings) > 0) and (len(pe_defending_floors) > 0)
    sw_cond_3 = any("Writers Holding / Decay" in r["Status"] for r in trapped_rows)
    sideways_active = sw_cond_1 and (sw_cond_2 or sw_cond_3)

    # 4. Render Primary Alert Banner
    if high_prob_ce:
        trig_s = ", ".join([r["Strike"] for r in ce_trapped_unwinding])
        floor_s = ", ".join([r["Strike"] for r in pe_defending_floors])
        st.success(
            f"### ✅ HIGH-PROB CE BUY ({idx}) — All 3 Table Conditions Aligned!\n"
            f"• **Trigger:** `{trig_s}` unwinding with expanding LTP | **Floor Backing:** `{floor_s}` | **Runway:** Clear for `{runway_pts}` pts above `{live_price}`."
        )
    elif high_prob_pe:
        trig_s = ", ".join([r["Strike"] for r in pe_trapped_unwinding])
        ceil_s = ", ".join([r["Strike"] for r in ce_defending_ceilings])
        st.error(
            f"### ✅ HIGH-PROB PE BUY ({idx}) — All 3 Table Conditions Aligned!\n"
            f"• **Trigger:** `{trig_s}` unwinding with expanding LTP | **Ceiling Backing:** `{ceil_s}` | **Runway:** Clear for `{runway_pts}` pts below `{live_price}`."
        )
    elif sideways_active:
        ceil_s = ", ".join([r["Strike"] for r in ce_defending_ceilings[:2]]) or "Overhead CE"
        floor_s = ", ".join([r["Strike"] for r in pe_defending_floors[:2]]) or "Lower PE"
        st.warning(
            f"### ⚖️ SIDEWAYS / THETA DECAY REGIME ({idx}) — Avoid Naked Option Buying\n"
            f"• **Behavior:** Breached strikes are decaying (`Writers Holding`) while walls hold (`{floor_s}` ↔ `{ceil_s}`). Favors **Iron Condor / Credit Spreads**."
        )
    else:
        st.info(
            f"### ⏳ TRANSITION / MIXED REGIME ({idx}) — Partial Alignment Only\n"
            f"• **Action:** Wait for 3/3 line-item alignment below before entering a directional CE or PE buy."
        )

    # 5. Line-by-Line Diagnostic Breakdown for Each Direction (CE / PE / Sideways)
    with st.expander("🔍 Line-by-Line Condition Checklist (CE Buy vs. PE Buy vs. Sideways)", expanded=True):
        chk_c1, chk_c2, chk_c3 = st.columns(3)

        with chk_c1:
            st.markdown(f"**🚀 CALL (CE) BUY [{sum([ce_cond_1, ce_cond_2, ce_cond_3])}/3]**")
            st.markdown(
                f"• {'✅' if ce_cond_1 else '❌'} **Left Table (Squeeze Fuel):** "
                + (f"`{ce_trapped_unwinding[0]['Strike']}` unwinding + LTP rising" if ce_cond_1 else "No breached CE unwinding with rising LTP")
            )
            st.markdown(
                f"• {'✅' if ce_cond_2 else '❌'} **Right Table (PE Floor):** "
                + (f"`{pe_defending_floors[0]['Strike']}` defending (+2,500L)" if ce_cond_2 else "No active PE floor defending below spot")
            )
            st.markdown(
                f"• {'✅' if ce_cond_3 else '❌'} **Runway ({runway_pts} pts Up):** "
                + ("Clear path above spot" if ce_cond_3 else f"Blocked by `{overhead_ce_blockers[0]['Strike']}` ceiling")
            )

        with chk_c2:
            st.markdown(f"**🔻 PUT (PE) BUY [{sum([pe_cond_1, pe_cond_2, pe_cond_3])}/3]**")
            st.markdown(
                f"• {'✅' if pe_cond_1 else '❌'} **Left Table (Drop Fuel):** "
                + (f"`{pe_trapped_unwinding[0]['Strike']}` unwinding + LTP rising" if pe_cond_1 else "No breached PE unwinding with rising LTP")
            )
            st.markdown(
                f"• {'✅' if pe_cond_2 else '❌'} **Right Table (CE Ceiling):** "
                + (f"`{ce_defending_ceilings[0]['Strike']}` defending (+2,500L)" if pe_cond_2 else "No active CE ceiling defending above spot")
            )
            st.markdown(
                f"• {'✅' if pe_cond_3 else '❌'} **Runway ({runway_pts} pts Down):** "
                + ("Clear path below spot" if pe_cond_3 else f"Blocked by `{lower_pe_blockers[0]['Strike']}` floor")
            )

        with chk_c3:
            st.markdown(f"**⚖️ SIDEWAYS / DECAY [{sum([sw_cond_1, sw_cond_2, sw_cond_3])}/3]**")
            st.markdown(
                f"• {'✅' if sw_cond_1 else '❌'} **No Active Squeeze:** "
                + ("Neither CE nor PE has rising-LTP unwind" if sw_cond_1 else "Directional squeeze active")
            )
            st.markdown(
                f"• {'✅' if sw_cond_2 else '❌'} **Dual Wall Containment:** "
                + ("Both CE ceilings & PE floors holding" if sw_cond_2 else "One-sided or missing wall defense")
            )
            st.markdown(
                f"• {'✅' if sw_cond_3 else '❌'} **Theta Decay Active:** "
                + ("Breached strikes show `Writers Holding / Decay`" if sw_cond_3 else "No decaying breached strikes")
            )

    b1, b2 = st.columns(2)
    with b1:
        st.caption("🔥 Trapped EOD Blocks (Crossed by Live Spot)")
        st.dataframe(
            _style_spot_divider(pd.DataFrame(trapped_rows)) if trapped_rows else pd.DataFrame(),
            hide_index=True,
            use_container_width=True,
        )
    with b2:
        st.caption("🚧 Active EOD Walls (Overhead Ceilings & Support Floors — Price Ladder)")
        st.dataframe(
            _style_spot_divider(pd.DataFrame(ladder_ceiling_rows)) if ladder_ceiling_rows else pd.DataFrame(),
            hide_index=True,
            use_container_width=True,
        )

    if cheat_sheet_rows:
        hide_contested = st.checkbox(
            "🎯 Hide Contested / Mixed Wall Rows (Show Only Clear Trade Signals)",
            value=True,
            key=f"hide_contested_cs_{idx}",
        )

        trapped_cs = [
            {k: v for k, v in r.items() if k != "Dashboard Panel"}
            for r in cheat_sheet_rows
            if "Left Panel" in r["Dashboard Panel"]
        ]
        walls_cs = sorted(
            [
                {k: v for k, v in r.items() if k != "Dashboard Panel"}
                for r in cheat_sheet_rows
                if "Right Panel" in r["Dashboard Panel"]
                and (not hide_contested or "Contested" not in r["Live Calculation Meaning"])
            ],
            key=lambda x: float(x["Strike"].split()[0]),
            reverse=True,
        )

        st.markdown("#### 🔥 Cheat Sheet 1: Trapped EOD Blocks (Crossed by Live Spot)")
        if trapped_cs:
            st.dataframe(pd.DataFrame(trapped_cs), hide_index=True, use_container_width=True)
        else:
            st.info("No EOD blocks crossed by live spot yet.")

        st.markdown("#### 🚧 Cheat Sheet 2: Active EOD Walls (Overhead Ceilings & Support Floors — Price Ladder)")
        if walls_cs:
            ce_part_cs = [r for r in walls_cs if r["Strike"].endswith("CE")]
            pe_part_cs = [r for r in walls_cs if r["Strike"].endswith("PE")]
            spot_marker_cs = {
                "Strike": f"📍 {round(live_price, 2)} SPOT",
                "Live Lots Chg": "—",
                "Live LTP vs. EOD Cls": "—",
                "Live Calculation Meaning": "⚡ CURRENT SPOT LEVEL (Ceilings Above | Floors Below)",
                "Actionable Live Trade": "Watch nearest CE ceiling above & PE floor below",
            }
            ladder_walls_cs = ce_part_cs + [spot_marker_cs] + pe_part_cs
            st.dataframe(
                _style_spot_divider(pd.DataFrame(ladder_walls_cs)),
                hide_index=True,
                use_container_width=True,
            )
        else:
            st.info("No clear directional wall signals within range (uncheck the filter above to view contested walls).")

    ce_walls = blocks[(blocks["OptnTp"] == "CE") & (blocks["StrkPric"] >= live_price)].sort_values("StrkPric")
    pe_walls = blocks[(blocks["OptnTp"] == "PE") & (blocks["StrkPric"] <= live_price)].sort_values("StrkPric", ascending=False)

    if not ce_walls.empty and not pe_walls.empty:
        short_ce = float(ce_walls["StrkPric"].iloc[0])
        short_pe = float(pe_walls["StrkPric"].iloc[0])

        st.markdown(f"#### 💰 Live Strategy Payoff & Intraday MTM Calculator (Lot Size: {lot_size})")

        base_step = 50.0 if idx in ["NIFTY", "FINNIFTY"] else (25.0 if idx == "MIDCPNIFTY" else 100.0)
        width_options = [base_step * 2, base_step * 3, base_step * 4]
        default_w_idx = 2 if idx in ["NIFTY", "FINNIFTY", "BANKNIFTY", "SENSEX", "BANKEX"] else 1

        cfg_c1, cfg_c2 = st.columns([1.2, 1.8])
        with cfg_c1:
            wing_width = st.selectbox(
                "Select Spread Strike Width (pts):",
                options=width_options,
                index=default_w_idx,
                format_func=lambda w: f"{int(w)} pts ({int(w // base_step)} Strikes)",
                key=f"wing_width_sel_{idx}",
            )
        with cfg_c2:
            entry_mode = st.radio(
                "Select Entry Price Basis:",
                ["⏮️ Yesterday EOD Close (Track Today's MTM)", "⚡ Current Live LTP (New Mid-Day Entry)"],
                horizontal=True,
                key=f"payoff_entry_mode_{idx}",
            )

        long_ce = short_ce + wing_width
        long_pe = short_pe - wing_width

        def _get_prices(opt_type, strk):
            eod_match = eod[(eod["OptnTp"] == opt_type) & (eod["StrkPric"] == strk)]
            e_p = float(eod_match["ClsPric"].iloc[0]) if not eod_match.empty else 0.0
            tbl = ce_live if opt_type == "CE" else pe_live
            l_p = float(tbl.loc[strk, "ltp"]) if (strk in tbl.index and "ltp" in tbl.columns) else e_p
            return round(e_p, 2), round(l_p, 2)

        sce_eod, sce_live = _get_prices("CE", short_ce)
        lce_eod, lce_live = _get_prices("CE", long_ce)
        spe_eod, spe_live = _get_prices("PE", short_pe)
        lpe_eod, lpe_live = _get_prices("PE", long_pe)

        ce_wall_oich = int(ce_live.loc[short_ce, "oich"]) if short_ce in ce_live.index else 0
        pe_wall_oich = int(pe_live.loc[short_pe, "oich"]) if short_pe in pe_live.index else 0
        ce_wall_tot_oi = int(ce_live.loc[short_ce, "oi"]) if (short_ce in ce_live.index and "oi" in ce_live.columns) else 0
        pe_wall_tot_oi = int(pe_live.loc[short_pe, "oi"]) if (short_pe in pe_live.index and "oi" in pe_live.columns) else 0

        ce_wall_lots = int(round(ce_wall_oich / lot_size))
        pe_wall_lots = int(round(pe_wall_oich / lot_size))

        wall_peak_key = f"wall_oich_peaks_{idx}_{datetime.date.today()}"
        if wall_peak_key not in st.session_state:
            st.session_state[wall_peak_key] = {}

        ce_pk_id = f"CE_{int(short_ce)}"
        pe_pk_id = f"PE_{int(short_pe)}"

        prev_ce_peak = st.session_state[wall_peak_key].get(ce_pk_id, max(0, ce_wall_oich))
        prev_pe_peak = st.session_state[wall_peak_key].get(pe_pk_id, max(0, pe_wall_oich))

        ce_peak_oich = max(prev_ce_peak, ce_wall_oich, 0)
        pe_peak_oich = max(prev_pe_peak, pe_wall_oich, 0)

        st.session_state[wall_peak_key][ce_pk_id] = ce_peak_oich
        st.session_state[wall_peak_key][pe_pk_id] = pe_peak_oich

        ce_unwound_from_peak = ce_peak_oich - ce_wall_oich
        pe_unwound_from_peak = pe_peak_oich - pe_wall_oich

        tc1, tc2, tc3, tc4 = st.columns([1.1, 1.1, 1.2, 0.8])
        with tc1:
            fixed_unwind_qty = st.number_input(
                "Fixed Unwinding Cutoff (Contracts):",
                min_value=10000,
                value=250000,
                step=25000,
                key=f"fixed_unwind_qty_{idx}",
            )
        with tc2:
            dyn_unwind_pct = st.number_input(
                "Dynamic Unwinding Cutoff (% of Total OI):",
                min_value=1.0,
                max_value=50.0,
                value=5.0,
                step=1.0,
                key=f"dyn_unwind_pct_{idx}",
            )
        with tc3:
            st.write("")
            require_net_neg = st.checkbox(
                "Require Net Negative (Live Chg < 0)",
                value=False,
                help="Unchecked = Fires on Peak-to-Current drop. Checked = Also requires Live Chg < 0.",
                key=f"req_net_neg_{idx}",
            )
        with tc4:
            st.write("")
            if st.button("🔄 Reset Peaks", key=f"reset_peaks_tab1_{idx}", use_container_width=True):
                st.session_state[wall_peak_key] = {}
                st.rerun()

        fixed_req = abs(int(fixed_unwind_qty))
        ce_fixed_net_ok = (ce_wall_oich < 0) if require_net_neg else True
        pe_fixed_net_ok = (pe_wall_oich < 0) if require_net_neg else True

        bull_fixed_active = (live_price > short_ce) and (ce_unwound_from_peak >= fixed_req) and ce_fixed_net_ok
        bear_fixed_active = (live_price < short_pe) and (pe_unwound_from_peak >= fixed_req) and pe_fixed_net_ok

        # --- METHOD 2: DYNAMIC % OF TOTAL OI CUTOFF (PEAK-DROP + OPTIONAL < 0) ---
        ce_dyn_req = int(round(ce_wall_tot_oi * (dyn_unwind_pct / 100.0)))
        pe_dyn_req = int(round(pe_wall_tot_oi * (dyn_unwind_pct / 100.0)))
        ce_peak_drop_pct = round((ce_unwound_from_peak / ce_wall_tot_oi) * 100, 2) if ce_wall_tot_oi > 0 else 0.0
        pe_peak_drop_pct = round((pe_unwound_from_peak / pe_wall_tot_oi) * 100, 2) if pe_wall_tot_oi > 0 else 0.0

        ce_dyn_net_ok = (ce_wall_oich < 0) if require_net_neg else True
        pe_dyn_net_ok = (pe_wall_oich < 0) if require_net_neg else True

        bull_dyn_active = (live_price > short_ce) and (ce_wall_tot_oi > 0) and (ce_unwound_from_peak >= ce_dyn_req) and ce_dyn_net_ok
        bear_dyn_active = (live_price < short_pe) and (pe_wall_tot_oi > 0) and (pe_unwound_from_peak >= pe_dyn_req) and pe_dyn_net_ok

        bull_trig_active = bull_fixed_active or bull_dyn_active
        bear_trig_active = bear_fixed_active or bear_dyn_active
        ic_trig_active = (short_pe <= live_price <= short_ce) and (ce_wall_oich >= 0) and (pe_wall_oich >= 0)

        ic_status = (
            f"🟢 ACTIVE RANGE (Walls Holding: PE {pe_wall_lots:+,}L | CE {ce_wall_lots:+,}L)"
            if ic_trig_active
            else ("🔴 AVOID (Wall Breached/Unwinding)" if (bull_trig_active or bear_trig_active) else "🟡 WATCH (Mixed Wall OI)")
        )
        bcs_status = (
            f"🚀 ACTIVE BREAKOUT (Spot > {int(short_ce)} & CE -{ce_unwound_from_peak:,} from peak)"
            if bull_trig_active
            else f"⏳ WAIT (Need Spot > {int(short_ce)} + CE Unwind)"
        )
        bps_status = (
            f"🔻 ACTIVE BREAKDOWN (Spot < {int(short_pe)} & PE -{pe_unwound_from_peak:,} from peak)"
            if bear_trig_active
            else f"⏳ WAIT (Need Spot < {int(short_pe)} + PE Unwind)"
        )

        if all(p > 0 for p in [sce_eod, lce_eod, spe_eod, lpe_eod]):
            is_live_entry = entry_mode.startswith("⚡")

            ic_credit_eod = round((sce_eod - lce_eod) + (spe_eod - lpe_eod), 2)
            ic_debit_now = round((sce_live - lce_live) + (spe_live - lpe_live), 2)
            ic_entry = ic_debit_now if is_live_entry else ic_credit_eod
            ic_mtm = round((ic_credit_eod - ic_debit_now) * lot_size, 2)
            ic_max_prof = round(ic_entry * lot_size, 2)
            ic_max_loss = round((wing_width - ic_entry) * lot_size, 2)
            ic_rr = f"{round(ic_max_prof / ic_max_loss, 2)} : 1" if ic_max_loss > 0 else "—"

            bcs_debit_eod = round(sce_eod - lce_eod, 2)
            bcs_val_now = round(sce_live - lce_live, 2)
            bcs_entry = bcs_val_now if is_live_entry else bcs_debit_eod
            bcs_mtm = round((bcs_val_now - bcs_debit_eod) * lot_size, 2)
            bcs_max_prof = round((wing_width - bcs_entry) * lot_size, 2)
            bcs_max_loss = round(bcs_entry * lot_size, 2)
            bcs_rr = f"{round(bcs_max_prof / bcs_max_loss, 2)} : 1" if bcs_max_loss > 0 else "—"

            bps_debit_eod = round(spe_eod - lpe_eod, 2)
            bps_val_now = round(spe_live - lpe_live, 2)
            bps_entry = bps_val_now if is_live_entry else bps_debit_eod
            bps_mtm = round((bps_val_now - bps_debit_eod) * lot_size, 2)
            bps_max_prof = round((wing_width - bps_entry) * lot_size, 2)
            bps_max_loss = round(bps_entry * lot_size, 2)
            bps_rr = f"{round(bps_max_prof / bps_max_loss, 2)} : 1" if bps_max_loss > 0 else "—"

            payoff_rows = [
                {
                    "Strategy (Auto-Picked Walls)": f"Iron Condor ({int(short_pe)} PE / {int(short_ce)} CE)",
                    "Active Trigger": ic_status,
                    "Entry Credit/Debit": f"+{ic_entry} pts",
                    "Current Live Value": f"{ic_debit_now} pts",
                    "Reward : Risk" if is_live_entry else "Today Intraday MTM": ic_rr if is_live_entry else f"₹{ic_mtm:+,.2f}",
                    "Max Expiry Profit": f"₹{ic_max_prof:,.2f}",
                    "Max Expiry Loss": f"-₹{ic_max_loss:,.2f}",
                    "Breakevens": f"{round(short_pe - ic_entry, 1)} – {round(short_ce + ic_entry, 1)}",
                },
                {
                    "Strategy (Auto-Picked Walls)": f"Bull Call Spread ({int(short_ce)}/{int(long_ce)} CE)",
                    "Active Trigger": bcs_status,
                    "Entry Credit/Debit": f"-{bcs_entry} pts",
                    "Current Live Value": f"{bcs_val_now} pts",
                    "Reward : Risk" if is_live_entry else "Today Intraday MTM": bcs_rr if is_live_entry else f"₹{bcs_mtm:+,.2f}",
                    "Max Expiry Profit": f"₹{bcs_max_prof:,.2f}",
                    "Max Expiry Loss": f"-₹{bcs_max_loss:,.2f}",
                    "Breakevens": f"{round(short_ce + bcs_entry, 1)}",
                },
                {
                    "Strategy (Auto-Picked Walls)": f"Bear Put Spread ({int(short_pe)}/{int(long_pe)} PE)",
                    "Active Trigger": bps_status,
                    "Entry Credit/Debit": f"-{bps_entry} pts",
                    "Current Live Value": f"{bps_val_now} pts",
                    "Reward : Risk" if is_live_entry else "Today Intraday MTM": bps_rr if is_live_entry else f"₹{bps_mtm:+,.2f}",
                    "Max Expiry Profit": f"₹{bps_max_prof:,.2f}",
                    "Max Expiry Loss": f"-₹{bps_max_loss:,.2f}",
                    "Breakevens": f"{round(short_pe - bps_entry, 1)}",
                },
            ]
            st.dataframe(pd.DataFrame(payoff_rows), hide_index=True, use_container_width=True)

            net_neg_tag = " + `Live Chg < 0`" if require_net_neg else " (Peak-Drop Mode)"

            st.markdown(f"##### 1️⃣ Fixed Contract Cutoff Results (`Unwound from Peak >= {fixed_req:,}`{net_neg_tag})")
            fb1, fb2 = st.columns(2)
            with fb1:
                if bull_fixed_active:
                    st.success(
                        f"🚀 **BULLISH TRIGGER BADGE (FIXED): ACTIVE ({idx})**\n\n"
                        f"Spot (**{live_price}**) > **{int(short_ce)}** AND **{int(short_ce)} CE** unwound **`{ce_unwound_from_peak:,}`** contracts "
                        f"from intraday peak (`+{ce_peak_oich:,}` → `{ce_wall_oich:+,}`). "
                        f"→ **Bull Call Spread ({int(short_ce)}/{int(long_ce)} CE)** active."
                    )
                else:
                    st.info(
                        f"⏳ **BULLISH TRIGGER BADGE (FIXED): STANDBY**\n\n"
                        f"Triggers when **Spot > {int(short_ce)}** AND **{int(short_ce)} CE** unwinds **≥ {fixed_req:,}** from peak{net_neg_tag} "
                        f"(Spot: **{live_price}** | Peak: `+{ce_peak_oich:,}` → Now: `{ce_wall_oich:+,}` | Unwound: `{ce_unwound_from_peak:,}`)."
                    )
            with fb2:
                if bear_fixed_active:
                    st.error(
                        f"🔻 **BEARISH TRAP TRIGGER BADGE (FIXED): ACTIVE ({idx})**\n\n"
                        f"Spot (**{live_price}**) < **{int(short_pe)}** AND **{int(short_pe)} PE** unwound **`{pe_unwound_from_peak:,}`** contracts "
                        f"from intraday peak (`+{pe_peak_oich:,}` → `{pe_wall_oich:+,}`). "
                        f"→ **Bear Put Spread ({int(short_pe)}/{int(long_pe)} PE)** active."
                    )
                else:
                    st.info(
                        f"⏳ **BEARISH TRAP TRIGGER BADGE (FIXED): STANDBY**\n\n"
                        f"Triggers when **Spot < {int(short_pe)}** AND **{int(short_pe)} PE** unwinds **≥ {fixed_req:,}** from peak{net_neg_tag} "
                        f"(Spot: **{live_price}** | Peak: `+{pe_peak_oich:,}` → Now: `{pe_wall_oich:+,}` | Unwound: `{pe_unwound_from_peak:,}`)."
                    )

            st.markdown(f"##### 2️⃣ Dynamic % of Total OI Results (`Unwound from Peak >= {dyn_unwind_pct}% of Total Strike OI`{net_neg_tag})")
            db1, db2 = st.columns(2)
            with db1:
                if bull_dyn_active:
                    st.success(
                        f"🚀 **BULLISH TRIGGER BADGE (DYNAMIC %): ACTIVE ({idx})**\n\n"
                        f"Spot (**{live_price}**) > **{int(short_ce)}** AND **{int(short_ce)} CE** unwound **`{ce_unwound_from_peak:,}`** contracts "
                        f"(**`{ce_peak_drop_pct:.2f}%`** of `{ce_wall_tot_oi:,}` Total OI) from peak (`+{ce_peak_oich:,}` → `{ce_wall_oich:+,}`). "
                        f"→ **Bull Call Spread ({int(short_ce)}/{int(long_ce)} CE)** active."
                    )
                else:
                    st.info(
                        f"⏳ **BULLISH TRIGGER BADGE (DYNAMIC %): STANDBY**\n\n"
                        f"Triggers when **Spot > {int(short_ce)}** AND **{int(short_ce)} CE** unwinds **≥ {ce_dyn_req:,}** ({dyn_unwind_pct}% of `{ce_wall_tot_oi:,}` OI) from peak{net_neg_tag} "
                        f"(Peak: `+{ce_peak_oich:,}` → Now: `{ce_wall_oich:+,}` | Unwound: `{ce_unwound_from_peak:,}` / `{ce_peak_drop_pct:.2f}%`)."
                    )
            with db2:
                if bear_dyn_active:
                    st.error(
                        f"🔻 **BEARISH TRAP TRIGGER BADGE (DYNAMIC %): ACTIVE ({idx})**\n\n"
                        f"Spot (**{live_price}**) < **{int(short_pe)}** AND **{int(short_pe)} PE** unwound **`{pe_unwound_from_peak:,}`** contracts "
                        f"(**`{pe_peak_drop_pct:.2f}%`** of `{pe_wall_tot_oi:,}` Total OI) from peak (`+{pe_peak_oich:,}` → `{pe_wall_oich:+,}`). "
                        f"→ **Bear Put Spread ({int(short_pe)}/{int(long_pe)} PE)** active."
                    )
                else:
                    st.info(
                        f"⏳ **BEARISH TRAP TRIGGER BADGE (DYNAMIC %): STANDBY**\n\n"
                        f"Triggers when **Spot < {int(short_pe)}** AND **{int(short_pe)} PE** unwinds **≥ {pe_dyn_req:,}** ({dyn_unwind_pct}% of `{pe_wall_tot_oi:,}` OI) from peak{net_neg_tag} "
                        f"(Peak: `+{pe_peak_oich:,}` → Now: `{pe_wall_oich:+,}` | Unwound: `{pe_unwound_from_peak:,}` / `{pe_peak_drop_pct:.2f}%`)."
                    )

            trap_mem_key = f"intraday_fresh_writers_{idx}_{datetime.date.today()}"
            if trap_mem_key not in st.session_state:
                st.session_state[trap_mem_key] = {}

            flipped_traps = []
            for opt_code, tbl_live in [("CE", ce_live), ("PE", pe_live)]:
                for s_val, r_val in tbl_live.iterrows():
                    cur_oich = int(r_val.get("oich", 0))
                    cur_lots = int(round(cur_oich / lot_size))
                    k_id = f"{int(s_val)}_{opt_code}"
                    prev_peak = st.session_state[trap_mem_key].get(k_id, 0)
                    if cur_lots > prev_peak:
                        st.session_state[trap_mem_key][k_id] = cur_lots
                        prev_peak = cur_lots
                    if prev_peak >= 2500 and cur_oich < 0:
                        flipped_traps.append(
                            f"**{int(s_val)} {opt_code}** (Peaked at **+{prev_peak:,} lots** → Flipped to **`{cur_lots:+,} lots`** / `{cur_oich:+,}`)"
                        )

            if flipped_traps:
                st.error(
                    f"🚨 **OI TRAP REVERSAL ALERT BADGE ({idx}) — Fresh Writers Trapped & Flipping Negative!**\n\n"
                    + "\n".join([f"• {item}" for item in flipped_traps])
                    + "\n\n⚡ **Action:** Aggressive intraday writers are underwater and unwinding—ride the squeeze in the direction of the trap!"
                )
            else:
                st.caption("🛡️ **OI Trap Reversal Monitor:** Active — watching strikes with ≥ +2,500 lots fresh addition for sudden negative flips.")

    st.markdown("#### 🎯 Live Option Buying Opportunity Radar (Naked CE / PE Trigger)")

    def _parse_lots(val_str):
        return int(val_str.split(" ")[0].replace(",", "").replace("+", ""))

    ce_squeeze = [
        r for r in cheat_sheet_rows
        if r["Strike"].endswith("CE")
        and "Left Panel" in r["Dashboard Panel"]
        and _parse_lots(r["Live Lots Chg"]) <= -min_unwind_lots
        and "LTP > EOD Cls" in r["Live LTP vs. EOD Cls"]
    ]
    pe_squeeze = [
        r for r in cheat_sheet_rows
        if r["Strike"].endswith("PE")
        and "Left Panel" in r["Dashboard Panel"]
        and _parse_lots(r["Live Lots Chg"]) <= -min_unwind_lots
        and "LTP > EOD Cls" in r["Live LTP vs. EOD Cls"]
    ]

    atm_strike = round(live_price / 50) * 50 if idx in ["NIFTY", "FINNIFTY"] else round(live_price / 100) * 100

    if ce_squeeze:
        top_trig = ce_squeeze[0]["Strike"]
        unwound_qty = ce_squeeze[0]["Live Lots Chg"].split(" ")[0]
        buy_ce_strk = atm_strike
        ce_ltp_now = round(float(ce_live.loc[buy_ce_strk, "ltp"]), 2) if buy_ce_strk in ce_live.index else 0.0
        ce_eod_ref = round(float(eod[(eod["OptnTp"] == "CE") & (eod["StrkPric"] == buy_ce_strk)]["ClsPric"].iloc[0]), 2) if not eod[(eod["OptnTp"] == "CE") & (eod["StrkPric"] == buy_ce_strk)].empty else round(ce_ltp_now * 0.85, 2)
        next_res = int(ce_walls["StrkPric"].iloc[0]) if not ce_walls.empty else int(atm_strike + 150)
        st.success(
            f"🚀 **ACTIVE CALL (CE) BUYING OPPORTUNITY ({idx})**\n\n"
            f"• **Squeeze Trigger:** `{top_trig}` sellers are breached and panic-covering (**{unwound_qty} lots** unwound + `Rising LTP`).\n"
            f"• **Recommended Buy:** **{int(buy_ce_strk)} CE** @ **₹{ce_ltp_now}**\n"
            f"• **Upside Target:** Spot move toward **{next_res}** ceiling wall\n"
            f"• **Hard Stop-Loss:** Exit if **{int(buy_ce_strk)} CE** drops below **₹{ce_eod_ref}** (EOD Cls)"
        )
    elif pe_squeeze:
        top_trig = pe_squeeze[0]["Strike"]
        unwound_qty = pe_squeeze[0]["Live Lots Chg"].split(" ")[0]
        buy_pe_strk = atm_strike
        pe_ltp_now = round(float(pe_live.loc[buy_pe_strk, "ltp"]), 2) if buy_pe_strk in pe_live.index else 0.0
        pe_eod_ref = round(float(eod[(eod["OptnTp"] == "PE") & (eod["StrkPric"] == buy_pe_strk)]["ClsPric"].iloc[0]), 2) if not eod[(eod["OptnTp"] == "PE") & (eod["StrkPric"] == buy_pe_strk)].empty else round(pe_ltp_now * 0.85, 2)
        next_sup = int(pe_walls["StrkPric"].iloc[0]) if not pe_walls.empty else int(atm_strike - 150)
        st.error(
            f"🔻 **ACTIVE PUT (PE) BUYING OPPORTUNITY ({idx})**\n\n"
            f"• **Squeeze Trigger:** `{top_trig}` sellers are breached and panic-covering (**{unwound_qty} lots** unwound + `Rising LTP`).\n"
            f"• **Recommended Buy:** **{int(buy_pe_strk)} PE** @ **₹{pe_ltp_now}**\n"
            f"• **Downside Target:** Spot move toward **{next_sup}** support floor\n"
            f"• **Hard Stop-Loss:** Exit if **{int(buy_pe_strk)} PE** drops below **₹{pe_eod_ref}** (EOD Cls)"
        )
    else:
        st.info(
            f"⏸️ **NO NAKED OPTION BUYING SIGNAL YET (Filter: ≥ {min_unwind_lots:,} Trapped Lots Unwound)**\n\n"
            "• No breached EOD institutional block has unwound enough lots with rising LTP yet.\n"
            "• **Action:** Avoid buying naked CE/PE; stick to **Credit Spreads / Iron Condor** above until a wall breaks and unwinds."
        )


def render_confluence_tab_v2(master, ce_live, pe_live, idx, live_price, step, skip_expired, call_sq, put_sq):
    st.subheader(f"🎯 Master Confluence Signal ({idx} @ {live_price})")
    if master is None or ce_live.empty:
        st.info("Connect **Fyers Live** in the sidebar AND load **Bhavcopy files** above to see the Combined Confluence verdict.")
        return

    latest_dt = master["TradDt"].max()
    active_exps = get_active_expiries(master, latest_dt, skip_expired, is_backtest=False)
    if not active_exps:
        return
    near_exp = active_exps[0]
    exp_df = master[master["XpryDt"] == near_exp].copy()
    latest_eod = compute_eod_surge_df(exp_df[exp_df["TradDt"] == latest_dt].copy())

    ce_avg = exp_df[exp_df["OptnTp"] == "CE"].groupby("StrkPric")["ClsPric"].mean()
    pe_avg = exp_df[exp_df["OptnTp"] == "PE"].groupby("StrkPric")["ClsPric"].mean()

    uw_ce = [int(k) for k, prem in ce_avg.items() if abs(k - live_price) <= 6 * step and live_price > (k + prem) and k in ce_live.index and ce_live.loc[k, "oich"] < 0]
    uw_pe = [int(k) for k, prem in pe_avg.items() if abs(k - live_price) <= 6 * step and live_price < (k - prem) and k in pe_live.index and pe_live.loc[k, "oich"] < 0]

    active_walls = latest_eod[(latest_eod["Surge_x"] >= 3.0) & (latest_eod["ClsPric"] >= 10.0)].copy()

    pe_walls = active_walls[(active_walls["OptnTp"] == "PE") & (active_walls["StrkPric"] <= live_price)].sort_values(by="StrkPric", ascending=False)
    ce_walls = active_walls[(active_walls["OptnTp"] == "CE") & (active_walls["StrkPric"] >= live_price)].sort_values(by="StrkPric", ascending=True)

    top_sup = int(pe_walls["StrkPric"].iloc[0]) if not pe_walls.empty else int(pe_live["oi"].idxmax())
    top_res = int(ce_walls["StrkPric"].iloc[0]) if not ce_walls.empty else int(ce_live["oi"].idxmax())
    atm = round(live_price / step) * step

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Trapped EOD Call Strikes", str(uw_ce[:3]) if uw_ce else "None")
    k2.metric("Trapped EOD Put Strikes", str(uw_pe[:3]) if uw_pe else "None")
    k3.metric("Active EOD Support Floor", f"{top_sup} PE")
    k4.metric("Active EOD Ceiling", f"{top_res} CE")

    st.divider()

    if call_sq or uw_ce:
        trig_txt = f"EOD Call sellers trapped at `{uw_ce[:3]}`" if uw_ce else f"Live intraday Call squeeze detected (`{call_sq}`)"
        st.success(
            f"🚀 **HIGH-CONVICTION BULLISH CONFLUENCE ({idx})**\n\n"
            f"• **Trigger:** {trig_txt}.\n"
            f"• **Directional Play:** Buy **{int(atm - step)} / {int(atm)} CE** targeting **{top_res}**.\n"
            f"• **Credit Spread Play:** Sell **{top_sup} PE / Buy {int(top_sup - 2 * step)} PE** (Bull Put Spread)."
        )
    elif put_sq or uw_pe:
        trig_txt = f"EOD Put sellers trapped & unwinding at `{uw_pe[:3]}`" if uw_pe else f"Live intraday Put squeeze detected (`{put_sq}`)"
        st.error(
            f"🔻 **HIGH-CONVICTION BEARISH CONFLUENCE ({idx})**\n\n"
            f"• **Trigger:** {trig_txt}.\n"
            f"• **Directional Play:** Buy **{int(atm + step)} / {int(atm)} PE** targeting **{top_sup}**.\n"
            f"• **Credit Spread Play:** Sell **{top_res} CE / Buy {int(top_res + 2 * step)} CE** (Bear Call Spread)."
        )
    else:
        st.warning(
            f"⚖️ **RANGEBOUND / IRON CONDOR CONFLUENCE ({idx})**\n\n"
            f"• **Trigger:** Spot (**{live_price}**) is contained cleanly between Active Support (**{top_sup} PE**) and Active Ceiling (**{top_res} CE**).\n"
            f"• **Iron Condor Setup:** Sell **{top_sup} PE** + Buy **{int(top_sup - 2 * step)} PE** | Sell **{top_res} CE** + Buy **{int(top_res + 2 * step)} CE**."
        )

    merged_rows = []
    focus_strikes = sorted([s for s in ce_live.index if abs(s - atm) <= 6 * step])
    for s in focus_strikes:
        c_eod_oi = int(latest_eod[(latest_eod["OptnTp"] == "CE") & (latest_eod["StrkPric"] == s)]["OpnIntrst"].sum())
        p_eod_oi = int(latest_eod[(latest_eod["OptnTp"] == "PE") & (latest_eod["StrkPric"] == s)]["OpnIntrst"].sum())
        c_live_chg = int(ce_live.loc[s, "oich"]) if s in ce_live.index else 0
        p_live_chg = int(pe_live.loc[s, "oich"]) if s in pe_live.index else 0

        merged_rows.append({
            "Strike": int(s),
            "CE EOD OI": c_eod_oi,
            "CE Live Chg": f"{c_live_chg:+,}",
            "PE EOD OI": p_eod_oi,
            "PE Live Chg": f"{p_live_chg:+,}",
            "Confluence Status": (
                "🛡️ Major Support Wall" if s == top_sup
                else ("🧱 Major Resistance Wall" if s == top_res
                else ("📍 ATM" if s == atm else "—"))
            ),
        })

    st.markdown(f"**📊 Combined EOD + Live Strike Matrix (Exp: {near_exp.strftime('%d %b')})**")
    st.dataframe(pd.DataFrame(merged_rows), hide_index=True, use_container_width=True)

    ce_res_chg = int(ce_live.loc[top_res, "oich"]) if top_res in ce_live.index else 0
    pe_sup_chg = int(pe_live.loc[top_sup, "oich"]) if top_sup in pe_live.index else 0
    ce_res_tot_oi = int(ce_live.loc[top_res, "oi"]) if (top_res in ce_live.index and "oi" in ce_live.columns) else 0
    pe_sup_tot_oi = int(pe_live.loc[top_sup, "oi"]) if (top_sup in pe_live.index and "oi" in pe_live.columns) else 0

    m_peak_key = f"matrix_wall_peaks_{idx}_{datetime.date.today()}"
    if m_peak_key not in st.session_state:
        st.session_state[m_peak_key] = {}

    m_ce_id = f"CE_{int(top_res)}"
    m_pe_id = f"PE_{int(top_sup)}"

    m_ce_peak = max(st.session_state[m_peak_key].get(m_ce_id, max(0, ce_res_chg)), ce_res_chg, 0)
    m_pe_peak = max(st.session_state[m_peak_key].get(m_pe_id, max(0, pe_sup_chg)), pe_sup_chg, 0)

    st.session_state[m_peak_key][m_ce_id] = m_ce_peak
    st.session_state[m_peak_key][m_pe_id] = m_pe_peak

    m_ce_unwound = m_ce_peak - ce_res_chg
    m_pe_unwound = m_pe_peak - pe_sup_chg

    mc1, mc2, mc3, mc4 = st.columns([1.1, 1.1, 1.2, 0.8])
    with mc1:
        m_fixed_qty = st.number_input(
            "Fixed Unwinding Cutoff (Contracts):",
            min_value=10000,
            value=250000,
            step=25000,
            key=f"m_fixed_qty_{idx}",
        )
    with mc2:
        m_dyn_pct = st.number_input(
            "Dynamic Unwinding Cutoff (% of Total OI):",
            min_value=1.0,
            max_value=50.0,
            value=5.0,
            step=1.0,
            key=f"m_dyn_pct_{idx}",
        )
    with mc3:
        st.write("")
        m_req_net_neg = st.checkbox(
            "Require Net Negative (Live Chg < 0)",
            value=False,
            help="Unchecked = Fires on Peak-to-Current drop. Checked = Also requires Live Chg < 0.",
            key=f"m_req_net_neg_{idx}",
        )
    with mc4:
        st.write("")
        if st.button("🔄 Reset Peaks", key=f"reset_peaks_tab3_{idx}", use_container_width=True):
            st.session_state[m_peak_key] = {}
            st.rerun()

    m_fixed_req = abs(int(m_fixed_qty))
    m_ce_net_ok = (ce_res_chg < 0) if m_req_net_neg else True
    m_pe_net_ok = (pe_sup_chg < 0) if m_req_net_neg else True

    m_bull_fixed = (live_price > top_res) and (m_ce_unwound >= m_fixed_req) and m_ce_net_ok
    m_bear_fixed = (live_price < top_sup) and (m_pe_unwound >= m_fixed_req) and m_pe_net_ok

    m_ce_dyn_req = int(round(ce_res_tot_oi * (m_dyn_pct / 100.0)))
    m_pe_dyn_req = int(round(pe_sup_tot_oi * (m_dyn_pct / 100.0)))
    m_ce_drop_pct = round((m_ce_unwound / ce_res_tot_oi) * 100, 2) if ce_res_tot_oi > 0 else 0.0
    m_pe_drop_pct = round((m_pe_unwound / pe_sup_tot_oi) * 100, 2) if pe_sup_tot_oi > 0 else 0.0

    m_bull_dyn = (live_price > top_res) and (ce_res_tot_oi > 0) and (m_ce_unwound >= m_ce_dyn_req) and m_ce_net_ok
    m_bear_dyn = (live_price < top_sup) and (pe_sup_tot_oi > 0) and (m_pe_unwound >= m_pe_dyn_req) and m_pe_net_ok

    m_net_tag = " + `Live Chg < 0`" if m_req_net_neg else " (Peak-Drop Mode)"

    st.markdown(f"##### 1️⃣ Fixed Contract Cutoff Results (`Unwound from Peak >= {m_fixed_req:,}`{m_net_tag})")
    mb1, mb2 = st.columns(2)
    with mb1:
        if m_bull_fixed:
            st.success(
                f"🚀 **BULLISH TRIGGER BADGE (FIXED): ACTIVE**\n\n"
                f"Spot (**{live_price}**) > **{top_res}** AND **{top_res} CE** unwound **`{m_ce_unwound:,}`** from peak "
                f"(`+{m_ce_peak:,}` → `{ce_res_chg:+,}`). Call unwinding confirmed!"
            )
        else:
            st.info(
                f"⏳ **BULLISH TRIGGER BADGE (FIXED): STANDBY**\n\n"
                f"Requires **Spot > {top_res}** AND **{top_res} CE** unwind **≥ {m_fixed_req:,}** from peak{m_net_tag} "
                f"(Peak: `+{m_ce_peak:,}` → Now: `{ce_res_chg:+,}` | Unwound: `{m_ce_unwound:,}`)."
            )
    with mb2:
        if m_bear_fixed:
            st.error(
                f"🔻 **BEARISH TRAP TRIGGER BADGE (FIXED): ACTIVE**\n\n"
                f"Spot (**{live_price}**) < **{top_sup}** AND **{top_sup} PE** unwound **`{m_pe_unwound:,}`** from peak "
                f"(`+{m_pe_peak:,}` → `{pe_sup_chg:+,}`). Put writers trapped & unwinding!"
            )
        else:
            st.info(
                f"⏳ **BEARISH TRAP TRIGGER BADGE (FIXED): STANDBY**\n\n"
                f"Requires **Spot < {top_sup}** AND **{top_sup} PE** unwind **≥ {m_fixed_req:,}** from peak{m_net_tag} "
                f"(Peak: `+{m_pe_peak:,}` → Now: `{pe_sup_chg:+,}` | Unwound: `{m_pe_unwound:,}`)."
            )

    st.markdown(f"##### 2️⃣ Dynamic % of Total OI Results (`Unwound from Peak >= {m_dyn_pct}% of Total Strike OI`{m_net_tag})")
    mdb1, mdb2 = st.columns(2)
    with mdb1:
        if m_bull_dyn:
            st.success(
                f"🚀 **BULLISH TRIGGER BADGE (DYNAMIC %): ACTIVE**\n\n"
                f"Spot (**{live_price}**) > **{top_res}** AND **{top_res} CE** unwound **`{m_ce_unwound:,}`** "
                f"(**`{m_ce_drop_pct:.2f}%`** of `{ce_res_tot_oi:,}` OI) from peak (`+{m_ce_peak:,}` → `{ce_res_chg:+,}`)."
            )
        else:
            st.info(
                f"⏳ **BULLISH TRIGGER BADGE (DYNAMIC %): STANDBY**\n\n"
                f"Requires **Spot > {top_res}** AND **{top_res} CE** unwind **≥ {m_ce_dyn_req:,}** ({m_dyn_pct}% of `{ce_res_tot_oi:,}` OI) from peak{m_net_tag} "
                f"(Peak: `+{m_ce_peak:,}` → Now: `{ce_res_chg:+,}` | Unwound: `{m_ce_unwound:,}` / `{m_ce_drop_pct:.2f}%`)."
            )
    with mdb2:
        if m_bear_dyn:
            st.error(
                f"🔻 **BEARISH TRAP TRIGGER BADGE (DYNAMIC %): ACTIVE**\n\n"
                f"Spot (**{live_price}**) < **{top_sup}** AND **{top_sup} PE** unwound **`{m_pe_unwound:,}`** "
                f"(**`{m_pe_drop_pct:.2f}%`** of `{pe_sup_tot_oi:,}` OI) from peak (`+{m_pe_peak:,}` → `{pe_sup_chg:+,}`)."
            )
        else:
            st.info(
                f"⏳ **BEARISH TRAP TRIGGER BADGE (DYNAMIC %): STANDBY**\n\n"
                f"Requires **Spot < {top_sup}** AND **{top_sup} PE** unwind **≥ {m_pe_dyn_req:,}** ({m_dyn_pct}% of `{pe_sup_tot_oi:,}` OI) from peak{m_net_tag} "
                f"(Peak: `+{m_pe_peak:,}` → Now: `{pe_sup_chg:+,}` | Unwound: `{m_pe_unwound:,}` / `{m_pe_drop_pct:.2f}%`)."
            )

    matrix_trap_key = f"matrix_oi_trap_{idx}_{datetime.date.today()}"
    if matrix_trap_key not in st.session_state:
        st.session_state[matrix_trap_key] = {}

    matrix_flips = []
    for s in focus_strikes:
        for opt_t, tbl in [("CE", ce_live), ("PE", pe_live)]:
            if s in tbl.index:
                chg_val = int(tbl.loc[s, "oich"])
                tag_k = f"{int(s)}_{opt_t}"
                pk_val = st.session_state[matrix_trap_key].get(tag_k, 0)
                if chg_val > pk_val:
                    st.session_state[matrix_trap_key][tag_k] = chg_val
                    pk_val = chg_val
                if pk_val >= 150000 and chg_val < 0:
                    matrix_flips.append(
                        f"**{int(s)} {opt_t}** peaked at **`+{pk_val / 100000:.2f}L`** intraday and flipped negative to **`{chg_val:+,}`**!"
                    )

    if matrix_flips:
        st.error(
            f"🚨 **OI TRAP REVERSAL BADGE ({idx}) — Massive Fresh Writers Flipped Negative!**\n\n"
            + "\n".join([f"• {f}" for f in matrix_flips])
        )


def render_smart_checklist(master, ce_live, pe_live, idx, live_price, step, skip_expired, part_file=None):
    with st.expander("📋 Smart Pre-Market & Live Execution Checklist (Auto-Populated)", expanded=True):
        fii_status = "⏳ Upload Participant OI CSV in sidebar"
        sup_txt = "⏳ Upload Bhavcopy to detect PE floors"
        res_txt = "⏳ Upload Bhavcopy to detect CE ceilings"
        be_txt = "⏳ Upload Bhavcopy to compute Writer_BE"
        live_bias_txt = "⏳ Connect Fyers Live token in sidebar"
        strat_txt = "⏳ Waiting for both EOD + Live data"

        if part_file is not None:
            try:
                part_file.seek(0)
                p_df = pd.read_csv(part_file, skiprows=1)
                p_df.columns = p_df.columns.str.strip()
                p_df["Client Type"] = p_df["Client Type"].astype(str).str.strip()
                fii = p_df[p_df["Client Type"] == "FII"].iloc[0]
                f_long, f_short = float(fii["Future Index Long"]), float(fii["Future Index Short"])
                fii_pct = round((f_long / (f_long + f_short)) * 100, 1)
                fii_net = int(f_long - f_short)
                tone = "🟢 Bullish" if fii_pct > 55 else ("🔴 Bearish" if fii_pct < 40 else "🟡 Neutral")
                fii_status = f"**{fii_pct}% Long** ({fii_net:+,} net contracts) → {tone}"
            except Exception:
                fii_status = "⚠️ Could not parse Participant OI CSV"

        top_sup, top_res = None, None
        if master is not None:
            latest_dt = master["TradDt"].max()
            active_exps = get_active_expiries(master, latest_dt, skip_expired, is_backtest=False)
            if active_exps:
                near_exp = active_exps[0]
                eod = master[(master["TradDt"] == latest_dt) & (master["XpryDt"] == near_exp)].copy()

                if not eod.empty:
                    eod = compute_eod_surge_df(eod)
                    walls = eod[(eod["Surge_x"] >= 3.0) & (eod["ClsPric"] >= 10.0)].copy()

                    pe_w = walls[(walls["OptnTp"] == "PE") & (walls["StrkPric"] <= live_price)].sort_values(by="Surge_x", ascending=False)
                    ce_w = walls[(walls["OptnTp"] == "CE") & (walls["StrkPric"] >= live_price)].sort_values(by="Surge_x", ascending=False)

                    if not pe_w.empty:
                        sup_items = [f"**{int(r['StrkPric'])} PE** ({r['Surge_x']}x)" for _, r in pe_w.head(2).iterrows()]
                        sup_txt = " | ".join(sup_items)
                        top_sup = int(pe_w.sort_values(by="StrkPric", ascending=False)["StrkPric"].iloc[0])

                    if not ce_w.empty:
                        res_items = [f"**{int(r['StrkPric'])} CE** ({r['Surge_x']}x)" for _, r in ce_w.head(2).iterrows()]
                        res_txt = " | ".join(res_items)
                        top_res = int(ce_w.sort_values(by="StrkPric", ascending=True)["StrkPric"].iloc[0])

                    atm = round(live_price / step) * step
                    pe_atm = eod[(eod["OptnTp"] == "PE") & (eod["StrkPric"] == atm)]
                    ce_atm = eod[(eod["OptnTp"] == "CE") & (eod["StrkPric"] == atm)]
                    pe_be = round(atm - float(pe_atm["ClsPric"].iloc[0]), 1) if not pe_atm.empty else "N/A"
                    ce_be = round(atm + float(ce_atm["ClsPric"].iloc[0]), 1) if not ce_atm.empty else "N/A"
                    be_txt = f"ATM ({int(atm)}) Put BE: **{pe_be}** | Call BE: **{ce_be}** (Exp: {near_exp.strftime('%d %b')})"

        if not ce_live.empty and not pe_live.empty:
            pe_lots = int(pe_live["oich"].sum())
            ce_lots = int(ce_live["oich"].sum())
            if pe_lots > ce_lots * 1.25:
                live_bias_txt = f"🟢 **Bullish Live Flow** (PE OI Chg: `{pe_lots:+,}` vs CE: `{ce_lots:+,}`)"
                if top_sup:
                    strat_txt = f"**Bull Put Spread:** Buy `{top_sup - 2*step} PE` + Sell `{top_sup} PE`"
            elif ce_lots > pe_lots * 1.25:
                live_bias_txt = f"🔴 **Bearish Live Flow** (CE OI Chg: `{ce_lots:+,}` vs PE: `{pe_lots:+,}`)"
                if top_res:
                    strat_txt = f"**Bear Call Spread:** Buy `{top_res + 2*step} CE` + Sell `{top_res} CE`"
            else:
                live_bias_txt = f"🟡 **Rangebound / Straddle Flow** (PE: `{pe_lots:+,}` vs CE: `{ce_lots:+,}`)"
                if top_sup and top_res:
                    strat_txt = f"**Iron Condor:** Buy `{top_sup - 2*step} PE` / Sell `{top_sup} PE` + Buy `{top_res + 2*step} CE` / Sell `{top_res} CE`"

        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**⏰ Phase 1: Pre-Market Prep (Auto-Populated)**")
            st.checkbox(f"1. Bhavcopy Loaded: {'✅ Ready' if master is not None else '❌ Pending'}", value=(master is not None), key=f"sc_1_{idx}")
            st.markdown(f"• **FII Futures Bias:** {fii_status}")
            st.markdown(f"• **Active Support Floors:** {sup_txt}")
            st.markdown(f"• **Active Resistance Ceilings:** {res_txt}")
            st.markdown(f"• **Hard Stop-Loss Lines:** {be_txt}")

        with c2:
            st.markdown("**⚡ Phase 2 & 3: Live Execution Plan (Auto-Populated)**")
            st.checkbox(f"2. Fyers Live Connected: {'✅ Ready' if not ce_live.empty else '❌ Pending'}", value=(not ce_live.empty), key=f"sc_2_{idx}")
            st.markdown(f"• **Intraday Smart Flow:** {live_bias_txt}")
            st.markdown(f"• **Suggested Setup:** {strat_txt}")
            st.checkbox("3. Confirmed 9:30 AM opening range & executed BUY wings first", key=f"sc_3_{idx}")
            st.checkbox("4. Exit on 15-min close past Writer_BE or book at 65%–75% decay", key=f"sc_4_{idx}")
       
