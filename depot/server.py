"""Mein Depot: small server for the Home Assistant add-on.

Serves the single-page app, keeps the portfolio in /data/depot.json
(included in Home Assistant backups) and fetches live quotes from Tradegate and daily history from Yahoo Finance or onvista.
Only the Python standard library is used.
"""
import http.cookiejar
import json
import os
import threading
import re
import tempfile
import time
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8099"))
DATA_DIR = os.environ.get("DATA_DIR", "/data")
STATE_FILE = os.path.join(DATA_DIR, "depot.json")
SYMBOL_FILE = os.path.join(DATA_DIR, "symbols.json")
HIST_DIR = os.path.join(DATA_DIR, "hist")
APP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
# Preferred listings for EUR prices: Xetra, Frankfurt, Stuttgart, Tradegate-like, then others.
PREFERRED_SUFFIXES = [".DE", ".F", ".SG", ".DU", ".MU", ".BE", ".HM", ".AS", ".PA", ".MI", ".VI"]
MAX_STATE = 5 * 1024 * 1024
ADVICE_FILE = os.path.join(DATA_DIR, "advice.json")
OPTIONS_FILE = os.path.join(DATA_DIR, "options.json")
ADVICE_MODEL = "claude-opus-5-5"
_quote_cache = {}
_advice_lock = threading.Lock()
_advice_job = {"running": False}

ADVICE_SYSTEM = (
    "Du bist ein unabhängiger, nüchterner Wertpapieranalyst und schreibst auf Deutsch für einen "
    "deutschen Privatanleger mit Depot bei der ING. Du recherchierst mit der Websuche aktuelle Nachrichten, "
    "Kursentwicklungen und Einschätzungen zu seinen Positionen und gibst klare, begründete Empfehlungen. "
    "Du erfindest keine Zahlen; was du nicht findest, benennst du. Du beachtest deutsches Steuerrecht "
    "(Abgeltungsteuer, Sparerpauschbetrag, getrennter Verlusttopf für Aktien, Teilfreistellung bei ETFs)."
)


def api_key():
    key = (_read_json(OPTIONS_FILE, {}) or {}).get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")
    return key.strip() if key else None


def _run_advice(prompt):
    """Runs one portfolio analysis with web search and stores the result in /data/advice.json."""
    try:
        import anthropic  # imported lazily so the app also starts without the package
    except ImportError:
        _write_atomic(ADVICE_FILE, json.dumps({"status": "error", "error": "Python-Paket anthropic fehlt."}))
        _advice_job["running"] = False
        return
    started = datetime.now(timezone.utc).isoformat()
    try:
        client = anthropic.Anthropic(api_key=api_key(), timeout=600)
        messages = [{"role": "user", "content": prompt}]
        resp = None
        for _ in range(5):  # resume paused server-tool turns
            with client.beta.messages.stream(
                model=ADVICE_MODEL,
                max_tokens=32000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": "medium"},
                system=ADVICE_SYSTEM,
                tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 12}],
                messages=messages,
            ) as stream:
                resp = stream.get_final_message()
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            break
        if resp.stop_reason == "refusal":
            raise RuntimeError("Claude hat die Anfrage abgelehnt.")
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        sources = []
        for b in resp.content:
            for c in (getattr(b, "citations", None) or []):
                url = getattr(c, "url", None)
                if url and url.startswith("https://") and url not in [x["url"] for x in sources]:
                    sources.append({"url": url, "title": getattr(c, "title", None) or url})
        result = {"status": "done", "text": text, "sources": sources[:20], "started": started,
                  "finished": datetime.now(timezone.utc).isoformat(), "model": resp.model}
    except anthropic.AuthenticationError:
        result = {"status": "error", "error": "Der API-Schlüssel wurde nicht akzeptiert. Bitte in der Add-on-Konfiguration prüfen."}
    except anthropic.RateLimitError:
        result = {"status": "error", "error": "Zu viele Anfragen. Bitte in einer Minute erneut versuchen."}
    except anthropic.APIConnectionError:
        result = {"status": "error", "error": "Keine Verbindung zur Claude-API."}
    except anthropic.APIStatusError as e:
        result = {"status": "error", "error": "Fehler der Claude-API (%s): %s" % (e.status_code, e.message)}
    except Exception as e:
        result = {"status": "error", "error": str(e)}
    if result["status"] == "error":
        old = _read_json(ADVICE_FILE, {})
        result = {**{k: v for k, v in old.items() if k in ("text", "sources", "finished")}, **result}
    _write_atomic(ADVICE_FILE, json.dumps(result))
    _advice_job["running"] = False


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


