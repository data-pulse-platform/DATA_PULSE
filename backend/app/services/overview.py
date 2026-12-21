from collections import Counter, defaultdict
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.assets import DataAsset, DataBatch
from app.models.incidents import Incident
from app.models.ingestion import IngestionJob
from app.models.quality import QualityCheck, QualityResult


HEALTH_STATES = ("healthy", "warning", "failed", "unevaluated", "in_progress")
ACTIVE_INCIDENT_STATUSES = ("open", "investigating")
IN_PROGRESS_BATCH_STATUSES = ("pending", "ingesting")


class OverviewQueryError(Exception):
    pass


def _asset_health(batch_status: str | None, outcomes: list[str]) -> str:
    if batch_status is None:
        return "unevaluated"
    if batch_status in IN_PROGRESS_BATCH_STATUSES:
        return "in_progress"
    if batch_status == "failed":
        return "failed"
    if batch_status == "partial":
        return "warning"
    if not outcomes:
        return "unevaluated"
    if any(outcome in {"failed", "error"} for outcome in outcomes):
        return "failed"
    if all(outcome == "passed" for outcome in outcomes):
        return "healthy"
    if any(outcome in {"warning", "skipped"} for outcome in outcomes):
        return "warning"
    return "unevaluated"


def get_overview(db: Session, limit: int = 10) -> dict:
    try:
        total_assets = db.query(func.count(DataAsset.asset_id)).scalar() or 0

        ranked_batches = (
            db.query(
                DataBatch.batch_id.label("batch_id"),
                DataBatch.target_asset_id.label("asset_id"),
                DataBatch.status.label("status"),
                func.row_number()
                .over(
                    partition_by=DataBatch.target_asset_id,
                    order_by=(DataBatch.created_at.desc(), DataBatch.batch_id.desc()),
                )
                .label("batch_rank"),
            )
            .subquery()
        )
        latest_batches = (
            db.query(
                ranked_batches.c.batch_id,
                ranked_batches.c.asset_id,
                ranked_batches.c.status,
            )
            .filter(ranked_batches.c.batch_rank == 1)
            .all()
        )

        outcomes_by_batch: dict[object, list[str]] = defaultdict(list)
        latest_batch_ids = [batch.batch_id for batch in latest_batches]
        if latest_batch_ids:
            results = (
                db.query(QualityResult.batch_id, QualityResult.outcome)
                .join(
                    QualityCheck,
                    QualityResult.quality_check_id == QualityCheck.quality_check_id,
                )
                .join(DataBatch, QualityResult.batch_id == DataBatch.batch_id)
                .filter(QualityResult.batch_id.in_(latest_batch_ids))
                .filter(QualityCheck.asset_id == DataBatch.target_asset_id)
                .all()
            )
            for batch_id, outcome in results:
                outcomes_by_batch[batch_id].append(outcome)

        health_counts = Counter({state: 0 for state in HEALTH_STATES})
        assets_with_batches = set()
        for batch in latest_batches:
            assets_with_batches.add(batch.asset_id)
            state = _asset_health(
                batch.status,
                outcomes_by_batch[batch.batch_id],
            )
            health_counts[state] += 1
        health_counts["unevaluated"] += total_assets - len(assets_with_batches)

        active_incidents = (
            db.query(func.count(Incident.incident_id))
            .filter(Incident.status.in_(ACTIVE_INCIDENT_STATUSES))
            .scalar()
            or 0
        )

        job_rows = (
            db.query(IngestionJob, DataBatch, DataAsset)
            .join(DataBatch, IngestionJob.batch_id == DataBatch.batch_id)
            .join(DataAsset, DataBatch.target_asset_id == DataAsset.asset_id)
            .order_by(IngestionJob.queued_at.desc(), IngestionJob.ingestion_job_id.desc())
            .limit(limit)
            .all()
        )
        recent_jobs = [
            {
                "ingestion_job_id": job.ingestion_job_id,
                "batch_id": batch.batch_id,
                "batch_key": batch.batch_key,
                "asset_id": asset.asset_id,
                "asset_name": asset.qualified_name,
                "status": job.status,
                "attempt_no": job.attempt_no,
                "queued_at": job.queued_at,
                "started_at": job.started_at,
                "completed_at": job.completed_at,
                "records_read_count": job.records_read_count,
                "records_written_count": job.records_written_count,
                "failure_code": job.failure_code,
                "failure_summary": job.failure_summary,
            }
            for job, batch, asset in job_rows
        ]

        incident_rows = (
            db.query(Incident, DataBatch, DataAsset)
            .outerjoin(DataBatch, Incident.batch_id == DataBatch.batch_id)
            .outerjoin(
                DataAsset,
                DataAsset.asset_id
                == func.coalesce(Incident.asset_id, DataBatch.target_asset_id),
            )
            .order_by(Incident.detected_at.desc(), Incident.incident_id.desc())
            .limit(limit)
            .all()
        )
        recent_incidents = [
            {
                "incident_id": incident.incident_id,
                "title": incident.title,
                "description": incident.description,
                "category": incident.category,
                "severity": incident.severity,
                "status": incident.status,
                "detected_at": incident.detected_at,
                "batch_id": batch.batch_id if batch is not None else None,
                "batch_key": batch.batch_key if batch is not None else None,
                "asset_id": asset.asset_id if asset is not None else None,
                "asset_name": asset.qualified_name if asset is not None else None,
            }
            for incident, batch, asset in incident_rows
        ]

        return {
            "generated_at": datetime.now(timezone.utc),
            "asset_health": {
                "total_assets": total_assets,
                **{state: health_counts[state] for state in HEALTH_STATES},
                "method": (
                    "Health uses each asset's latest-created batch. Healthy requires "
                    "a completed batch with at least one result for a check on that asset "
                    "and all such results passed. In-progress, partial, failed, and "
                    "unevaluated batches remain distinct."
                ),
            },
            "active_incidents": active_incidents,
            "recent_ingestion_jobs": recent_jobs,
            "recent_incidents": recent_incidents,
        }
    except SQLAlchemyError as error:
        raise OverviewQueryError("Overview data could not be retrieved.") from error
