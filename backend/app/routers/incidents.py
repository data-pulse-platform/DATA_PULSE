from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.incidents import (
    IncidentNotFoundError,
    IncidentReadError,
    get_incident_detail,
    list_incidents,
)


router = APIRouter()

IncidentCategory = Literal[
    "ingestion_failure",
    "record_shortfall",
    "stale_data",
    "quality_violation",
    "lineage_issue",
    "governance_concern",
]
IncidentSeverity = Literal["low", "medium", "high", "critical"]
IncidentStatus = Literal["open", "investigating", "resolved", "closed"]


class IncidentBatchResponse(BaseModel):
    batch_id: UUID
    batch_key: str
    status: Literal["pending", "ingesting", "completed", "partial", "failed"]
    expected_record_count: int | None
    received_record_count: int
    created_at: datetime
    completed_at: datetime | None


class IncidentAssetResponse(BaseModel):
    asset_id: UUID
    qualified_name: str
    asset_type: Literal["source_dataset", "table", "view", "report", "file", "stream"]
    source_system: str


class IncidentItemResponse(BaseModel):
    incident_id: UUID
    title: str
    category: IncidentCategory
    severity: IncidentSeverity
    status: IncidentStatus
    description: str
    detected_at: datetime
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    reporter_user_id: UUID | None
    assigned_user_id: UUID | None
    batch: IncidentBatchResponse | None
    asset: IncidentAssetResponse | None


class IncidentSummaryResponse(BaseModel):
    scope: Literal["global"]
    total_incidents: int
    open_incidents: int
    investigating_incidents: int
    critical_or_high_incidents: int


class IncidentListResponse(BaseModel):
    items: list[IncidentItemResponse]
    total: int
    limit: int
    offset: int
    summary: IncidentSummaryResponse


class IncidentDetailResponse(IncidentItemResponse):
    evidence_count: int


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@router.get("/incidents", response_model=IncidentListResponse)
def read_incidents(
    search: str | None = Query(default=None, max_length=200),
    severity: IncidentSeverity | None = None,
    status: IncidentStatus | None = None,
    category: IncidentCategory | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    start_at = _utc(start_at)
    end_at = _utc(end_at)
    if start_at is not None and end_at is not None and start_at > end_at:
        raise HTTPException(
            status_code=422,
            detail="start_at must be earlier than or equal to end_at.",
        )
    try:
        return list_incidents(
            db,
            search=search,
            severity=severity,
            status=status,
            category=category,
            start_at=start_at,
            end_at=end_at,
            limit=limit,
            offset=offset,
        )
    except IncidentReadError:
        raise HTTPException(
            status_code=503,
            detail="Incident inventory could not be retrieved.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Incident inventory could not be retrieved.",
        ) from None


@router.get("/incidents/{incident_id}", response_model=IncidentDetailResponse)
def read_incident_detail(
    incident_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        return get_incident_detail(db, incident_id)
    except IncidentNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except IncidentReadError:
        raise HTTPException(
            status_code=503,
            detail="Incident details could not be retrieved.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Incident details could not be retrieved.",
        ) from None
