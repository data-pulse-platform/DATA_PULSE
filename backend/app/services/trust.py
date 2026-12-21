from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import and_, case, cast, func, or_, String
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.models.assets import (
    DataAsset,
    DataBatch,
    LineageRelationship,
    AssetRun,
    BatchAssetConsumption,
)
from app.models.governance import GovernanceDecision, GovernanceReview, TrustScore
from app.models.identity import AppUser
from app.models.quality import QualityCheck, QualityResult
from app.services.lineage import LineageReadError, list_lineage
from app.services.quality_validation import (
    FRESHNESS_CHECK_CODE,
    FRESHNESS_EVALUATION_KEY,
    QUALITY_CHECK_CODE,
    QUALITY_EVALUATION_KEY,
    QUALITY_VERSION,
    QualityValidationError,
    get_quality_validation,
)


HIGH_TRUST_THRESHOLD = 80
TRUST_SCORE_EXPLANATION = (
    "This is the persisted TrustScore for the latest evaluated target batch. "
    "The database enforces an equal-weight arithmetic mean of its four "
    "component scores. No score is recalculated by this API."
)


class TrustAssetNotFoundError(Exception):
    pass


class TrustReadError(Exception):
    pass


def _latest_score_subquery(db: Session):
    ranked_scores = (
        db.query(
            DataBatch.target_asset_id.label("asset_id"),
            TrustScore.trust_score_id.label("trust_score_id"),
            TrustScore.batch_id.label("batch_id"),
            TrustScore.score.label("score"),
            TrustScore.component_scores.label("component_scores"),
            TrustScore.model_version.label("model_version"),
            TrustScore.calculated_at.label("calculated_at"),
            func.row_number()
            .over(
                partition_by=DataBatch.target_asset_id,
                order_by=(
                    TrustScore.calculated_at.desc(),
                    TrustScore.trust_score_id.desc(),
                ),
            )
            .label("score_rank"),
        )
        .join(DataBatch, TrustScore.batch_id == DataBatch.batch_id)
        .subquery()
    )
    return (
        db.query(ranked_scores)
        .filter(ranked_scores.c.score_rank == 1)
        .subquery()
    )


def _latest_quality_subquery(db: Session):
    freshness_check = aliased(QualityCheck)
    quality_check = aliased(QualityCheck)
    freshness_result = aliased(QualityResult)
    quality_result = aliased(QualityResult)

    ranked_results = (
        db.query(
            DataBatch.target_asset_id.label("asset_id"),
            DataBatch.batch_id.label("batch_id"),
            freshness_result.quality_result_id.label("freshness_result_id"),
            freshness_result.outcome.label("freshness_outcome"),
            freshness_result.observed_value.label("freshness_observed_value"),
            freshness_result.evaluated_at.label("freshness_evaluated_at"),
            func.coalesce(
                func.jsonb_extract_path_text(freshness_result.observed_value, "state"),
                "unknown",
            ).label("freshness_state"),
            quality_result.quality_result_id.label("quality_result_id"),
            quality_result.outcome.label("quality_outcome"),
            quality_result.observed_value.label("quality_observed_value"),
            quality_result.evaluated_at.label("quality_evaluated_at"),
            func.row_number()
            .over(
                partition_by=DataBatch.target_asset_id,
                order_by=(
                    func.greatest(
                        freshness_result.evaluated_at,
                        quality_result.evaluated_at,
                    ).desc(),
                    DataBatch.batch_id.desc(),
                ),
            )
            .label("result_rank"),
        )
        .join(
            freshness_result,
            freshness_result.batch_id == DataBatch.batch_id,
        )
        .join(
            freshness_check,
            freshness_result.quality_check_id == freshness_check.quality_check_id,
        )
        .join(
            quality_result,
            quality_result.batch_id == DataBatch.batch_id,
        )
        .join(
            quality_check,
            quality_result.quality_check_id == quality_check.quality_check_id,
        )
        .filter(
            freshness_check.asset_id == DataBatch.target_asset_id,
            freshness_check.check_code == FRESHNESS_CHECK_CODE,
            freshness_check.version == QUALITY_VERSION,
            freshness_result.evaluation_key == FRESHNESS_EVALUATION_KEY,
            quality_check.asset_id == DataBatch.target_asset_id,
            quality_check.check_code == QUALITY_CHECK_CODE,
            quality_check.version == QUALITY_VERSION,
            quality_result.evaluation_key == QUALITY_EVALUATION_KEY,
        )
        .subquery()
    )
    return (
        db.query(ranked_results)
        .filter(ranked_results.c.result_rank == 1)
        .subquery()
    )


