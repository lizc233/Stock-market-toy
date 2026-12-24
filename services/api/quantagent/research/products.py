from __future__ import annotations

import copy
import hashlib
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

import requests


PRODUCT_CODES = ("513100", "159941")
CONTRACT_VERSION = "nasdaq-products-1"
PROFILE_FIELDS = (
    "基金全称", "基金简称", "基金代码", "基金管理人", "管理费率", "托管费率",
    "销售服务费率", "业绩比较基准", "跟踪标的",
)


class ProfileParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells: list[str] = []
        self.parts: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag in {"th", "td"}:
            self._finish_cell()
            self.parts = []

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in {"th", "td", "tr", "table"}:
            self._finish_cell()

    def _finish_cell(self):
        if self.parts is not None:
            self.cells.append(" ".join("".join(self.parts).split()))
            self.parts = None


def parse_profile(document: str, code: str) -> dict:
    parser = ProfileParser()
    parser.feed(document)
    fields = {
        label: parser.cells[index + 1]
        for index, label in enumerate(parser.cells[:-1])
        if label in PROFILE_FIELDS
    }
    if fields.get("基金代码", "").split("（")[0].strip() != code:
        raise ValueError("profile_identity_mismatch")
    if not fields.get("基金全称"):
        raise ValueError("profile_name_missing")
    return fields


def parse_nav(payload: dict, as_of: datetime) -> list[dict]:
    if payload.get("ErrCode") != 0:
        raise ValueError("nav_source_error")
    rows = (payload.get("Data") or {}).get("LSJZList")
    if not isinstance(rows, list) or not rows:
        raise ValueError("nav_rows_missing")
    today = as_of.astimezone(ZoneInfo("Asia/Shanghai")).date()
    observed: dict[str, dict] = {}
    for row in rows:
        nav_date = datetime.strptime(row["FSRQ"], "%Y-%m-%d").date()
        value = float(row["DWJZ"])
        if nav_date > today or not math.isfinite(value) or value <= 0:
            raise ValueError("nav_invalid_date_or_value")
        record = {
            "date": nav_date.isoformat(), "unit_nav": value,
            "age_calendar_days": (today - nav_date).days,
            "subscription_status": row.get("SGZT"), "redemption_status": row.get("SHZT"),
            "raw": row,
        }
        if record["date"] in observed:
            raise ValueError("nav_duplicate_date")
        observed[record["date"]] = record
    return sorted(observed.values(), key=lambda record: record["date"], reverse=True)


def _download(url: str, *, params=None, headers=None) -> tuple[bytes, str]:
    response = requests.get(url, params=params, headers=headers, timeout=(3, 6))
    response.raise_for_status()
    if len(response.content) > 1_000_000:
        raise ValueError("source_document_too_large")
    return response.content, response.url


class ProductService:
    def __init__(self, downloader=None, clock=None):
        self.downloader = downloader or _download
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.lock = threading.Lock()
        self.cached: dict | None = None
        self.cached_at = 0.0

    def _product(self, code: str, as_of: datetime) -> dict:
        product = {
            "code": code, "profile": None, "nav": None, "sources": [],
            "currency": None, "share_basis": None, "fx": None, "iopv": None,
            "market_price": None, "premium_pct": None,
            "premium_status": "unavailable",
            "premium_reason": "场内价格、IOPV、币种及份额口径尚未核验；不计算实时溢价。",
            "warnings": ["第三方公开资料，未完成基金管理人一手文件核验。", "净值日期不是发布时间；申赎文字不是实时交易权限或可成交保证。"],
        }
        for kind in ("profile", "nav"):
            url = (f"https://fundf10.eastmoney.com/jbgk_{code}.html" if kind == "profile"
                   else "https://api.fund.eastmoney.com/f10/lsjz")
            source = {"kind": kind, "url": url, "provider": "天天基金 / 东方财富", "fetched_at": None}
            try:
                params = {"fundCode": code, "pageIndex": 1, "pageSize": 2} if kind == "nav" else None
                content, final_url = self.downloader(
                    url, params=params, headers={"Referer": f"https://fundf10.eastmoney.com/jjjz_{code}.html"},
                )
                source.update(url=final_url, fetched_at=self.clock().isoformat(),
                              sha256=hashlib.sha256(content).hexdigest())
                if kind == "profile":
                    product["profile"] = parse_profile(content.decode("utf-8-sig"), code)
                else:
                    product["nav"] = parse_nav(json.loads(content), as_of)
                source["status"] = "received"
            except Exception as error:
                source.update(status="unavailable", error=type(error).__name__)
                product["warnings"].append(f"{kind}来源不可用，未补齐缺失数据。")
            product["sources"].append(source)
        received = sum(source["status"] == "received" for source in product["sources"])
        product["status"] = "received" if received == 2 else "partial" if received else "unavailable"
        return product

    def snapshot(self) -> dict:
        with self.lock:
            if self.cached is not None and time.monotonic() - self.cached_at < 600:
                return {**copy.deepcopy(self.cached), "cache_hit": True}
            as_of = self.clock()
            with ThreadPoolExecutor(max_workers=2) as pool:
                products = list(pool.map(lambda code: self._product(code, as_of), PRODUCT_CODES))
            result = {
                "contract_version": CONTRACT_VERSION, "requested_at": as_of.isoformat(),
                "parameters": {"codes": list(PRODUCT_CODES), "nav_rows": 2, "cache_seconds": 600},
                "cache_hit": False, "products": products,
                "limitations": ["仅两个数据可行性样本，不是产品推荐或全市场排名。", "未接入实时估值、汇率、买卖价差和跟踪误差。", "管理与托管费不是全部交易成本；基准描述不等于基金实际回报。", "结果仅在进程内缓存10分钟，未建立历史产品档案。"],
            }
            self.cached, self.cached_at = copy.deepcopy(result), time.monotonic()
            return result


product_service = ProductService()
