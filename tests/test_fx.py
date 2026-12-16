from datetime import date, timedelta

import pytest

from pfund_kit.utils import fx

DAY = date(2024, 1, 1)


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(fx, "_CACHE", tmp_path / "rates.db")
    monkeypatch.setattr(
        fx, "_request", lambda *a, **kw: pytest.fail("Unexpected request")
    )


def test_identity():
    assert fx.get_fx_rates("usd", "USD", DAY, DAY) == {DAY: 1.0}


def test_cross_and_reverse_from_cache(monkeypatch):
    def request(url, **params):
        if "coinbase" in url:
            assert "USDT-USD" in url
            return [[1704067200, 0, 0, 0, 0.99, 0]]
        return [{"date": "2024-01-01", "base": "USD", "quote": "CAD", "rate": 1.4}]

    with monkeypatch.context() as patch:
        patch.setattr(fx, "_request", request)
        assert fx.convert_currency(100, "USDT", "CAD", "2024-01-01") == pytest.approx(
            138.6
        )
    assert fx.convert_currency(138.6, "CAD", "USDT", DAY) == pytest.approx(100)


def test_fiat_holiday_and_no_lookahead(monkeypatch):
    monkeypatch.setattr(fx, "_fetch", lambda *args: {DAY: 1.1})
    assert fx.convert_currency(1, "EUR", "USD", DAY + timedelta(days=2)) == 1.1
    for offset in (-1, 8):
        with pytest.raises(ValueError, match="EUR/USD"):
            fx.convert_currency(1, "EUR", "USD", DAY + timedelta(days=offset))


def test_crypto_missing_close(monkeypatch):
    monkeypatch.setattr(fx, "_fetch", lambda *args: {DAY: 40000})
    with pytest.raises(ValueError, match="BTC/USD"):
        fx.get_fx_rates("BTC", "USD", DAY, DAY + timedelta(days=1))


def test_pagination(monkeypatch):
    def fetch(currency, start, end):
        assert (end - start).days <= 298
        return {start + timedelta(days=i): 2000 for i in range((end - start).days + 1)}

    monkeypatch.setattr(fx, "_fetch", fetch)
    rates = fx.get_fx_rates("USD", "ETH", DAY, DAY + timedelta(days=600))
    assert len(rates) == 601
    assert set(rates.values()) == {0.0005}