def _active_lineage_assets(db: Session, as_of: datetime):
    active_filter = and_(
        LineageRelationship.valid_from <= as_of,
        or_(
            LineageRelationship.valid_to.is_(None),
            LineageRelationship.valid_to > as_of,
        ),
    )
    upstream_assets = db.query(
        LineageRelationship.upstream_asset_id.label("asset_id")
    ).filter(active_filter)
    downstream_assets = db.query(
        LineageRelationship.downstream_asset_id.label("asset_id")
    ).filter(active_filter)
    return upstream_assets.union(downstream_assets).subquery()


def _classification_expression(score_column, score_id_column):
    return case(
        (score_id_column.is_(None), "insufficient_information"),
        (score_column >= HIGH_TRUST_THRESHOLD, "high_trust"),
        else_="needs_attention",
    )


def _freshness_status_expression(quality):
    return case(
        (quality.c.batch_id.is_(None), "unavailable"),
        (quality.c.freshness_state == "unknown", "unknown"),
        (quality.c.freshness_outcome.in_(("error", "skipped")), "unknown"),
        else_=quality.c.freshness_outcome,
    )


def _quality_status_expression(quality):
    return case(
        (quality.c.batch_id.is_(None), "unavailable"),
        (quality.c.quality_outcome.in_(("error", "skipped")), "unknown"),
        else_=quality.c.quality_outcome,
    )


def _inventory_query(
    db: Session,
    *,
    search: str | None = None,
    asset_type: str | None = None,
    trust_classification: str | None = None,
    freshness_status: str | None = None,
    quality_status: str | None = None,
    lineage_status: str | None = None,
    governance_status: str | None = None,
):
    as_of = datetime.now(timezone.utc)
    owner = aliased(AppUser, name="owner")
    latest_score = _latest_score_subquery(db)
    latest_quality = _latest_quality_subquery(db)
    active_lineage = _active_lineage_assets(db, as_of)
    classification = _classification_expression(
        latest_score.c.score,
        latest_score.c.trust_score_id,
    )
    freshness = _freshness_status_expression(latest_quality)
    quality = _quality_status_expression(latest_quality)
    lineage = case(
        (active_lineage.c.asset_id.is_not(None), "available"),
        (func.trim(DataAsset.source_system) != "", "available"),
        else_="unavailable",
    )
    governance = case(
        (
            and_(owner.display_name != "", owner.email != ""),
            "available",
        ),
        else_="unavailable",
    )

    query = (
        db.query(
            DataAsset,
            owner,
            latest_score.c.trust_score_id,
            latest_score.c.batch_id.label("assessment_batch_id"),
            latest_score.c.score,
            latest_score.c.component_scores,
            latest_score.c.model_version,
            latest_score.c.calculated_at,
            latest_quality.c.batch_id.label("quality_batch_id"),
            latest_quality.c.freshness_result_id,
            latest_quality.c.freshness_outcome,
            latest_quality.c.freshness_state,
            latest_quality.c.freshness_observed_value,
            latest_quality.c.freshness_evaluated_at,
            latest_quality.c.quality_result_id,
            latest_quality.c.quality_outcome,
            latest_quality.c.quality_observed_value,
            latest_quality.c.quality_evaluated_at,
            freshness.label("freshness_status"),
            quality.label("quality_status"),
            lineage.label("lineage_status"),
            governance.label("governance_status"),
            active_lineage.c.asset_id.label("active_lineage_asset_id"),
        )
        .join(owner, DataAsset.owner_user_id == owner.user_id)
        .outerjoin(latest_score, latest_score.c.asset_id == DataAsset.asset_id)
        .outerjoin(latest_quality, latest_quality.c.asset_id == DataAsset.asset_id)
        .outerjoin(active_lineage, active_lineage.c.asset_id == DataAsset.asset_id)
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
                owner.display_name.ilike(pattern),
                owner.email.ilike(pattern),
            )
        )
    if asset_type is not None:
        filters.append(DataAsset.asset_type == asset_type)
    if trust_classification is not None:
        filters.append(classification == trust_classification)
    if freshness_status is not None:
        filters.append(freshness == freshness_status)
    if quality_status is not None:
        filters.append(quality == quality_status)
    if lineage_status is not None:
        filters.append(lineage == lineage_status)
    if governance_status is not None:
        filters.append(governance == governance_status)
    if filters:
        query = query.filter(*filters)
    return query, classification


