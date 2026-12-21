from uuid import UUID

from sqlalchemy import and_, cast, func, or_, String
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.ingestion import IngestionJob
from app.models.quality import QualityCheck, QualityResult
from app.services.quality_validation import (
    FRESHNESS_CHECK_CODE,
    FRESHNESS_EVALUATION_KEY,
    QUALITY_CHECK_CODE,
    QUALITY_EVALUATION_KEY,
    QUALITY_VERSION,
    QualityValidationError,
    get_quality_validation,
)
from app.services.reconciliation import (
    RECONCILIATION_CHECK_CODE,
    RECONCILIATION_EVALUATION_KEY,
    RECONCILIATION_VERSION,
    ReconciliationError,
    get_reconciliation,
)


class AssetNotFoundError(Exception):
    pass


class AssetReadError(Exception):
    pass


def _asset_fields(asset: DataAsset, owner: AppUser) -> dict:
    return {
        "asset_id": asset.asset_id,
        "asset_type": asset.asset_type,
        "qualified_name": asset.qualified_name,
        "source_system": asset.source_system,
        "description": asset.description,
        "criticality": asset.criticality,
        "classification": asset.classification,
        "created_at": asset.created_at,
        "updated_at": asset.updated_at,
        "owner": {
            "user_id": owner.user_id,
            "display_name": owner.display_name,
            "email": owner.email,
        },
    }


