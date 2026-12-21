from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.assets import DataBatch
from app.models.identity import AppUser
from app.models.incidents import Incident, IncidentEvidence, IncidentHypothesis, HypothesisEvidence
from app.models.ingestion import IngestionJob, JobLog
from app.models.quality import QualityCheck, QualityResult
from app.models.root_cause import RCAAnalysis, RCAAnalysisEvidence, RCAReviewDecision


RCA_RULE_VERSION = "rca-rules-v1"
CONFIDENCE_INTERPRETATION = "Evidence strength, not a probability or guarantee."

WEIGHT_INGESTION_FAILURE = Decimal("0.9500")
WEIGHT_QUALITY_FAILURE = Decimal("0.8500")
WEIGHT_FRESHNESS_FAILURE = Decimal("0.8000")
WEIGHT_VOLUME_ANOMALY = Decimal("0.8000")
WEIGHT_BATCH_COUNT = Decimal("0.6500")
WEIGHT_CONTRADICTION = Decimal("0.4000")
SCORING_UNCERTAINTY = Decimal("0.2500")
CONFIDENCE_CAP = Decimal("0.9500")
MINIMUM_EVIDENCE_STRENGTH = Decimal("0.4500")
CONFIDENCE_MEDIUM_THRESHOLD = Decimal("0.6000")
CONFIDENCE_HIGH_THRESHOLD = Decimal("0.7500")

RECONCILIATION_CHECK_CODE = "record-reconciliation"
FRESHNESS_CHECK_CODE = "freshness-validation-v1"
FIELD_QUALITY_CHECK_CODE = "retail-field-quality-v1"

FAILURE_CAUSES = {
    "CSV_VALIDATION_FAILED": "SOURCE_DATA_QUALITY_ISSUE",
    "ORDER_CONFLICT": "CONFLICTING_RETRY_DATA",
    "DATABASE_WRITE_FAILED": "DESTINATION_WRITE_FAILURE",
}

CAUSE_DESCRIPTIONS = {
    "INGESTION_EXECUTION_FAILURE": "An ingestion attempt failed.",
    "SOURCE_DATA_QUALITY_ISSUE": "Persisted validation evidence indicates source records contain invalid or missing values.",
    "CONFLICTING_RETRY_DATA": "An ingestion retry encountered conflicting stored records.",
    "DESTINATION_WRITE_FAILURE": "An ingestion attempt reported a destination database write failure.",
    "INCOMPLETE_DATA_TRANSFER": "The received record count is below the expected record count.",
    "DUPLICATE_RECORDS": "Persisted reconciliation or field-quality evidence reports duplicate identifiers.",
    "STALE_SOURCE_DATA": "Freshness evidence reports that source data is stale.",
    "DELAYED_SOURCE_UPDATE": "Freshness evidence reports a delayed source-data update.",
    "SCHEMA_INCONSISTENCY": "Persisted field-quality evidence reports missing, unexpected, or inconsistent schema fields.",
    "UNEXPECTED_VOLUME_CHANGE": "Reconciliation evidence reports a significant volume drop or increase.",
}

EvidenceSourceType = Literal[
    "job_log",
    "data_batch",
    "quality_result",
    "batch_asset_consumption",
    "lineage_relationship",
]
EvidenceStance = Literal["supports", "contradicts"]
ReviewAction = Literal["accepted", "rejected", "inconclusive"]


class RootCauseAnalysisError(Exception):
    pass


class IncidentNotFoundError(RootCauseAnalysisError):
    pass


class AnalysisNotFoundError(RootCauseAnalysisError):
    pass


class ReviewerNotFoundError(RootCauseAnalysisError):
    pass


class HypothesisNotFoundError(RootCauseAnalysisError):
    pass


class InvalidReviewError(RootCauseAnalysisError):
    pass


class EvidenceRelationshipError(RootCauseAnalysisError):
    pass


@dataclass(frozen=True)
class EvidenceContext:
    evidence: IncidentEvidence
    source_type: EvidenceSourceType
    source_id: UUID
    source_object: Any
    batch_id: UUID | None


@dataclass(frozen=True)
class EvidenceSignal:
    evidence_id: UUID
    stance: EvidenceStance
    weight: Decimal
    scoring_group: tuple[str, str]
    detail: str


@dataclass
class CauseCandidate:
    cause_code: str
    signals: list[EvidenceSignal]


@dataclass(frozen=True)
class HypothesisReport:
    hypothesis: IncidentHypothesis
    evidence_links: list[tuple[HypothesisEvidence, EvidenceSourceType, UUID]]
    latest_review: RCAReviewDecision | None


@dataclass(frozen=True)
class AnalysisReport:
    analysis: RCAAnalysis
    findings: list[HypothesisReport]