def _score_components(raw_components) -> dict[str, float | None]:
    raw_components = raw_components or {}
    return {
        name: (
            float(raw_components[name])
            if raw_components.get(name) is not None
            else None
        )
        for name in ("freshness", "quality", "lineage", "governance")
    }


def _classification(score, trust_score_id) -> str:
    if trust_score_id is None:
        return "insufficient_information"
    if float(score) >= HIGH_TRUST_THRESHOLD:
        return "high_trust"
    return "needs_attention"


def _row_dimensions(row, scores, detailed=False):
    freshness_status = row.freshness_status
    quality_status = row.quality_status
    lineage_status = row.lineage_status
    governance_status = row.governance_status

    freshness_evidence = []
    quality_evidence = []
    if row.freshness_result_id is not None:
        stored_status = row.freshness_outcome
        freshness_evidence.append(
            {
                "type": "quality_result",
                "id": row.freshness_result_id,
                "batch_id": row.quality_batch_id,
                "observed_at": row.freshness_evaluated_at,
                "status": stored_status,
                "summary": (
                    "Freshness evaluation state is unknown."
                    if row.freshness_state == "unknown"
                    else f"Freshness evaluation outcome: {stored_status}."
                ),
            }
        )
    if row.quality_result_id is not None:
        quality_evidence.append(
            {
                "type": "quality_result",
                "id": row.quality_result_id,
                "batch_id": row.quality_batch_id,
                "observed_at": row.quality_evaluated_at,
                "status": row.quality_outcome,
                "summary": f"Field quality evaluation outcome: {row.quality_outcome}.",
            }
        )

    dimensions = {
        "freshness": {
            "score": scores["freshness"],
            "status": freshness_status,
            "last_evaluated_at": row.freshness_evaluated_at,
            "explanation": (
                "The persisted freshness result has no source-update timestamp."
                if row.freshness_state == "unknown" and row.freshness_result_id is not None
                else (
                    "No complete persisted freshness evaluation is available."
                    if freshness_status == "unavailable"
                    else (
                        "The persisted freshness evaluation could not determine a result."
                        if freshness_status == "unknown"
                        else f"Persisted freshness result: {freshness_status}."
                    )
                )
            ),
            "evidence": freshness_evidence,
            "details": (
                row.freshness_observed_value
                if detailed and row.freshness_observed_value is not None
                else {}
            ),
        },
        "quality": {
            "score": scores["quality"],
            "status": quality_status,
            "last_evaluated_at": row.quality_evaluated_at,
            "explanation": (
                "No complete persisted field-quality result is available."
                if quality_status == "unavailable"
                else (
                    "The persisted field-quality evaluation could not determine a result."
                    if quality_status == "unknown"
                    else f"Persisted field-quality result: {quality_status}."
                )
            ),
            "evidence": quality_evidence,
            "details": (
                row.quality_observed_value
                if detailed and row.quality_observed_value is not None
                else {}
            ),
        },
        "lineage": {
            "score": scores["lineage"],
            "status": lineage_status,
            "last_evaluated_at": None,
            "explanation": (
                "Source-system metadata is present."
                if lineage_status == "available"
                else "No persisted origin or active lineage evidence is available."
            ),
            "evidence": [],
            "details": {},
        },
        "governance": {
            "score": scores["governance"],
            "status": governance_status,
            "last_evaluated_at": None,
            "explanation": (
                "Asset ownership information is present."
                if governance_status == "available"
                else "Asset ownership information is unavailable."
            ),
            "evidence": [
                {
                    "type": "asset_owner",
                    "id": row.owner.user_id,
                    "batch_id": None,
                    "observed_at": row.owner.updated_at,
                    "status": "available" if governance_status == "available" else "unknown",
                    "summary": f"Owner: {row.owner.display_name}.",
                }
            ]
            if governance_status == "available"
            else [],
            "details": {},
        },
    }
    return dimensions


