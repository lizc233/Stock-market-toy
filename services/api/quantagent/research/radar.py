from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from io import StringIO
from typing import Any, Callable

import pandas as pd

from quantagent.research.config import HistoryConfig
from quantagent.research.history import HistoryService, get_history_service


GLOBAL_MARKETS = (
    {"key": "shanghai", "name": "上证指数", "symbol": "000001.SS", "group": "A股", "sina": ("cn", "sh000001")},
    {"key": "csi300", "name": "沪深300", "symbol": "000300.SS", "group": "A股", "sina": ("cn", "sh000300")},
    {"key": "chinext", "name": "创业板指", "symbol": "399006.SZ", "group": "A股", "sina": ("cn", "sz399006")},
    {"key": "star50", "name": "科创50", "symbol": "000688.SS", "group": "A股", "sina": ("cn", "sh000688")},
    {"key": "hsi", "name": "恒生指数", "symbol": "^HSI", "group": "海外", "sina": ("hk", "HSI")},
    {"key": "nasdaq", "name": "纳斯达克综合指数", "symbol": "^IXIC", "group": "海外", "sina": ("us_index", ".IXIC")},
    {"key": "nasdaq100", "name": "纳斯达克100", "symbol": "^NDX", "group": "海外"},
    {"key": "sp500", "name": "标普500", "symbol": "^GSPC", "group": "海外", "sina": ("us_index", ".INX")},
    {"key": "soxx", "name": "半导体ETF（SOXX）", "symbol": "SOXX", "group": "海外", "sina": ("us_stock", "SOXX")},
    {"key": "usdcny", "name": "美元兑人民币", "symbol": "CNY=X", "group": "宏观"},
    {"key": "ust10y", "name": "美国10年期收益率", "symbol": "^TNX", "group": "宏观", "unit": "%"},
    {"key": "dxy", "name": "美元指数", "symbol": "DX-Y.NYB", "group": "宏观"},
    {"key": "gold", "name": "COMEX黄金", "symbol": "GC=F", "group": "宏观"},
)


def _number(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, digits)


def _pick(row: pd.Series, *names: str) -> Any:
    for name in names:
        if name in row and pd.notna(row[name]):
            return row[name]
    return None


def _market_amount(value: Any) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip().replace(",", "")
    multiplier = 1.0
    if text.endswith("亿"):
        multiplier = 100_000_000.0
        text = text[:-1]
    elif text.endswith("万"):
        multiplier = 10_000.0
        text = text[:-1]
    try:
        return float(text) * multiplier
    except (TypeError, ValueError):
        return None


def _board_name_key(value: Any) -> str:
    text = re.sub(r"[（(].*?[）)]", "", str(value or ""))
    text = text.replace("概念", "").replace("板块", "").replace("行业", "")
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", text).lower()


def _match_board_code(frame: pd.DataFrame, name: str) -> str:
    if frame.empty or "name" not in frame.columns or "code" not in frame.columns:
        raise ValueError("备用源板块目录为空")
    exact = frame[frame["name"].astype(str) == name]
    if not exact.empty:
        return str(exact.iloc[0]["code"])
    target = _board_name_key(name)
    candidates = frame.copy()
    candidates["_key"] = candidates["name"].map(_board_name_key)
    candidates = candidates[candidates["_key"].map(lambda item: bool(item) and (item in target or target in item))]
    if candidates.empty:
        raise ValueError(f"备用源未找到板块：{name}")
    candidates["_distance"] = candidates["_key"].map(lambda item: abs(len(item) - len(target)))
    return str(candidates.sort_values("_distance").iloc[0]["code"])


def _period_return(close: pd.Series, periods: int) -> float | None:
    clean = pd.to_numeric(close, errors="coerce").dropna()
    if len(clean) <= periods or clean.iloc[-periods - 1] == 0:
        return None
    return float((clean.iloc[-1] / clean.iloc[-periods - 1] - 1) * 100)


