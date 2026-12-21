from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.overview import OverviewQueryError, get_overview


router = APIRouter()


class AssetHealthResponse(BaseModel):
    total_assets: int
    healthy: int
    warning: int
    failed: int
    unevaluated: int
    in_progress: int
    method: str


class RecentIngestionJobResponse(BaseModel):
    ingestion_job_id: UUID
    batch_id: UUID
    batch_key: str
    asset_id: UUID
    asset_name: str
    status: Literal["queued", "running", "succeeded", "partial", "failed", "cancelled"]
    attempt_no: int
    queued_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    records_read_count: int
    records_written_count: int
    failure_code: str | None
    failure_summary: str | None


class RecentIncidentResponse(BaseModel):
    incident_id: UUID
    title: str
    description: str
    category: str
    severity: Literal["low", "medium", "high", "critical"]
    status: Literal["open", "investigating", "resolved", "closed"]
    detected_at: datetime
    batch_id: UUID | None
    batch_key: str | None
    asset_id: UUID | None
    asset_name: str | None


class OverviewResponse(BaseModel):
    generated_at: datetime
    asset_health: AssetHealthResponse
    active_incidents: int
    recent_ingestion_jobs: list[RecentIngestionJobResponse]
    recent_incidents: list[RecentIncidentResponse]


@router.get("/overview", response_model=OverviewResponse)
def read_overview(
    limit: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    try:
        return get_overview(db, limit=limit)
    except OverviewQueryError:
        raise HTTPException(
            status_code=503,
            detail="Overview data could not be retrieved.",
        ) from None
