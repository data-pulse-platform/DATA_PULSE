from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.quality_validation import (
    BatchNotFoundError,
    QualityValidationError,
    get_quality_validation,
    validate_quality,
)


router = APIRouter()


class QualityValidationRequest(BaseModel):
    source_updated_at: datetime | None = None
    evaluated_at: datetime | None = None
    warning_threshold_hours: int = Field(default=24, ge=0)
    stale_threshold_hours: int = Field(default=72, ge=0)
    incoming_records: list[dict[str, object]] | None = None
    schema_fields: list[str] | None = None


class ValidationIssueResponse(BaseModel):
    code: str
    description: str
    severity: str


class FreshnessResponse(BaseModel):
    status: Literal["passed", "warning", "failed"]
    state: Literal["fresh", "delayed", "stale", "unknown"]
    source_updated_at: datetime | None
    batch_ingestion_at: datetime | None
    evaluated_at: datetime
    delay_hours: float | None
    warning_threshold_hours: int
    stale_threshold_hours: int
    issues: list[ValidationIssueResponse]


class FieldQualityResponse(BaseModel):
    status: Literal["passed", "warning", "failed"]
    duplicate_record_count: int
    null_field_count: int
    invalid_value_count: int
    schema_field_count: int
    issues: list[ValidationIssueResponse]
    evaluated_at: datetime


class QualityValidationResponse(BaseModel):
    batch_id: UUID
    batch_key: str
    target_asset_id: UUID
    status: Literal["passed", "warning", "failed"]
    freshness: FreshnessResponse
    field_quality: FieldQualityResponse
    evaluated_at: datetime


def quality_validation_to_response(result) -> QualityValidationResponse:
    return QualityValidationResponse(
        batch_id=result.batch_id,
        batch_key=result.batch_key,
        target_asset_id=result.target_asset_id,
        status=result.status,
        freshness=FreshnessResponse(
            status=result.freshness.status,
            state=result.freshness.state,
            source_updated_at=result.freshness.source_updated_at,
            batch_ingestion_at=result.freshness.batch_ingestion_at,
            evaluated_at=result.freshness.evaluated_at,
            delay_hours=result.freshness.delay_hours,
            warning_threshold_hours=result.freshness.warning_threshold_hours,
            stale_threshold_hours=result.freshness.stale_threshold_hours,
            issues=[
                ValidationIssueResponse(
                    code=issue.code,
                    description=issue.description,
                    severity=issue.severity,
                )
                for issue in result.freshness.issues
            ],
        ),
        field_quality=FieldQualityResponse(
            status=result.field_quality.status,
            duplicate_record_count=result.field_quality.duplicate_record_count,
            null_field_count=result.field_quality.null_field_count,
            invalid_value_count=result.field_quality.invalid_value_count,
            schema_field_count=result.field_quality.schema_field_count,
            issues=[
                ValidationIssueResponse(
                    code=issue.code,
                    description=issue.description,
                    severity=issue.severity,
                )
                for issue in result.field_quality.issues
            ],
            evaluated_at=result.field_quality.evaluated_at,
        ),
        evaluated_at=result.evaluated_at,
    )


@router.post(
    "/batches/{batch_id}/quality-validation",
    response_model=QualityValidationResponse,
)
def run_quality_validation(
    batch_id: UUID,
    request: QualityValidationRequest | None = None,
    db: Session = Depends(get_db),
):
    request = request or QualityValidationRequest()
    try:
        result = validate_quality(
            db,
            batch_id,
            source_updated_at=request.source_updated_at,
            evaluated_at=request.evaluated_at,
            warning_threshold_hours=request.warning_threshold_hours,
            stale_threshold_hours=request.stale_threshold_hours,
            incoming_records=request.incoming_records,
            schema_fields=request.schema_fields,
        )
        return quality_validation_to_response(result)
    except BatchNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except QualityValidationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.get(
    "/batches/{batch_id}/quality-validation",
    response_model=QualityValidationResponse,
)
def get_quality_validation_result(
    batch_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        result = get_quality_validation(db, batch_id)
        return quality_validation_to_response(result)
    except BatchNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except QualityValidationError as error:
        raise HTTPException(
            status_code=404 if "has not been run" in str(error) else 503,
            detail=str(error),
        ) from None