def normalize_board_frame(frame: pd.DataFrame, kind: str, limit: int = 15) -> list[dict[str, Any]]:
    """Normalize Eastmoney/THS board snapshots into one small UI contract."""
    rows: list[dict[str, Any]] = []
    for _, row in frame.iterrows():
        name = _pick(row, "板块名称", "板块", "行业")
        change = _number(_pick(row, "涨跌幅", "行业-涨跌幅"))
        if not name or change is None:
            continue
        advancers = _number(_pick(row, "上涨家数"), 0)
        decliners = _number(_pick(row, "下跌家数"), 0)
        breadth = None
        if advancers is not None and decliners is not None and advancers + decliners > 0:
            breadth = advancers / (advancers + decliners) * 100
        rows.append(
            {
                "kind": kind,
                "name": str(name),
                "code": str(_pick(row, "板块代码", "行业指数", "code") or ""),
                "price": _number(_pick(row, "最新价", "均价", "行业指数")),
                "change_percent": change,
                "turnover": _number(_pick(row, "换手率")),
                "breadth": _number(breadth),
                "advancers": advancers,
                "decliners": decliners,
                "leader": str(_pick(row, "领涨股票", "领涨股") or ""),
                "leader_change": _number(_pick(row, "领涨股票-涨跌幅", "领涨股-涨跌幅")),
                "net_inflow": _number(_pick(row, "净流入", "净额")),
            }
        )
    rows.sort(key=lambda item: item["change_percent"], reverse=True)
    for rank, item in enumerate(rows[:limit], 1):
        item["rank"] = rank
    return rows[:limit]


def normalize_board_leaders(frame: pd.DataFrame, limit: int = 8) -> list[dict[str, Any]]:
    """Rank board constituents by observable daily market participation."""
    if frame.empty:
        return []
    normalized = frame.copy()
    if "代码" not in normalized.columns or "名称" not in normalized.columns:
        return []
    if "成交额" in normalized.columns:
        normalized["成交额"] = normalized["成交额"].map(_market_amount)
    for column in ("最新价", "涨跌幅", "成交额", "换手率", "市盈率-动态", "市净率"):
        if column not in normalized.columns:
            normalized[column] = None
        normalized[column] = pd.to_numeric(normalized[column], errors="coerce")
    normalized = normalized.dropna(subset=["代码", "名称"])
    normalized = normalized[normalized["成交额"].notna() | normalized["涨跌幅"].notna()]
    if normalized.empty:
        return []

    liquidity_rank = normalized["成交额"].fillna(0).rank(pct=True)
    strength_rank = normalized["涨跌幅"].fillna(normalized["涨跌幅"].median()).rank(pct=True)
    activity_rank = normalized["换手率"].clip(upper=30).fillna(0).rank(pct=True)
    normalized["市场验证分"] = (liquidity_rank * 0.6 + strength_rank * 0.25 + activity_rank * 0.15) * 100
    normalized = normalized.sort_values(["市场验证分", "成交额"], ascending=False).head(limit)

    leaders: list[dict[str, Any]] = []
    for rank, (_, row) in enumerate(normalized.iterrows(), 1):
        reasons = []
        if row["成交额"] >= normalized["成交额"].median():
            reasons.append("成交活跃")
        if row["涨跌幅"] > 0:
            reasons.append("价格走强")
        if row["换手率"] >= normalized["换手率"].median():
            reasons.append("换手较高")
        leaders.append(
            {
                "rank": rank,
                "code": str(row["代码"]),
                "name": str(row["名称"]),
                "price": _number(row["最新价"], 4),
                "change_percent": _number(row["涨跌幅"]),
                "amount": _number(row["成交额"], 0),
                "turnover": _number(row["换手率"]),
                "pe": _number(row["市盈率-动态"]),
                "pb": _number(row["市净率"]),
                "validation_score": _number(row["市场验证分"]),
                "reasons": reasons or ["板块成分股"],
            }
        )
    return leaders


