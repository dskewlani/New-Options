import sqlite3
import json
from datetime import datetime
from contextlib import contextmanager

DB_PATH = "optionspulse.db"

@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS paper_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT UNIQUE,
            timestamp TEXT,
            symbol TEXT,
            token TEXT,
            exchange TEXT,
            option_type TEXT,
            strike REAL,
            expiry TEXT,
            action TEXT,
            qty INTEGER,
            entry_price REAL,
            exit_price REAL,
            status TEXT DEFAULT 'OPEN',
            pnl REAL DEFAULT 0,
            virtual_balance REAL,
            notes TEXT
        );

        CREATE TABLE IF NOT EXISTS watchlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT UNIQUE,
            token TEXT,
            exchange TEXT,
            instrument_type TEXT,
            strike REAL,
            expiry TEXT,
            added_at TEXT
        );

        CREATE TABLE IF NOT EXISTS virtual_account (
            id INTEGER PRIMARY KEY,
            balance REAL DEFAULT 1000000,
            used_margin REAL DEFAULT 0,
            last_updated TEXT
        );

        CREATE TABLE IF NOT EXISTS signal_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            symbol TEXT,
            token TEXT,
            signal TEXT,
            confidence REAL,
            reason TEXT,
            ltp REAL,
            acted INTEGER DEFAULT 0
        );

        INSERT OR IGNORE INTO virtual_account (id, balance, used_margin, last_updated)
        VALUES (1, 1000000, 0, datetime('now'));
        """)

# --- Virtual Account ---
def get_account():
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM virtual_account WHERE id=1").fetchone()
        return dict(row) if row else {"balance": 1000000, "used_margin": 0}

def update_balance(new_balance, used_margin=None):
    with get_conn() as conn:
        if used_margin is not None:
            conn.execute(
                "UPDATE virtual_account SET balance=?, used_margin=?, last_updated=? WHERE id=1",
                (new_balance, used_margin, datetime.now().isoformat())
            )
        else:
            conn.execute(
                "UPDATE virtual_account SET balance=?, last_updated=? WHERE id=1",
                (new_balance, datetime.now().isoformat())
            )

# --- Paper Trades ---
def place_paper_trade(symbol, token, exchange, option_type, strike, expiry, action, qty, entry_price):
    import uuid
    order_id = str(uuid.uuid4())[:12].upper()
    acct = get_account()
    margin_needed = entry_price * qty * 1  # 1 lot size simplified (actual lot size applied in app)
    new_balance = acct["balance"] - margin_needed

    with get_conn() as conn:
        conn.execute("""
        INSERT INTO paper_trades
        (order_id, timestamp, symbol, token, exchange, option_type, strike, expiry,
         action, qty, entry_price, status, virtual_balance)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,'OPEN',?)
        """, (order_id, datetime.now().isoformat(), symbol, token, exchange,
              option_type, strike, expiry, action, qty, entry_price, new_balance))

    update_balance(new_balance, acct.get("used_margin", 0) + margin_needed)
    return order_id

def close_paper_trade(order_id, exit_price):
    with get_conn() as conn:
        trade = conn.execute(
            "SELECT * FROM paper_trades WHERE order_id=? AND status='OPEN'", (order_id,)
        ).fetchone()
        if not trade:
            return None, "Trade not found or already closed"
        trade = dict(trade)

        pnl = (exit_price - trade["entry_price"]) * trade["qty"]
        if trade["action"] == "SELL":
            pnl = -pnl

        acct = get_account()
        margin_released = trade["entry_price"] * trade["qty"]
        new_balance = acct["balance"] + margin_released + pnl
        new_margin = max(0, acct.get("used_margin", 0) - margin_released)

        conn.execute("""
        UPDATE paper_trades SET exit_price=?, pnl=?, status='CLOSED'
        WHERE order_id=?
        """, (exit_price, pnl, order_id))

        update_balance(new_balance, new_margin)
        return pnl, None

def get_open_trades():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM paper_trades WHERE status='OPEN' ORDER BY timestamp DESC"
        ).fetchall()
        return [dict(r) for r in rows]

def get_trade_history(limit=50):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM paper_trades ORDER BY timestamp DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

def get_today_pnl():
    today = datetime.now().strftime("%Y-%m-%d")
    with get_conn() as conn:
        row = conn.execute("""
        SELECT COALESCE(SUM(pnl), 0) as total_pnl,
               COUNT(*) as trade_count
        FROM paper_trades
        WHERE status='CLOSED' AND timestamp LIKE ?
        """, (f"{today}%",)).fetchone()
        return dict(row) if row else {"total_pnl": 0, "trade_count": 0}

# --- Watchlist ---
def add_to_watchlist(symbol, token, exchange, instrument_type, strike=None, expiry=None):
    with get_conn() as conn:
        try:
            conn.execute("""
            INSERT OR IGNORE INTO watchlist
            (symbol, token, exchange, instrument_type, strike, expiry, added_at)
            VALUES (?,?,?,?,?,?,?)
            """, (symbol, token, exchange, instrument_type, strike, expiry,
                  datetime.now().isoformat()))
            return True
        except:
            return False

def remove_from_watchlist(symbol):
    with get_conn() as conn:
        conn.execute("DELETE FROM watchlist WHERE symbol=?", (symbol,))

def get_watchlist():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM watchlist ORDER BY added_at DESC").fetchall()
        return [dict(r) for r in rows]

# --- Signals ---
def log_signal(symbol, token, signal, confidence, reason, ltp):
    with get_conn() as conn:
        conn.execute("""
        INSERT INTO signal_log (timestamp, symbol, token, signal, confidence, reason, ltp)
        VALUES (?,?,?,?,?,?,?)
        """, (datetime.now().isoformat(), symbol, token, signal, confidence, reason, ltp))

def get_recent_signals(limit=20):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM signal_log ORDER BY timestamp DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
