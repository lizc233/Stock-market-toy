import pandas as pd
import pytest

from quantagent.research.breadth import BreadthService, calculate_breadth


def test_breadth_uses_individual_averages_and_separate_coverage():
    dates = pd.date_range("2026-01-01", periods=70)
    frame = pd.DataFrame({"UP": range(100, 170), "DOWN": range(170, 100, -1), "NEW": [None] * 40 + list(range(30))}, index=dates)
    result = calculate_breadth(frame, ["UP", "DOWN", "NEW", "MISSING"])
    assert result["ma20"]["above"] == 2
    assert result["ma20"]["valid"] == 3
    assert result["ma60"]["valid"] == 2
    assert result["ma20"]["coverage"] == 75
    assert result["reliable"] is False
    assert result["state"] == "数据不足"
    assert result["missing"] == ["MISSING"]


def test_stale_stock_is_not_forward_filled_into_current_breadth():
    dates = pd.date_range("2026-01-01", periods=70)
    frame = pd.DataFrame({"UP": range(100, 170), "STALE": list(range(100, 169)) + [None]}, index=dates)
    result = calculate_breadth(frame, ["UP", "STALE"])
    assert result["ma20"]["valid"] == 1
    assert result["daily_valid"] == 1
    assert result["missing"] == ["STALE"]


def test_flat_market_is_neither_advancing_nor_above_average():
    frame = pd.DataFrame({"FLAT": [100] * 70}, index=pd.date_range("2026-01-01", periods=70))
    result = calculate_breadth(frame, ["FLAT"])
    assert result["ma20"]["percent"] == 0
    assert result["unchanged"] == 1
    assert result["ma20"]["change5_pp"] == 0


def test_no_prices_does_not_return_zero_breadth():
    with pytest.raises(ValueError, match="有效"):
        calculate_breadth(pd.DataFrame(index=pd.date_range("2026-01-01", periods=70)), ["MISSING"])


def test_failed_yahoo_probe_switches_to_fallback_and_caches(monkeypatch):
    import yfinance as yf

    service = BreadthService()
    calls = []
    prices = pd.DataFrame({"ONE": range(100, 170)}, index=pd.date_range("2026-01-01", periods=70))
    monkeypatch.setattr(service, "members", lambda universe: (["ONE"], "test"))
    monkeypatch.setattr(service, "fallback_closes", lambda universe, symbols: prices)

    def failed_probe(**kwargs):
        calls.append(kwargs["tickers"])
        return pd.DataFrame()

    monkeypatch.setattr(yf, "download", failed_probe)
    first = service.snapshot("nasdaq100")
    second = service.snapshot("nasdaq100")
    assert len(calls) == 1
    assert first["received"] == 1
    assert first["cached"] is False
    assert second["cached"] is True


def test_breadth_failure_is_cooled_down(monkeypatch):
    service = BreadthService()
    calls = []

    def unavailable(universe):
        calls.append(universe)
        raise ValueError("source unavailable")

    monkeypatch.setattr(service, "members", unavailable)
    with pytest.raises(ValueError):
        service.snapshot("nasdaq100")
    with pytest.raises(RuntimeError, match="冷却"):
        service.snapshot("nasdaq100")
    assert len(calls) == 1
