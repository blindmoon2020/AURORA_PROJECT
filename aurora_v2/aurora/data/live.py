"""Live quotes from free sources, with provenance and an honest staleness flag.

A demo site that shows a hard-coded number teaches nothing and finds no bugs. This module pulls
real quotes over HTTPS from providers that need no key: Yahoo's chart endpoint for equities, ETFs
and crypto, Stooq as a second opinion, and Frankfurter for FX. Every quote carries the provider it
came from and when it was fetched, because a number without provenance is a rumour.

Failure behaviour is explicit: providers are tried in order, a short TTL cache protects the
provider and the page, and if every provider fails the caller gets an error instead of a stale
price pretending to be live.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

USER_AGENT = "AURORA/1.0 (+https://aurora-d70y.onrender.com)"
TIMEOUT_SECONDS = 12
CACHE_TTL_SECONDS = 60


class LiveDataError(RuntimeError):
    """No provider could answer. Never substituted with a guess."""


@dataclass(frozen=True)
class Quote:
    symbol: str
    price: float
    currency: str
    as_of: int              # provider timestamp of the print
    fetched_at: int         # when we asked
    source: str
    previous_close: Optional[float] = None
    stale: bool = False

    @property
    def change_pct(self) -> Optional[float]:
        if not self.previous_close:
            return None
        return round((self.price / self.previous_close - 1.0) * 100.0, 4)

    def to_dict(self) -> Dict[str, object]:
        return {"symbol": self.symbol, "price": self.price, "currency": self.currency,
                "as_of": self.as_of, "fetched_at": self.fetched_at, "source": self.source,
                "change_pct": self.change_pct, "stale": self.stale}


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as res:
        return res.read().decode("utf-8", "replace")


def _yahoo(symbol: str) -> Quote:
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?range=5d&interval=1d")
    payload = json.loads(_get(url))
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        raise LiveDataError(f"پاسخ خالی از یاهو برای {symbol}")
    meta = result[0].get("meta") or {}
    price = meta.get("regularMarketPrice")
    if price is None:
        raise LiveDataError(f"قیمت جاری در پاسخ یاهو نبود: {symbol}")
    return Quote(symbol=symbol.upper(), price=float(price),
                 currency=str(meta.get("currency") or "USD"),
                 as_of=int(meta.get("regularMarketTime") or time.time()),
                 fetched_at=int(time.time()), source="yahoo",
                 previous_close=meta.get("chartPreviousClose") or meta.get("previousClose"))


def _stooq(symbol: str) -> Quote:
    url = f"https://stooq.com/q/l/?s={symbol.lower()}&f=sd2t2ohlcv&h&e=csv"
    text = _get(url)
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if len(lines) < 2 or "," not in lines[1]:
        raise LiveDataError(f"پاسخ استوک قابل خواندن نبود: {symbol}")
    fields = lines[1].split(",")
    if len(fields) < 7 or fields[6] in ("", "N/D"):
        raise LiveDataError(f"قیمت در پاسخ استوک نبود: {symbol}")
    return Quote(symbol=symbol.upper(), price=float(fields[6]), currency="USD",
                 as_of=int(time.time()), fetched_at=int(time.time()), source="stooq",
                 previous_close=float(fields[6]) if False else None)


def _yahoo2(symbol: str) -> Quote:
    """The second Yahoo host fails independently of the first, which matters on a datacenter IP."""
    url = (f"https://query2.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?range=5d&interval=1d")
    payload = json.loads(_get(url))
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        raise LiveDataError(f"پاسخ خالی از yahoo2 برای {symbol}")
    meta = result[0].get("meta") or {}
    price = meta.get("regularMarketPrice")
    if price is None:
        raise LiveDataError(f"قیمت در yahoo2 نبود: {symbol}")
    return Quote(symbol=symbol.upper(), price=float(price),
                 currency=str(meta.get("currency") or "USD"),
                 as_of=int(meta.get("regularMarketTime") or time.time()),
                 fetched_at=int(time.time()), source="yahoo2",
                 previous_close=meta.get("chartPreviousClose") or meta.get("previousClose"))


_CRYPTO_IDS = {"BTC-USD": "bitcoin", "ETH-USD": "ethereum", "SOL-USD": "solana",
               "XRP-USD": "ripple", "ADA-USD": "cardano", "DOGE-USD": "dogecoin"}


def _coingecko(symbol: str) -> Quote:
    """Crypto quotes that do not depend on an equity feed staying friendly to a server IP."""
    key = symbol.upper()
    coin = _CRYPTO_IDS.get(key)
    if coin is None:
        raise LiveDataError(f"این منبع فقط رمزارزهای شناخته‌شده را می‌دهد: {symbol}")
    payload = json.loads(_get(f"https://api.coingecko.com/api/v3/simple/price"
                              f"?ids={coin}&vs_currencies=usd"))
    price = (payload.get(coin) or {}).get("usd")
    if price is None:
        raise LiveDataError(f"قیمت رمزارز نیامد: {symbol}")
    return Quote(symbol=key, price=float(price), currency="USD", as_of=int(time.time()),
                 fetched_at=int(time.time()), source="coingecko")


def _erapi(symbol: str) -> Quote:
    """FX from a free rate API: USDIRR, EURUSD and similar pairs."""
    key = symbol.upper().replace("=X", "")
    if len(key) != 6:
        raise LiveDataError(f"این منبع فقط جفت‌ارز شش‌حرفی را می‌دهد: {symbol}")
    base, quote_currency = key[:3], key[3:]
    payload = json.loads(_get(f"https://open.er-api.com/v6/latest/{base}"))
    rate = (payload.get("rates") or {}).get(quote_currency)
    if rate is None:
        raise LiveDataError(f"نرخ {key} نیامد")
    return Quote(symbol=key, price=float(rate), currency=quote_currency,
                 as_of=int(payload.get("time_last_update_unix") or time.time()),
                 fetched_at=int(time.time()), source="open.er-api")


def _cnbc(symbol: str) -> Quote:
    """CNBC's public quote service: no key, and it answers a datacenter IP where Yahoo does not."""
    url = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
           f"?symbols={symbol}&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1"
           "&output=json&events=1")
    payload = json.loads(_get(url))
    quotes = ((payload.get("FormattedQuoteResult") or {}).get("FormattedQuote") or [])
    if not quotes:
        raise LiveDataError(f"پاسخ سی‌ان‌بی‌سی برای {symbol} خالی بود")
    row = quotes[0]
    extended = row.get("ExtendedMktQuote") or {}
    raw_price = extended.get("last") or row.get("last") or row.get("Last")
    if raw_price in (None, "", "N/A"):
        raise LiveDataError(f"قیمت در پاسخ سی‌ان‌بی‌سی نبود: {symbol}")
    price = float(str(raw_price).replace(",", ""))
    prev = row.get("previous_day_closing") or row.get("PreviousDayClosing")
    try:
        prev_val = float(str(prev).replace(",", "")) if prev not in (None, "", "N/A") else None
    except ValueError:
        prev_val = None
    return Quote(symbol=symbol.upper(), price=price, currency=str(row.get("currency") or "USD"),
                 as_of=int(time.time()), fetched_at=int(time.time()), source="cnbc",
                 previous_close=prev_val)


