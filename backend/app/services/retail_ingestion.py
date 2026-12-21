import csv
import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.ingestion import IngestionJob
from app.models.retail import RetailOrder
from app.services.ingestion_logs import (
    build_ingestion_context,
    create_ingestion_failure_evidence,
    log_ingestion_event,
    resolve_ingestion_failure_incident,
)


logger = logging.getLogger(__name__)

CSV_COLUMNS = (
    "order_id",
    "customer_id",
    "product_id",
    "order_date",
    "quantity",
    "unit_price",
    "total_amount",
    "region",
    "order_status",
)
SOURCE_SYSTEM = "synthetic-retail"
SOURCE_QUALIFIED_NAME = "retail.orders.snapshot_10000"
SOURCE_SNAPSHOT_KEY = "retail-orders-snapshot-v1"
DATA_DIRECTORY = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "synthetic"
    / "retail"
)
CENT = Decimal("0.01")
VALID_REGIONS = {"Northeast", "Midwest", "South", "West"}
VALID_ORDER_STATUSES = {"pending", "processing", "shipped", "delivered", "cancelled"}


@dataclass(frozen=True)
class ScenarioConfig:
    scenario: str
    filename: str
    batch_key: str
    target_qualified_name: str
    expected_record_count: int
    source_scope_key: str
    batch_status: str
    job_status: str


SCENARIOS = {
    "healthy": ScenarioConfig(
        scenario="healthy",
        filename="orders_healthy_3000.csv",
        batch_key="retail-orders-healthy-v1",
        target_qualified_name="retail.orders.healthy_batch",
        expected_record_count=3_000,
        source_scope_key="orders:1-3000",
        batch_status="completed",
        job_status="succeeded",
    ),
    "interrupted": ScenarioConfig(
        scenario="interrupted",
        filename="orders_interrupted_received_3000.csv",
        batch_key="retail-orders-interrupted-v1",
        target_qualified_name="retail.orders.interrupted_batch",
        expected_record_count=10_000,
        source_scope_key="orders:snapshot-1-10000",
        batch_status="partial",
        job_status="partial",
    ),
}


class RetailIngestionError(Exception):
    pass


class DatasetValidationError(RetailIngestionError):
    pass


class OwnerNotFoundError(RetailIngestionError):
    pass


class AssetOwnershipConflictError(RetailIngestionError):
    pass


class BatchMetadataConflictError(RetailIngestionError):
    pass


class OrderConflictError(RetailIngestionError):
    pass


class DatabasePersistenceError(RetailIngestionError):
    pass


def register_asset(
    db: Session,
    *,
    asset_type: str,
    qualified_name: str,
    source_system: str,
    owner_user_id: UUID,
    description: str | None = None,
    criticality: str | None = None,
    classification: str | None = None,
) -> tuple[DataAsset, bool]:
    owner = (
        db.query(AppUser)
        .filter_by(user_id=owner_user_id)
        .with_for_update()
        .one_or_none()
    )
    if owner is None:
        raise OwnerNotFoundError("The specified asset owner does not exist.")

    asset = (
        db.query(DataAsset)
        .filter_by(source_system=source_system, qualified_name=qualified_name)
        .one_or_none()
    )
    if asset is not None:
        if asset.owner_user_id != owner_user_id:
            raise AssetOwnershipConflictError(
                "The existing asset is assigned to a different owner."
            )
        return asset, False

    asset = DataAsset(
        asset_type=asset_type,
        qualified_name=qualified_name,
        source_system=source_system,
        description=description,
        owner_user_id=owner_user_id,
        criticality=criticality,
        classification=classification,
    )
    db.add(asset)
    db.flush()
    return asset, True


def load_scenario_orders(
    scenario: str,
    data_directory: Path = DATA_DIRECTORY,
) -> list[dict[str, Any]]:
    config = SCENARIOS.get(scenario)
    if config is None:
        raise DatasetValidationError("Unknown retail dataset scenario.")

    snapshot = _read_csv(data_directory / "orders_snapshot_10000.csv", 10_000)
    batch_rows = _read_csv(data_directory / config.filename, 3_000)
    if batch_rows != snapshot[:3_000]:
        raise DatasetValidationError(
            f"{config.filename} does not match the first 3,000 snapshot records."
        )

    _parse_orders(snapshot, "orders_snapshot_10000.csv")
    return _parse_orders(batch_rows, config.filename)