def _missing_information(row, dimensions):
    missing = []
    if row.trust_score_id is None:
        missing.append("No persisted trust score exists for a target batch.")
    if row.quality_batch_id is None:
        missing.append("No complete persisted freshness and quality evaluation is available.")
    elif row.freshness_state == "unknown":
        missing.append("The persisted freshness evaluation has no source-update timestamp.")
    elif dimensions["freshness"]["status"] == "unknown":
        missing.append("The persisted freshness evaluation could not determine a result.")
    if row.active_lineage_asset_id is None:
        missing.append(
            "No active lineage relationship is recorded; source-system metadata is the available origin evidence."
        )
    if dimensions["governance"]["status"] in {"unknown", "unavailable"}:
        missing.append("Asset ownership information is unavailable.")
    return missing


def _inventory_item(row, detailed=False):
    scores = _score_components(row.component_scores)
    trust_classification = _classification(row.score, row.trust_score_id)
    dimensions = _row_dimensions(row, scores, detailed=detailed)
    item = {
        "asset_id": row.DataAsset.asset_id,
        "asset_type": row.DataAsset.asset_type,
        "qualified_name": row.DataAsset.qualified_name,
        "source_system": row.DataAsset.source_system,
        "description": row.DataAsset.description,
        "criticality": row.DataAsset.criticality,
        "asset_classification": row.DataAsset.classification,
        "created_at": row.DataAsset.created_at,
        "updated_at": row.DataAsset.updated_at,
        "owner": {
            "user_id": row.owner.user_id,
            "display_name": row.owner.display_name,
            "email": row.owner.email,
            "is_active": row.owner.is_active,
        },
        "score": float(row.score) if row.score is not None else None,
        "trust_classification": trust_classification,
        "trust_score_id": row.trust_score_id,
        "assessment_batch_id": row.assessment_batch_id,
        "model_version": row.model_version,
        "last_evaluated_at": row.calculated_at,
        "dimensions": dimensions,
        "missing_information": _missing_information(row, dimensions),
        "calculation_explanation": TRUST_SCORE_EXPLANATION,
    }
    return item


def get_trust_summary(db: Session) -> dict:
    try:
        latest_score = _latest_score_subquery(db)
        classification = _classification_expression(
            latest_score.c.score,
            latest_score.c.trust_score_id,
        )
        rows = (
            db.query(classification.label("trust_classification"), func.count(DataAsset.asset_id))
            .select_from(DataAsset)
            .outerjoin(latest_score, latest_score.c.asset_id == DataAsset.asset_id)
            .group_by(classification)
            .all()
        )
        counts = {name: count for name, count in rows}
        total = sum(counts.values())
        evaluated = (
            counts.get("high_trust", 0) + counts.get("needs_attention", 0)
        )
        return {
            "scope": "global",
            "total_assets": total,
            "evaluated_assets": evaluated,
            "high_trust_assets": counts.get("high_trust", 0),
            "assets_requiring_attention": counts.get("needs_attention", 0),
            "assets_with_insufficient_information": counts.get(
                "insufficient_information",
                0,
            ),
            "classification_policy": (
                "High trust: persisted score >= 80; needs attention: persisted score < 80; "
                "insufficient information: no persisted TrustScore."
            ),
        }
    except SQLAlchemyError as error:
        raise TrustReadError("Trust summary could not be retrieved.") from error


