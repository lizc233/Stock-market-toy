from datetime import date

import pandas as pd
import pytest

from quantagent.research.instruments import get_instrument
from quantagent.research.providers import SinaHistoryProvider, YahooHistoryProvider


START = date(2025, 1, 2)
END = date(2025, 1, 3)


def test_sina_reuses_existing_fetch_contract_and_preserves_raw_rows():
    calls = []
    fixture = pd.DataFrame({"date": [START, START], "close": [100, 101]})

    def fetcher(**kwargs):
        calls.append(kwargs)
        return fixture

    result = SinaHistoryProvider(fetcher).fetch_daily(get_instrument("^NDX"), START, END, "price_index")
    assert calls == [{"symbol": ".NDX"}]
    assert len(result.raw_rows) == 2
    assert result.price_basis == "price_index"
    assert result.provider_revision is None
    assert result.fetched_at.tzinfo is not None


def test_yahoo_preserves_price_index_and_exclusive_end():
    calls = []
    columns = pd.MultiIndex.from_product([["Open", "Close", "High", "Low", "Volume"], ["^NDX"]])
    fixture = pd.DataFrame([[99, 100, 101, 98, 12]], columns=columns, index=pd.to_datetime([START]))

    def fetcher(**kwargs):
        calls.append(kwargs)
        return fixture

    result = YahooHistoryProvider(fetcher=fetcher).fetch_daily(get_instrument("^NDX"), START, END, "price_index")
    assert calls[0]["auto_adjust"] is False
    assert calls[0]["end"] == "2025-01-04"
    assert result.raw_rows.iloc[0]["close"] == 100
    assert "date" in result.raw_rows


@pytest.mark.parametrize("provider", [SinaHistoryProvider, YahooHistoryProvider])
def test_no_rows_and_timeouts_are_not_synthetic_data(provider):
    with pytest.raises(ValueError):
        provider(fetcher=lambda **kwargs: pd.DataFrame()).fetch_daily(get_instrument("^NDX"), START, END, "price_index")

    def timeout(**kwargs):
        raise TimeoutError("fixture timeout")

    with pytest.raises(TimeoutError):
        provider(fetcher=timeout).fetch_daily(get_instrument("^NDX"), START, END, "price_index")


@pytest.mark.parametrize("provider", [SinaHistoryProvider, YahooHistoryProvider])
def test_total_return_cannot_be_substituted(provider):
    with pytest.raises(ValueError, match="总回报"):
        provider().fetch_daily(get_instrument("^NDX"), START, END, "total_return")
