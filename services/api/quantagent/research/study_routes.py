from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from quantagent.research.analysis import AnalysisRuntimeConfig
from quantagent.research.config import HistoryConfig
from quantagent.research.study import historical_view
from quantagent.research.study_store import study_service


router = APIRouter(prefix="/api/research/studies/ndx", tags=["historical-research"])
StudyId = Annotated[str, Path(pattern=r"^[a-f0-9]{64}$")]
RunId = Annotated[str, Path(pattern=r"^[a-f0-9]{32}$")]


class StudyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


def configured():
    try:
        enabled = HistoryConfig.from_env().enabled and AnalysisRuntimeConfig.from_env().enabled
    except ValueError:
        enabled = False
    if not enabled:
        raise HTTPException(503, detail="历史研究未启用，请使用统一start.bat启动。")


def public_run(run):
    return {key: value for key, value in run.items() if key not in {"key", "updated"}}


@router.post("/runs", status_code=202)
def start_study(payload: StudyRequest):
    configured()
    try:
        return public_run(study_service.start(payload.batch_id))
    except RuntimeError:
        raise HTTPException(409, detail="已有其他历史研究任务运行，请稍后重试。") from None


@router.get("/runs/{run_id}")
def study_progress(run_id: RunId):
    configured()
    try:
        return public_run(study_service.progress(run_id))
    except LookupError:
        raise HTTPException(410, detail="任务记录已过期或服务重启；可读取最近已保存研究。") from None


def read_report(study_id=None, anchor_date=None):
    configured()
    try:
        study = study_service.store.load(study_id) if study_id else study_service.store.latest()
        return historical_view(study, anchor_date)
    except FileNotFoundError:
        raise HTTPException(404, detail="尚无该历史研究报告，请手动生成。") from None
    except LookupError:
        raise HTTPException(422, detail="所选日期没有可用评分，请选择已评分交易日。") from None
    except Exception:
        raise HTTPException(503, detail="研究文件读取或完整性校验失败，未忽略错误。") from None


@router.get("/latest")
def latest_study():
    return read_report()


@router.get("/reports/{study_id}")
def study_report(study_id: StudyId, anchor_date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
    return read_report(study_id, anchor_date)


@router.get("/reports/{study_id}/dates")
def study_dates(study_id: StudyId, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    configured()
    try:
        study = study_service.store.load(study_id)
        features = study["features"][offset:offset + limit]
        return {"study_id": study_id, "total": len(study["features"]), "offset": offset,
                "features": features, "outcomes": {feature["date"]: study["outcomes"][feature["date"]] for feature in features},
                "notice": "outcomes是事后结果，非特征、预测或当时可见信息。"}
    except FileNotFoundError:
        raise HTTPException(404, detail="研究报告不存在。") from None
    except Exception:
        raise HTTPException(503, detail="研究文件读取或校验失败。") from None