def list_trust_assets(
    db: Session,
    *,
    search: str | None = None,
    asset_type: str | None = None,
    trust_classification: str | None = None,
    freshness_status: str | None = None,
    quality_status: str | None = None,
    lineage_status: str | None = None,
    governance_status: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict:
    try:
        query, _ = _inventory_query(
            db,
            search=search,
            asset_type=asset_type,
            trust_classification=trust_classification,
            freshness_status=freshness_status,
            quality_status=quality_status,
            lineage_status=lineage_status,
            governance_status=governance_status,
        )
        total = query.order_by(None).count()
        rows = (
            query.order_by(DataAsset.qualified_name.asc(), DataAsset.asset_id.asc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return {
            "items": [_inventory_item(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    except SQLAlchemyError as error:
        raise TrustReadError("Trust asset inventory could not be retrieved.") from error


def _latest_quality_for_asset(db: Session, asset_id: UUID):
    freshness_check = aliased(QualityCheck)
    quality_check = aliased(QualityCheck)
    freshness_result = aliased(QualityResult)
    quality_result = aliased(QualityResult)
    return (
        db.query(DataBatch, freshness_result, quality_result)
        .join(
            freshness_result,
            freshness_result.batch_id == DataBatch.batch_id,
        )
        .join(
            freshness_check,
            freshness_result.quality_check_id == freshness_check.quality_check_id,
        )
        .join(
            quality_result,
            quality_result.batch_id == DataBatch.batch_id,
        )
        .join(
            quality_check,
            quality_result.quality_check_id == quality_check.quality_check_id,
        )
        .filter(
            DataBatch.target_asset_id == asset_id,
            freshness_check.asset_id == asset_id,
            freshness_check.check_code == FRESHNESS_CHECK_CODE,
            freshness_check.version == QUALITY_VERSION,
            freshness_result.evaluation_key == FRESHNESS_EVALUATION_KEY,
            quality_check.asset_id == asset_id,
            quality_check.check_code == QUALITY_CHECK_CODE,
            quality_check.version == QUALITY_VERSION,
            quality_result.evaluation_key == QUALITY_EVALUATION_KEY,
        )
        .order_by(
            func.greatest(
                freshness_result.evaluated_at,
                quality_result.evaluated_at,
            ).desc(),
            DataBatch.batch_id.desc(),
        )
        .first()
    )


def _governance_evidence(db: Session, asset_id: UUID):
    rows = (
        db.query(GovernanceReview)
        .join(
            BatchAssetConsumption,
            GovernanceReview.consumption_id == BatchAssetConsumption.consumption_id,
        )
        .join(
            AssetRun,
            BatchAssetConsumption.consumer_run_id == AssetRun.asset_run_id,
        )
        .filter(AssetRun.asset_id == asset_id)
        .order_by(GovernanceReview.created_at.desc(), GovernanceReview.governance_review_id.desc())
        .limit(50)
        .all()
    )
    review_ids = [review.governance_review_id for review in rows]
    decisions = (
        db.query(GovernanceDecision)
        .filter(GovernanceDecision.governance_review_id.in_(review_ids))
        .order_by(
            GovernanceDecision.created_at.desc(),
            GovernanceDecision.governance_decision_id.desc(),
        )
        .all()
        if review_ids
        else []
    )
    decisions_by_review = {}
    for decision in decisions:
        decisions_by_review.setdefault(decision.governance_review_id, []).append(decision)
    return [
        {
            "review": review,
            "decisions": decisions_by_review.get(review.governance_review_id, []),
        }
        for review in rows
    ]


def get_trust_asset_detail(db: Session, asset_id: UUID) -> dict:
    try:
        query, _ = _inventory_query(db, asset_type=None)
        row = query.filter(DataAsset.asset_id == asset_id).one_or_none()
        if row is None:
            raise TrustAssetNotFoundError("Asset not found.")

        item = _inventory_item(row, detailed=True)
        quality_evidence = None
        if row.quality_batch_id is not None:
            quality_evidence = get_quality_validation(db, row.quality_batch_id)
            item["dimensions"]["freshness"]["details"] = {
                "state": quality_evidence.freshness.state,
                "source_updated_at": quality_evidence.freshness.source_updated_at,
                "batch_ingestion_at": quality_evidence.freshness.batch_ingestion_at,
                "delay_hours": quality_evidence.freshness.delay_hours,
                "issues": [
                    {
                        "code": issue.code,
                        "description": issue.description,
                        "severity": issue.severity,
                    }
                    for issue in quality_evidence.freshness.issues
                ],
            }
            item["dimensions"]["quality"]["details"] = {
                "duplicate_record_count": quality_evidence.field_quality.duplicate_record_count,
                "null_field_count": quality_evidence.field_quality.null_field_count,
                "invalid_value_count": quality_evidence.field_quality.invalid_value_count,
                "schema_field_count": quality_evidence.field_quality.schema_field_count,
                "issues": [
                    {
                        "code": issue.code,
                        "description": issue.description,
                        "severity": issue.severity,
                    }
                    for issue in quality_evidence.field_quality.issues
                ],
            }

        try:
            lineage_result = list_lineage(
                db,
                asset_id=asset_id,
                direction="both",
                include_inactive=True,
                limit=100,
                offset=0,
            )
        except LineageReadError as error:
            raise TrustReadError("Lineage evidence could not be retrieved.") from error

        lineage_items = lineage_result["items"]
        item["dimensions"]["lineage"]["evidence"] = [
            {
                "type": "lineage_relationship",
                "id": relationship["lineage_relationship_id"],
                "batch_id": None,
                "observed_at": relationship["created_at"],
                "status": "available" if relationship["is_active"] else "inactive",
                "summary": (
                    f"{relationship['upstream_asset']['qualified_name']} "
                    f"{relationship['relationship_type']} "
                    f"{relationship['downstream_asset']['qualified_name']}."
                ),
            }
            for relationship in lineage_items
        ]
        item["dimensions"]["lineage"]["details"] = {
            "source_system": row.DataAsset.source_system,
            "relationships": lineage_items,
            "as_of": lineage_result["as_of"],
            "truncated": lineage_result["total"] > len(lineage_items),
        }

        governance_rows = _governance_evidence(db, asset_id)
        item["dimensions"]["governance"]["evidence"].extend(
            {
                "type": "governance_review",
                "id": record["review"].governance_review_id,
                "batch_id": None,
                "observed_at": record["review"].created_at,
                "status": record["review"].status,
                "summary": (
                    f"Governance review {record['review'].status}: "
                    f"{record['review'].reason}"
                ),
            }
            for record in governance_rows
        )
        item["dimensions"]["governance"]["evidence"].extend(
            {
                "type": "governance_decision",
                "id": decision.governance_decision_id,
                "batch_id": None,
                "observed_at": decision.created_at,
                "status": decision.action,
                "summary": f"Governance decision action: {decision.action}.",
            }
            for record in governance_rows
            for decision in record["decisions"]
        )
        item["dimensions"]["governance"]["details"] = {
            "owner": item["owner"],
            "asset_classification": item["asset_classification"],
            "criticality": item["criticality"],
            "reviews": [
                {
                    "governance_review_id": record["review"].governance_review_id,
                    "status": record["review"].status,
                    "reason": record["review"].reason,
                    "created_at": record["review"].created_at,
                    "decisions": [
                        {
                            "governance_decision_id": decision.governance_decision_id,
                            "action": decision.action,
                            "note": decision.note,
                            "created_at": decision.created_at,
                        }
                        for decision in record["decisions"]
                    ],
                }
                for record in governance_rows
            ],
        }
        item["missing_information"] = _missing_information(row, item["dimensions"])
        if not governance_rows:
            item["missing_information"].append(
                "No governance review is recorded for the asset's consumer runs."
            )
        return item
    except TrustAssetNotFoundError:
        raise
    except (QualityValidationError, LineageReadError, SQLAlchemyError) as error:
        raise TrustReadError("Trust asset details could not be retrieved.") from error
