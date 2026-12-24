from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from quantagent.research.database import MySqlSettings, ResearchRepository
from quantagent.research.intelligence import intelligence_service
from quantagent.research.market import market_service
from quantagent.research.breadth import breadth_service
from quantagent.research.radar import radar_service
from quantagent.research.validation import normalize_group_name, normalize_symbol
from quantagent.research.analysis import AnalysisRuntimeConfig, get_analysis_service
from quantagent.research.config import HistoryConfig
from quantagent.research.products import product_service

router = APIRouter(prefix="/api/research", tags=["research"])


@router.get("/products/nasdaq-etfs")
def nasdaq_etf_products() -> dict:
    return product_service.snapshot()


class GroupCreate(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return normalize_group_name(value)


class ItemCreate(BaseModel):
    symbol: str
    name: str = Field(default="", max_length=120)
    market: str = Field(default="CN", max_length=16)
    asset_type: str = Field(default="stock", max_length=16)
    notes: str = Field(default="", max_length=500)

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        return normalize_symbol(value)

    @field_validator("name", "market", "asset_type", "notes")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class ItemReorder(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=200)

    @field_validator("item_ids")
    @classmethod
    def unique_items(cls, value: list[int]) -> list[int]:
        if len(value) != len(set(value)):
            raise ValueError("item_ids cannot contain duplicates")
        return value


class AiAnalysisRequest(BaseModel):
    mode: str = Field(pattern="^(market|theme)$")
    theme: str | None = Field(default=None, max_length=64)

    @field_validator("theme")
    @classmethod
    def strip_theme(cls, value: str | None) -> str | None:
        return value.strip() if value else None


@lru_cache(maxsize=1)
def get_repository() -> ResearchRepository:
    return ResearchRepository()


def _repository() -> ResearchRepository:
    repository = get_repository()
    repository.ensure_schema()
    return repository


@router.get("/health")
def health() -> dict:
    settings = MySqlSettings.from_env()
    try:
        get_repository().ping()
        return {"ok": True, "mysql": {**settings.public_dict(), "reachable": True}}
    except Exception as exc:
        return {
            "ok": False,
            "mysql": {**settings.public_dict(), "reachable": False},
            "error": f"{type(exc).__name__}: {exc}",
        }


@router.get("/watchlists")
def list_watchlists() -> list[dict]:
    repository = _repository()
    groups = repository.list_groups()
    for group in groups:
        group["items"] = repository.list_items(group["id"])
    return groups


@router.post("/watchlists", status_code=201)
def create_watchlist(payload: GroupCreate) -> dict:
    try:
        return _repository().create_group(payload.name)
    except Exception as exc:
        if "Duplicate" in str(exc):
            raise HTTPException(status_code=409, detail="watchlist name already exists") from exc
        raise


@router.delete("/watchlists/{group_id}")
def delete_watchlist(group_id: int) -> dict:
    if not _repository().delete_group(group_id):
        raise HTTPException(status_code=404, detail="watchlist not found")
    return {"ok": True}


@router.post("/watchlists/{group_id}/items", status_code=201)
def add_watchlist_item(group_id: int, payload: ItemCreate) -> dict:
    return _repository().add_item(
        group_id=group_id,
        symbol=payload.symbol,
        name=payload.name,
        market=payload.market,
        asset_type=payload.asset_type,
        notes=payload.notes,
    )


@router.delete("/watchlists/items/{item_id}")
def delete_watchlist_item(item_id: int) -> dict:
    if not _repository().delete_item(item_id):
        raise HTTPException(status_code=404, detail="watchlist item not found")
    return {"ok": True}


@router.put("/watchlists/{group_id}/order")
def reorder_watchlist_items(group_id: int, payload: ItemReorder) -> dict:
    try:
        _repository().reorder_items(group_id, payload.item_ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True}


@router.get("/market/snapshots")
def market_snapshots(group_id: int, force: bool = False) -> dict:
    items = _repository().list_items(group_id)
    results: list[dict] = []
    for item in items:
        try:
            snapshot = market_service.snapshot(
                symbol=item["symbol"],
                asset_type=item["asset_type"],
                force=force,
            )
            results.append({"item_id": item["id"], "symbol": item["symbol"], **snapshot})
        except Exception as exc:
            results.append(
                {
                    "item_id": item["id"],
                    "symbol": item["symbol"],
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    return {
        "group_id": group_id,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "items": results,
    }


@router.get("/market/radar")
def market_radar(force: bool = False) -> dict:
    """Global context, A-share board ranking and descriptive theme lifecycle."""
    return radar_service.snapshot(force=force)


@router.get("/market/breadth")
def market_breadth(universe: Literal["nasdaq100", "csi300"] = "nasdaq100") -> dict:
    try:
        return breadth_service.snapshot(universe)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"市场广度暂不可用：{exc}") from exc


@router.get("/market/board-leaders")
def market_board_leaders(
    kind: Literal["industry", "concept"],
    name: str = Query(min_length=1, max_length=64),
    code: str = Query(default="", max_length=32),
    force: bool = False,
) -> dict:
    return radar_service.board_leaders(
        kind=kind,
        name=name.strip(),
        code=code.strip(),
        force=force,
    )


@router.get("/market/intelligence")
def market_intelligence(force: bool = False) -> dict:
    payload = intelligence_service.snapshot(_repository(), force=force)
    return {**payload, "ai": intelligence_service.ai_status()}


@router.post("/market/ai-analysis")
def market_ai_analysis(payload: AiAnalysisRequest) -> dict:
    if payload.mode == "theme" and not payload.theme:
        raise HTTPException(status_code=400, detail="theme is required for theme analysis")
    try:
        radar = {**radar_service.snapshot(), "verified_analysis": ai_analysis_context()}
        intelligence = intelligence_service.snapshot(_repository())
        return intelligence_service.generate_ai_analysis(
            mode=payload.mode,
            radar=radar,
            intelligence=intelligence,
            theme=payload.theme,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def ai_analysis_context() -> dict:
    try:
        runtime, history = AnalysisRuntimeConfig.from_env(), HistoryConfig.from_env()
        if not runtime.enabled or not history.enabled:
            return {"status": "disabled", "reason": "analysis_not_enabled_no_fetch"}
        snapshot = get_analysis_service(runtime, history).latest()
        return {"status": snapshot["status"], "analysis_id": snapshot["analysis_id"],
                "as_of_trade_date": snapshot["metadata"]["as_of_trade_date"], "computed_at": snapshot["metadata"]["computed_at"],
                "is_current_target": snapshot["is_current_target"], "input_batch_id": snapshot["metadata"]["input_batch_id"],
                "quality_version": snapshot["metadata"]["quality_version"], "quality_status": snapshot["metadata"]["quality"]["status"],
                "config_hash": snapshot["metadata"]["config_hash"], "source_refs": snapshot["metadata"]["source_refs"],
                "algorithm_manifest": snapshot["metadata"]["algorithm_manifest"],
                **{name: {key: snapshot[name].get(key) for key in ("score", "status", "state", "reasons", "notice", "metrics")} for name in ("trend", "risk", "breadth")}}
    except LookupError:
        return {"status": "not_computed", "reason": "no_existing_snapshot_no_fetch"}
    except Exception:
        return {"status": "unavailable", "reason": "analysis_read_failed_no_fallback_to_legacy"}