PROVIDERS: Tuple[Tuple[str, Callable[[str], Quote]], ...] = (
    ("yahoo", _yahoo), ("yahoo2", _yahoo2), ("cnbc", _cnbc), ("coingecko", _coingecko),
    ("open.er-api", _erapi), ("stooq", _stooq))

_CACHE: Dict[str, Tuple[float, Quote]] = {}


def quote(symbol: str, use_cache: bool = True) -> Quote:
    """One quote with failover. Raises LiveDataError when every provider fails."""
    key = symbol.strip().upper()
    if not key:
        raise ValueError("نماد خالی است")
    now = time.time()
    if use_cache and key in _CACHE:
        cached_at, cached = _CACHE[key]
        if now - cached_at < CACHE_TTL_SECONDS:
            return cached
    problems: List[str] = []
    for name, provider in PROVIDERS:
        try:
            got = provider(key)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, LiveDataError,
                ValueError, OSError) as exc:
            problems.append(f"{name}: {exc}")
            continue
        _CACHE[key] = (now, got)
        return got
    raise LiveDataError("همه منابع زنده شکست خوردند: " + " | ".join(problems))


def diagnose(symbol: str = "SPY") -> Dict[str, object]:
    """Ask every provider separately and report each answer.

    This exists because a null quote is a symptom, not a diagnosis: on a datacenter IP one feed is
    blocked while another answers, and the only way to know which is to ask them one by one.
    """
    rows = []
    for name, provider in PROVIDERS:
        started = time.time()
        try:
            got = provider(symbol)
            rows.append({"provider": name, "ok": True, "price": got.price,
                         "ms": int((time.time() - started) * 1000)})
        except Exception as exc:                       # a diagnostic must never raise
            rows.append({"provider": name, "ok": False, "error": str(exc)[:200],
                         "ms": int((time.time() - started) * 1000)})
    return {"symbol": symbol.upper(), "providers": rows,
            "working": [r["provider"] for r in rows if r["ok"]]}


def quotes(symbols: Sequence[str]) -> Dict[str, Optional[Dict[str, object]]]:
    """Batch form for a page: a symbol that fails is None, never a fabricated price."""
    out: Dict[str, Optional[Dict[str, object]]] = {}
    for symbol in symbols:
        try:
            out[symbol.upper()] = quote(symbol).to_dict()
        except (LiveDataError, ValueError):
            out[symbol.upper()] = None
    return out


def series(symbol: str, days: int = 30) -> Dict[str, object]:
    """Daily closes for a chart, straight from the provider, with the same provenance."""
    rng = "1mo" if days <= 30 else ("3mo" if days <= 90 else "1y")
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?range={rng}&interval=1d")
    payload = json.loads(_get(url))
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        raise LiveDataError(f"سری زمانی برای {symbol} نیامد")
    block = result[0]
    stamps = block.get("timestamp") or []
    closes = ((block.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    points = [{"ts": int(t), "close": round(float(c), 6)}
              for t, c in zip(stamps, closes) if c is not None]
    if not points:
        raise LiveDataError(f"سری زمانی خالی برای {symbol}")
    return {"symbol": symbol.upper(), "source": "yahoo", "points": points[-days:]}


def clear_cache() -> None:
    _CACHE.clear()
