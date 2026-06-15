import requests
import pyotp
import json
import time
from logzero import logger

class AngelOneAPI:
    BASE_URL = "https://apiconnect.angelone.in"

    def __init__(self, api_key, client_id, password, totp_secret):
        self.api_key = api_key
        self.client_id = client_id
        self.password = password
        self.totp_secret = totp_secret
        self.auth_token = None
        self.refresh_token = None
        self.feed_token = None
        self.session = requests.Session()

    def _headers(self, with_auth=False):
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-UserType": "USER",
            "X-SourceID": "WEB",
            "X-ClientLocalIP": "127.0.0.1",
            "X-ClientPublicIP": "106.193.147.98",
            "X-MACAddress": "fe80::216e:6507:4b90:3719",
            "X-PrivateKey": self.api_key,
        }
        if with_auth and self.auth_token:
            h["Authorization"] = f"Bearer {self.auth_token}"
        return h

    def login(self):
        totp = pyotp.TOTP(self.totp_secret).now()
        payload = {
            "clientcode": self.client_id,
            "password": self.password,
            "totp": totp
        }
        try:
            resp = self.session.post(
                f"{self.BASE_URL}/rest/auth/angelbroking/user/v1/loginByPassword",
                headers=self._headers(),
                json=payload,
                timeout=10
            )
            data = resp.json()
            if data.get("status") and data.get("data"):
                self.auth_token = data["data"]["jwtToken"]
                self.refresh_token = data["data"]["refreshToken"]
                self.feed_token = data["data"]["feedToken"]
                logger.info("Angel One login successful")
                return True, data["data"]
            else:
                logger.error(f"Login failed: {data.get('message', 'Unknown error')}")
                return False, data.get("message", "Login failed")
        except Exception as e:
            logger.error(f"Login exception: {e}")
            return False, str(e)

    def get_profile(self):
        resp = self.session.get(
            f"{self.BASE_URL}/rest/secure/angelbroking/user/v1/getProfile",
            headers=self._headers(with_auth=True),
            timeout=10
        )
        return resp.json()

    def get_ltp(self, exchange, symbol_token, trading_symbol):
        payload = {
            "exchange": exchange,
            "symboltoken": symbol_token,
            "tradingsymbol": trading_symbol
        }
        resp = self.session.post(
            f"{self.BASE_URL}/rest/secure/angelbroking/order/v1/getLtpData",
            headers=self._headers(with_auth=True),
            json=payload,
            timeout=10
        )
        return resp.json()

    def search_scrip(self, exchange, symbol):
        resp = self.session.get(
            f"{self.BASE_URL}/rest/secure/angelbroking/order/v1/searchScrip",
            headers=self._headers(with_auth=True),
            params={"exchange": exchange, "searchscrip": symbol},
            timeout=10
        )
        return resp.json()

    def get_option_chain(self, name, expiry, strike, optiontype):
        payload = {
            "name": name,
            "expirydate": expiry,
            "strike": strike,
            "optiontype": optiontype
        }
        resp = self.session.post(
            f"{self.BASE_URL}/rest/secure/angelbroking/order/v1/getOptionChain",
            headers=self._headers(with_auth=True),
            json=payload,
            timeout=15
        )
        return resp.json()

    def get_market_data(self, mode, exchange_tokens):
        payload = {
            "mode": mode,
            "exchangeTokens": exchange_tokens
        }
        resp = self.session.post(
            f"{self.BASE_URL}/rest/secure/angelbroking/market/v1/quote/",
            headers=self._headers(with_auth=True),
            json=payload,
            timeout=15
        )
        return resp.json()

    def place_order(self, params):
        resp = self.session.post(
            f"{self.BASE_URL}/rest/secure/angelbroking/order/v1/placeOrder",
            headers=self._headers(with_auth=True),
            json=params,
            timeout=15
        )
        return resp.json()

    def get_order_book(self):
        resp = self.session.get(
            f"{self.BASE_URL}/rest/secure/angelbroking/order/v1/getOrderBook",
            headers=self._headers(with_auth=True),
            timeout=10
        )
        return resp.json()

    def get_positions(self):
        resp = self.session.get(
            f"{self.BASE_URL}/rest/secure/angelbroking/order/v1/getPosition",
            headers=self._headers(with_auth=True),
            timeout=10
        )
        return resp.json()

    def logout(self):
        payload = {"clientcode": self.client_id}
        try:
            self.session.post(
                f"{self.BASE_URL}/rest/secure/angelbroking/user/v1/logout",
                headers=self._headers(with_auth=True),
                json=payload,
                timeout=10
            )
        except:
            pass
