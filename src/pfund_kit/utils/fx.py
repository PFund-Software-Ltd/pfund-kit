"""Historical daily exchange rates for reporting, expressed as quote per base."""

import json
import math
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pfund_kit.paths import ProjectPaths

_CRYPTO = {"BTC", "ETH", "USDT"}
_DAY = timedelta(days=1)
_CACHE = ProjectPaths("pfund-kit").cache_path / "fx.sqlite3"


def _request(url, **params):
    request = Request(f"{url}?{urlencode(params)}", headers={"User-Agent": "pfund-kit"})
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def _fetch(currency: str, start: date, end: date) -> dict[date, float]:
    """Fetch USD per unit of currency, including both endpoints."""
    if currency in _CRYPTO:
        candles = _request(
            f"https://api.exchange.coinbase.com/products/{currency}-USD/candles",
            start=start.isoformat(),
            end=(end + _DAY).isoformat(),
            granularity=86400,
        )
        return {datetime.fromtimestamp(c[0], UTC).date(): float(c[4]) for c in candles}

    rows = _request(
        "https://api.frankfurter.dev/v2/rates",
        **{
            "base": "USD",
            "quotes": currency,
            "from": start.isoformat(),
            "to": end.isoformat(),
        },
    )
    return {
        date.fromisoformat(row["date"]): 1 / float(row["rate"])
        for row in rows
        if row["base"] == "USD" and row["quote"] == currency
    }


def _usd_rates(
    db: sqlite3.Connection, currency: str, days: list[date]
) -> dict[date, float]:
    if currency == "USD":
        return dict.fromkeys(days, 1.0)

    rates = {
        date.fromisoformat(day): rate
        for day, rate in db.execute(
            "SELECT day, rate FROM rates WHERE currency = ? AND day BETWEEN ? AND ?",
            (currency, days[0].isoformat(), days[-1].isoformat()),
        )
    }
    missing = [day for day in days if day not in rates]
    while missing:
        start = missing[0]
        # Leave room for the inclusive end candle in Coinbase's 300-candle limit.
        end = min(start + 298 * _DAY, missing[-1])
        lookback = 0 if currency in _CRYPTO else 7
        try:
            observed = _fetch(currency, start - lookback * _DAY, end)
        except (
            OSError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            ZeroDivisionError,
        ) as exc:
            raise ValueError(
                f"Could not load {currency}/USD rates for {start} to {end}: {exc}"
            ) from exc
        batch = []
        for day in missing:
            if day > end:
                break
            # Carry fiat reference rates through holidays using only earlier observations.
            for offset in range(lookback + 1):
                rate = observed.get(day - offset * _DAY)
                if rate is not None:
                    break
            if rate is None or not math.isfinite(rate) or rate <= 0:
                raise ValueError(f"No valid {currency}/USD rate for {day}.")
            rates[day] = rate
            batch.append((currency, day.isoformat(), rate))
        with db:
            db.executemany("INSERT OR IGNORE INTO rates VALUES (?, ?, ?)", batch)
        missing = missing[len(batch) :]
    return rates


def get_fx_rates(
    base: str, quote: str, start_date: date | str, end_date: date | str
) -> dict[date, float]:
    """Return quote units per base unit for each completed UTC day, inclusive.

    Accept dates or ISO date strings. Cross through USD using Frankfurter fiat
    reference rates and Coinbase BTC, ETH and USDT daily closes. Fiat gaps can
    use the preceding seven days. Crypto requires an exact daily close.
    """
    base, quote = base.upper(), quote.upper()
    for code in (base, quote):
        if not code.isascii() or not code.isalpha() or len(code) not in (3, 4):
            raise ValueError(f"Invalid currency code {code!r}.")
    start = date.fromisoformat(str(start_date))
    end = date.fromisoformat(str(end_date))
    if start > end:
        raise ValueError("start_date must be on or before end_date.")
    days = [start + i * _DAY for i in range((end - start).days + 1)]
    if base == quote:
        return dict.fromkeys(days, 1.0)
    if end >= datetime.now(UTC).date():
        raise ValueError("Historical FX conversion requires completed UTC days.")
    _CACHE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(_CACHE)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS rates (currency TEXT, day TEXT, rate REAL, PRIMARY KEY(currency, day))"
        )
        source = _usd_rates(db, base, days)
        target = _usd_rates(db, quote, days)
    return {day: source[day] / target[day] for day in days}


def convert_currency(amount: float, base: str, quote: str, day: date | str) -> float:
    """Convert an amount using the historical daily rate."""
    return amount * next(iter(get_fx_rates(base, quote, day, day).values()))
