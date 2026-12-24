from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

import pandas as pd
import requests


def calculate_breadth(closes: pd.DataFrame, symbols: list[str]) -> dict[str, Any]:
    symbols = list(dict.fromkeys(symbols))
    prices = closes.reindex(columns=symbols).apply(pd.to_numeric, errors="coerce")
    prices = prices.where(prices > 0)
    prices.index = pd.to_datetime(prices.index, utc=True).tz_convert(None).normalize()
    prices = prices.sort_index().groupby(level=0).last().dropna(how="all")
    if prices.empty or not symbols:
        raise ValueError("没有取得有效成分股收盘数据")
    counts = prices.notna().sum(axis=1)
    substantial = counts[counts >= max(1, len(symbols) * 0.5)]
    trade_date = substantial.index[-1] if not substantial.empty else prices.index[-1]
    prices = prices.loc[:trade_date]
    latest = prices.iloc[-1]
    results = {}
    for period in (20, 60):
        averages = prices.rolling(period, min_periods=period).mean()
        valid = latest.notna() & averages.iloc[-1].notna()
        above = int((latest[valid] > averages.iloc[-1][valid]).sum())
        denominator = int(valid.sum())
        change5 = None
        common_count = 0
        if len(prices) >= period + 5:
            common = valid & prices.iloc[-6].notna() & averages.iloc[-6].notna()
            common_count = int(common.sum())
            if int(common.sum()) > 0:
                today = (latest[common] > averages.iloc[-1][common]).mean()
                earlier = (prices.iloc[-6][common] > averages.iloc[-6][common]).mean()
                change5 = round(float(today - earlier) * 100, 2)
        results[f"ma{period}"] = {
            "above": above,
            "valid": denominator,
            "percent": round(above / denominator * 100, 2) if denominator else None,
            "coverage": round(denominator / len(symbols) * 100, 2),
            "change5_pp": change5,
            "change5_valid": common_count,
        }
    ma20 = results["ma20"]
    reliable = ma20["coverage"] >= 80
    state = "数据不足" if not reliable else "广泛走强" if ma20["percent"] >= 65 else "参与偏弱" if ma20["percent"] <= 35 else "分化"
    missing = [symbol for symbol in symbols if pd.isna(latest[symbol])]
    previous = prices.iloc[-2] if len(prices) >= 2 else pd.Series(index=symbols, dtype=float)
    daily_valid = latest.notna() & previous.notna()
    return {
        "trade_date": trade_date.strftime("%Y-%m-%d"),
        "total": len(symbols),
        "received": int(latest.notna().sum()),
        "missing": missing,
        "state": state,
        "reliable": reliable,
        "advancers": int((latest[daily_valid] > previous[daily_valid]).sum()),
        "decliners": int((latest[daily_valid] < previous[daily_valid]).sum()),
        "unchanged": int((latest[daily_valid] == previous[daily_valid]).sum()),
        "daily_valid": int(daily_valid.sum()),
        **results,
    }


