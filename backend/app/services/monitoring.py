from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import String, and_, cast, func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.models.assets import DataAsset, DataBatch
from app.models.ingestion import IngestionJob
from app.models.quality import QualityCheck, QualityResult
from app.services.quality_validation import (
    FRESHNESS_CHECK_CODE,
    FRESHNESS_EVALUATION_KEY,
    QUALITY_CHECK_CODE,
    QUALITY_EVALUATION_KEY,
    QUALITY_VERSION,
    QualityValidationResult,
    quality_validation_from_results,
)
from app.services.reconciliation import (
    RECONCILIATION_CHECK_CODE,
    RECONCILIATION_EVALUATION_KEY,
    RECONCILIATION_VERSION,
    ReconciliationResult,
    reconciliation_from_result,
)
from app.services.retail_ingestion import batch_metrics


BATCH_STATUSES = ("pending", "ingesting", "completed", "partial", "failed")
JOB_STATUSES = ("queued", "running", "succeeded", "partial", "failed", "cancelled")


class MonitoringReadError(Exception):
    pass


class MonitoringBatchNotFoundError(MonitoringReadError):
    pass


class MonitoringAssetNotFoundError(MonitoringReadError):
    pass


@dataclass(frozen=True)
class MonitoringBatchItem:
    batch: DataBatch
    source_asset: DataAsset | None
    target_asset: DataAsset | None
    latest_job: IngestionJob | None
    missing_record_count: int | None
    shortfall_percentage: float | None
    reconciliation: ReconciliationResult | None
    reconciliation_state: str
    quality_validation: QualityValidationResult | None
    quality_validation_state: str


def normalize_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _status_counts(db: Session, model: Any, statuses: tuple[str, ...], id_column: Any):
    total = db.query(func.count(id_column)).scalar() or 0
    counts = {status: 0 for status in statuses}
    for status, count in db.query(model.status, func.count(id_column)).group_by(model.status):
        counts[status] = count
    return total, counts