_cookies = http.cookiejar.CookieJar()
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_cookies))
_yahoo = {"crumb": None, "blocked_until": 0.0, "last": 0.0}
_yahoo_lock = threading.Lock()


class YahooBlocked(Exception):
    pass


def _http(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,text/plain,*/*",
                                               "Accept-Language": "de-DE,de;q=0.9,en;q=0.8"})
    with _opener.open(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _yahoo_json(url):
    """Yahoo request with cookie + crumb, one at a time, and a 30-minute pause after HTTP 429."""
    with _yahoo_lock:
        if time.time() < _yahoo["blocked_until"]:
            raise YahooBlocked("Yahoo Finance pausiert bis %s" % datetime.fromtimestamp(_yahoo["blocked_until"]).strftime("%H:%M"))
        wait = 1.5 - (time.time() - _yahoo["last"])
        if wait > 0:
            time.sleep(wait)
        try:
            if not _yahoo["crumb"]:
                try:
                    _http("https://fc.yahoo.com/", timeout=10)
                except Exception:
                    pass  # only needed for the cookie, usually answers 404
                _yahoo["crumb"] = _http("https://query2.finance.yahoo.com/v1/test/getcrumb", timeout=10).strip() or None
            sep = "&" if "?" in url else "?"
            full = url + (sep + "crumb=" + urllib.parse.quote(_yahoo["crumb"]) if _yahoo["crumb"] else "")
            return json.loads(_http(full))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                _yahoo["blocked_until"] = time.time() + 1800
                raise YahooBlocked("Yahoo Finance: zu viele Anfragen, Pause 30 Minuten")
            if e.code in (401, 403):
                _yahoo["crumb"] = None
            raise
        finally:
            _yahoo["last"] = time.time()


def _get_json(url):
    return _yahoo_json(url)


def _num(v):
    """Tradegate mixes JSON numbers and German strings like "1.234,56"."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(".", "").replace(",", ".") if "," in str(v) else str(v).strip()
    try:
        return float(s)
    except ValueError:
        return None


def tradegate(isin):
    """Live EUR quote from Tradegate (no key, one small request)."""
    data = json.loads(_http("https://www.tradegatebsx.com/refresh.php?isin=" + isin, timeout=10))
    last = _num(data.get("last")) or _num(data.get("bid"))
    if not last:
        return None
    now = datetime.now(timezone.utc)
    return {"price": last, "prev": _num(data.get("close")), "date": now.astimezone().strftime("%Y-%m-%d"),
            "time": now.isoformat(), "currency": "EUR", "source": "Tradegate"}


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
    prev = meta.get("regularMarketPreviousClose") or meta.get("previousClose")
    if not prev and hist:
        prev = hist[-2]["p"] if len(hist) > 1 and hist[-1]["d"] == date else hist[-1]["p"]
    if prev and meta.get("currency") == "GBp":
        prev = prev / 100
    return {"symbol": symbol, "currency": currency, "price": price, "prev": prev, "date": date,
            "time": datetime.fromtimestamp(when, timezone.utc).isoformat() if when else None, "hist": hist}


def _yahoo_quote(isin):
    symbols = _read_json(SYMBOL_FILE, {})
    order = ([symbols[isin]] if isin in symbols else []) + [s for s in _candidates(isin) if s != symbols.get(isin)]
    for sym in order[:4]:
        try:
            q = _chart(sym)
        except YahooBlocked:
            raise
        except Exception:
            continue
        if q["price"] and q["currency"] == "EUR":
            if symbols.get(isin) != sym:
                symbols[isin] = sym
                _write_atomic(SYMBOL_FILE, json.dumps(symbols))
            return q
    return None


PROBE_HOSTS = {"api.onvista.de", "www.onvista.de", "stooq.com", "www.ls-tc.de", "api.boerse-frankfurt.de",
               "www.tradegatebsx.com", "query1.finance.yahoo.com", "query2.finance.yahoo.com", "www.ariva.de"}
def _shape(v, depth=0):
    if isinstance(v, dict):
        return {k: _shape(x, depth + 1) for k, x in v.items()} if depth < 5 else "{...}"
    if isinstance(v, list):
        return {"len": len(v), "first": _shape(v[0], depth + 1), "last": _shape(v[-1], depth + 1)} if v else []
    return v


_hist_status = {}  # isin -> {"tried": ts, "source": ..., "error": ...}
HIST_RETRY = 1800  # seconds between attempts while no history could be fetched


def _onvista_json(url):
    return json.loads(_http(url, timeout=15))


def _onvista_history(isin):
    """12-month daily closes from onvista (no key), preferring a EUR listing."""
    found = _onvista_json("https://api.onvista.de/api/v1/instruments/query?" +
                          urllib.parse.urlencode({"searchValue": isin, "limit": 5}))
    items = found.get("list") or found.get("instrumentList", {}).get("list") or []
    inst = next((i for i in items if (i.get("isin") or "").upper() == isin), items[0] if items else None)
    if not inst:
        raise ValueError("onvista: ISIN nicht gefunden")
    etype, evalue = inst.get("entityType"), inst.get("entityValue")
    notation = None
    try:
        snap = _onvista_json("https://api.onvista.de/api/v1/instruments/%s/%s/snapshot" % (etype, evalue))
        quotes = (snap.get("quoteList") or {}).get("list") or []
        def rank(q):
            name = ((q.get("market") or {}).get("name") or "").lower()
            eur = (q.get("isoCurrency") or q.get("currency") or "") == "EUR"
            pref = next((i for i, m in enumerate(("xetra", "tradegate", "frankfurt", "stuttgart", "gettex")) if m in name), 9)
            return (0 if eur else 1, pref)
        if quotes:
            notation = sorted(quotes, key=rank)[0].get("market", {}).get("idNotation") or sorted(quotes, key=rank)[0].get("idNotation")
        notation = notation or (snap.get("quote") or {}).get("market", {}).get("idNotation") or (snap.get("quote") or {}).get("idNotation")
    except Exception:
        pass
    end = datetime.now(timezone.utc)
    params = {"resolution": "1D", "startDate": (end.replace(year=end.year - 1)).strftime("%Y-%m-%d"),
              "endDate": end.strftime("%Y-%m-%d")}
    if notation:
        params["idNotation"] = notation
    data = _onvista_json("https://api.onvista.de/api/v1/instruments/%s/%s/chart_history?%s" %
                         (etype, evalue, urllib.parse.urlencode(params)))
    times, closes = data.get("datetimeLast") or [], data.get("last") or []
    hist = {}
    for t, c in zip(times, closes):
        if c:
            hist[datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")] = round(float(c), 4)
    return [{"d": d, "p": p} for d, p in sorted(hist.items())]


def history(isin, force=False):
    """12-month daily history, fetched at most once per day per security (Yahoo, then onvista)."""
    path = os.path.join(HIST_DIR, isin + ".json")
    cached = _read_json(path, None)
    today = datetime.now().strftime("%Y-%m-%d")
    if cached and cached.get("fetched") == today and cached.get("hist") and not force:
        return cached["hist"]
    st = _hist_status.get(isin, {})
    if not force and time.time() - st.get("tried", 0) < HIST_RETRY:
        return cached.get("hist", []) if cached else []
    errors, hist, source = [], [], None
    try:
        q = _yahoo_quote(isin)
        if q and q.get("hist"):
            hist, source = q["hist"], "Yahoo Finance (%s)" % q["symbol"]
        else:
            errors.append("Yahoo: kein Euro-Kursverlauf gefunden")
    except Exception as e:
        errors.append("Yahoo: %s" % e)
    if len(hist) < 30:
        try:
            oh = _onvista_history(isin)
            if len(oh) > len(hist):
                hist, source = oh, "onvista"
            elif not oh:
                errors.append("onvista: leerer Kursverlauf")
        except Exception as e:
            errors.append("onvista: %s" % e)
    _hist_status[isin] = {"tried": time.time(), "source": source, "points": len(hist), "errors": errors}
    if hist:
        _write_atomic(path, json.dumps({"fetched": today, "source": source, "hist": hist}))
        return hist
    print("Kein Kursverlauf für %s: %s" % (isin, "; ".join(errors)))
    return cached.get("hist", []) if cached else []


def quote(isin, with_hist=False):
    hit = _quote_cache.get(isin)
    if hit and time.time() - hit[0] < 300 and not with_hist:
        return hit[1]
    q, errors = None, []
    try:
        q = tradegate(isin)
    except Exception as e:
        errors.append("Tradegate: %s" % e)
    if not q:
        try:
            yq = _yahoo_quote(isin)
            if yq:
                q = {k: yq[k] for k in ("price", "prev", "date", "time", "currency", "symbol")}
                q["source"] = "Yahoo Finance"
        except Exception as e:
            errors.append(str(e))
    if not q:
        return {"error": "Kein Kurs gefunden", "details": errors}
    try:
        q["hist"] = history(isin) if with_hist else []
    except Exception:
        q["hist"] = []
    _quote_cache[isin] = (time.time(), {**q, "hist": []})
    return q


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
        m = re.search(r"/api/(state|quote|advice|diag)$", path.path.rstrip("/"))
        if m:
            name = m.group(1)
            if name == "state":
                return self._send(200, json.dumps(_read_json(STATE_FILE, {})))
            if name == "advice":
                info = _read_json(ADVICE_FILE, {})
                info.update({"enabled": bool(api_key()), "running": _advice_job["running"]})
                return self._send(200, json.dumps(info))
            if name == "diag":
                isin = (urllib.parse.parse_qs(path.query).get("isin") or [""])[0].upper()
                out = {"yahoo_paused_until": _yahoo["blocked_until"] and datetime.fromtimestamp(_yahoo["blocked_until"]).isoformat(),
                       "status": _hist_status}
                probe = (urllib.parse.parse_qs(path.query).get("url") or [""])[0]
                if probe:
                    host = urllib.parse.urlparse(probe).hostname or ""
                    if host not in PROBE_HOSTS:
                        return self._send(400, json.dumps({"error": "Host nicht erlaubt"}))
                    try:
                        req = urllib.request.Request(probe, headers={"User-Agent": UA, "Accept": "application/json,text/csv,text/html,*/*",
                                                                     "Accept-Language": "de-DE,de;q=0.9", "Referer": "https://%s/" % host})
                        with urllib.request.urlopen(req, timeout=15) as r:
                            raw = r.read().decode("utf-8", "replace")
                        try:
                            out["probe"] = {"status": 200, "shape": _shape(json.loads(raw))}
                        except ValueError:
                            out["probe"] = {"status": 200, "body": raw[:4000]}
                    except urllib.error.HTTPError as e:
                        out["probe"] = {"status": e.code, "body": e.read(1500).decode("utf-8", "replace")}
                    except Exception as e:
                        out["probe"] = {"error": str(e)}
                    return self._send(200, json.dumps(out, default=str))
                if ISIN_RE.match(isin):
                    h = history(isin, force=True)
                    out["test"] = {"isin": isin, "points": len(h), "first": h[:1], "last": h[-1:], **_hist_status.get(isin, {})}
                return self._send(200, json.dumps(out, default=str))
            if name == "quote":
                isin = (urllib.parse.parse_qs(path.query).get("isin") or [""])[0].upper()
                if not ISIN_RE.match(isin):
                    return self._send(400, json.dumps({"error": "Ungültige ISIN"}))
                try:
                    q = quote(isin, (urllib.parse.parse_qs(path.query).get("hist") or ["0"])[0] == "1")
                except Exception as e:
                    q = {"error": str(e)}
                return self._send(502 if "error" in q else 200, json.dumps(q))
        with open(APP_FILE, "rb") as f:
            return self._send(200, f.read(), "text/html; charset=utf-8")

    def do_POST(self):
        if not self.path.split("?")[0].rstrip("/").endswith("/api/advice"):
            return self._send(404, json.dumps({"error": "unbekannt"}))
        if not api_key():
            return self._send(400, json.dumps({"error": "Kein API-Schlüssel konfiguriert"}))
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > 200000:
            return self._send(413, json.dumps({"error": "Zu groß"}))
        try:
            prompt = json.loads(self.rfile.read(n).decode("utf-8"))["prompt"]
            assert isinstance(prompt, str) and prompt.strip()
        except Exception:
            return self._send(400, json.dumps({"error": "Ungültige Anfrage"}))
        with _advice_lock:
            if _advice_job["running"]:
                return self._send(409, json.dumps({"error": "Analyse läuft bereits"}))
            _advice_job["running"] = True
        threading.Thread(target=_run_advice, args=(prompt,), daemon=True).start()
        return self._send(202, json.dumps({"ok": True}))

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