def normalize_ths_board_leader_frame(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.rename(
        columns={
            "现价": "最新价",
            "涨跌幅(%)": "涨跌幅",
            "换手(%)": "换手率",
            "市盈率": "市盈率-动态",
        }
    )


def normalize_sina_board_leader_frame(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.rename(
        columns={
            "symbol": "代码",
            "name": "名称",
            "trade": "最新价",
            "changepercent": "涨跌幅",
            "amount": "成交额",
            "turnoverratio": "换手率",
            "per": "市盈率-动态",
            "pb": "市净率",
        }
    )


def _rsi(close: pd.Series, periods: int = 14) -> float | None:
    clean = pd.to_numeric(close, errors="coerce")
    if len(clean.dropna()) <= periods:
        return None
    delta = clean.diff()
    gain = delta.clip(lower=0).rolling(periods).mean().iloc[-1]
    loss = -delta.clip(upper=0).rolling(periods).mean().iloc[-1]
    if pd.isna(gain) or pd.isna(loss):
        return None
    if loss == 0:
        return 100.0
    return float(100 - 100 / (1 + gain / loss))


def analyze_theme(history: pd.DataFrame, board: dict[str, Any]) -> dict[str, Any]:
    """Describe a theme's lifecycle from price, breadth and activity; not a forecast."""
    close_column = "收盘" if "收盘" in history.columns else "收盘价" if "收盘价" in history.columns else "close"
    volume_column = "成交额" if "成交额" in history.columns else "volume"
    if close_column not in history.columns:
        raise ValueError("theme history has no close column")
    close = pd.to_numeric(history[close_column], errors="coerce").dropna()
    if len(close) < 21:
        raise ValueError("theme history needs at least 21 trading days")

    latest = float(close.iloc[-1])
    ma20 = float(close.tail(20).mean())
    return5 = _period_return(close, 5)
    return20 = _period_return(close, 20)
    rsi14 = _rsi(close, 14)
    volume_ratio = None
    if volume_column in history.columns:
        activity = pd.to_numeric(history[volume_column], errors="coerce").dropna()
        if len(activity) >= 20 and activity.tail(20).mean() > 0:
            volume_ratio = float(activity.tail(5).mean() / activity.tail(20).mean())

    breadth = board.get("breadth")
    has_breadth = breadth is not None
    breadth_ratio = float(breadth) / 100 if has_breadth else 0.5
    price_confirmed = bool(
        latest >= ma20
        and (return5 or 0) > 0
        and (not has_breadth or breadth_ratio >= 0.55)
    )

    if (return20 or 0) >= 15 and ((rsi14 or 0) >= 75 or (has_breadth and breadth_ratio < 0.55)):
        stage = "拥挤"
        stage_note = "中期涨幅较大，需留意过热或内部扩散减弱"
    elif price_confirmed and (return5 or 0) >= 5 and (volume_ratio or 1) >= 1.2 and breadth_ratio >= 0.65:
        stage = "加速"
        stage_note = "价格、活跃度与上涨广度同步增强"
    elif price_confirmed and (return20 or 0) >= 2:
        stage = "确认"
        stage_note = "价格站上中期均线，短中期方向得到确认"
    elif (return20 or 0) <= 2 and (return5 or 0) > 1 and (volume_ratio or 1) >= 1.1:
        stage = "潜伏"
        stage_note = "近期开始转强，但中期趋势尚未充分展开"
    elif latest < ma20 and (return5 or 0) < 0:
        stage = "衰退"
        stage_note = "价格跌回中期均线下方，短线表现转弱"
    else:
        stage = "观察"
        stage_note = "价格与广度尚未形成清晰的共同方向"

    strength = 50.0
    strength += max(-15, min(15, (return5 or 0) * 2.5))
    strength += max(-15, min(15, (return20 or 0) * 0.8))
    if has_breadth:
        strength += max(-15, min(15, (breadth_ratio - 0.5) * 40))
    if volume_ratio is not None:
        strength += max(-8, min(8, (volume_ratio - 1) * 12))
    strength = max(0, min(100, strength))

    evidence = [
        f"5日涨跌 {return5:+.2f}%" if return5 is not None else "5日涨跌数据不足",
        f"20日涨跌 {return20:+.2f}%" if return20 is not None else "20日涨跌数据不足",
        "位于MA20上方" if latest >= ma20 else "位于MA20下方",
    ]
    if breadth is not None:
        evidence.append(f"上涨家数占比 {breadth:.0f}%")
    if volume_ratio is not None:
        evidence.append(f"近5日活跃度为20日均值的 {volume_ratio:.2f} 倍")

    return {
        **board,
        "stage": stage,
        "stage_note": stage_note,
        "strength": _number(strength),
        "price_confirmed": price_confirmed,
        "return5": _number(return5),
        "return20": _number(return20),
        "ma20": _number(ma20, 4),
        "latest": _number(latest, 4),
        "rsi14": _number(rsi14),
        "activity_ratio": _number(volume_ratio),
        "evidence": evidence,
        "sparkline": [_number(value, 4) for value in close.tail(30)],
    }


def summarize_global_history(history: pd.DataFrame, market: dict[str, Any]) -> dict[str, Any]:
    normalized = history.copy()
    normalized.columns = [str(column).lower() for column in normalized.columns]
    close_key = "close" if "close" in normalized.columns else "adj close"
    if close_key not in normalized.columns:
        raise ValueError("global history has no close column")
    close = pd.to_numeric(normalized[close_key], errors="coerce").dropna()
    if len(close) < 2:
        raise ValueError("global history has too few rows")
    latest = float(close.iloc[-1])
    previous = float(close.iloc[-2])
    ma20 = float(close.tail(20).mean()) if len(close) >= 20 else None
    return5 = _period_return(close, 5)
    return20 = _period_return(close, 20)
    if ma20 is None:
        state = "数据积累中"
    elif latest >= ma20 and (return5 or 0) > 0:
        state = "强势"
    elif latest >= ma20:
        state = "震荡偏强"
    elif (return5 or 0) > 0:
        state = "尝试转强"
    else:
        state = "偏弱"
    if "date" in normalized.columns:
        date_series = pd.to_datetime(normalized.loc[close.index, "date"], errors="coerce").dropna()
        index_value = date_series.iloc[-1] if not date_series.empty else close.index[-1]
    else:
        index_value = close.index[-1]
    trade_date = index_value.strftime("%Y-%m-%d") if hasattr(index_value, "strftime") else str(index_value)
    return {
        **market,
        "price": _number(latest, 4),
        "change_percent": _number((latest / previous - 1) * 100),
        "return5": _number(return5),
        "return20": _number(return20),
        "above_ma20": ma20 is not None and latest >= ma20,
        "state": state,
        "trade_date": trade_date,
        "sparkline": [_number(value, 4) for value in close.tail(30)],
    }


@dataclass
class RadarCache:
    created_at: float
    expires_at: float
    value: dict[str, Any]


def summarize_verified_index(market: dict[str, Any], service: HistoryService) -> dict[str, Any]:
    result = service.recent_history(market["symbol"])
    quality = result.audit.quality
    if quality["status"] != "pass" or quality["tail_contiguous_sessions"] < 21:
        raise ValueError(f"指数日线质量未通过或连续预热不足：{quality['issues']}")
    history = result.audit.complete_frame().drop(columns=["date"], errors="ignore").rename(columns={"trade_date": "date"})
    summary = summarize_global_history(history, market)
    return {
        **summary,
        "instrument_id": result.instrument.instrument_id,
        "source": result.provenance["source_refs"][0]["source"],
        "provider_symbol": result.provenance["source_refs"][0]["provider_symbol"],
        "price_basis": result.instrument.price_basis,
        "price_unit": result.instrument.price_unit,
        "last_complete_trade_date": quality["last_complete_trade_date"],
        "expected_trade_date": quality["expected_trade_date"],
        "is_complete": True, "quality": quality,
        "volume_semantics": result.instrument.as_dict()["volume_semantics"],
        "provenance": result.provenance,
        "attempts": result.attempts,
        "cross_source": result.cross_source,
        "cached": result.cached,
        "rule_version": "legacy-ma20-return5; not-three-dimensional",
    }


class MarketRadarService:
    def __init__(self, ttl_seconds: int = 1800) -> None:
        self.ttl_seconds = ttl_seconds
        self._cache: RadarCache | None = None
        self._board_leader_cache: dict[str, RadarCache] = {}
        self._eastmoney_board_blocked_until = 0.0
        self._lock = threading.Lock()

    def snapshot(self, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            cached = self._cache
            force_is_too_soon = cached and now - cached.created_at < 60
            if cached and cached.expires_at > now and (not force or force_is_too_soon):
                return {**cached.value, "cached": True}

        value = self._build_snapshot()
        with self._lock:
            self._cache = RadarCache(now, now + self.ttl_seconds, value)
        return {**value, "cached": False}

    def board_leaders(self, kind: str, name: str, code: str = "", force: bool = False) -> dict[str, Any]:
        cache_key = f"{kind}:{code or name}"
        now = time.monotonic()
        with self._lock:
            cached = self._board_leader_cache.get(cache_key)
            if cached and cached.expires_at > now and not force:
                return {**cached.value, "cached": True}

        import akshare as ak

        warnings: list[str] = []
        failures: list[str] = []
        leaders: list[dict[str, Any]] = []
        source = ""
        eastmoney_is_cooling = now < self._eastmoney_board_blocked_until
        if eastmoney_is_cooling:
            warnings.append("东方财富 push2 仍在15分钟冷却期，本次已跳过并直接使用备用源。")
        else:
            symbol = code if re.match(r"^BK\d+$", code, re.IGNORECASE) else name
            loader = ak.stock_board_industry_cons_em if kind == "industry" else ak.stock_board_concept_cons_em
            try:
                leaders = normalize_board_leaders(loader(symbol=symbol))
                if leaders:
                    source = "东方财富板块成分行情"
                else:
                    failures.append("东方财富板块成分：返回空数据")
            except Exception as exc:
                detail = f"东方财富板块成分：{type(exc).__name__}: {exc}"
                failures.append(detail)
                if "push2" in str(exc).lower() or "Push2RateLimitError" in type(exc).__name__:
                    with self._lock:
                        self._eastmoney_board_blocked_until = time.monotonic() + 15 * 60
                    warnings.append("东方财富 push2 已触发限流，15分钟内不再重试。")

        if not leaders:
            try:
                leaders = self._load_ths_board_leaders(kind, name)
                if leaders:
                    source = "同花顺板块成分行情（公开详情页）"
                    warnings.append("东方财富不可用，本次已自动切换同花顺备用源。")
                    warnings.append("同花顺结果基于公开详情页当前返回的成分股候选计算。")
            except Exception as exc:
                failures.append(f"同花顺板块成分：{type(exc).__name__}: {exc}")

        if not leaders:
            try:
                leaders = self._load_sina_board_leaders(kind, name)
                if leaders:
                    source = "新浪板块成分行情"
                    warnings.append("东方财富、同花顺不可用，本次已自动切换新浪备用源。")
            except Exception as exc:
                failures.append(f"新浪板块成分：{type(exc).__name__}: {exc}")

        errors = [] if leaders else failures
        value = {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "kind": kind,
            "name": name,
            "code": code,
            "source": source or "暂无可用来源",
            "method": "成交额60% + 涨跌强度25% + 换手活跃15%",
            "leaders": leaders,
            "warnings": warnings,
            "errors": errors,
        }
        with self._lock:
            self._board_leader_cache[cache_key] = RadarCache(now, now + (600 if leaders else 60), value)
        return {**value, "cached": False}

    @staticmethod
    def _load_ths_board_leaders(kind: str, name: str) -> list[dict[str, Any]]:
        import akshare as ak
        from akshare.utils import http

        directory = ak.stock_board_industry_name_ths() if kind == "industry" else ak.stock_board_concept_name_ths()
        board_code = _match_board_code(directory, name)
        segment = "thshy" if kind == "industry" else "gn"
        response = http.get(
            f"https://q.10jqka.com.cn/{segment}/detail/code/{board_code}/",
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
                "Referer": "https://q.10jqka.com.cn/",
            },
        )
        response.raise_for_status()
        tables = pd.read_html(StringIO(response.text))
        if not tables:
            raise ValueError("公开详情页未返回成分股表格")
        return normalize_board_leaders(normalize_ths_board_leader_frame(tables[0]))

    @staticmethod
    def _load_sina_board_leaders(kind: str, name: str) -> list[dict[str, Any]]:
        import akshare as ak

        indicators = ("新浪行业", "行业") if kind == "industry" else ("概念",)
        target = _board_name_key(name)
        for indicator in indicators:
            directory = ak.stock_sector_spot(indicator=indicator)
            if directory.empty:
                continue
            matches = directory[directory["板块"].map(_board_name_key).map(
                lambda item: bool(item) and (item in target or target in item)
            )]
            if matches.empty:
                continue
            details = ak.stock_sector_detail(sector=str(matches.iloc[0]["label"]))
            leaders = normalize_board_leaders(normalize_sina_board_leader_frame(details))
            if leaders:
                return leaders
        raise ValueError(f"新浪目录未找到板块：{name}")

    def _build_snapshot(self) -> dict[str, Any]:
        errors: list[str] = []
        global_markets = self._load_global_markets(errors)
        industries, industry_source = self._load_boards("industry", errors)
        concepts, concept_source = self._load_boards("concept", errors)
        themes = self._load_themes(industries[:2] + concepts[:4], errors)
        return {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "global_markets": global_markets,
            "industries": industries,
            "concepts": concepts,
            "themes": themes,
            "sources": {
                "global": "Yahoo Finance / 新浪财经日线",
                "industry": industry_source,
                "concept": concept_source,
            },
            "errors": errors,
        }

    @staticmethod
    def _load_global_markets(errors: list[str]) -> list[dict[str, Any]]:
        import akshare as ak

        config = HistoryConfig.from_env()
        markets = [market for market in GLOBAL_MARKETS if config.enabled or market["symbol"] != "^NDX"]
        verified_symbols = {"^NDX", "^IXIC"} if config.enabled else set()
        frame = pd.DataFrame()
        try:
            from quantagent.research.yahoo_gateway import yahoo_gateway

            symbols = [market["symbol"] for market in markets if market["symbol"] not in verified_symbols]
            frame = yahoo_gateway.download(
                consumer="global_radar",
                tickers=symbols,
                period="6mo",
                interval="1d",
                auto_adjust=False,
                progress=False,
                group_by="ticker",
                threads=True,
                timeout=15,
            ) if symbols else pd.DataFrame()
        except Exception as exc:
            if getattr(exc, "category", None) not in {"empty_data", "request_cooldown_empty_data"}:
                errors.append(f"Yahoo Finance 批量行情：{type(exc).__name__}: {exc}")

        results: list[dict[str, Any]] = []
        for market in markets:
            symbol = market["symbol"]
            if symbol in verified_symbols:
                try:
                    result = summarize_verified_index(market, get_history_service(config))
                    result.pop("sina", None)
                    results.append(result)
                except Exception as exc:
                    errors.append(f"{market['name']}质量读取：{type(exc).__name__}: {exc}")
                continue
            result = None
            if not frame.empty:
                try:
                    if isinstance(frame.columns, pd.MultiIndex):
                        if symbol in frame.columns.get_level_values(0):
                            history = frame[symbol]
                        else:
                            history = frame.xs(symbol, axis=1, level=1)
                    else:
                        history = frame
                    result = summarize_global_history(history, market)
                except Exception:
                    result = None
            if result is None and market.get("sina"):
                provider, fallback_symbol = market["sina"]
                try:
                    if provider == "cn":
                        history = ak.index_zh_daily_sina(symbol=fallback_symbol)
                    elif provider == "hk":
                        history = ak.index_hk_daily_sina(symbol=fallback_symbol)
                    elif provider == "us_index":
                        history = ak.index_us_daily_sina(symbol=fallback_symbol)
                    else:
                        history = ak.stock_us_hist_sina(symbol=fallback_symbol)
                    result = summarize_global_history(history.tail(180), market)
                except Exception as exc:
                    errors.append(f"{market['name']}：{type(exc).__name__}: {exc}")
            if result is not None:
                result.pop("sina", None)
                results.append(result)
        return results

    @staticmethod
    def _load_boards(kind: str, errors: list[str]) -> tuple[list[dict[str, Any]], str]:
        import akshare as ak

        primary: Callable[[], pd.DataFrame]
        fallback: Callable[[], pd.DataFrame]
        if kind == "industry":
            primary = ak.stock_board_industry_name_em
            fallback = ak.stock_board_industry_summary_ths
        else:
            primary = ak.stock_board_concept_name_em
            fallback = lambda: ak.stock_fund_flow_concept_ths(symbol="即时")
        try:
            rows = normalize_board_frame(primary(), kind)
            for row in rows:
                row["data_source"] = "em"
            return rows, "东方财富板块行情"
        except Exception as first_exc:
            errors.append(f"{kind} 东方财富：{type(first_exc).__name__}: {first_exc}")
        try:
            rows = normalize_board_frame(fallback(), kind)
            for row in rows:
                row["data_source"] = "ths"
            return rows, "同花顺板块行情（备用）"
        except Exception as second_exc:
            errors.append(f"{kind} 同花顺：{type(second_exc).__name__}: {second_exc}")
            return [], "暂无可用来源"

    @staticmethod
    def _load_themes(candidates: list[dict[str, Any]], errors: list[str]) -> list[dict[str, Any]]:
        import akshare as ak

        start_date = (date.today() - timedelta(days=150)).strftime("%Y%m%d")
        end_date = date.today().strftime("%Y%m%d")
        themes: list[dict[str, Any]] = []
        for board in candidates:
            code = board.get("code") or board["name"]
            try:
                if board.get("data_source") == "ths" and board["kind"] == "industry":
                    history = ak.stock_board_industry_index_ths(
                        symbol=board["name"], start_date=start_date, end_date=end_date
                    )
                elif board.get("data_source") == "ths":
                    concept_name = board["name"]
                    try:
                        history = ak.stock_board_concept_index_ths(
                            symbol=concept_name, start_date=start_date, end_date=end_date
                        )
                    except KeyError:
                        simplified_name = re.sub(r"[（(].*?[）)]", "", concept_name).strip()
                        history = ak.stock_board_concept_index_ths(
                            symbol=simplified_name, start_date=start_date, end_date=end_date
                        )
                elif board["kind"] == "industry":
                    history = ak.stock_board_industry_hist_em(
                        symbol=code,
                        start_date=start_date,
                        end_date=end_date,
                        period="日k",
                        adjust="",
                    )
                else:
                    history = ak.stock_board_concept_hist_em(
                        symbol=code,
                        start_date=start_date,
                        end_date=end_date,
                        period="daily",
                        adjust="",
                    )
                themes.append(analyze_theme(history, board))
            except Exception as exc:
                errors.append(f"主题 {board['name']}：{type(exc).__name__}: {exc}")
                themes.append(
                    {
                        **board,
                        "stage": "数据不足",
                        "stage_note": "历史行情暂不可用，仅展示当日板块强弱",
                        "strength": None,
                        "price_confirmed": False,
                        "evidence": [f"当日涨跌 {board['change_percent']:+.2f}%"],
                        "sparkline": [],
                    }
                )
        return themes


radar_service = MarketRadarService()
