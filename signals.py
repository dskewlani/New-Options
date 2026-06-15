from datetime import datetime

# NSE Index tokens
INDEX_TOKENS = {
    "NIFTY":    {"token": "26000", "exchange": "NSE", "exchangeType": 1},
    "BANKNIFTY":{"token": "26009", "exchange": "NSE", "exchangeType": 1},
    "FINNIFTY": {"token": "26037", "exchange": "NSE", "exchangeType": 1},
}

LOT_SIZE = {
    "NIFTY": 75,
    "BANKNIFTY": 30,
    "FINNIFTY": 40,
}

def analyze_signal(quote: dict) -> dict:
    """
    Generates a trading signal from a live quote dict.
    Returns signal dict with: signal, confidence, reason, strategy
    """
    ltp = quote.get("ltp", 0)
    open_p = quote.get("open", 0)
    high = quote.get("high", 0)
    low = quote.get("low", 0)
    close = quote.get("close", 0)
    volume = quote.get("volume", 0)
    change_pct = quote.get("change_pct", 0)

    if not ltp or not open_p:
        return {"signal": "WAIT", "confidence": 0, "reason": "Insufficient data", "strategy": ""}

    signals = []
    reasons = []

    # 1. Price vs Open
    if ltp > open_p * 1.003:
        signals.append(1)
        reasons.append("LTP above open (bullish)")
    elif ltp < open_p * 0.997:
        signals.append(-1)
        reasons.append("LTP below open (bearish)")
    else:
        signals.append(0)

    # 2. Price position in day range
    if high > low:
        range_position = (ltp - low) / (high - low)
        if range_position > 0.75:
            signals.append(1)
            reasons.append("Price near day high")
        elif range_position < 0.25:
            signals.append(-1)
            reasons.append("Price near day low")
        else:
            signals.append(0)
    else:
        signals.append(0)

    # 3. Change percentage momentum
    if change_pct > 0.5:
        signals.append(1)
        reasons.append(f"Positive momentum +{change_pct:.2f}%")
    elif change_pct < -0.5:
        signals.append(-1)
        reasons.append(f"Negative momentum {change_pct:.2f}%")
    else:
        signals.append(0)

    # 4. Breakout check
    avg = (high + low + close) / 3
    if ltp > avg * 1.002:
        signals.append(1)
        reasons.append("Above pivot (breakout)")
    elif ltp < avg * 0.998:
        signals.append(-1)
        reasons.append("Below pivot (breakdown)")
    else:
        signals.append(0)

    # Aggregate
    score = sum(signals)
    total = len(signals)
    confidence = abs(score) / total * 100

    if score >= 2:
        signal = "BUY"
        strategy = "Momentum + Breakout"
        option = "CE"
    elif score <= -2:
        signal = "SELL"
        strategy = "Reversal + Breakdown"
        option = "PE"
    else:
        signal = "WAIT"
        strategy = "Consolidation"
        option = "NEUTRAL"

    return {
        "signal": signal,
        "confidence": round(confidence, 1),
        "reason": " | ".join(reasons),
        "strategy": strategy,
        "option_type": option,
        "score": score,
        "change_pct": change_pct,
    }

def get_atm_strike(ltp: float, index: str) -> int:
    """Returns ATM strike for given LTP"""
    if index == "BANKNIFTY":
        step = 100
    elif index == "FINNIFTY":
        step = 50
    else:  # NIFTY
        step = 50
    return round(ltp / step) * step

def get_strike_range(atm: int, index: str, count: int = 5):
    """Returns list of strikes around ATM"""
    if index == "BANKNIFTY":
        step = 100
    elif index == "FINNIFTY":
        step = 50
    else:
        step = 50
    return [atm + (i - count // 2) * step for i in range(count)]

def is_market_open():
    now = datetime.now()
    if now.weekday() >= 5:
        return False
    market_open = now.replace(hour=9, minute=15, second=0, microsecond=0)
    market_close = now.replace(hour=15, minute=30, second=0, microsecond=0)
    return market_open <= now <= market_close

def format_expiry_for_symbol(expiry_str: str) -> str:
    """Convert 2025-06-26 -> 26JUN25"""
    try:
        dt = datetime.strptime(expiry_str, "%Y-%m-%d")
        return dt.strftime("%d%b%y").upper()
    except:
        return expiry_str

def build_option_symbol(index: str, strike: int, option_type: str, expiry: str) -> str:
    """Build option trading symbol e.g. NIFTY26JUN2524900CE"""
    exp = format_expiry_for_symbol(expiry)
    return f"{index}{exp}{strike}{option_type}"