def _read_csv(path: Path, expected_count: int) -> list[dict[str, str]]:
    try:
        with path.open(newline="", encoding="utf-8") as csv_file:
            reader = csv.DictReader(csv_file)
            if tuple(reader.fieldnames or ()) != CSV_COLUMNS:
                raise DatasetValidationError(
                    f"{path.name} must contain the approved retail order columns."
                )
            rows = list(reader)
    except (OSError, csv.Error):
        raise DatasetValidationError(f"Unable to read dataset file {path.name}.") from None

    if len(rows) != expected_count:
        raise DatasetValidationError(
            f"{path.name} must contain exactly {expected_count} records."
        )

    order_ids = set()
    for row_number, row in enumerate(rows, start=2):
        if None in row or any(value is None for value in row.values()):
            raise DatasetValidationError(
                f"{path.name} row {row_number} has an invalid number of columns."
            )
        if any(not row[column].strip() for column in CSV_COLUMNS):
            raise DatasetValidationError(
                f"{path.name} row {row_number} contains an empty required value."
            )
        order_id = row["order_id"]
        if order_id in order_ids:
            raise DatasetValidationError(
                f"{path.name} contains duplicate order IDs."
            )
        order_ids.add(order_id)

    return rows


def _parse_orders(
    rows: list[dict[str, str]],
    filename: str,
) -> list[dict[str, Any]]:
    parsed = []
    for row_number, row in enumerate(rows, start=2):
        try:
            order_date = date.fromisoformat(row["order_date"])
            quantity = int(row["quantity"])
            unit_price = Decimal(row["unit_price"])
            total_amount = Decimal(row["total_amount"])
        except (InvalidOperation, ValueError):
            raise DatasetValidationError(
                f"{filename} row {row_number} has an invalid date or numeric value."
            ) from None

        if quantity <= 0:
            raise DatasetValidationError(
                f"{filename} row {row_number} quantity must be positive."
            )
        try:
            unit_price_is_valid = (
                unit_price.is_finite()
                and unit_price >= 0
                and unit_price.quantize(CENT) == unit_price
            )
            total_amount_is_valid = (
                total_amount.is_finite()
                and total_amount >= 0
                and total_amount.quantize(CENT) == total_amount
                and total_amount == unit_price * quantity
            )
        except InvalidOperation:
            raise DatasetValidationError(
                f"{filename} row {row_number} has an invalid monetary value."
            ) from None
        if not unit_price_is_valid:
            raise DatasetValidationError(
                f"{filename} row {row_number} has an invalid unit price."
            )
        if not total_amount_is_valid:
            raise DatasetValidationError(
                f"{filename} row {row_number} total_amount does not match quantity times unit_price."
            )
        if row["region"] not in VALID_REGIONS:
            raise DatasetValidationError(
                f"{filename} row {row_number} has an unsupported region."
            )
        if row["order_status"] not in VALID_ORDER_STATUSES:
            raise DatasetValidationError(
                f"{filename} row {row_number} has an unsupported order status."
            )

        parsed.append(
            {
                "order_id": row["order_id"],
                "customer_id": row["customer_id"],
                "product_id": row["product_id"],
                "order_date": order_date,
                "quantity": quantity,
                "unit_price": unit_price,
                "total_amount": total_amount,
                "region": row["region"],
                "order_status": row["order_status"],
            }
        )
    return parsed


def _get_demo_assets(
    db: Session,
    owner_user_id: UUID,
) -> tuple[DataAsset, dict[str, DataAsset]]:
    source_asset, _ = register_asset(
        db,
        asset_type="source_dataset",
        qualified_name=SOURCE_QUALIFIED_NAME,
        source_system=SOURCE_SYSTEM,
        owner_user_id=owner_user_id,
        description="Canonical synthetic retail order snapshot.",
    )
    config_assets = {}
    for config in SCENARIOS.values():
        target_asset, _ = register_asset(
            db,
            asset_type="table",
            qualified_name=config.target_qualified_name,
            source_system="data-pulse",
            owner_user_id=owner_user_id,
            description=f"Logical target for the {config.scenario} retail batch.",
        )
        config_assets[config.scenario] = target_asset
    return source_asset, config_assets


