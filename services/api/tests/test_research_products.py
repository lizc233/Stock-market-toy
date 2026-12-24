import json
from datetime import datetime, timezone

import pytest

from quantagent.research.products import ProductService, parse_nav, parse_profile


NOW = datetime(2026, 12, 23, 8, tzinfo=timezone.utc)


def profile_html(code):
    return f'<table><tr><th>基金代码</th><td>{code}（主代码）</td><th>基金全称</th><td>测试基金</td></tr><tr><th>管理费率</th><td>0.60%（每年）</td></tr></table>'


def nav_payload(value="1.8381", nav_date="2026-12-22"):
    return {"ErrCode": 0, "Data": {"LSJZList": [{"FSRQ": nav_date, "DWJZ": value, "SGZT": "暂停申购"}]}}


def test_profile_preserves_source_terms_and_checks_identity():
    assert parse_profile(profile_html("513100"), "513100")["管理费率"] == "0.60%（每年）"
    with pytest.raises(ValueError, match="identity"):
        parse_profile(profile_html("159941"), "513100")


def test_profile_accepts_html_optional_cell_end_tags():
    document = profile_html("513100").replace("（主代码）</td>", "（主代码）")
    assert parse_profile(document, "513100")["基金全称"] == "测试基金"


@pytest.mark.parametrize("value", ["NaN", "inf", "0", "-1", "--"])
def test_nav_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        parse_nav(nav_payload(value), NOW)


def test_nav_rejects_future_dates_and_duplicates():
    with pytest.raises(ValueError):
        parse_nav(nav_payload(nav_date="2026-12-24"), NOW)
    payload = nav_payload()
    payload["Data"]["LSJZList"] *= 2
    with pytest.raises(ValueError, match="duplicate"):
        parse_nav(payload, NOW)


def test_nav_dates_use_china_timezone_not_publication_time():
    as_of = datetime(2026, 12, 22, 17, tzinfo=timezone.utc)
    assert parse_nav(nav_payload(nav_date="2026-12-23"), as_of)[0]["age_calendar_days"] == 0


def test_stale_nav_never_becomes_a_live_premium_and_cache_isolated():
    calls = []

    def download(url, **kwargs):
        calls.append(url)
        code = kwargs["params"]["fundCode"] if kwargs["params"] else url.split("_")[-1][:6]
        content = json.dumps(nav_payload(nav_date="2026-11-01")) if kwargs["params"] else profile_html(code)
        return content.encode(), url

    service = ProductService(download, lambda: NOW)
    result = service.snapshot()
    for product in result["products"]:
        assert product["status"] == "received"
        assert product["premium_pct"] is None
        assert product["currency"] is None
        assert product["nav"][0]["age_calendar_days"] == 52
        assert all(source["sha256"] for source in product["sources"])
    result["products"].clear()
    assert len(service.snapshot()["products"]) == 2
    assert service.snapshot()["cache_hit"] is True
    assert len(calls) == 4


def test_one_source_failure_preserves_other_evidence_and_hides_exception_details():
    def download(url, **kwargs):
        if kwargs["params"]:
            return json.dumps(nav_payload()).encode(), url
        raise RuntimeError("secret credential")

    result = ProductService(download, lambda: NOW).snapshot()
    assert all(product["nav"] and product["profile"] is None for product in result["products"])
    assert all(product["status"] == "partial" for product in result["products"])
    assert "secret" not in json.dumps(result)


def test_product_route_does_not_require_database_or_ai(monkeypatch):
    from quantagent.research import routes

    monkeypatch.setattr(routes.product_service, "snapshot", lambda: {"products": []})
    assert routes.nasdaq_etf_products() == {"products": []}


def test_all_sources_unavailable_is_not_an_empty_success():
    def download(url, **kwargs):
        raise TimeoutError("private address")

    result = ProductService(download, lambda: NOW).snapshot()
    assert all(product["status"] == "unavailable" for product in result["products"])
    assert all(product["nav"] is None and product["profile"] is None for product in result["products"])
    assert "private" not in json.dumps(result)


def test_cache_expires_and_failed_refresh_does_not_relabel_old_data(monkeypatch):
    from quantagent.research import products

    elapsed = [100.0]
    monkeypatch.setattr(products.time, "monotonic", lambda: elapsed[0])

    def download(url, **kwargs):
        if elapsed[0] > 700:
            raise TimeoutError()
        code = kwargs["params"]["fundCode"] if kwargs["params"] else url.split("_")[-1][:6]
        content = json.dumps(nav_payload()) if kwargs["params"] else profile_html(code)
        return content.encode(), url

    service = ProductService(download, lambda: NOW)
    assert service.snapshot()["products"][0]["status"] == "received"
    elapsed[0] = 701
    result = service.snapshot()
    assert result["cache_hit"] is False
    assert all(product["nav"] is None for product in result["products"])
