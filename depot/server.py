"""Mein Depot: small server for the Home Assistant add-on.

Serves the single-page app, keeps the portfolio in /data/depot.json
(included in Home Assistant backups) and fetches quotes from Yahoo Finance.
Only the Python standard library is used.
"""
import json
import os
import re
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8099"))
DATA_DIR = os.environ.get("DATA_DIR", "/data")
STATE_FILE = os.path.join(DATA_DIR, "depot.json")
SYMBOL_FILE = os.path.join(DATA_DIR, "symbols.json")
APP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
# Preferred listings for EUR prices: Xetra, Frankfurt, Stuttgart, Tradegate-like, then others.
PREFERRED_SUFFIXES = [".DE", ".F", ".SG", ".DU", ".MU", ".BE", ".HM", ".AS", ".PA", ".MI", ".VI"]
MAX_STATE = 5 * 1024 * 1024
_quote_cache = {}


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_atomic(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def _candidates(isin):
    """Yahoo symbols for an ISIN, best EUR listings first."""
    url = "https://query2.finance.yahoo.com/v1/finance/search?" + urllib.parse.urlencode(
        {"q": isin, "quotesCount": 15, "newsCount": 0, "listsCount": 0})
    quotes = _get_json(url).get("quotes", [])
    syms = [q.get("symbol") for q in quotes if q.get("symbol")]

    def rank(sym):
        for i, suf in enumerate(PREFERRED_SUFFIXES):
            if sym.endswith(suf):
                return i
        return len(PREFERRED_SUFFIXES) + (0 if "." not in sym else 1)
    return sorted(dict.fromkeys(syms), key=rank)


def _chart(symbol):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1y&interval=1d" % urllib.parse.quote(symbol)
    res = _get_json(url)["chart"]["result"][0]
    meta = res.get("meta", {})
    ts = res.get("timestamp") or []
    closes = (res.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    hist = []
    for t, c in zip(ts, closes):
        if c:
            hist.append({"d": datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d"), "p": round(float(c), 4)})
    price = meta.get("regularMarketPrice") or (hist[-1]["p"] if hist else None)
    when = meta.get("regularMarketTime")
    date = datetime.fromtimestamp(when, timezone.utc).strftime("%Y-%m-%d") if when else (hist[-1]["d"] if hist else None)
    currency = meta.get("currency")
    if currency == "GBp":  # London quotes in pence
        price = price / 100 if price else price
        hist = [{"d": h["d"], "p": h["p"] / 100} for h in hist]
        currency = "GBP"
    return {"symbol": symbol, "currency": currency, "price": price, "date": date, "hist": hist}


def quote(isin):
    hit = _quote_cache.get(isin)
    if hit and time.time() - hit[0] < 900:
        return hit[1]
    symbols = _read_json(SYMBOL_FILE, {})
    tried = []
    order = ([symbols[isin]] if isin in symbols else []) + [s for s in _candidates(isin) if s != symbols.get(isin)]
    fallback = None
    for sym in order[:6]:
        try:
            q = _chart(sym)
        except Exception as e:  # try the next listing
            tried.append("%s: %s" % (sym, e))
            continue
        if not q["price"]:
            continue
        if q["currency"] == "EUR":
            symbols[isin] = sym
            _write_atomic(SYMBOL_FILE, json.dumps(symbols))
            _quote_cache[isin] = (time.time(), q)
            return q
        fallback = fallback or q
    if fallback:
        return {"error": "Kein Euro-Kurs gefunden (nur %s)" % fallback["currency"], "symbol": fallback["symbol"]}
    return {"error": "Kein Kurs gefunden", "tried": tried}


class Handler(BaseHTTPRequestHandler):
    server_version = "MeinDepot/0.1"

    def log_message(self, fmt, *args):
        print("%s %s" % (self.command, self.path.split("?")[0]))

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path)
        m = re.search(r"/api/(state|quote)$", path.path.rstrip("/"))
        if m:
            name = m.group(1)
            if name == "state":
                return self._send(200, json.dumps(_read_json(STATE_FILE, {})))
            if name == "quote":
                isin = (urllib.parse.parse_qs(path.query).get("isin") or [""])[0].upper()
                if not ISIN_RE.match(isin):
                    return self._send(400, json.dumps({"error": "Ungültige ISIN"}))
                try:
                    q = quote(isin)
                except Exception as e:
                    q = {"error": str(e)}
                return self._send(502 if "error" in q else 200, json.dumps(q))
        with open(APP_FILE, "rb") as f:
            return self._send(200, f.read(), "text/html; charset=utf-8")

    def do_PUT(self):
        if not self.path.split("?")[0].rstrip("/").endswith("/api/state"):
            return self._send(404, json.dumps({"error": "unbekannt"}))
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_STATE:
            return self._send(413, json.dumps({"error": "Zu groß"}))
        raw = self.rfile.read(n).decode("utf-8")
        try:
            state = json.loads(raw)
            assert isinstance(state, dict) and isinstance(state.get("tx"), list)
        except Exception:
            return self._send(400, json.dumps({"error": "Ungültige Daten"}))
        _write_atomic(STATE_FILE, raw)
        return self._send(200, json.dumps({"ok": True}))


if __name__ == "__main__":
    print("Mein Depot läuft auf Port %d, Daten in %s" % (PORT, STATE_FILE))
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
