import websocket
import json
import threading
import time
from logzero import logger
from datetime import datetime

class LiveFeed:
    WS_URL = "wss://smartapisocket.angelone.in/smart-stream"

    def __init__(self, auth_token, feed_token, client_id):
        self.auth_token = auth_token
        self.feed_token = feed_token
        self.client_id = client_id
        self.ws = None
        self.connected = False
        self.subscriptions = {}      # token -> latest tick data
        self.callbacks = []          # list of callback functions
        self._thread = None
        self._reconnect = True
        self._ping_thread = None
        self.last_ping = None
        self.ping_latency = None

    def add_callback(self, fn):
        self.callbacks.append(fn)

    def _on_open(self, ws):
        self.connected = True
        logger.info("WebSocket connected")
        # Send heartbeat
        self._send_heartbeat()
        # Re-subscribe if reconnecting
        if self.subscriptions:
            tokens = list(self.subscriptions.keys())
            self._subscribe_tokens(tokens)

    def _on_message(self, ws, message):
        try:
            if isinstance(message, bytes):
                data = self._parse_binary(message)
            else:
                data = json.loads(message)

            if data:
                token = str(data.get("token", ""))
                if token:
                    self.subscriptions[token] = {**self.subscriptions.get(token, {}), **data}
                for cb in self.callbacks:
                    try:
                        cb(data)
                    except Exception as e:
                        logger.error(f"Callback error: {e}")
        except Exception as e:
            logger.error(f"Message parse error: {e}")

    def _on_error(self, ws, error):
        logger.error(f"WebSocket error: {error}")
        self.connected = False

    def _on_close(self, ws, code, msg):
        logger.warning(f"WebSocket closed: {code} {msg}")
        self.connected = False
        if self._reconnect:
            time.sleep(3)
            self.connect()

    def _parse_binary(self, data):
        try:
            # Angel One SmartStream binary format
            # Mode 1 (LTP): token(25), ltp(4)
            # Mode 2 (QUOTE): token(25), various fields
            # Mode 3 (SNAP QUOTE): full data
            import struct
            if len(data) < 30:
                return None

            token = data[2:27].decode("utf-8").strip("\x00")
            exchange = data[0]
            sub_mode = data[1]

            if sub_mode == 1:  # LTP mode
                ltp = struct.unpack(">I", data[43:47])[0] / 100
                return {
                    "token": token,
                    "ltp": ltp,
                    "exchange": exchange,
                    "mode": "ltp",
                    "timestamp": datetime.now().isoformat()
                }
            elif sub_mode in [2, 3]:  # Quote / Snap Quote
                ltp = struct.unpack(">I", data[43:47])[0] / 100
                open_p = struct.unpack(">I", data[47:51])[0] / 100
                high_p = struct.unpack(">I", data[51:55])[0] / 100
                low_p = struct.unpack(">I", data[55:59])[0] / 100
                close_p = struct.unpack(">I", data[59:63])[0] / 100
                volume = struct.unpack(">I", data[63:67])[0] if len(data) > 67 else 0
                change = round(ltp - close_p, 2)
                change_pct = round((change / close_p * 100), 2) if close_p else 0

                return {
                    "token": token,
                    "ltp": ltp,
                    "open": open_p,
                    "high": high_p,
                    "low": low_p,
                    "close": close_p,
                    "volume": volume,
                    "change": change,
                    "change_pct": change_pct,
                    "exchange": exchange,
                    "mode": "quote",
                    "timestamp": datetime.now().isoformat()
                }
        except Exception as e:
            logger.error(f"Binary parse error: {e}")
            return None

    def _send_heartbeat(self):
        try:
            if self.ws and self.connected:
                self.ws.send(json.dumps({"heartbeat": "ping"}))
                self.last_ping = datetime.now()
        except:
            pass

    def _ping_loop(self):
        while self._reconnect:
            time.sleep(25)
            self._send_heartbeat()

    def connect(self):
        headers = {
            "Authorization": self.auth_token,
            "x-api-key": "",
            "x-client-code": self.client_id,
            "x-feed-token": self.feed_token
        }
        self.ws = websocket.WebSocketApp(
            self.WS_URL,
            header=headers,
            on_open=self._on_open,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close
        )
        self._thread = threading.Thread(
            target=self.ws.run_forever,
            kwargs={"ping_interval": 20, "ping_timeout": 10},
            daemon=True
        )
        self._thread.start()
        # Ping thread
        self._ping_thread = threading.Thread(target=self._ping_loop, daemon=True)
        self._ping_thread.start()
        # Wait for connection
        time.sleep(2)
        return self.connected

    def subscribe(self, tokens_list, mode=2):
        """
        tokens_list: list of dicts {"exchangeType": 1, "tokens": ["26000", ...]}
        mode: 1=LTP, 2=Quote, 3=SnapQuote
        """
        payload = {
            "correlationID": "optionspulse",
            "action": 1,
            "params": {
                "mode": mode,
                "tokenList": tokens_list
            }
        }
        if self.ws and self.connected:
            self.ws.send(json.dumps(payload))
            # Register tokens
            for item in tokens_list:
                for t in item.get("tokens", []):
                    if t not in self.subscriptions:
                        self.subscriptions[t] = {}
            logger.info(f"Subscribed to {tokens_list}")
            return True
        return False

    def unsubscribe(self, tokens_list, mode=2):
        payload = {
            "correlationID": "optionspulse",
            "action": 0,
            "params": {
                "mode": mode,
                "tokenList": tokens_list
            }
        }
        if self.ws and self.connected:
            self.ws.send(json.dumps(payload))

    def get_ltp(self, token):
        data = self.subscriptions.get(str(token), {})
        return data.get("ltp", None)

    def get_quote(self, token):
        return self.subscriptions.get(str(token), {})

    def disconnect(self):
        self._reconnect = False
        if self.ws:
            self.ws.close()
        self.connected = False