def _json_safe(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def _count(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not number.is_finite() or number < 0 or number != number.to_integral_value():
        return None
    return int(number)


def _related_batch_ids(db: Session, incident: Incident) -> set[UUID]:
    if incident.batch_id is not None:
        return {incident.batch_id}
    if incident.asset_id is None:
        return set()

    batches = (
        db.query(DataBatch.batch_id)
        .filter(
            or_(
                DataBatch.target_asset_id == incident.asset_id,
                DataBatch.source_asset_id == incident.asset_id,
            )
        )
        .order_by(DataBatch.created_at.desc(), DataBatch.batch_id)
        .limit(20)
        .all()
    )
    return {batch_id for (batch_id,) in batches}


def _source_identity(evidence: IncidentEvidence) -> tuple[EvidenceSourceType, UUID]:
    sources = (
        ("data_batch", evidence.data_batch_id),
        ("job_log", evidence.job_log_id),
        ("quality_result", evidence.quality_result_id),
        ("batch_asset_consumption", evidence.batch_asset_consumption_id),
        ("lineage_relationship", evidence.lineage_relationship_id),
    )
    populated = [(source_type, source_id) for source_type, source_id in sources if source_id]
    if len(populated) != 1:
        raise EvidenceRelationshipError(
            "Incident evidence must reference exactly one valid source."
        )
    source_type, source_id = populated[0]
    return source_type, source_id


def _source_batch_id(context: EvidenceContext) -> UUID | None:
    if context.batch_id is not None:
        return context.batch_id
    if context.source_type == "job_log" and isinstance(context.source_object, tuple):
        _, job = context.source_object
        return job.batch_id
    if context.source_type == "quality_result" and isinstance(
        context.source_object,
        QualityResult,
    ):
        return context.source_object.batch_id
    return None


def _source_details(context: EvidenceContext) -> dict[str, Any]:
    source = context.source_object
    if context.source_type == "data_batch" and isinstance(source, DataBatch):
        return {
            "batch_key": source.batch_key,
            "status": source.status,
            "expected_record_count": source.expected_record_count,
            "received_record_count": source.received_record_count,
            "started_at": source.started_at,
            "completed_at": source.completed_at,
        }
    if context.source_type == "quality_result" and isinstance(source, QualityResult):
        check = source.quality_check
        return {
            "check_code": check.check_code,
            "evaluation_key": source.evaluation_key,
            "outcome": source.outcome,
            "observed_value": source.observed_value,
            "expected_value": source.expected_value,
            "details": source.details,
            "evaluated_at": source.evaluated_at,
        }
    if context.source_type == "job_log" and isinstance(source, tuple):
        log_entry, job = source
        return {
            "ingestion_job_id": job.ingestion_job_id,
            "attempt_no": job.attempt_no,
            "job_status": job.status,
            "failure_code": job.failure_code,
            "failure_summary": job.failure_summary,
            "event_code": log_entry.event_code,
            "severity": log_entry.severity,
            "message": log_entry.message,
            "context": log_entry.context,
            "occurred_at": log_entry.occurred_at,
        }
    return {}


def _analysis_evidence_snapshot(context: EvidenceContext) -> dict[str, Any]:
    return _json_safe({
        "source_type": context.source_type,
        "source_id": context.source_id,
        "source_observation": _source_details(context),
        "incident_evidence": {
            "evidence_id": context.evidence.evidence_id,
            "evidence_role": context.evidence.evidence_role,
            "relevance_score": context.evidence.relevance_score,
            "evidence_snapshot": context.evidence.evidence_snapshot,
            "observed_at": context.evidence.observed_at,
            "created_at": context.evidence.created_at,
        },
    })


def _new_incident_evidence(
    incident_id: UUID,
    source_type: EvidenceSourceType,
    source_id: UUID,
    source_object: Any,
    batch_id: UUID | None,
) -> IncidentEvidence:
    if source_type == "data_batch" and isinstance(source_object, DataBatch):
        source_fields = {
            "data_batch_id": source_id,
            "job_log_id": None,
            "quality_result_id": None,
            "batch_asset_consumption_id": None,
            "lineage_relationship_id": None,
        }
    elif source_type == "job_log":
        source_fields = {
            "data_batch_id": None,
            "job_log_id": source_id,
            "quality_result_id": None,
            "batch_asset_consumption_id": None,
            "lineage_relationship_id": None,
        }
    elif source_type == "quality_result":
        source_fields = {
            "data_batch_id": None,
            "job_log_id": None,
            "quality_result_id": source_id,
            "batch_asset_consumption_id": None,
            "lineage_relationship_id": None,
        }
    else:
        raise EvidenceRelationshipError(
            "RCA cannot create a reference for this evidence source type."
        )

    return IncidentEvidence(
        incident_id=incident_id,
        **source_fields,
        evidence_role="rca_source_reference",
        relevance_score=Decimal("0.5000"),
        evidence_snapshot={
            "source_type": source_type,
            "source_id": str(source_id),
            "batch_id": str(batch_id) if batch_id is not None else None,
        },
        observed_at=datetime.now(timezone.utc),
    )


def _collect_evidence(
    db: Session,
    incident: Incident,
) -> list[EvidenceContext]:
    existing_links = (
        db.query(IncidentEvidence)
        .filter_by(incident_id=incident.incident_id)
        .order_by(IncidentEvidence.created_at, IncidentEvidence.evidence_id)
        .all()
    )
    existing_by_identity: dict[tuple[EvidenceSourceType, UUID], IncidentEvidence] = {}
    linked_batch_ids = _related_batch_ids(db, incident)
    linked_quality_ids: set[UUID] = set()
    linked_log_ids: set[UUID] = set()

    for evidence in existing_links:
        source_type, source_id = _source_identity(evidence)
        existing_by_identity.setdefault((source_type, source_id), evidence)
        if source_type == "data_batch":
            linked_batch_ids.add(source_id)
        elif source_type == "quality_result":
            linked_quality_ids.add(source_id)
        elif source_type == "job_log":
            linked_log_ids.add(source_id)

    batches: dict[UUID, DataBatch] = {}
    if linked_batch_ids:
        batches.update({
            batch.batch_id: batch
            for batch in db.query(DataBatch)
            .filter(DataBatch.batch_id.in_(linked_batch_ids))
            .all()
        })

    quality_filters = []
    if linked_batch_ids:
        quality_filters.append(QualityResult.batch_id.in_(linked_batch_ids))
    if linked_quality_ids:
        quality_filters.append(QualityResult.quality_result_id.in_(linked_quality_ids))
    quality_results: dict[UUID, QualityResult] = {}
    if quality_filters:
        quality_results.update({
            result.quality_result_id: result
            for result in (
                db.query(QualityResult)
                .join(QualityCheck)
                .filter(or_(*quality_filters))
                .all()
            )
        })
        linked_batch_ids.update(result.batch_id for result in quality_results.values())

    log_filters = []
    if linked_batch_ids:
        log_filters.append(IngestionJob.batch_id.in_(linked_batch_ids))
    if linked_log_ids:
        log_filters.append(JobLog.job_log_id.in_(linked_log_ids))
    job_logs: dict[UUID, tuple[JobLog, IngestionJob]] = {}
    if log_filters:
        job_logs.update({
            log_entry.job_log_id: (log_entry, job)
            for log_entry, job in (
                db.query(JobLog, IngestionJob)
                .join(
                    IngestionJob,
                    JobLog.ingestion_job_id == IngestionJob.ingestion_job_id,
                )
                .filter(or_(*log_filters))
                .all()
            )
        })
        linked_batch_ids.update(job.batch_id for _, job in job_logs.values())

    if linked_batch_ids:
        batches.update({
            batch.batch_id: batch
            for batch in db.query(DataBatch)
            .filter(DataBatch.batch_id.in_(linked_batch_ids))
            .all()
        })
        quality_results.update({
            result.quality_result_id: result
            for result in (
                db.query(QualityResult)
                .join(QualityCheck)
                .filter(QualityResult.batch_id.in_(linked_batch_ids))
                .all()
            )
        })
        job_logs.update({
            log_entry.job_log_id: (log_entry, job)
            for log_entry, job in (
                db.query(JobLog, IngestionJob)
                .join(
                    IngestionJob,
                    JobLog.ingestion_job_id == IngestionJob.ingestion_job_id,
                )
                .filter(IngestionJob.batch_id.in_(linked_batch_ids))
                .all()
            )
        })

    contexts_by_identity: dict[tuple[EvidenceSourceType, UUID], EvidenceContext] = {}
    for source_type, source_records in (
        ("data_batch", batches.values()),
        ("quality_result", quality_results.values()),
        ("job_log", job_logs.values()),
    ):
        for source_record in source_records:
            if source_type == "job_log":
                log_entry, job = source_record
                source_id = log_entry.job_log_id
                source_object: Any = (log_entry, job)
                batch_id = job.batch_id
            else:
                source_object = source_record
                source_id = (
                    source_record.batch_id
                    if source_type == "data_batch"
                    else source_record.quality_result_id
                )
                batch_id = source_record.batch_id

            identity = (source_type, source_id)
            evidence = existing_by_identity.get(identity)
            if evidence is None:
                evidence = _new_incident_evidence(
                    incident.incident_id,
                    source_type,
                    source_id,
                    source_object,
                    batch_id,
                )
                db.add(evidence)
                db.flush()
                existing_by_identity[identity] = evidence
            contexts_by_identity[identity] = EvidenceContext(
                evidence=evidence,
                source_type=source_type,
                source_id=source_id,
                source_object=source_object,
                batch_id=batch_id,
            )

    for evidence in existing_links:
        identity = _source_identity(evidence)
        if identity in contexts_by_identity:
            continue
        source_type, source_id = identity
        source_object = None
        batch_id = None
        if source_type == "data_batch":
            source_object = batches.get(source_id)
            batch_id = source_id
        elif source_type == "quality_result":
            source_object = quality_results.get(source_id)
            if source_object is not None:
                batch_id = source_object.batch_id
        elif source_type == "job_log":
            source_object = job_logs.get(source_id)
            if source_object is not None:
                batch_id = source_object[1].batch_id
        contexts_by_identity[identity] = EvidenceContext(
            evidence=evidence,
            source_type=source_type,
            source_id=source_id,
            source_object=source_object,
            batch_id=batch_id,
        )

    for identity, evidence in existing_by_identity.items():
        if identity not in contexts_by_identity:
            source_type, source_id = identity
            contexts_by_identity[identity] = EvidenceContext(
                evidence=evidence,
                source_type=source_type,
                source_id=source_id,
                source_object=None,
                batch_id=None,
            )

    return sorted(
        contexts_by_identity.values(),
        key=lambda context: (
            context.evidence.observed_at,
            context.source_type,
            str(context.source_id),
        ),
    )


def _signal(
    candidate: CauseCandidate,
    context: EvidenceContext,
    stance: EvidenceStance,
    weight: Decimal,
    detail: str,
) -> None:
    candidate.signals.append(EvidenceSignal(
        evidence_id=context.evidence.evidence_id,
        stance=stance,
        weight=weight,
        scoring_group=(
            "attempt",
            str(context.source_object[1].ingestion_job_id),
        )
        if context.source_type == "job_log"
        and isinstance(context.source_object, tuple)
        and candidate.cause_code
        in {
            "INGESTION_EXECUTION_FAILURE",
            "SOURCE_DATA_QUALITY_ISSUE",
            "CONFLICTING_RETRY_DATA",
            "DESTINATION_WRITE_FAILURE",
        }
        else (
            "batch",
            str(_source_batch_id(context)),
        )
        if _source_batch_id(context) is not None
        else ("evidence", str(context.evidence.evidence_id)),
        detail=detail,
    ))


def _candidate(
    candidates: dict[str, CauseCandidate],
    cause_code: str,
) -> CauseCandidate:
    candidate = candidates.get(cause_code)
    if candidate is None:
        candidate = CauseCandidate(cause_code=cause_code, signals=[])
        candidates[cause_code] = candidate
    return candidate


def _add_signal(
    candidates: dict[str, CauseCandidate],
    cause_code: str,
    context: EvidenceContext,
    stance: EvidenceStance,
    weight: Decimal,
    detail: str,
) -> None:
    _signal(
        _candidate(candidates, cause_code),
        context,
        stance,
        weight,
        detail,
    )


def _failure_cause(failure_code: str | None) -> str:
    if failure_code is None:
        return "INGESTION_EXECUTION_FAILURE"
    return FAILURE_CAUSES.get(failure_code, "INGESTION_EXECUTION_FAILURE")


def _identify_candidates(
    contexts: list[EvidenceContext],
) -> dict[str, CauseCandidate]:
    candidates: dict[str, CauseCandidate] = {}
    for context in contexts:
        source = context.source_object
        if context.source_type == "data_batch" and isinstance(source, DataBatch):
            expected = source.expected_record_count
            received = source.received_record_count
            if expected is not None and received < expected:
                _add_signal(
                    candidates,
                    "INCOMPLETE_DATA_TRANSFER",
                    context,
                    "supports",
                    WEIGHT_BATCH_COUNT,
                    f"Batch {source.batch_key} received {received} of {expected} expected records.",
                )

        if context.source_type == "job_log" and isinstance(source, tuple):
            log_entry, job = source
            log_failure_code = (
                log_entry.context.get("failure_code")
                if isinstance(log_entry.context, dict)
                and isinstance(log_entry.context.get("failure_code"), str)
                else None
            )
            failure_code = job.failure_code or log_failure_code
            if job.status == "failed" or log_entry.event_code == "INGESTION_FAILED":
                cause_code = _failure_cause(failure_code)
                weight = (
                    WEIGHT_INGESTION_FAILURE
                    if failure_code is not None
                    else WEIGHT_QUALITY_FAILURE
                )
                _add_signal(
                    candidates,
                    cause_code,
                    context,
                    "supports",
                    weight,
                    (
                        f"Ingestion attempt {job.attempt_no} failed"
                        + (f" with failure code {failure_code}." if failure_code else ".")
                    ),
                )

        if context.source_type != "quality_result" or not isinstance(
            source,
            QualityResult,
        ):
            continue

        check_code = source.quality_check.check_code
        observed = source.observed_value or {}
        issues = observed.get("issues", [])
        issue_codes = {
            item.get("code")
            for item in issues
            if isinstance(item, dict) and isinstance(item.get("code"), str)
        }

        if check_code == RECONCILIATION_CHECK_CODE:
            missing = _count(observed.get("missing_record_count"))
            duplicates = _count(observed.get("duplicate_record_count"))
            anomalies = observed.get("anomalies", [])
            anomaly_codes = {
                item.get("code")
                for item in anomalies
                if isinstance(item, dict) and isinstance(item.get("code"), str)
            }
            if (missing is not None and missing > 0) or anomaly_codes.intersection({
                "MISSING_RECORDS",
                "HIGH_MISSING_RECORD_PERCENTAGE",
            }):
                _add_signal(
                    candidates,
                    "INCOMPLETE_DATA_TRANSFER",
                    context,
                    "supports",
                    WEIGHT_QUALITY_FAILURE,
                    f"Reconciliation reports {missing or 'some'} missing records.",
                )
            if (duplicates is not None and duplicates > 0) or "DUPLICATE_RECORDS" in anomaly_codes:
                _add_signal(
                    candidates,
                    "DUPLICATE_RECORDS",
                    context,
                    "supports",
                    WEIGHT_QUALITY_FAILURE,
                    f"Reconciliation reports {duplicates or 'one or more'} duplicate identifiers.",
                )
            if anomaly_codes.intersection({
                "SIGNIFICANT_VOLUME_DROP",
                "UNEXPECTED_VOLUME_INCREASE",
                "VOLUME_INCREASE",
            }):
                _add_signal(
                    candidates,
                    "UNEXPECTED_VOLUME_CHANGE",
                    context,
                    "supports",
                    WEIGHT_VOLUME_ANOMALY,
                    "Reconciliation reports a significant volume drop or increase.",
                )
            if source.outcome == "passed":
                if not (
                    (missing is not None and missing > 0)
                    or anomaly_codes.intersection({
                        "MISSING_RECORDS",
                        "HIGH_MISSING_RECORD_PERCENTAGE",
                    })
                ):
                    _add_signal(
                        candidates,
                        "INCOMPLETE_DATA_TRANSFER",
                        context,
                        "contradicts",
                        WEIGHT_CONTRADICTION,
                        "The reconciliation check passed without missing-record evidence.",
                    )
                if not (
                    (duplicates is not None and duplicates > 0)
                    or "DUPLICATE_RECORDS" in anomaly_codes
                ):
                    _add_signal(
                        candidates,
                        "DUPLICATE_RECORDS",
                        context,
                        "contradicts",
                        WEIGHT_CONTRADICTION,
                        "The reconciliation check passed without duplicate-record evidence.",
                    )
                if not anomaly_codes.intersection({
                    "SIGNIFICANT_VOLUME_DROP",
                    "UNEXPECTED_VOLUME_INCREASE",
                    "VOLUME_INCREASE",
                }):
                    _add_signal(
                        candidates,
                        "UNEXPECTED_VOLUME_CHANGE",
                        context,
                        "contradicts",
                        WEIGHT_CONTRADICTION,
                        "The reconciliation check passed without a volume anomaly.",
                    )

        elif check_code == FRESHNESS_CHECK_CODE:
            state = observed.get("state")
            if state == "stale" or "STALE_DATA" in issue_codes:
                _add_signal(
                    candidates,
                    "STALE_SOURCE_DATA",
                    context,
                    "supports",
                    WEIGHT_FRESHNESS_FAILURE,
                    "Freshness validation classified the source data as stale.",
                )
            elif state == "delayed" or "DELAYED_DATA" in issue_codes:
                _add_signal(
                    candidates,
                    "DELAYED_SOURCE_UPDATE",
                    context,
                    "supports",
                    WEIGHT_FRESHNESS_FAILURE,
                    "Freshness validation classified the source update as delayed.",
                )
            elif source.outcome == "passed":
                for cause_code in ("STALE_SOURCE_DATA", "DELAYED_SOURCE_UPDATE"):
                    _add_signal(
                        candidates,
                        cause_code,
                        context,
                        "contradicts",
                        WEIGHT_CONTRADICTION,
                        "Freshness validation passed without a delay or stale-data issue.",
                    )

        elif check_code == FIELD_QUALITY_CHECK_CODE:
            duplicate_count = _count(observed.get("duplicate_record_count")) or 0
            null_count = _count(observed.get("null_field_count")) or 0
            invalid_count = _count(observed.get("invalid_value_count")) or 0
            schema_count = _count(observed.get("schema_field_count")) or 0
            if duplicate_count > 0 or "DUPLICATE_RECORDS" in issue_codes:
                _add_signal(
                    candidates,
                    "DUPLICATE_RECORDS",
                    context,
                    "supports",
                    WEIGHT_QUALITY_FAILURE,
                    f"Field validation reports {duplicate_count or 'one or more'} duplicate identifiers.",
                )
            if null_count > 0 or invalid_count > 0 or issue_codes.intersection({
                "NULL_OR_EMPTY_FIELDS",
                "INVALID_REGION",
                "INVALID_ORDER_STATUS",
                "INVALID_QUANTITY",
                "INVALID_UNIT_PRICE",
                "INVALID_TOTAL_AMOUNT",
                "INVALID_TOTAL_CALCULATION",
                "INVALID_MONETARY_VALUE",
                "INVALID_ORDER_DATE",
            }):
                _add_signal(
                    candidates,
                    "SOURCE_DATA_QUALITY_ISSUE",
                    context,
                    "supports",
                    WEIGHT_QUALITY_FAILURE,
                    (
                        f"Field validation reports {null_count} null/empty and "
                        f"{invalid_count} invalid value(s)."
                    ),
                )
            if schema_count > 0 or issue_codes.intersection({
                "SCHEMA_FIELDS_MISSING",
                "SCHEMA_FIELDS_UNEXPECTED",
                "RECORD_SCHEMA_INCONSISTENT",
            }):
                _add_signal(
                    candidates,
                    "SCHEMA_INCONSISTENCY",
                    context,
                    "supports",
                    WEIGHT_QUALITY_FAILURE,
                    f"Field validation reports {schema_count or 'one or more'} schema difference(s).",
                )
            if source.outcome == "passed":
                if duplicate_count == 0 and "DUPLICATE_RECORDS" not in issue_codes:
                    _add_signal(
                        candidates,
                        "DUPLICATE_RECORDS",
                        context,
                        "contradicts",
                        WEIGHT_CONTRADICTION,
                        "Field-quality validation passed without duplicate-record evidence.",
                    )
                if (
                    null_count == 0
                    and invalid_count == 0
                    and not issue_codes.intersection({
                        "NULL_OR_EMPTY_FIELDS",
                        "INVALID_REGION",
                        "INVALID_ORDER_STATUS",
                        "INVALID_QUANTITY",
                        "INVALID_UNIT_PRICE",
                        "INVALID_TOTAL_AMOUNT",
                        "INVALID_TOTAL_CALCULATION",
                        "INVALID_MONETARY_VALUE",
                        "INVALID_ORDER_DATE",
                    })
                ):
                    _add_signal(
                        candidates,
                        "SOURCE_DATA_QUALITY_ISSUE",
                        context,
                        "contradicts",
                        WEIGHT_CONTRADICTION,
                        "Field-quality validation passed without null or invalid-value evidence.",
                    )
                if (
                    schema_count == 0
                    and not issue_codes.intersection({
                        "SCHEMA_FIELDS_MISSING",
                        "SCHEMA_FIELDS_UNEXPECTED",
                        "RECORD_SCHEMA_INCONSISTENT",
                    })
                ):
                    _add_signal(
                        candidates,
                        "SCHEMA_INCONSISTENCY",
                        context,
                        "contradicts",
                        WEIGHT_CONTRADICTION,
                        "Field-quality validation passed without schema-difference evidence.",
                    )

    return {
        cause_code: candidate
        for cause_code, candidate in candidates.items()
        if any(signal.stance == "supports" for signal in candidate.signals)
    }


def _normalized_signals(candidate: CauseCandidate) -> list[EvidenceSignal]:
    by_evidence: dict[UUID, EvidenceSignal] = {}
    for signal in candidate.signals:
        current = by_evidence.get(signal.evidence_id)
        if (
            current is None
            or signal.weight > current.weight
            or (signal.weight == current.weight and signal.stance == "supports")
        ):
            by_evidence[signal.evidence_id] = signal
    return list(by_evidence.values())


def _confidence(candidate: CauseCandidate) -> Decimal:
    group_weights: dict[tuple[EvidenceStance, tuple[str, str]], Decimal] = {}
    for signal in _normalized_signals(candidate):
        key = (signal.stance, signal.scoring_group)
        group_weights[key] = max(
            group_weights.get(key, Decimal("0")),
            signal.weight,
        )

    support = sum(
        (
            weight
            for (stance, _), weight in group_weights.items()
            if stance == "supports"
        ),
        Decimal("0"),
    )
    contradiction = sum(
        (
            weight
            for (stance, _), weight in group_weights.items()
            if stance == "contradicts"
        ),
        Decimal("0"),
    )
    score = support / (support + contradiction + SCORING_UNCERTAINTY)
    return min(score, CONFIDENCE_CAP).quantize(
        Decimal("0.0001"),
        rounding=ROUND_HALF_UP,
    )


def confidence_label(confidence: Decimal) -> str:
    if confidence >= CONFIDENCE_HIGH_THRESHOLD:
        return "high"
    if confidence >= CONFIDENCE_MEDIUM_THRESHOLD:
        return "medium"
    return "low"


def _rank_supported_candidates(
    candidates: dict[str, CauseCandidate],
) -> list[tuple[CauseCandidate, Decimal]]:
    ranked = []
    for candidate in candidates.values():
        confidence = _confidence(candidate)
        if confidence >= MINIMUM_EVIDENCE_STRENGTH:
            ranked.append((candidate, confidence))
    return sorted(
        ranked,
        key=lambda item: (-item[1], item[0].cause_code),
    )


def _finding_explanation(candidate: CauseCandidate) -> str:
    support_details = list(dict.fromkeys(
        signal.detail
        for signal in _normalized_signals(candidate)
        if signal.stance == "supports"
    ))
    contradiction_details = list(dict.fromkeys(
        signal.detail
        for signal in _normalized_signals(candidate)
        if signal.stance == "contradicts"
    ))
    explanation = CAUSE_DESCRIPTIONS[candidate.cause_code]
    if support_details:
        explanation += " Supporting observations: " + " ".join(support_details)
    if contradiction_details:
        explanation += " Contradicting observations: " + " ".join(contradiction_details)
    return explanation


def _source_links_for_hypothesis(
    db: Session,
    hypothesis_id: UUID,
) -> list[tuple[HypothesisEvidence, EvidenceSourceType, UUID]]:
    rows = (
        db.query(HypothesisEvidence, IncidentEvidence)
        .join(
            IncidentEvidence,
            HypothesisEvidence.evidence_id == IncidentEvidence.evidence_id,
        )
        .filter(HypothesisEvidence.hypothesis_id == hypothesis_id)
        .all()
    )
    results = []
    for link, evidence in rows:
        source_type, source_id = _source_identity(evidence)
        results.append((link, source_type, source_id))
    return results


def run_root_cause_analysis(db: Session, incident_id: UUID) -> UUID:
    managed_transaction = not db.in_transaction()
    transaction = db.begin() if managed_transaction else None
    try:
        db.execute(
            select(
                func.pg_advisory_xact_lock(
                    func.hashtextextended(f"data-pulse-rca:{incident_id}", 0)
                )
            )
        )
        incident = (
            db.query(Incident)
            .filter_by(incident_id=incident_id)
            .with_for_update()
            .one_or_none()
        )
        if incident is None:
            raise IncidentNotFoundError("Incident not found.")

        latest_sequence = (
            db.query(func.max(RCAAnalysis.sequence_no))
            .filter_by(incident_id=incident.incident_id)
            .scalar()
        )
        contexts = _collect_evidence(db, incident)
        candidates = _identify_candidates(contexts)
        ranked_candidates = _rank_supported_candidates(candidates)
        conclusion = "identified" if ranked_candidates else "inconclusive"
        summary = (
            f"{len(ranked_candidates)} sufficiently supported root-cause candidate(s) were ranked."
            if ranked_candidates
            else (
                "No root-cause candidate met the minimum evidence-strength "
                "threshold of 0.45."
            )
        )

        analysis = RCAAnalysis(
            incident_id=incident.incident_id,
            sequence_no=(latest_sequence or 0) + 1,
            rule_version=RCA_RULE_VERSION,
            conclusion=conclusion,
            summary=summary,
            evidence_count=len(contexts),
        )
        db.add(analysis)
        db.flush()

        db.add_all([
            RCAAnalysisEvidence(
                analysis_id=analysis.analysis_id,
                evidence_id=context.evidence.evidence_id,
                source_type=context.source_type,
                source_id=context.source_id,
                evidence_snapshot=_analysis_evidence_snapshot(context),
                observed_at=context.evidence.observed_at,
            )
            for context in contexts
        ])

        for candidate, confidence in ranked_candidates:
            hypothesis = IncidentHypothesis(
                incident_id=incident.incident_id,
                analysis_id=analysis.analysis_id,
                cause_code=candidate.cause_code,
                explanation=_finding_explanation(candidate),
                confidence=confidence,
                state="proposed",
                generated_by="rule",
            )
            db.add(hypothesis)
            db.flush()
            db.add_all([
                HypothesisEvidence(
                    hypothesis_id=hypothesis.hypothesis_id,
                    evidence_id=signal.evidence_id,
                    stance=signal.stance,
                    weight=signal.weight,
                )
                for signal in _normalized_signals(candidate)
            ])

        db.flush()
        analysis_id = analysis.analysis_id
        if managed_transaction:
            transaction.commit()
        return analysis_id
    except RootCauseAnalysisError:
        if managed_transaction:
            transaction.rollback()
        raise
    except SQLAlchemyError as error:
        if managed_transaction:
            transaction.rollback()
        raise RootCauseAnalysisError(
            "Root cause analysis could not be persisted."
        ) from error


def get_analysis(db: Session, analysis_id: UUID) -> RCAAnalysis:
    analysis = (
        db.query(RCAAnalysis)
        .filter_by(analysis_id=analysis_id)
        .one_or_none()
    )
    if analysis is None:
        raise AnalysisNotFoundError("RCA analysis not found.")
    return analysis


def get_analysis_report(db: Session, analysis_id: UUID) -> AnalysisReport:
    analysis = get_analysis(db, analysis_id)
    hypotheses = (
        db.query(IncidentHypothesis)
        .filter_by(analysis_id=analysis.analysis_id)
        .order_by(IncidentHypothesis.confidence.desc(), IncidentHypothesis.cause_code)
        .all()
    )
    reports = []
    for hypothesis in hypotheses:
        reviews = (
            db.query(RCAReviewDecision)
            .filter_by(hypothesis_id=hypothesis.hypothesis_id)
            .order_by(RCAReviewDecision.sequence_no.desc())
            .limit(1)
            .all()
        )
        reports.append(HypothesisReport(
            hypothesis=hypothesis,
            evidence_links=_source_links_for_hypothesis(db, hypothesis.hypothesis_id),
            latest_review=reviews[0] if reviews else None,
        ))
    return AnalysisReport(analysis=analysis, findings=reports)


def get_latest_analysis(db: Session, incident_id: UUID) -> RCAAnalysis:
    if db.query(Incident.incident_id).filter_by(incident_id=incident_id).first() is None:
        raise IncidentNotFoundError("Incident not found.")
    analysis = (
        db.query(RCAAnalysis)
        .filter_by(incident_id=incident_id)
        .order_by(RCAAnalysis.sequence_no.desc())
        .first()
    )
    if analysis is None:
        raise AnalysisNotFoundError("RCA has not been run for this incident.")
    return analysis


def list_incident_analyses(
    db: Session,
    incident_id: UUID,
    *,
    offset: int = 0,
    limit: int = 100,
) -> list[RCAAnalysis]:
    if db.query(Incident.incident_id).filter_by(incident_id=incident_id).first() is None:
        raise IncidentNotFoundError("Incident not found.")
    return (
        db.query(RCAAnalysis)
        .filter_by(incident_id=incident_id)
        .order_by(RCAAnalysis.sequence_no.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def list_analysis_evidence(
    db: Session,
    analysis_id: UUID,
    *,
    offset: int = 0,
    limit: int = 100,
) -> list[RCAAnalysisEvidence]:
    get_analysis(db, analysis_id)
    return (
        db.query(RCAAnalysisEvidence)
        .filter_by(analysis_id=analysis_id)
        .order_by(
            RCAAnalysisEvidence.observed_at,
            RCAAnalysisEvidence.source_type,
            RCAAnalysisEvidence.source_id,
        )
        .offset(offset)
        .limit(limit)
        .all()
    )


def submit_review_decision(
    db: Session,
    *,
    analysis_id: UUID,
    hypothesis_id: UUID,
    reviewer_user_id: UUID,
    action: ReviewAction,
    note: str | None,
) -> UUID:
    if action not in {"accepted", "rejected", "inconclusive"}:
        raise InvalidReviewError("Unsupported RCA review action.")
    if action in {"rejected", "inconclusive"} and not (note and note.strip()):
        raise InvalidReviewError(
            "A non-empty note is required for rejected or inconclusive decisions."
        )

    managed_transaction = not db.in_transaction()
    transaction = db.begin() if managed_transaction else None
    try:
        analysis = (
            db.query(RCAAnalysis)
            .filter_by(analysis_id=analysis_id)
            .one_or_none()
        )
        if analysis is None:
            raise AnalysisNotFoundError("RCA analysis not found.")

        hypothesis = (
            db.query(IncidentHypothesis)
            .filter_by(
                hypothesis_id=hypothesis_id,
                analysis_id=analysis_id,
            )
            .with_for_update()
            .one_or_none()
        )
        if hypothesis is None:
            raise HypothesisNotFoundError(
                "Hypothesis not found for the specified RCA analysis."
            )

        reviewer = (
            db.query(AppUser)
            .filter_by(user_id=reviewer_user_id, is_active=True)
            .one_or_none()
        )
        if reviewer is None:
            raise ReviewerNotFoundError("Active reviewer user not found.")

        latest_sequence = (
            db.query(func.max(RCAReviewDecision.sequence_no))
            .filter_by(hypothesis_id=hypothesis_id)
            .scalar()
        )
        decision = RCAReviewDecision(
            hypothesis_id=hypothesis_id,
            sequence_no=(latest_sequence or 0) + 1,
            actor_user_id=reviewer.user_id,
            action=action,
            note=note.strip() if note and note.strip() else None,
        )
        db.add(decision)
        db.flush()
        decision_id = decision.review_decision_id
        if managed_transaction:
            transaction.commit()
        return decision_id
    except RootCauseAnalysisError:
        if managed_transaction:
            transaction.rollback()
        raise
    except SQLAlchemyError as error:
        if managed_transaction:
            transaction.rollback()
        raise RootCauseAnalysisError(
            "RCA review decision could not be persisted."
        ) from error


def list_hypothesis_reviews(
    db: Session,
    *,
    analysis_id: UUID,
    hypothesis_id: UUID,
    offset: int = 0,
    limit: int = 100,
) -> list[RCAReviewDecision]:
    if db.query(RCAAnalysis.analysis_id).filter_by(analysis_id=analysis_id).first() is None:
        raise AnalysisNotFoundError("RCA analysis not found.")
    if (
        db.query(IncidentHypothesis.hypothesis_id)
        .filter_by(hypothesis_id=hypothesis_id, analysis_id=analysis_id)
        .first()
        is None
    ):
        raise HypothesisNotFoundError(
            "Hypothesis not found for the specified RCA analysis."
        )
    return (
        db.query(RCAReviewDecision)
        .filter_by(hypothesis_id=hypothesis_id)
        .order_by(RCAReviewDecision.sequence_no)
        .offset(offset)
        .limit(limit)
        .all()
    )
