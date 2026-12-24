import pandas as pd
import pytest

from quantagent.research.yahoo_gateway import YahooGateway, YahooRequestError, failure_category


def frame(value=100):
    return pd.DataFrame({"Close": [float(value)]}, index=pd.DatetimeIndex(["2025-01-02"]))


def test_shared_admission_forces_serial_download_and_immutable_cache():
    gateway = YahooGateway(minimum_interval=0)
    calls = []
    def fetcher(**kwargs):
        calls.append(kwargs)
        return frame()
    result = gateway.download(consumer="radar", fetcher=fetcher, tickers="FIXTURE", auto_adjust=False, threads=10)
    result.iloc[0, 0] = 999
    again = gateway.download(consumer="index", fetcher=fetcher, tickers="FIXTURE", auto_adjust=False, threads=10)
    assert again.iloc[0, 0] == 100
    assert len(calls) == 1 and calls[0]["threads"] is False
    assert gateway.diagnostics()["events"][-1]["category"] == "cache_hit"


def test_empty_data_not_invented_as_429_and_failure_cools_down():
    gateway = YahooGateway(minimum_interval=0)
    calls = []
    def empty(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame()
    for category in ("empty_data", "request_cooldown_empty_data"):
        with pytest.raises(YahooRequestError, match=category):
            gateway.download(consumer="fixture", fetcher=empty, tickers="EMPTY")
    assert len(calls) == 1
    assert gateway.diagnostics()["global_cooldown"] is False


def test_confirmed_429_has_provider_cooldown_and_no_extra_retry():
    class YFRateLimitError(Exception):
        pass
    gateway = YahooGateway(minimum_interval=0)
    calls = []
    def limited(**kwargs):
        calls.append(kwargs)
        raise YFRateLimitError("secret_cookie")
    with pytest.raises(YahooRequestError, match="http_429"):
        gateway.download(consumer="fixture", fetcher=limited, tickers="ONE")
    with pytest.raises(YahooRequestError, match="provider_cooldown"):
        gateway.download(consumer="fixture", fetcher=limited, tickers="TWO")
    assert len(calls) == 1
    assert "secret_cookie" not in str(gateway.diagnostics())


def test_batch_keeps_ticker_labels_and_missing_symbol_separate():
    gateway = YahooGateway(minimum_interval=0)
    def fetcher(**kwargs):
        return pd.DataFrame() if kwargs["tickers"] == "MISSING" else frame()
    result = gateway.download(consumer="fixture", fetcher=fetcher, tickers=["ONE", "MISSING", "TWO"], group_by="ticker")
    assert set(result.columns.get_level_values(0)) == {"ONE", "TWO"}
    assert [item["symbol"] for item in gateway.diagnostics()["events"]] == ["ONE", "MISSING", "TWO"]


def test_minimum_call_spacing_and_timeout_categories():
    clock = [0.0]
    def sleep(delay):
        clock[0] += delay
    gateway = YahooGateway(clock=lambda: clock[0], sleep=sleep, minimum_interval=0.5)
    for symbol in ("ONE", "TWO"):
        gateway.download(consumer="fixture", fetcher=lambda **kwargs: frame(), tickers=symbol)
    assert clock[0] == 0.5
    assert failure_category(TimeoutError("private_proxy")) == "timeout"
    assert failure_category(RuntimeError("429 in unrelated message")) == "unknown"


def test_queue_bound_and_identity_mismatch_are_explicit():
    gateway = YahooGateway(minimum_interval=0, queue_timeout=0)
    gateway.gate.acquire()
    try:
        with pytest.raises(YahooRequestError, match="local_queue_timeout"):
            gateway.download(consumer="fixture", fetcher=lambda **kwargs: frame(), tickers="ONE")
    finally:
        gateway.gate.release()
    wrong = pd.concat({"OTHER": frame()}, axis=1)
    with pytest.raises(YahooRequestError, match="mapping_error"):
        gateway.download(consumer="fixture", fetcher=lambda **kwargs: wrong, tickers="ONE")


def test_three_transient_failures_open_circuit_and_expiry_permits_recovery():
    clock = [0.0]
    gateway = YahooGateway(clock=lambda: clock[0], minimum_interval=0)
    def timeout(**kwargs):
        raise TimeoutError("private_tls_or_proxy_address")
    for symbol in ("ONE", "TWO", "THREE"):
        with pytest.raises(YahooRequestError, match="timeout"):
            gateway.download(consumer="fixture", fetcher=timeout, tickers=symbol)
    assert gateway.diagnostics()["global_cooldown"] is True
    clock[0] = 61
    assert not gateway.diagnostics()["global_cooldown"]
    gateway.download(consumer="fixture", fetcher=lambda **kwargs: frame(), tickers="RECOVERED")
    assert gateway.transient_failures == 0
    assert "private_tls" not in str(gateway.diagnostics())


def test_auto_adjust_and_interval_are_separate_cache_identities():
    gateway = YahooGateway(minimum_interval=0)
    calls = []
    def fetcher(**kwargs):
        calls.append(kwargs)
        return frame()
    for auto_adjust in (True, False):
        gateway.download(consumer="fixture", fetcher=fetcher, tickers="ONE", interval="1d", auto_adjust=auto_adjust)
    assert len(calls) == 2


@pytest.mark.parametrize(("status", "expected"), [(401, "http_401"), (403, "http_403"), (429, "http_429"), (503, "http_5xx")])
def test_http_categories_require_actual_status_metadata(status, expected):
    error = RuntimeError("not_parsed_for_error_numbers")
    error.response = type("Response", (), {"status_code": status})()
    assert failure_category(error) == expected


def test_library_suppressed_rate_limit_is_captured_without_raw_log_or_retry():
    import logging
    gateway = YahooGateway(minimum_interval=0)
    def swallowed(**kwargs):
        logging.getLogger("yfinance").error("fixture YFRateLimitError with private_cookie_value")
        return pd.DataFrame()
    with pytest.raises(YahooRequestError, match="http_429"):
        gateway.download(consumer="fixture", fetcher=swallowed, tickers="ONE")
    diagnostics = gateway.diagnostics()
    assert diagnostics["global_cooldown"] is True
    assert diagnostics["events"][-1]["classification_evidence"].startswith("yfinance_reported")
    assert "private_cookie_value" not in str(diagnostics)


def test_concurrent_consumers_share_one_gate_without_starting_second_fetch():
    from concurrent.futures import ThreadPoolExecutor
    import threading
    gateway = YahooGateway(minimum_interval=0, queue_timeout=0)
    entered, release = threading.Event(), threading.Event()
    calls = []
    def blocking(**kwargs):
        calls.append(kwargs["tickers"])
        entered.set()
        assert release.wait(timeout=3)
        return frame()
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(gateway.download, consumer="radar", fetcher=blocking, tickers="ONE")
        try:
            assert entered.wait(timeout=3)
            with pytest.raises(YahooRequestError, match="local_queue_timeout"):
                gateway.download(consumer="breadth", fetcher=blocking, tickers="TWO")
        finally:
            release.set()
        assert not first.result(timeout=3).empty
    assert calls == ["ONE"]