def list_assets(
    db: Session,
    *,
    search: str | None = None,
    asset_type: str | None = None,
    source_system: str | None = None,
    criticality: str | None = None,
    classification: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict:
    try:
        latest_batch = (
            db.query(
                DataBatch.target_asset_id.label("asset_id"),
                DataBatch.batch_id.label("batch_id"),
                DataBatch.status.label("status"),
                DataBatch.created_at.label("created_at"),
                func.row_number()
                .over(
                    partition_by=DataBatch.target_asset_id,
                    order_by=(DataBatch.created_at.desc(), DataBatch.batch_id.desc()),
                )
                .label("batch_rank"),
            )
            .subquery()
        )

        filters = []
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    DataAsset.qualified_name.ilike(pattern),
                    DataAsset.source_system.ilike(pattern),
                    DataAsset.description.ilike(pattern),
                    cast(DataAsset.asset_id, String).ilike(pattern),
                )
            )
        if asset_type is not None:
            filters.append(DataAsset.asset_type == asset_type)
        if source_system is not None:
            filters.append(DataAsset.source_system == source_system)
        if criticality is not None:
            filters.append(DataAsset.criticality == criticality)
        if classification is not None:
            filters.append(DataAsset.classification == classification)

        total = (
            db.query(func.count(DataAsset.asset_id))
            .filter(*filters)
            .scalar()
            or 0
        )
        rows = (
            db.query(
                DataAsset,
                AppUser,
                latest_batch.c.batch_id,
                latest_batch.c.status,
                latest_batch.c.created_at,
            )
            .join(AppUser, DataAsset.owner_user_id == AppUser.user_id)
            .outerjoin(
                latest_batch,
                and_(
                    latest_batch.c.asset_id == DataAsset.asset_id,
                    latest_batch.c.batch_rank == 1,
                ),
            )
            .filter(*filters)
            .order_by(DataAsset.created_at.desc(), DataAsset.asset_id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )

        items = []
        for asset, owner, batch_id, batch_status, batch_created_at in rows:
            items.append(
                {
                    **_asset_fields(asset, owner),
                    "latest_batch_id": batch_id,
                    "latest_batch_status": batch_status,
                    "latest_batch_created_at": batch_created_at,
                }
            )
        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    except SQLAlchemyError as error:
        raise AssetReadError("Asset inventory could not be retrieved.") from error


def get_asset_detail(
    db: Session,
    asset_id: UUID,
    *,
    batch_limit: int = 10,
    batch_offset: int = 0,
) -> dict:
    try:
        asset = db.query(DataAsset).filter_by(asset_id=asset_id).one_or_none()
        if asset is None:
            raise AssetNotFoundError("Asset not found.")

        owner = db.query(AppUser).filter_by(user_id=asset.owner_user_id).one()
        latest_batch = (
            db.query(DataBatch)
            .filter_by(target_asset_id=asset.asset_id)
            .order_by(DataBatch.created_at.desc(), DataBatch.batch_id.desc())
            .first()
        )
        batch_query = db.query(DataBatch).filter(
            or_(
                DataBatch.target_asset_id == asset.asset_id,
                DataBatch.source_asset_id == asset.asset_id,
            )
        )
        batches_total = batch_query.count()
        batch_rows = (
            batch_query
            .order_by(DataBatch.created_at.desc(), DataBatch.batch_id.desc())
            .offset(batch_offset)
            .limit(batch_limit)
            .all()
        )
        batches = []
        for batch in batch_rows:
            is_source = batch.source_asset_id == asset.asset_id
            is_target = batch.target_asset_id == asset.asset_id
            batches.append(
                {
                    "batch_id": batch.batch_id,
                    "source_asset_id": batch.source_asset_id,
                    "target_asset_id": batch.target_asset_id,
                    "asset_role": (
                        "source_and_target"
                        if is_source and is_target
                        else "source"
                        if is_source
                        else "target"
                    ),
                    "batch_key": batch.batch_key,
                    "source_snapshot_key": batch.source_snapshot_key,
                    "source_scope_key": batch.source_scope_key,
                    "expected_record_count": batch.expected_record_count,
                    "received_record_count": batch.received_record_count,
                    "status": batch.status,
                    "started_at": batch.started_at,
                    "completed_at": batch.completed_at,
                    "created_at": batch.created_at,
                }
            )

        latest_job_row = (
            db.query(IngestionJob, DataBatch.batch_key)
            .join(DataBatch, IngestionJob.batch_id == DataBatch.batch_id)
            .filter(DataBatch.target_asset_id == asset.asset_id)
            .order_by(IngestionJob.queued_at.desc(), IngestionJob.ingestion_job_id.desc())
            .first()
        )
        latest_job = None
        if latest_job_row is not None:
            latest_job, latest_job_batch_key = latest_job_row
            latest_job = {
                "ingestion_job_id": latest_job.ingestion_job_id,
                "batch_id": latest_job.batch_id,
                "batch_key": latest_job_batch_key,
                "attempt_no": latest_job.attempt_no,
                "status": latest_job.status,
                "queued_at": latest_job.queued_at,
                "started_at": latest_job.started_at,
                "completed_at": latest_job.completed_at,
                "records_read_count": latest_job.records_read_count,
                "records_written_count": latest_job.records_written_count,
                "failure_code": latest_job.failure_code,
                "failure_summary": latest_job.failure_summary,
            }

        reconciliation_batch_id = (
            db.query(QualityResult.batch_id)
            .join(
                QualityCheck,
                QualityResult.quality_check_id == QualityCheck.quality_check_id,
            )
            .join(DataBatch, QualityResult.batch_id == DataBatch.batch_id)
            .filter(DataBatch.target_asset_id == asset.asset_id)
            .filter(QualityCheck.asset_id == asset.asset_id)
            .filter(
                QualityCheck.check_code == RECONCILIATION_CHECK_CODE,
                QualityCheck.version == RECONCILIATION_VERSION,
                QualityResult.evaluation_key == RECONCILIATION_EVALUATION_KEY,
            )
            .order_by(
                QualityResult.evaluated_at.desc(),
                QualityResult.quality_result_id.desc(),
            )
            .first()
        )
        reconciliation = (
            get_reconciliation(db, reconciliation_batch_id[0])
            if reconciliation_batch_id is not None
            else None
        )

        freshness_check = aliased(QualityCheck)
        field_check = aliased(QualityCheck)
        freshness_result = aliased(QualityResult)
        field_result = aliased(QualityResult)
        quality_batch = (
            db.query(DataBatch.batch_id)
            .join(
                freshness_result,
                freshness_result.batch_id == DataBatch.batch_id,
            )
            .join(
                freshness_check,
                freshness_result.quality_check_id
                == freshness_check.quality_check_id,
            )
            .join(
                field_result,
                field_result.batch_id == DataBatch.batch_id,
            )
            .join(
                field_check,
                field_result.quality_check_id == field_check.quality_check_id,
            )
            .filter(DataBatch.target_asset_id == asset.asset_id)
            .filter(
                freshness_check.asset_id == asset.asset_id,
                freshness_check.check_code == FRESHNESS_CHECK_CODE,
                freshness_check.version == QUALITY_VERSION,
                freshness_result.evaluation_key == FRESHNESS_EVALUATION_KEY,
                field_check.asset_id == asset.asset_id,
                field_check.check_code == QUALITY_CHECK_CODE,
                field_check.version == QUALITY_VERSION,
                field_result.evaluation_key == QUALITY_EVALUATION_KEY,
            )
            .order_by(
                func.greatest(
                    freshness_result.evaluated_at,
                    field_result.evaluated_at,
                ).desc(),
                DataBatch.batch_id.desc(),
            )
            .first()
        )
        quality_validation = (
            get_quality_validation(db, quality_batch[0])
            if quality_batch is not None
            else None
        )

        return {
            **_asset_fields(asset, owner),
            "latest_batch_id": latest_batch.batch_id if latest_batch is not None else None,
            "latest_batch_status": latest_batch.status if latest_batch is not None else None,
            "latest_batch_created_at": (
                latest_batch.created_at if latest_batch is not None else None
            ),
            "batches": batches,
            "batches_total": batches_total,
            "batches_limit": batch_limit,
            "batches_offset": batch_offset,
            "latest_ingestion_job": latest_job,
            "latest_reconciliation": reconciliation,
            "latest_quality_validation": quality_validation,
        }
    except AssetNotFoundError:
        raise
    except (ReconciliationError, QualityValidationError) as error:
        raise AssetReadError("Stored asset validation results could not be retrieved.") from error
    except SQLAlchemyError as error:
        raise AssetReadError("Asset details could not be retrieved.") from error
