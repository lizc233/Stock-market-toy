from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException

from quantagent.research.config import HistoryConfig
from quantagent.research.history import HistoryUnavailable, get_history_service
from quantagent.research.history_repository import HistoryRepository
from quantagent.research.instruments import INSTRUMENTS
from quantagent.research.migrations import schema_ready
from quantagent.research.trading_calendar import CalendarUnavailable, NasdaqTradingCalendar
from quantagent.research.analysis import AnalysisRuntimeConfig
from quantagent.research.analysis_repository import AnalysisRepository


router = APIRouter(prefix="/api/research", tags=["history-quality"])


@router.get("/sources/yahoo")
def yahoo_diagnostics() -> dict:
    from quantagent.research.yahoo_gateway import yahoo_gateway

    return yahoo_gateway.diagnostics()


def enabled_config() -> HistoryConfig:
    try:
        config = HistoryConfig.from_env()
    except ValueError as exc:
        raise HTTPException(503, detail={"code": "history_config_invalid", "message": "研究历史配置无效"}) from exc
    if not config.enabled:
        raise HTTPException(503, detail={"code": "feature_disabled", "message": "NDX质量模块未启用，原有功能仍可使用"})
    return config


@router.get("/capabilities")
def capabilities() -> dict:
    try:
        config = HistoryConfig.from_env()
    except ValueError:
        return {"enabled": False, "config_status": "invalid", "message": "研究历史配置无效"}
    try:
        calendar = {"available": True, **NasdaqTradingCalendar().metadata()}
    except CalendarUnavailable:
        calendar = {"available": False, "message": "日历依赖不可用"}
    persistence = {"enabled": config.persistence_enabled, "status": "disabled", "automatic_ddl": False}
    if config.persistence_enabled:
        try:
            persistence["status"] = "ready" if schema_ready(HistoryRepository()) else "migration_required"
        except Exception:
            persistence["status"] = "unavailable_or_unmigrated"
    try:
        analysis = {"enabled": config.enabled and AnalysisRuntimeConfig.from_env().enabled, "config_status": "valid",
                    "persistence": "disabled", "breadth_status": "blocked_source_verification", "automatic_ddl": False,
                    "breadth_availability": {
                        "calculation_implemented": True,
                        "production_collection_connected": False,
                        "source_validation": "not_approved",
                        "can_run": False,
                        "coverage_pct": None,
                        "message": "广度算法已完成，但完整成分行情未通过验证，生产分析尚未接入成分采集。",
                        "requirements": [
                            "取得对应日期的完整成分证券名单及来源记录",
                            "验证个股拆股调整口径，并取得截至完整交易日的连续历史行情",
                            "接通成分采集、质量审计与归档链路，再核算各窗口覆盖率",
                        ],
                    }}
        if config.persistence_enabled:
            try:
                analysis["persistence"] = "ready" if AnalysisRepository().ready() else "migration_required"
            except Exception:
                analysis["persistence"] = "unavailable_or_unmigrated"
    except ValueError:
        analysis = {"enabled": False, "config_status": "invalid"}
    return {"enabled": config.enabled, "config_status": "valid", "calendar": calendar, "persistence": persistence, "analysis": analysis,
            "instruments": [instrument.as_dict() for instrument in INSTRUMENTS], "params": config.as_dict(),
            "price_bases": ["price_index"], "max_years": config.max_years,
            "message": "数据质量与可选独立Trend/Risk分析；完整广度来源仍未就绪，未实现回测",
            "yahoo_validation": "not_verified"}


def read_history(symbol: str, start: date, end: date):
    config = enabled_config()
    try:
        return get_history_service(config).get_history(symbol, start, end)
    except CalendarUnavailable as exc:
        raise HTTPException(503, detail={"code": "calendar_unavailable", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "invalid_history_request", "message": str(exc)}) from exc
    except HistoryUnavailable as exc:
        raise HTTPException(503, detail={"code": "history_unavailable", "message": str(exc), "attempts": exc.attempts, "failure_batch_id": exc.failure_batch_id}) from exc


@router.get("/market/history")
def market_history(
    start: date, end: date,
    symbol: Literal["^NDX", "^IXIC"] = "^NDX",
    complete_only: bool = True,
    price_basis: Literal["price_index"] = "price_index",
) -> dict:
    return read_history(symbol, start, end).as_dict(complete_only=complete_only)


@router.get("/market/data-quality")
def market_data_quality(
    start: date, end: date,
    symbol: Literal["^NDX", "^IXIC"] = "^NDX",
) -> dict:
    result = read_history(symbol, start, end)
    payload = result.as_dict()
    payload.pop("bars")
    return payload


@router.get("/market/history/batches/{batch_id}")
def history_batch(batch_id: str) -> dict:
    config = enabled_config()
    if not config.persistence_enabled:
        raise HTTPException(503, detail={"code": "persistence_disabled", "message": "历史归档读取未启用"})
    try:
        repository = HistoryRepository()
        archived = repository.load_payload(batch_id)
        if archived.get("failure"):
            return {**archived, "archive_view": True, "archive_note": "来源失败归档，没有可用价格，不代表零价格或模拟行情"}
        result = repository.load(batch_id)
        payload = result.as_dict(complete_only=False)
        payload["archive_view"] = True
        payload["archive_note"] = "固定批次历史快照，质量日期为原计算时点，不代表当前最新行情"
        return payload
    except LookupError as exc:
        raise HTTPException(404, detail={"code": "batch_not_found", "message": "未找到该历史批次"}) from exc
    except ValueError as exc:
        code = 422 if str(exc) == "invalid_batch_id" else 503
        raise HTTPException(code, detail={"code": "batch_invalid", "message": str(exc)}) from exc
    except Exception as exc:
        raise HTTPException(503, detail={"code": "archive_unavailable", "message": "归档不可用，请检查迁移和数据库连接"}) from exc
