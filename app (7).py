import streamlit as st
import time
import json
import threading
from datetime import datetime, timedelta
import pandas as pd

from angel_api import AngelOneAPI
from websocket_feed import LiveFeed
from database import (
    init_db, get_account, get_open_trades, get_trade_history,
    get_today_pnl, get_watchlist, add_to_watchlist, remove_from_watchlist,
    place_paper_trade, close_paper_trade, log_signal, get_recent_signals
)
from signals import (
    analyze_signal, get_atm_strike, get_strike_range,
    is_market_open, build_option_symbol, INDEX_TOKENS, LOT_SIZE
)
from symbol_master import (
    get_expiry_dates, find_option_token, get_index_token,
    get_option_tokens, download_master
)

# ─── Page config ────────────────────────────────────────────────
st.set_page_config(
    page_title="OptionsPulse",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ─── Custom CSS ─────────────────────────────────────────────────
st.markdown("""
<style>
body, .stApp { background: #0A0E1A; color: #E2E8F0; }
.stApp { font-family: 'Inter', 'Segoe UI', sans-serif; }

/* Sidebar */
[data-testid="stSidebar"] {
    background: #0D1321 !important;
    border-right: 1px solid #1E2D4A;
}

/* Metric cards */
.metric-card {
    background: #111827;
    border: 1px solid #1E2D4A;
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 8px;
}
.metric-label { color: #64748B; font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; }
.metric-value { font-size: 22px; font-weight: 700; margin-top: 2px; }
.metric-change { font-size: 12px; margin-top: 4px; }

/* Signal box */
.signal-box {
    background: linear-gradient(135deg, #0F1A2E, #0A1628);
    border: 1px solid #1E3A5F;
    border-radius: 14px;
    padding: 20px;
    text-align: center;
}
.signal-name { font-size: 28px; font-weight: 800; color: #00D4FF; letter-spacing: 2px; }
.signal-badge-buy { background: #00FF88; color: #001A0A; padding: 6px 20px; border-radius: 20px; font-weight: 700; font-size: 14px; display: inline-block; }
.signal-badge-sell { background: #FF4444; color: white; padding: 6px 20px; border-radius: 20px; font-weight: 700; font-size: 14px; display: inline-block; }
.signal-badge-wait { background: #FFB800; color: #1A1200; padding: 6px 20px; border-radius: 20px; font-weight: 700; font-size: 14px; display: inline-block; }

/* Watchlist */
.wl-row {
    background: #111827;
    border: 1px solid #1E2D4A;
    border-radius: 8px;
    padding: 10px 14px;
    margin-bottom: 6px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}
.wl-symbol { font-weight: 600; font-size: 13px; color: #CBD5E0; }
.wl-price { font-size: 16px; font-weight: 700; }
.green { color: #00FF88; }
.red { color: #FF4444; }
.yellow { color: #FFB800; }
.gray { color: #64748B; }

/* Bottom bar */
.bottom-bar {
    background: #0D1321;
    border-top: 1px solid #1E2D4A;
    padding: 10px 20px;
    display: flex;
    gap: 30px;
    align-items: center;
}

/* Buttons */
.stButton > button {
    border-radius: 8px !important;
    font-weight: 600 !important;
    transition: all 0.2s !important;
}
.buy-btn > button { background: #00C853 !important; color: white !important; border: none !important; }
.sell-btn > button { background: #FF1744 !important; color: white !important; border: none !important; }

/* Tables */
.stDataFrame { background: #111827 !important; }
thead tr th { background: #0D1321 !important; color: #64748B !important; }

/* Input fields */
.stSelectbox > div, .stNumberInput > div { background: #111827 !important; }

/* Header */
.header-bar {
    background: #0D1321;
    border-bottom: 1px solid #1E2D4A;
    padding: 10px 0;
    margin-bottom: 16px;
}
.index-chip {
    background: #111827;
    border: 1px solid #1E2D4A;
    border-radius: 8px;
    padding: 8px 14px;
    display: inline-block;
    margin-right: 8px;
}
.index-name { font-size: 11px; color: #64748B; }
.index-price { font-size: 18px; font-weight: 700; color: white; }
.index-change-g { font-size: 11px; color: #00FF88; }
.index-change-r { font-size: 11px; color: #FF4444; }

.ws-dot-green { color: #00FF88; font-size: 10px; }
.ws-dot-red { color: #FF4444; font-size: 10px; }
</style>
""", unsafe_allow_html=True)

# ─── Session state init ─────────────────────────────────────────
def init_session():
    defaults = {
        "logged_in": False,
        "api": None,
        "feed": None,
        "feed_connected": False,
        "index_quotes": {},       # {NIFTY: {ltp, open, high, low, change_pct...}}
        "option_quotes": {},      # {token: quote}
        "selected_index": "NIFTY",
        "selected_expiry": None,
        "selected_strike": None,
        "selected_option_type": "CE",
        "auto_trade": False,
        "auto_trade_max_loss": 2000,
        "auto_trade_target_pct": 30,
        "auto_trade_sl_pct": 20,
        "auto_trade_max_trades": 3,
        "auto_trades_today": 0,
        "top_signal": None,
        "last_refresh": None,
        "tab": "Dashboard",
        "option_chain_data": {},
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

init_session()
init_db()

# ─── Login sidebar ───────────────────────────────────────────────
def login_ui():
    st.sidebar.image("https://img.icons8.com/fluency/96/stock-market.png", width=60)
    st.sidebar.title("OptionsPulse")
    st.sidebar.caption("Paper Trading • Live Data")
    st.sidebar.divider()
    st.sidebar.subheader("🔐 Angel One Login")

    with st.sidebar.form("login_form"):
        api_key    = st.text_input("API Key", type="password")
        client_id  = st.text_input("Client ID")
        password   = st.text_input("Password", type="password")
        totp_secret= st.text_input("TOTP Secret", type="password")
        submitted  = st.form_submit_button("Login", use_container_width=True)

    if submitted:
        if not all([api_key, client_id, password, totp_secret]):
            st.sidebar.error("All fields required")
            return

        with st.sidebar.status("Connecting to Angel One..."):
            api = AngelOneAPI(api_key, client_id, password, totp_secret)
            ok, data = api.login()

        if not ok:
            st.sidebar.error(f"Login failed: {data}")
            return

        st.session_state.api = api
        st.session_state.logged_in = True
        st.session_state.feed_token = api.feed_token

        # Connect WebSocket
        with st.sidebar.status("Connecting live feed..."):
            feed = LiveFeed(api.auth_token, api.feed_token, client_id)

            def on_tick(data):
                token = str(data.get("token", ""))
                # Map index tokens
                for idx, info in INDEX_TOKENS.items():
                    if token == info["token"]:
                        st.session_state.index_quotes[idx] = data
                        break
                else:
                    st.session_state.option_quotes[token] = data

            feed.add_callback(on_tick)
            connected = feed.connect()

        if connected:
            st.session_state.feed = feed
            st.session_state.feed_connected = True
            # Subscribe to indices
            _subscribe_indices()
            st.sidebar.success("Connected! Live data active.")
        else:
            st.sidebar.warning("Feed connection failed. Will use REST polling.")

        # Download scrip master
        with st.sidebar.status("Loading instrument master..."):
            download_master()

        st.session_state.last_refresh = datetime.now()
        st.rerun()

def _subscribe_indices():
    feed = st.session_state.feed
    if not feed or not feed.connected:
        return
    token_list = [{"exchangeType": 1, "tokens": ["26000", "26009", "26037"]}]
    feed.subscribe(token_list, mode=2)

# ─── REST fallback for index quotes ─────────────────────────────
def fetch_index_quotes_rest():
    api = st.session_state.api
    if not api:
        return
    indices = [
        ("NSE", "26000", "Nifty 50", "NIFTY"),
        ("NSE", "26009", "Nifty Bank", "BANKNIFTY"),
        ("NSE", "26037", "Nifty Fin Service", "FINNIFTY"),
    ]
    tokens = {"NSE": ["26000", "26009", "26037"]}
    try:
        resp = api.get_market_data("FULL", tokens)
        if resp.get("status") and resp.get("data"):
            data = resp["data"].get("fetched", [])
            for item in data:
                token = item.get("symbolToken", "")
                ltp = float(item.get("ltp", 0))
                close = float(item.get("close", 0))
                change = ltp - close
                change_pct = (change / close * 100) if close else 0
                for idx, info in INDEX_TOKENS.items():
                    if token == info["token"]:
                        st.session_state.index_quotes[idx] = {
                            "token": token,
                            "ltp": ltp,
                            "open": float(item.get("open", 0)),
                            "high": float(item.get("high", 0)),
                            "low": float(item.get("low", 0)),
                            "close": close,
                            "volume": int(item.get("tradedVolume", 0)),
                            "change": round(change, 2),
                            "change_pct": round(change_pct, 2),
                        }
    except Exception as e:
        pass

# ─── Header: live index prices ──────────────────────────────────
def render_header():
    quotes = st.session_state.index_quotes
    feed_ok = st.session_state.feed_connected and (
        st.session_state.feed and st.session_state.feed.connected
    )

    ws_status = "🟢 WS Live" if feed_ok else "🔴 REST Mode"
    mkt_status = "🟢 Market Open" if is_market_open() else "🔴 Market Closed"
    now_str = datetime.now().strftime("%H:%M:%S")

    cols = st.columns([2, 2, 2, 3])
    for i, idx in enumerate(["NIFTY", "BANKNIFTY", "FINNIFTY"]):
        q = quotes.get(idx, {})
        ltp = q.get("ltp", 0)
        chg = q.get("change", 0)
        chg_pct = q.get("change_pct", 0)
        color = "green" if chg >= 0 else "red"
        arrow = "▲" if chg >= 0 else "▼"
        cols[i].markdown(f"""
        <div class="index-chip">
            <div class="index-name">{idx}</div>
            <div class="index-price">{'₹{:,.2f}'.format(ltp) if ltp else '—'}</div>
            <div class="index-change-{'g' if chg >= 0 else 'r'}">{arrow} {abs(chg):.2f} ({abs(chg_pct):.2f}%)</div>
        </div>
        """, unsafe_allow_html=True)

    cols[3].markdown(f"""
    <div style="text-align:right; padding-top:8px;">
        <span style="color:#64748B; font-size:12px;">{ws_status} &nbsp;|&nbsp; {mkt_status} &nbsp;|&nbsp; {now_str}</span>
    </div>
    """, unsafe_allow_html=True)

# ─── Top Signal panel ───────────────────────────────────────────
def render_top_signal():
    best_signal = None
    best_conf = 0

    for idx in ["NIFTY", "BANKNIFTY", "FINNIFTY"]:
        q = st.session_state.index_quotes.get(idx, {})
        if not q:
            continue
        sig = analyze_signal(q)
        if sig["confidence"] > best_conf and sig["signal"] != "WAIT":
            best_conf = sig["confidence"]
            best_signal = {"index": idx, **sig, "ltp": q.get("ltp", 0)}

    if not best_signal:
        # Check if any index has data
        any_data = any(st.session_state.index_quotes.values())
        if any_data:
            # All WAIT
            idx = st.session_state.selected_index
            q = st.session_state.index_quotes.get(idx, {})
            sig = analyze_signal(q)
            best_signal = {"index": idx, **sig, "ltp": q.get("ltp", 0)}
        else:
            st.info("⏳ Waiting for live data...")
            return

    sig_color = {"BUY": "green", "SELL": "red", "WAIT": "yellow"}.get(best_signal["signal"], "gray")
    badge_class = {"BUY": "signal-badge-buy", "SELL": "signal-badge-sell", "WAIT": "signal-badge-wait"}.get(best_signal["signal"], "signal-badge-wait")

    atm = get_atm_strike(best_signal["ltp"], best_signal["index"]) if best_signal["ltp"] else 0
    opt = best_signal.get("option_type", "CE") if best_signal["signal"] == "BUY" else "PE"

    st.markdown(f"""
    <div class="signal-box">
        <div style="font-size:11px; color:#64748B; text-transform:uppercase; letter-spacing:1px; margin-bottom:6px;">
            🔥 Top Signal Right Now
        </div>
        <div class="signal-name">{best_signal["index"]} {atm} {opt}</div>
        <div style="color:#64748B; font-size:12px; margin:4px 0;">
            LTP ₹{best_signal["ltp"]:,.2f} &nbsp;•&nbsp; Next Expiry
        </div>
        <div style="margin: 12px 0;">
            <span class="{badge_class}">{best_signal["signal"]}</span>
        </div>
        <div style="margin-top:10px;">
            <div style="background:#1E3A5F; border-radius:50%; width:70px; height:70px; margin:auto; 
                        display:flex; align-items:center; justify-content:center;">
                <span style="font-size:20px; font-weight:800; color:#00D4FF;">{best_signal['confidence']:.0f}%</span>
            </div>
            <div style="font-size:11px; color:#64748B; margin-top:4px;">CONFIDENCE</div>
        </div>
        <div style="margin-top:10px; font-size:12px; color:#94A3B8;">{best_signal.get("strategy", "")}</div>
        <div style="margin-top:6px; font-size:11px; color:#64748B;">{best_signal.get("reason", "")}</div>
    </div>
    """, unsafe_allow_html=True)

    st.session_state.top_signal = best_signal
    # Log signal
    if best_signal["signal"] != "WAIT":
        log_signal(
            f"{best_signal['index']}{atm}{opt}",
            "",
            best_signal["signal"],
            best_signal["confidence"],
            best_signal.get("reason", ""),
            best_signal["ltp"]
        )

# ─── Watchlist panel ────────────────────────────────────────────
def render_watchlist():
    st.subheader("📋 Watchlist")
    wl = get_watchlist()

    if not wl:
        st.caption("No items. Add from Manual Trade panel.")
        return

    for item in wl:
        token = item["token"]
        symbol = item["symbol"]
        # Try WebSocket first, fallback to REST
        q = st.session_state.option_quotes.get(token, {})
        ltp = q.get("ltp", 0)
        chg_pct = q.get("change_pct", 0)
        chg = q.get("change", 0)

        if not ltp and st.session_state.api:
            try:
                r = st.session_state.api.get_ltp(item["exchange"], token, symbol)
                if r.get("status"):
                    ltp = float(r["data"].get("ltp", 0))
                    close = float(r["data"].get("close", 0))
                    chg = ltp - close
                    chg_pct = (chg / close * 100) if close else 0
            except:
                pass

        color = "green" if chg >= 0 else "red"
        arrow = "▲" if chg >= 0 else "▼"
        sig = analyze_signal({**q, "ltp": ltp}) if ltp else {"signal": "—"}

        sig_colors = {"BUY": "#00FF88", "SELL": "#FF4444", "WAIT": "#FFB800", "—": "#64748B"}
        sig_col = sig_colors.get(sig["signal"], "#64748B")

        c1, c2, c3 = st.columns([3, 2, 1])
        with c1:
            st.markdown(f"<div class='wl-symbol'>{symbol}</div>", unsafe_allow_html=True)
        with c2:
            price_html = f"<div class='wl-price {color}'>₹{ltp:,.2f}</div>" if ltp else "<div class='gray'>—</div>"
            change_html = f"<div style='font-size:11px; color:{'#00FF88' if chg>=0 else '#FF4444'}'>{arrow} {abs(chg_pct):.2f}%</div>" if ltp else ""
            st.markdown(price_html + change_html, unsafe_allow_html=True)
        with c3:
            st.markdown(f"<div style='color:{sig_col}; font-size:12px; font-weight:700;'>{sig['signal']}</div>", unsafe_allow_html=True)

        if st.button("✕", key=f"rm_{token}", help="Remove"):
            remove_from_watchlist(symbol)
            st.rerun()

        st.divider()

# ─── Manual Trade Panel ─────────────────────────────────────────
def render_manual_trade():
    st.subheader("📝 Manual Trade")

    index = st.selectbox("Index", ["NIFTY", "BANKNIFTY", "FINNIFTY"], key="sel_index")
    st.session_state.selected_index = index

    # Expiry dates
    expiries = get_expiry_dates(index)
    if not expiries:
        st.warning("Loading instrument data...")
        return

    expiry = st.selectbox("Expiry", expiries[:8], key="sel_expiry")

    # Get ATM strike from live LTP
    q = st.session_state.index_quotes.get(index, {})
    ltp = q.get("ltp", 0)

    if ltp:
        atm = get_atm_strike(ltp, index)
        strike_range = get_strike_range(atm, index, count=11)
    else:
        atm = 0
        strike_range = []

    strike_options = [str(int(s)) for s in strike_range] if strike_range else ["Enter manually"]
    strike_sel = st.selectbox("Strike", strike_options, index=len(strike_options)//2 if strike_options else 0, key="sel_strike")
    strike = float(strike_sel) if strike_sel.isdigit() else 0

    opt_type = st.radio("Option Type", ["CE", "PE"], horizontal=True, key="sel_opt")

    direction = st.radio("Direction", ["BUY", "SELL"], horizontal=True)
    qty = st.number_input("Quantity (Lots)", min_value=1, max_value=50, value=1)

    lot_size = LOT_SIZE.get(index, 1)
    total_qty = qty * lot_size

    # Find option token
    token_info = find_option_token(index, expiry, strike, opt_type) if strike else None

    # Get option LTP
    opt_ltp = 0
    if token_info:
        token = token_info["token"]
        q_opt = st.session_state.option_quotes.get(token, {})
        opt_ltp = q_opt.get("ltp", 0)

        if not opt_ltp and st.session_state.api:
            try:
                r = st.session_state.api.get_ltp("NFO", token, token_info["symbol"])
                if r.get("status"):
                    opt_ltp = float(r["data"].get("ltp", 0))
            except:
                pass

    symbol_display = token_info["symbol"] if token_info else f"{index} {strike} {opt_type}"

    if opt_ltp:
        est_cost = opt_ltp * total_qty
        st.metric("Option LTP", f"₹{opt_ltp:.2f}", help="Live price")
        st.caption(f"Estimated cost: ₹{est_cost:,.0f} | Lots: {qty} × {lot_size} = {total_qty} qty")
    else:
        st.caption("LTP loading...")

    acct = get_account()
    st.caption(f"💰 Available: ₹{acct['balance']:,.0f}")

    col1, col2 = st.columns(2)

    with col1:
        if st.button("📌 Add to Watchlist", use_container_width=True):
            if token_info:
                add_to_watchlist(
                    token_info["symbol"], token_info["token"], "NFO", "OPT",
                    strike, expiry
                )
                # Subscribe WebSocket
                feed = st.session_state.feed
                if feed and feed.connected:
                    feed.subscribe([{"exchangeType": 2, "tokens": [token_info["token"]]}], mode=2)
                st.success("Added to watchlist!")
                st.rerun()

    with col2:
        btn_label = f"{'🟢 BUY' if direction == 'BUY' else '🔴 SELL'} (Paper)"
        if st.button(btn_label, use_container_width=True, type="primary"):
            if not token_info:
                st.error("Option token not found. Check expiry/strike.")
            elif not opt_ltp:
                st.error("Could not fetch live price. Try again.")
            else:
                est_cost = opt_ltp * total_qty
                if acct["balance"] < est_cost and direction == "BUY":
                    st.error(f"Insufficient balance! Need ₹{est_cost:,.0f}")
                else:
                    order_id = place_paper_trade(
                        symbol=token_info["symbol"],
                        token=token_info["token"],
                        exchange="NFO",
                        option_type=opt_type,
                        strike=strike,
                        expiry=expiry,
                        action=direction,
                        qty=total_qty,
                        entry_price=opt_ltp
                    )
                    st.success(f"✅ Paper {direction} placed! Order: {order_id}")
                    st.rerun()

# ─── Auto Trade Panel ───────────────────────────────────────────
def render_auto_trade():
    st.subheader("🤖 Auto Trade Settings")

    auto_on = st.toggle("Enable Auto Trade", value=st.session_state.auto_trade)
    st.session_state.auto_trade = auto_on

    if auto_on:
        st.success(f"🟢 Active — watching {len(INDEX_TOKENS)} signals")
    else:
        st.caption("Auto trade is OFF")

    st.session_state.auto_trade_max_loss = st.number_input(
        "Max Loss / Trade (₹)", value=st.session_state.auto_trade_max_loss, step=500
    )
    st.session_state.auto_trade_target_pct = st.number_input(
        "Target %", value=st.session_state.auto_trade_target_pct, step=5
    )
    st.session_state.auto_trade_sl_pct = st.number_input(
        "Stop Loss %", value=st.session_state.auto_trade_sl_pct, step=5
    )
    st.session_state.auto_trade_max_trades = st.number_input(
        "Max Trades / Day", value=st.session_state.auto_trade_max_trades, min_value=1, max_value=20
    )

    st.caption(f"Trades today: {st.session_state.auto_trades_today} / {st.session_state.auto_trade_max_trades}")

def run_auto_trade():
    if not st.session_state.auto_trade:
        return
    if not is_market_open():
        return
    if st.session_state.auto_trades_today >= st.session_state.auto_trade_max_trades:
        return
    if not st.session_state.api:
        return

    # Check open positions vs SL/Target
    open_trades = get_open_trades()
    for trade in open_trades:
        token = trade["token"]
        q = st.session_state.option_quotes.get(token, {})
        current_ltp = q.get("ltp", 0)
        if not current_ltp:
            continue

        entry = trade["entry_price"]
        if entry == 0:
            continue

        pnl_pct = ((current_ltp - entry) / entry) * 100

        # Target hit
        if pnl_pct >= st.session_state.auto_trade_target_pct:
            pnl, err = close_paper_trade(trade["order_id"], current_ltp)
            if not err:
                st.toast(f"🎯 Target hit! {trade['symbol']} closed. P&L: ₹{pnl:.0f}")

        # SL hit
        elif pnl_pct <= -st.session_state.auto_trade_sl_pct:
            pnl, err = close_paper_trade(trade["order_id"], current_ltp)
            if not err:
                st.toast(f"🛑 SL hit! {trade['symbol']} closed. P&L: ₹{pnl:.0f}")

    # Check for new signal entry
    top_sig = st.session_state.top_signal
    if not top_sig or top_sig["signal"] == "WAIT":
        return
    if top_sig["confidence"] < 60:
        return

    idx = top_sig["index"]
    expiries = get_expiry_dates(idx)
    if not expiries:
        return
    expiry = expiries[0]

    q = st.session_state.index_quotes.get(idx, {})
    ltp = q.get("ltp", 0)
    if not ltp:
        return

    atm = get_atm_strike(ltp, idx)
    opt_type = top_sig.get("option_type", "CE")
    token_info = find_option_token(idx, expiry, atm, opt_type)
    if not token_info:
        return

    token = token_info["token"]
    q_opt = st.session_state.option_quotes.get(token, {})
    opt_ltp = q_opt.get("ltp", 0)
    if not opt_ltp:
        return

    lot_size = LOT_SIZE.get(idx, 1)
    acct = get_account()
    if acct["balance"] < opt_ltp * lot_size:
        return

    order_id = place_paper_trade(
        symbol=token_info["symbol"], token=token, exchange="NFO",
        option_type=opt_type, strike=atm, expiry=expiry,
        action="BUY", qty=lot_size, entry_price=opt_ltp
    )
    st.session_state.auto_trades_today += 1
    st.toast(f"🤖 Auto BUY: {token_info['symbol']} @ ₹{opt_ltp:.2f}")

# ─── Positions / Trade History ───────────────────────────────────
def render_positions():
    st.subheader("📊 Open Positions")
    trades = get_open_trades()
    if not trades:
        st.caption("No open positions")
    else:
        for t in trades:
            token = t["token"]
            q = st.session_state.option_quotes.get(token, {})
            current_ltp = q.get("ltp", t["entry_price"])
            live_pnl = (current_ltp - t["entry_price"]) * t["qty"]
            pnl_color = "green" if live_pnl >= 0 else "red"

            c1, c2, c3, c4 = st.columns([3, 2, 2, 1])
            c1.markdown(f"<div class='wl-symbol'>{t['symbol']}</div><div class='gray' style='font-size:10px'>{t['action']} | Qty: {t['qty']}</div>", unsafe_allow_html=True)
            c2.markdown(f"<div style='font-size:13px'>Entry: ₹{t['entry_price']:.2f}</div><div style='font-size:13px'>LTP: ₹{current_ltp:.2f}</div>", unsafe_allow_html=True)
            c3.markdown(f"<div class='{pnl_color}' style='font-size:16px; font-weight:700'>{'₹{:+,.0f}'.format(live_pnl)}</div>", unsafe_allow_html=True)
            with c4:
                if st.button("Exit", key=f"exit_{t['order_id']}"):
                    pnl, err = close_paper_trade(t["order_id"], current_ltp)
                    if err:
                        st.error(err)
                    else:
                        st.success(f"Closed. P&L: ₹{pnl:.0f}")
                        st.rerun()
            st.divider()

def render_trade_history():
    st.subheader("📜 Trade History")
    history = get_trade_history(limit=30)
    if not history:
        st.caption("No trades yet.")
        return

    rows = []
    for t in history:
        rows.append({
            "Symbol": t["symbol"],
            "Action": t["action"],
            "Qty": t["qty"],
            "Entry ₹": f"₹{t['entry_price']:.2f}",
            "Exit ₹": f"₹{t['exit_price']:.2f}" if t.get("exit_price") else "OPEN",
            "P&L": f"₹{t['pnl']:.0f}" if t.get("pnl") else "—",
            "Status": t["status"],
            "Time": t["timestamp"][:16],
        })
    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)

# ─── Option Chain ─────────────────────────────────────────────────
def render_option_chain():
    st.subheader("🔗 Option Chain")
    index = st.selectbox("Index", ["NIFTY", "BANKNIFTY", "FINNIFTY"], key="oc_index")
    expiries = get_expiry_dates(index)
    if not expiries:
        st.warning("Loading instrument data...")
        return
    expiry = st.selectbox("Expiry", expiries[:6], key="oc_expiry")

    q = st.session_state.index_quotes.get(index, {})
    ltp = q.get("ltp", 0)
    if ltp:
        atm = get_atm_strike(ltp, index)
        st.metric(f"{index} LTP", f"₹{ltp:,.2f}")
    else:
        atm = 0
        st.warning("Waiting for live price...")
        return

    # Get option tokens for this expiry
    with st.spinner("Loading option chain..."):
        options = get_option_tokens(index, expiry)

    if not options:
        st.warning("No data found. Check expiry date.")
        return

    strikes = get_strike_range(atm, index, count=13)
    ce_data, pe_data = [], []

    # Subscribe WebSocket for these tokens
    feed = st.session_state.feed
    ce_tokens, pe_tokens = [], []

    for strike in strikes:
        ce_sym = None
        pe_sym = None
        for sym, info in options.items():
            if abs(info["strike"] - strike) < 0.01:
                if info["option_type"] == "CE":
                    ce_sym = (sym, info)
                elif info["option_type"] == "PE":
                    pe_sym = (sym, info)

        def get_ltp_for(sym_info):
            if not sym_info:
                return 0, 0, 0
            sym, info = sym_info
            token = info["token"]
            q_opt = st.session_state.option_quotes.get(token, {})
            l = q_opt.get("ltp", 0)
            oi = q_opt.get("volume", 0)
            iv = 0
            if not l and st.session_state.api:
                try:
                    r = st.session_state.api.get_ltp("NFO", token, sym)
                    if r.get("status"):
                        l = float(r["data"].get("ltp", 0))
                except:
                    pass
            return l, oi, iv

        ce_ltp, ce_oi, ce_iv = get_ltp_for(ce_sym)
        pe_ltp, pe_oi, pe_iv = get_ltp_for(pe_sym)

        if ce_sym:
            ce_tokens.append(ce_sym[1]["token"])
        if pe_sym:
            pe_tokens.append(pe_sym[1]["token"])

        is_atm = abs(strike - atm) < 0.01
        ce_data.append({"LTP": ce_ltp, "OI": ce_oi, "Strike": int(strike), "ATM": is_atm})
        pe_data.append({"LTP": pe_ltp, "OI": pe_oi, "Strike": int(strike), "ATM": is_atm})

    # Subscribe
    if feed and feed.connected and ce_tokens:
        feed.subscribe([{"exchangeType": 2, "tokens": ce_tokens + pe_tokens}], mode=2)

    # Display
    headers = st.columns([2, 2, 2, 2, 2])
    headers[0].markdown("**CE LTP**")
    headers[1].markdown("**CE OI**")
    headers[2].markdown("**Strike**")
    headers[3].markdown("**PE OI**")
    headers[4].markdown("**PE LTP**")

    for ce, pe in zip(ce_data, pe_data):
        bg = "background:#1A2744;" if ce["ATM"] else ""
        cols = st.columns([2, 2, 2, 2, 2])
        cols[0].markdown(f"<div style='{bg} padding:4px; border-radius:4px; color:#00D4FF'>₹{ce['LTP']:.2f}</div>" if ce["LTP"] else "—", unsafe_allow_html=True)
        cols[1].markdown(f"<div style='{bg} padding:4px; font-size:11px; color:#94A3B8'>{ce['OI']:,}</div>", unsafe_allow_html=True)
        atm_style = "font-weight:800; color:#FFB800;" if ce["ATM"] else ""
        cols[2].markdown(f"<div style='text-align:center; {atm_style} padding:4px;'>{ce['Strike']}</div>", unsafe_allow_html=True)
        cols[3].markdown(f"<div style='{bg} padding:4px; font-size:11px; color:#94A3B8'>{pe['OI']:,}</div>", unsafe_allow_html=True)
        cols[4].markdown(f"<div style='{bg} padding:4px; border-radius:4px; color:#FF6B6B'>₹{pe['LTP']:.2f}</div>" if pe["LTP"] else "—", unsafe_allow_html=True)

# ─── P&L Summary ─────────────────────────────────────────────────
def render_bottom_bar():
    acct = get_account()
    today = get_today_pnl()
    open_trades = get_open_trades()

    # Live unrealized P&L
    unrealized = 0
    for t in open_trades:
        token = t["token"]
        q = st.session_state.option_quotes.get(token, {})
        cur_ltp = q.get("ltp", t["entry_price"])
        unrealized += (cur_ltp - t["entry_price"]) * t["qty"]

    pnl_color = "green" if today["total_pnl"] >= 0 else "red"
    unr_color = "green" if unrealized >= 0 else "red"

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("💰 Virtual Balance", f"₹{acct['balance']:,.0f}")
    c2.metric("📅 Today's P&L", f"₹{today['total_pnl']:+,.0f}", delta_color="normal" if today["total_pnl"] >= 0 else "inverse")
    c3.metric("📈 Open P&L (Live)", f"₹{unrealized:+,.0f}")
    c4.metric("📦 Open Positions", len(open_trades))
    c5.metric("✅ Trades Today", today["trade_count"])

# ─── Main App ───────────────────────────────────────────────────
def main():
    if not st.session_state.logged_in:
        st.markdown("## 📈 OptionsPulse — Paper Trading with Live NSE Data")
        st.markdown("Login with your Angel One credentials in the sidebar to start.")
        login_ui()
        return

    # Sidebar navigation
    st.sidebar.title("📈 OptionsPulse")
    acct = get_account()
    st.sidebar.metric("Virtual Balance", f"₹{acct['balance']:,.0f}")
    st.sidebar.divider()

    tab = st.sidebar.radio("Navigate", [
        "🏠 Dashboard",
        "🔗 Option Chain",
        "📊 Positions",
        "📜 Trade History",
        "📋 Watchlist",
        "⚙️ Settings"
    ])

    if st.sidebar.button("🔄 Refresh Data"):
        fetch_index_quotes_rest()
        st.rerun()

    if st.sidebar.button("🚪 Logout"):
        if st.session_state.feed:
            st.session_state.feed.disconnect()
        if st.session_state.api:
            st.session_state.api.logout()
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()

    # Refresh index data if no WebSocket
    if not st.session_state.feed_connected or not any(st.session_state.index_quotes.values()):
        fetch_index_quotes_rest()

    # Run auto trade checks
    run_auto_trade()

    # Render header
    render_header()
    st.divider()

    if tab == "🏠 Dashboard":
        col_left, col_center, col_right = st.columns([1.2, 1.5, 1.3])
        with col_left:
            render_watchlist()
        with col_center:
            render_top_signal()
        with col_right:
            render_manual_trade()
            st.divider()
            render_auto_trade()
        st.divider()
        render_bottom_bar()

    elif tab == "🔗 Option Chain":
        render_option_chain()

    elif tab == "📊 Positions":
        render_positions()
        render_bottom_bar()

    elif tab == "📜 Trade History":
        render_trade_history()

    elif tab == "📋 Watchlist":
        render_watchlist()

    elif tab == "⚙️ Settings":
        st.subheader("⚙️ Settings")
        st.info("Angel One API connected. WebSocket: " + ("🟢 Connected" if st.session_state.feed_connected else "🔴 Disconnected"))
        if st.button("Re-download Instrument Master"):
            download_master()
            st.success("Downloaded!")
        st.caption("Paper trading resets are manual — use DB deletion to reset.")

    # Auto-refresh every 5 seconds via meta refresh (when market open)
    if is_market_open():
        st.markdown("""
        <script>
        setTimeout(function() { window.location.reload(); }, 5000);
        </script>
        """, unsafe_allow_html=True)

if __name__ == "__main__":
    main()