def _ensure_batch(
    db: Session,
    *,
    config: ScenarioConfig,
    source_asset: DataAsset,
    target_asset: DataAsset,
    now: datetime,
) -> tuple[DataBatch, str, int]:
    db.query(DataAsset).filter_by(asset_id=target_asset.asset_id).with_for_update().one()
    batch = (
        db.query(DataBatch)
        .filter_by(target_asset_id=target_asset.asset_id, batch_key=config.batch_key)
        .with_for_update()
        .one_or_none()
    )
    if batch is None:
        batch = DataBatch(
            target_asset_id=target_asset.asset_id,
            source_asset_id=source_asset.asset_id,
            batch_key=config.batch_key,
            source_snapshot_key=SOURCE_SNAPSHOT_KEY,
            source_scope_key=config.source_scope_key,
            expected_record_count=config.expected_record_count,
            received_record_count=0,
            status="ingesting",
            started_at=now,
        )
        db.add(batch)
        db.flush()
        previous_status = "pending"
        previous_received_count = 0
        return batch, previous_status, previous_received_count

    if (
        batch.source_asset_id != source_asset.asset_id
        or batch.source_snapshot_key != SOURCE_SNAPSHOT_KEY
        or batch.source_scope_key != config.source_scope_key
        or batch.expected_record_count != config.expected_record_count
    ):
        raise BatchMetadataConflictError(
            "The existing batch metadata conflicts with the selected scenario."
        )

    previous_status = batch.status
    previous_received_count = batch.received_record_count
    if batch.status not in {"completed", "partial"}:
        batch.status = "ingesting"
        batch.started_at = batch.started_at or now
        batch.completed_at = None
    return batch, previous_status, previous_received_count


def _create_ingestion_job(
    db: Session,
    *,
    batch_id: UUID,
    owner_user_id: UUID,
    now: datetime,
) -> IngestionJob:
    latest_attempt = (
        db.query(func.max(IngestionJob.attempt_no))
        .filter_by(batch_id=batch_id)
        .scalar()
        or 0
    )
    job = IngestionJob(
        batch_id=batch_id,
        attempt_no=latest_attempt + 1,
        status="running",
        initiated_by_user_id=owner_user_id,
        queued_at=now,
        started_at=now,
        records_read_count=0,
        records_written_count=0,
    )
    db.add(job)
    db.flush()
    return job


