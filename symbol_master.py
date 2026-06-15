import requests
import json
import os
import pandas as pd
from datetime import datetime, timedelta
import streamlit as st

MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
CACHE_FILE = "scrip_master.json"

def download_master():
    """Download Angel One scrip master (instrument list)"""
    try:
        resp = requests.get(MASTER_URL, timeout=30)
        data = resp.json()
        with open(CACHE_FILE, "w") as f:
            json.dump(data, f)
        return data
    except Exception as e:
        return None

def load_master():
    """Load from cache or download fresh"""
    if os.path.exists(CACHE_FILE):
        mtime = os.path.getmtime(CACHE_FILE)
        age_hours = (datetime.now().timestamp() - mtime) / 3600
        if age_hours < 6:
            with open(CACHE_FILE) as f:
                return json.load(f)
    return download_master()

@st.cache_data(ttl=21600)  # Cache 6 hours
def get_option_tokens(index_name: str, expiry_date: str):
    """
    Get all option tokens for a given index and expiry.
    Returns dict: {symbol: {token, strike, option_type, expiry}}
    """
    master = load_master()
    if not master:
        return {}

    df = pd.DataFrame(master)
    # Filter for NFO options
    mask = (
        (df["exch_seg"] == "NFO") &
        (df["instrumenttype"].isin(["OPTIDX"])) &
        (df["name"] == index_name) &
        (df["expiry"] == expiry_date)
    )
    filtered = df[mask]

    result = {}
    for _, row in filtered.iterrows():
        symbol = row["symbol"]
        result[symbol] = {
            "token": row["token"],
            "strike": float(row["strike"]) / 100,
            "option_type": row["opttype"],
            "expiry": row["expiry"],
            "lotsize": int(row.get("lotsize", 1)),
            "symbol": symbol,
            "exchange": "NFO"
        }
    return result

@st.cache_data(ttl=21600)
def get_expiry_dates(index_name: str):
    """Get all available expiry dates for an index"""
    master = load_master()
    if not master:
        return []

    df = pd.DataFrame(master)
    mask = (
        (df["exch_seg"] == "NFO") &
        (df["instrumenttype"] == "OPTIDX") &
        (df["name"] == index_name)
    )
    filtered = df[mask]
    expiries = sorted(filtered["expiry"].unique().tolist())
    return expiries

def find_option_token(index_name: str, expiry: str, strike: float, option_type: str):
    """Find token for specific option"""
    master = load_master()
    if not master:
        return None

    df = pd.DataFrame(master)
    target_strike = strike * 100  # Angel One stores strike * 100

    mask = (
        (df["exch_seg"] == "NFO") &
        (df["instrumenttype"] == "OPTIDX") &
        (df["name"] == index_name) &
        (df["expiry"] == expiry) &
        (df["strike"].astype(float) == target_strike) &
        (df["opttype"] == option_type)
    )
    result = df[mask]
    if not result.empty:
        row = result.iloc[0]
        return {
            "token": row["token"],
            "symbol": row["symbol"],
            "lotsize": int(row.get("lotsize", 1)),
            "exchange": "NFO"
        }
    return None

def get_index_token(index_name: str):
    """Get NSE index token"""
    tokens = {
        "NIFTY": {"token": "26000", "exchange": "NSE", "exchangeType": 1},
        "BANKNIFTY": {"token": "26009", "exchange": "NSE", "exchangeType": 1},
        "FINNIFTY": {"token": "26037", "exchange": "NSE", "exchangeType": 1},
    }
    return tokens.get(index_name)