def get_monitoring_data(
    db: Session,
    *,
    search: str | None = None,
    batch_id: UUID | None = None,
    asset_id: UUID | None = None,
    batch_status: str | None = None,
    job_status: str | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[dict[str, Any], list[MonitoringBatchItem], int]:
    try:
        return _get_monitoring_data(
            db,
            search=search,
            batch_id=batch_id,
            asset_id=asset_id,
            batch_status=batch_status,
            job_status=job_status,
            start_at=start_at,
            end_at=end_at,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as error:
        raise MonitoringReadError("Monitoring data could not be loaded.") from error


def _get_monitoring_data(
    db: Session,
    *,
    search: str | None,
    batch_id: UUID | None,
    asset_id: UUID | None,
    batch_status: str | None,
    job_status: str | None,
    start_at: datetime | None,
    end_at: datetime | None,
    limit: int,
    offset: int,
) -> tuple[dict[str, Any], list[MonitoringBatchItem], int]:
    if batch_id is not None and not db.query(DataBatch.batch_id).filter_by(
        batch_id=batch_id
    ).first():
        raise MonitoringBatchNotFoundError("Batch not found.")
    if asset_id is not None and not db.query(DataAsset.asset_id).filter_by(
        asset_id=asset_id
    ).first():
        raise MonitoringAssetNotFoundError("Asset not found.")

    total_batches, batch_status_counts = _status_counts(
        db, DataBatch, BATCH_STATUSES, DataBatch.batch_id
    )
    total_jobs, job_status_counts = _status_counts(
        db, IngestionJob, JOB_STATUSES, IngestionJob.ingestion_job_id
    )
    summary = {
        "total_batches": total_batches,
        "batch_status_counts": batch_status_counts,
        "total_jobs": total_jobs,
        "job_status_counts": job_status_counts,
    }

    source_asset = aliased(DataAsset, name="source_asset")
    target_asset = aliased(DataAsset, name="target_asset")
    latest_job = aliased(IngestionJob, name="latest_job")
    ranked_jobs = (
        db.query(
            IngestionJob.ingestion_job_id.label("ingestion_job_id"),
            IngestionJob.batch_id.label("batch_id"),
            func.row_number()
            .over(
                partition_by=IngestionJob.batch_id,
                order_by=(
                    IngestionJob.attempt_no.desc(),
                    IngestionJob.queued_at.desc(),
                    IngestionJob.ingestion_job_id.desc(),
                ),
            )
            .label("attempt_rank"),
        )
        .subquery()
    )
    query = (
        db.query(DataBatch, source_asset, target_asset, latest_job)
        .outerjoin(source_asset, DataBatch.source_asset_id == source_asset.asset_id)
        .outerjoin(target_asset, DataBatch.target_asset_id == target_asset.asset_id)
        .outerjoin(
            ranked_jobs,
            and_(
                ranked_jobs.c.batch_id == DataBatch.batch_id,
                ranked_jobs.c.attempt_rank == 1,
            ),
        )
        .outerjoin(
            latest_job,
            latest_job.ingestion_job_id == ranked_jobs.c.ingestion_job_id,
        )
    )

    if batch_id is not None:
        query = query.filter(DataBatch.batch_id == batch_id)
    if asset_id is not None:
        query = query.filter(
            or_(
                DataBatch.source_asset_id == asset_id,
                DataBatch.target_asset_id == asset_id,
            )
        )
    if batch_status is not None:
        query = query.filter(DataBatch.status == batch_status)
    if job_status is not None:
        query = query.filter(latest_job.status == job_status)
    start_at = normalize_datetime(start_at)
    end_at = normalize_datetime(end_at)
    if start_at is not None:
        query = query.filter(DataBatch.created_at >= start_at)
    if end_at is not None:
        query = query.filter(DataBatch.created_at <= end_at)
    normalized_search = search.strip() if search else ""
    if normalized_search:
        pattern = f"%{normalized_search}%"
        query = query.filter(
            or_(
                DataBatch.batch_key.ilike(pattern),
                cast(DataBatch.batch_id, String).ilike(pattern),
                source_asset.qualified_name.ilike(pattern),
                source_asset.source_system.ilike(pattern),
                cast(source_asset.asset_id, String).ilike(pattern),
                target_asset.qualified_name.ilike(pattern),
                target_asset.source_system.ilike(pattern),
                cast(target_asset.asset_id, String).ilike(pattern),
                cast(latest_job.ingestion_job_id, String).ilike(pattern),
                db.query(IngestionJob.ingestion_job_id)
                .filter(
                    IngestionJob.batch_id == DataBatch.batch_id,
                    cast(IngestionJob.ingestion_job_id, String).ilike(pattern),
                )
                .exists(),
            )
        )

    total = query.with_entities(func.count(DataBatch.batch_id)).scalar() or 0
    rows = (
        query.order_by(DataBatch.created_at.desc(), DataBatch.batch_id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    batch_ids = [batch.batch_id for batch, _, _, _ in rows]
    evaluation_map: dict[UUID, dict[str, QualityResult]] = {
        current_batch_id: {} for current_batch_id in batch_ids
    }
    if batch_ids:
        evaluations = (
            db.query(QualityResult, QualityCheck)
            .join(
                DataBatch,
                QualityResult.batch_id == DataBatch.batch_id,
            )
            .join(
                QualityCheck,
                QualityResult.quality_check_id == QualityCheck.quality_check_id,
            )
            .filter(
                DataBatch.batch_id.in_(batch_ids),
                QualityCheck.asset_id == DataBatch.target_asset_id,
                or_(
                    and_(
                        QualityCheck.check_code == RECONCILIATION_CHECK_CODE,
                        QualityCheck.version == RECONCILIATION_VERSION,
                        QualityResult.evaluation_key == RECONCILIATION_EVALUATION_KEY,
                    ),
                    and_(
                        QualityCheck.check_code == FRESHNESS_CHECK_CODE,
                        QualityCheck.version == QUALITY_VERSION,
                        QualityResult.evaluation_key == FRESHNESS_EVALUATION_KEY,
                    ),
                    and_(
                        QualityCheck.check_code == QUALITY_CHECK_CODE,
                        QualityCheck.version == QUALITY_VERSION,
                        QualityResult.evaluation_key == QUALITY_EVALUATION_KEY,
                    ),
                ),
            )
            .all()
        )
        for result, check in evaluations:
            evaluation_map[result.batch_id][check.check_code] = result

    items = []
    for batch, source, target, job in rows:
        results = evaluation_map[batch.batch_id]
        reconciliation_row = results.get(RECONCILIATION_CHECK_CODE)
        reconciliation = (
            reconciliation_from_result(batch, reconciliation_row)
            if reconciliation_row is not None
            else None
        )
        freshness_row = results.get(FRESHNESS_CHECK_CODE)
        quality_row = results.get(QUALITY_CHECK_CODE)
        quality_validation = None
        if freshness_row is not None and quality_row is not None:
            quality_validation = quality_validation_from_results(
                batch,
                freshness_row,
                quality_row,
            )
        if freshness_row is None and quality_row is None:
            quality_validation_state = "unevaluated"
        elif quality_validation is None:
            quality_validation_state = "incomplete"
        else:
            quality_validation_state = "available"

        missing_count, shortfall = batch_metrics(
            batch.expected_record_count,
            batch.received_record_count,
        )
        items.append(
            MonitoringBatchItem(
                batch=batch,
                source_asset=source,
                target_asset=target,
                latest_job=job,
                missing_record_count=missing_count,
                shortfall_percentage=(
                    float(shortfall) if shortfall is not None else None
                ),
                reconciliation=reconciliation,
                reconciliation_state=(
                    "available" if reconciliation is not None else "unevaluated"
                ),
                quality_validation=quality_validation,
                quality_validation_state=quality_validation_state,
            )
        )

    return summary, items, total
