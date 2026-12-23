from __future__ import annotations

import copy
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool

from quantagent.research.analysis import AnalysisBusy, AnalysisExpired, AnalysisRuntimeConfig, get_analysis_service
from quantagent.research.analysis_repository import AnalysisRepository
from quantagent.research.config import HistoryConfig


router = APIRouter(prefix="/api/research/analysis", tags=["market-analysis"])
SnapshotId = Annotated[str, Path(pattern=r"^[a-f0-9]{32}$")]
RunId = Annotated[str, Path(pattern=r"^[a-f0-9]{8}-[a-f0-9]{32}$")]


class StartAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: Literal["^NDX"] = "^NDX"
    include_breadth: StrictBool = False


def configuration():
    try:
        runtime, history = AnalysisRuntimeConfig.from_env(), HistoryConfig.from_env()
    except ValueError:
        raise HTTPException(503, detail={"code": "analysis_config_invalid", "message": "市场分析配置无效"}) from None
    if not runtime.enabled or not history.enabled:
        raise HTTPException(503, detail={"code": "analysis_disabled", "message": "市场分析未启用，原有功能可继续使用"})
    return runtime, history


def service():
    runtime, history = configuration()
    try:
        return get_analysis_service(runtime, history)
    except Exception:
        raise HTTPException(503, detail={"code": "analysis_not_ready", "message": "分析日历或归档尚未就绪；请核对显式迁移，无自动DDL"}) from None


def public_payload(value):
    payload = copy.deepcopy(value)
    payload.pop("algorithm_sources", None)
    if isinstance(payload.get("snapshot"), dict):
        payload["snapshot"].pop("algorithm_sources", None)
    return payload


@router.post("/runs")
def start_analysis(request: StartAnalysis):
    reader = service()
    try:
        payload, status = reader.start(request.include_breadth)
        return JSONResponse(public_payload(payload), status_code=status)
    except AnalysisBusy as exc:
        raise HTTPException(409, detail={"code": "analysis_busy", "message": "已有其他分析正在执行", "run_id": exc.run_id}) from None
    except Exception:
        raise HTTPException(503, detail={"code": "analysis_unavailable", "message": "市场分析或归档不可用，没有降级为未保存的成功结果"}) from None


@router.get("/runs/{run_id}")
def analysis_progress(run_id: RunId):
    reader = service()
    try:
        return public_payload(reader.progress(run_id))
    except AnalysisExpired:
        raise HTTPException(410, detail={"code": "run_expired", "message": "任务状态已过期或服务已重启；已保存快照可按ID读取"}) from None
    except LookupError:
        raise HTTPException(404, detail={"code": "run_not_found", "message": "未找到分析任务"}) from None
    except Exception:
        raise HTTPException(503, detail={"code": "run_unavailable", "message": "任务状态暂不可用"}) from None


@router.get("/latest")
def latest_analysis(symbol: Literal["^NDX"] = "^NDX"):
    reader = service()
    try:
        return public_payload(reader.latest())
    except LookupError:
        raise HTTPException(404, detail={"code": "analysis_not_found", "message": "尚无分析快照，请手动发起计算"}) from None
    except Exception:
        raise HTTPException(503, detail={"code": "latest_unavailable", "message": "最近分析读取失败"}) from None


@router.get("/snapshots/{analysis_id}")
def analysis_snapshot(analysis_id: SnapshotId, include_sources: bool = False):
    _, history = configuration()
    if not history.persistence_enabled:
        raise HTTPException(503, detail={"code": "analysis_persistence_disabled", "message": "分析归档未启用"})
    try:
        payload = AnalysisRepository().load_analysis(analysis_id)
        payload = payload if include_sources else public_payload(payload)
        return {**payload, "archive_view": True, "archive_note": "固定历史分析与输入批次，不能当作当前实时行情"}
    except LookupError:
        raise HTTPException(404, detail={"code": "analysis_not_found", "message": "未找到分析归档"}) from None
    except Exception:
        raise HTTPException(503, detail={"code": "analysis_archive_unavailable", "message": "分析归档或完整性校验失败"}) from None