class BreadthService:
    def __init__(self) -> None:
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._failures: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()

    def cached(self) -> dict[str, Any]:
        now = time.monotonic()
        return {key: value for key, (expiry, value) in list(self._cache.items()) if expiry > now}

    @staticmethod
    def members(universe: str) -> tuple[list[str], str]:
        if universe == "nasdaq100":
            response = requests.get("https://api.nasdaq.com/api/quote/list-type/nasdaq100", timeout=20,
                                    headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Origin": "https://www.nasdaq.com"})
            response.raise_for_status()
            payload = response.json().get("data") or {}
            rows = (payload.get("data") or {}).get("rows") or []
            symbols = list(dict.fromkeys(str(row["symbol"]).replace(".", "-") for row in rows if row.get("symbol")))
            if len(symbols) >= 90 and len(symbols) == int(payload.get("totalrecords", 0)):
                return symbols, f"Nasdaq官方成分名单（{payload.get('date', '日期未提供')}） / Yahoo前复权收盘"
            raise ValueError("未找到完整的纳斯达克100成分名单")
        import akshare as ak

        frame = ak.index_stock_cons_sina(symbol="000300")
        if "symbol" not in frame or len(frame) < 250:
            raise ValueError("未取得完整沪深300成分名单")
        symbols = [str(value)[2:] + (".SS" if str(value).startswith("sh") else ".SZ") for value in frame["symbol"]]
        return list(dict.fromkeys(symbols)), "新浪当前沪深300成分名单 / Yahoo前复权收盘"

    @staticmethod
    def fallback_closes(universe: str, symbols: list[str]) -> pd.DataFrame:
        def load(symbol: str) -> pd.Series:
            try:
                if universe == "nasdaq100":
                    import akshare as ak

                    history = ak.stock_us_hist_sina(symbol=symbol.replace("-", "."), adjust="qfq")
                else:
                    from quantagent.research.market import market_service

                    history, _ = market_service._history(symbol, "stock")
                history = history.tail(140).copy()
                history["date"] = pd.to_datetime(history["date"])
                return history.drop_duplicates("date").set_index("date")["close"].rename(symbol)
            except Exception:
                return pd.Series(name=symbol, dtype=float)

        with ThreadPoolExecutor(max_workers=2) as pool:
            series = list(pool.map(load, symbols))
        valid = [item for item in series if not item.empty]
        return pd.concat(valid, axis=1) if valid else pd.DataFrame()

    def snapshot(self, universe: str) -> dict[str, Any]:
        cached = self.cached().get(universe)
        if cached:
            return {**cached, "cached": True}
        failure = self._failures.get(universe)
        if failure and failure[0] > time.monotonic():
            raise RuntimeError(f"上次请求失败，稍后重试（失败冷却60秒）：{failure[1]}")
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("正在计算市场广度，请等待当前任务完成后重试")
        try:
            cached = self.cached().get(universe)
            if cached:
                return {**cached, "cached": True}
            from quantagent.research.yahoo_gateway import yahoo_gateway

            symbols, source = self.members(universe)
            try:
                probe = yahoo_gateway.download(consumer="legacy_breadth_probe", tickers=[symbols[0]], period="6mo", interval="1d", auto_adjust=True,
                                    progress=False, group_by="column", threads=False, timeout=10)
                if probe.empty or not probe.notna().any().any():
                    frame = pd.DataFrame()
                else:
                    frame = yahoo_gateway.download(consumer="legacy_breadth", tickers=symbols, period="6mo", interval="1d", auto_adjust=True,
                                        progress=False, group_by="column", threads=4, timeout=15)
            except Exception:
                frame = pd.DataFrame()
            closes = frame["Close"] if not frame.empty else pd.DataFrame()
            if isinstance(closes, pd.Series):
                closes = closes.to_frame(name=symbols[0])
            if not closes.empty:
                closes.index = pd.to_datetime(closes.index, utc=True).tz_convert(None).normalize()
            missing = [symbol for symbol in symbols if symbol not in closes or closes[symbol].notna().sum() < 20]
            if missing:
                fallback = self.fallback_closes(universe, missing)
                if not fallback.empty:
                    closes = closes.drop(columns=missing, errors="ignore").join(fallback, how="outer") if not closes.empty else fallback
                    source += " / 新浪前复权日线备用（A股可降级腾讯）" if universe == "csi300" else " / 新浪前复权日线备用"
            if closes.empty:
                raise ValueError("Yahoo及备用行情源均未取得有效日线")
            timezone = "America/New_York" if universe == "nasdaq100" else "Asia/Shanghai"
            local_now = pd.Timestamp.now(tz=timezone)
            market_close_hour = 16 if universe == "nasdaq100" else 15
            if local_now.hour < market_close_hour:
                dates = pd.to_datetime(closes.index).date
                closes = closes.loc[dates < local_now.date()]
            value = {
                **calculate_breadth(closes, symbols),
                "universe": universe,
                "name": "纳斯达克100" if universe == "nasdaq100" else "沪深300",
                "source": source,
                "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "membership_note": "按当前成分股等权统计；5日变化使用两日均有有效数据的同一批股票，不是历史成分回测。",
            }
            self._cache[universe] = (time.monotonic() + 3600, value)
            return {**value, "cached": False}
        except Exception as exc:
            self._failures[universe] = (time.monotonic() + 60, str(exc))
            raise
        finally:
            self._lock.release()


breadth_service = BreadthService()
