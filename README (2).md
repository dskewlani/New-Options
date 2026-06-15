# OptionsPulse — Paper Trading Dashboard
Live NSE data via Angel One API + WebSocket. 100% paper trades.

## Setup

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the app
streamlit run app.py
```

## Login
Enter in the sidebar:
- API Key (from Angel One developer portal)
- Client ID
- Password
- TOTP Secret (the base32 secret from your authenticator app setup)

## Features
- Live NIFTY / BANKNIFTY / FINNIFTY prices via WebSocket
- Real-time Option Chain with live LTPs
- Paper trading with virtual ₹10,00,000
- Auto trade with Target % / Stop Loss % automation
- Watchlist with live prices and signals
- Full trade history and P&L tracking
- Signal engine (Momentum + Breakout based)

## Angel One API Setup
1. Go to https://smartapi.angelbroking.com/
2. Create an app → get API Key
3. Enable TOTP in your Angel One account
4. Use the base32 TOTP secret (not the QR code image)

## Notes
- All trades are PAPER ONLY — no real money involved
- WebSocket auto-reconnects on disconnect
- Instrument master auto-downloads on first login
- Market hours: 9:15 AM - 3:30 PM IST (Mon-Fri)