def _find_orders_to_insert(
    existing_orders: list[RetailOrder],
    incoming_orders: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    incoming_by_id = {order["order_id"]: order for order in incoming_orders}
    existing_by_id = {order.order_id: order for order in existing_orders}

    if existing_by_id.keys() - incoming_by_id.keys():
        raise OrderConflictError(
            "Stored batch records do not match the selected dataset."
        )

    fields = (
        "customer_id",
        "product_id",
        "order_date",
        "quantity",
        "unit_price",
        "total_amount",
        "region",
        "order_status",
    )
    new_orders = []
    for order_id, incoming in incoming_by_id.items():
        existing = existing_by_id.get(order_id)
        if existing is None:
            new_orders.append(incoming)
            continue
        if any(getattr(existing, field) != incoming[field] for field in fields):
            raise OrderConflictError(
                "A stored order ID conflicts with the incoming dataset."
            )
    return new_orders


def batch_metrics(
    expected_record_count: int | None,
    received_record_count: int,
) -> tuple[int | None, Decimal | None]:
    if expected_record_count is None:
        return None, None
    missing_record_count = max(expected_record_count - received_record_count, 0)
    if expected_record_count == 0:
        return missing_record_count, None
    shortfall_percentage = (
        Decimal(missing_record_count * 100) / Decimal(expected_record_count)
    )
    return missing_record_count, shortfall_percentage


def _mark_job_failed(
    db: Session,
    *,
    batch_id: UUID,
    job_id: UUID,
    previous_status: str,
    previous_received_count: int,
    failure_code: str,
    failure_summary: str,
) -> None:
    with db.begin():
        batch = (
            db.query(DataBatch)
            .filter_by(batch_id=batch_id)
            .with_for_update()
            .one()
        )
        job = (
            db.query(IngestionJob)
            .filter_by(ingestion_job_id=job_id)
            .with_for_update()
            .one()
        )
        now = datetime.now(timezone.utc)
        job.status = "failed"
        job.completed_at = now
        job.failure_code = failure_code
        job.failure_summary = failure_summary

        duration_seconds = (
            max((now - job.started_at).total_seconds(), 0)
            if job.started_at is not None
            else None
        )
        failure_log = log_ingestion_event(
            db,
            job=job,
            severity="error",
            event_code="INGESTION_FAILED",
            message=failure_summary,
            context=build_ingestion_context(
                batch,
                attempt_no=job.attempt_no,
                records_read_count=job.records_read_count,
                records_written_count=job.records_written_count,
                duration_seconds=duration_seconds,
                failure_code=failure_code,
            ),
            occurred_at=now,
        )
        create_ingestion_failure_evidence(
            db,
            batch=batch,
            job=job,
            job_log=failure_log,
            failure_code=failure_code,
            failure_summary=failure_summary,
            occurred_at=now,
        )

        if previous_received_count == 0 and previous_status not in {"completed", "partial"}:
            batch.status = "failed"
            batch.completed_at = now


def ingest_retail_scenario(
    db: Session,
    *,
    scenario: str,
    owner_user_id: UUID,
) -> dict[str, Any]:
    config = SCENARIOS.get(scenario)
    if config is None:
        raise DatasetValidationError("Unknown retail dataset scenario.")

    now = datetime.now(timezone.utc)
    attempt_committed = False
    try:
        with db.begin():
            source_asset, target_assets = _get_demo_assets(db, owner_user_id)
            target_asset = target_assets[scenario]
            batch, previous_status, previous_received_count = _ensure_batch(
                db,
                config=config,
                source_asset=source_asset,
                target_asset=target_asset,
                now=now,
            )
            job = _create_ingestion_job(
                db,
                batch_id=batch.batch_id,
                owner_user_id=owner_user_id,
                now=now,
            )
            batch_id = batch.batch_id
            job_id = job.ingestion_job_id
            attempt_no = job.attempt_no
            source_asset_id = source_asset.asset_id
            target_asset_id = target_asset.asset_id
            log_ingestion_event(
                db,
                job=job,
                severity="info",
                event_code="INGESTION_STARTED",
                message="Retail ingestion attempt started.",
                context=build_ingestion_context(
                    batch,
                    attempt_no=job.attempt_no,
                ),
                occurred_at=now,
            )
        attempt_committed = True

        orders = load_scenario_orders(scenario)
        with db.begin():
            batch = (
                db.query(DataBatch)
                .filter_by(batch_id=batch_id)
                .with_for_update()
                .one()
            )
            job = (
                db.query(IngestionJob)
                .filter_by(ingestion_job_id=job_id)
                .with_for_update()
                .one()
            )
            existing_orders = (
                db.query(RetailOrder)
                .filter_by(batch_id=batch_id)
                .with_for_update()
                .all()
            )
            new_orders = _find_orders_to_insert(existing_orders, orders)
            db.add_all(
                [
                    RetailOrder(batch_id=batch_id, **order)
                    for order in new_orders
                ]
            )
            db.flush()

            completed_at = datetime.now(timezone.utc)
            job.status = config.job_status
            job.records_read_count = len(orders)
            job.records_written_count = len(new_orders)
            job.completed_at = completed_at
            job.failure_code = None
            job.failure_summary = None

            batch.received_record_count = len(orders)
            batch.status = config.batch_status
            batch.completed_at = completed_at
            log_ingestion_event(
                db,
                job=job,
                severity="info",
                event_code="INGESTION_COMPLETED",
                message="Retail ingestion attempt completed.",
                context=build_ingestion_context(
                    batch,
                    attempt_no=job.attempt_no,
                    records_read_count=len(orders),
                    records_written_count=len(new_orders),
                    duration_seconds=max(
                        (completed_at - job.started_at).total_seconds(),
                        0,
                    ) if job.started_at is not None else None,
                ),
                occurred_at=completed_at,
            )
            resolve_ingestion_failure_incident(db, batch, completed_at)

        missing_record_count, shortfall_percentage = batch_metrics(
            config.expected_record_count,
            len(orders),
        )
        return {
            "scenario": scenario,
            "batch_id": batch_id,
            "batch_key": config.batch_key,
            "source_asset_id": source_asset_id,
            "target_asset_id": target_asset_id,
            "source_snapshot_key": SOURCE_SNAPSHOT_KEY,
            "source_scope_key": config.source_scope_key,
            "status": config.batch_status,
            "expected_record_count": config.expected_record_count,
            "received_record_count": len(orders),
            "missing_record_count": missing_record_count,
            "shortfall_percentage": shortfall_percentage,
            "ingestion_job_id": job_id,
            "attempt_no": attempt_no,
            "job_status": config.job_status,
            "records_read_count": len(orders),
            "records_written_count": len(new_orders),
        }
    except DatasetValidationError as error:
        if attempt_committed:
            _mark_job_failed(
                db,
                batch_id=batch_id,
                job_id=job_id,
                previous_status=previous_status,
                previous_received_count=previous_received_count,
                failure_code="CSV_VALIDATION_FAILED",
                failure_summary=str(error),
            )
        raise
    except OrderConflictError as error:
        if attempt_committed:
            _mark_job_failed(
                db,
                batch_id=batch_id,
                job_id=job_id,
                previous_status=previous_status,
                previous_received_count=previous_received_count,
                failure_code="ORDER_CONFLICT",
                failure_summary=str(error),
            )
        raise
    except SQLAlchemyError:
        if attempt_committed:
            _mark_job_failed(
                db,
                batch_id=batch_id,
                job_id=job_id,
                previous_status=previous_status,
                previous_received_count=previous_received_count,
                failure_code="DATABASE_WRITE_FAILED",
                failure_summary="Database write failed.",
            )
        raise DatabasePersistenceError("Retail ingestion could not be persisted.") from None
