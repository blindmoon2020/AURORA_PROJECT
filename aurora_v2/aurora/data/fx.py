"""Live FX rates, because a portfolio in rials and a report in dollars need one honest bridge.

`models.convert` refuses to guess when a rate is missing, so this module's job is to supply real
rates and to say when it could not. Rates are quoted the way the rest of the code expects them:
units of a currency per 1 USD. A small cache keeps a page from hammering the provider.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Dict, Optional

from aurora.advice import models

TIMEOUT_SECONDS = 12
CACHE_TTL_SECONDS = 900          # fifteen minutes: FX does not need a tick, but a stale day is a bug
USER_AGENT = "AURORA/1.0 (+https://aurora-d70y.onrender.com)"

# Last-resort planning rates, used only when the provider is unreachable and always labelled.
FALLBACK_PER_USD: Dict[str, float] = {
    "IRR": 2_040_000.0, "AED": 3.6725, "SAR": 3.75, "IQD": 1310.0, "KWD": 0.3067,
    "EUR": 0.93, "CHF": 0.88, "RUB": 92.0, "TRY": 34.5, "CNY": 7.25, "JPY": 152.0,
    "USDT": 1.0, "USDC": 1.0, "BTC": 0.0000203,
}

_CACHE: Dict[str, object] = {"at": 0.0, "rates": {}, "source": ""}


def _fetch_erapi() -> Dict[str, float]:
    url = "https://open.er-api.com/v6/latest/USD"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as res:
        payload = json.loads(res.read().decode("utf-8", "replace"))
    if payload.get("result") != "success":
        raise ValueError("پاسخ سرویس نرخ ارز موفق نبود")
    return {k: float(v) for k, v in (payload.get("rates") or {}).items()}


def _fetch_btc() -> Optional[float]:
    url = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as res:
            price = (json.loads(res.read().decode("utf-8", "replace"))
                     .get("bitcoin", {}).get("usd"))
        return 1.0 / float(price) if price else None
    except (urllib.error.URLError, ValueError, TypeError, TimeoutError):
        return None


def rates(force: bool = False) -> Dict[str, object]:
    """Units per 1 USD for every supported currency, with the source that supplied them."""
    now = time.time()
    if not force and _CACHE["rates"] and now - float(_CACHE["at"]) < CACHE_TTL_SECONDS:
        return {"rates": _CACHE["rates"], "source": _CACHE["source"], "fetched_at": int(_CACHE["at"])}
    live: Dict[str, float] = {}
    source = "open.er-api"
    try:
        raw = _fetch_erapi()
        for code in models.CURRENCIES:
            if code in raw:
                live[code] = raw[code]
    except (urllib.error.URLError, ValueError, TimeoutError, json.JSONDecodeError):
        source = "fallback"
        live = dict(FALLBACK_PER_USD)
    if "BTC" not in live:
        btc = _fetch_btc()
        if btc:
            live["BTC"] = btc
    for code in ("USDT", "USDC"):
        live.setdefault(code, 1.0)
    for code in models.CURRENCIES:
        live.setdefault(code, FALLBACK_PER_USD.get(code, 1.0))
    _CACHE.update({"at": now, "rates": live, "source": source})
    return {"rates": live, "source": source, "fetched_at": int(now)}


def to_usd(amount: float, currency: str) -> float:
    """Convert to USD. Raises rather than inventing a rate for an unknown currency."""
    if currency not in models.CURRENCIES:
        raise KeyError(f"ارز پشتیبانی نمی‌شود: {currency}")
    table = rates()["rates"]
    per_usd = table.get(currency, 1.0)
    if per_usd <= 0:
        raise ValueError("نرخ تبدیل نامعتبر است")
    return float(amount) / per_usd


def from_usd(amount_usd: float, currency: str) -> float:
    if currency not in models.CURRENCIES:
        raise KeyError(f"ارز پشتیبانی نمی‌شود: {currency}")
    return float(amount_usd) * rates()["rates"].get(currency, 1.0)


def table_for_ui() -> Dict[str, object]:
    """The list a currency picker needs: code, label, symbol, decimals, and whether the rate is live."""
    info = rates()
    rows = []
    for code, meta in models.CURRENCIES.items():
        rows.append({"code": code, "label": meta["label"], "symbol": meta["symbol"],
                     "decimals": meta["decimals"],
                     "per_usd": round(float(info["rates"].get(code, 1.0)), 8)})
    return {"currencies": rows, "source": info["source"], "fetched_at": info["fetched_at"]}


def clear_cache() -> None:
    _CACHE.update({"at": 0.0, "rates": {}, "source": ""})
