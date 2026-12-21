from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Numeric, String, Text, event, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.common import created_at_column, updated_at_column, uuid_primary_key


class Incident(Base):
    __tablename__ = "incident"

    incident_id = uuid_primary_key()
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_batch.batch_id", ondelete="RESTRICT"),
        nullable=True,
    )
    asset_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_asset.asset_id", ondelete="RESTRICT"),
        nullable=True,
    )
    category = Column(String, nullable=False)
    severity = Column(String, nullable=False)
    status = Column(String, nullable=False)
    title = Column(Text, nullable=False)
    description = Column(Text, nullable=False)
    detected_at = Column(DateTime(timezone=True), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    reporter_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=True,
    )
    assigned_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at = created_at_column()
    updated_at = updated_at_column()

    __table_args__ = (
        CheckConstraint(
            "batch_id IS NOT NULL OR asset_id IS NOT NULL",
            name="ck_incident_has_target",
        ),
        CheckConstraint(
            "category IN ('ingestion_failure', 'record_shortfall', 'stale_data', "
            "'quality_violation', 'lineage_issue', 'governance_concern')",
            name="ck_incident_category",
        ),
        CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_incident_severity",
        ),
        CheckConstraint(
            "status IN ('open', 'investigating', 'resolved', 'closed')",
            name="ck_incident_status",
        ),
        Index("ix_incident_status_severity_detected", "status", "severity", text("detected_at DESC")),
        Index("ix_incident_batch", "batch_id"),
        Index("ix_incident_asset", "asset_id"),
        Index("ix_incident_reporter", "reporter_user_id"),
        Index("ix_incident_assignee", "assigned_user_id"),
    )

    batch = relationship("DataBatch", back_populates="incidents", foreign_keys=[batch_id])
    asset = relationship("DataAsset", back_populates="incidents", foreign_keys=[asset_id])
    reporter = relationship(
        "AppUser",
        back_populates="reported_incidents",
        foreign_keys=[reporter_user_id],
    )
    assignee = relationship(
        "AppUser",
        back_populates="assigned_incidents",
        foreign_keys=[assigned_user_id],
    )
    evidence = relationship("IncidentEvidence", back_populates="incident")
    hypotheses = relationship("IncidentHypothesis", back_populates="incident")
    rca_analyses = relationship("RCAAnalysis", back_populates="incident")


class IncidentEvidence(Base):
    __tablename__ = "incident_evidence"

    evidence_id = uuid_primary_key()
    incident_id = Column(
        UUID(as_uuid=True),
        ForeignKey("incident.incident_id", ondelete="RESTRICT"),
        nullable=False,
    )
    data_batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_batch.batch_id", ondelete="RESTRICT"),
        nullable=True,
    )
    job_log_id = Column(
        UUID(as_uuid=True),
        ForeignKey("job_log.job_log_id", ondelete="RESTRICT"),
        nullable=True,
    )
    quality_result_id = Column(
        UUID(as_uuid=True),
        ForeignKey("quality_result.quality_result_id", ondelete="RESTRICT"),
        nullable=True,
    )
    batch_asset_consumption_id = Column(
        UUID(as_uuid=True),
        ForeignKey("batch_asset_consumption.consumption_id", ondelete="RESTRICT"),
        nullable=True,
    )
    lineage_relationship_id = Column(
        UUID(as_uuid=True),
        ForeignKey("lineage_relationship.lineage_relationship_id", ondelete="RESTRICT"),
        nullable=True,
    )
    evidence_role = Column(String, nullable=False)
    relevance_score = Column(Numeric(5, 4), nullable=True)
    evidence_snapshot = Column(JSONB, nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)
    created_at = created_at_column()

    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(data_batch_id, job_log_id, quality_result_id, "
            "batch_asset_consumption_id, lineage_relationship_id) = 1",
            name="ck_incident_evidence_exactly_one_source",
        ),
        CheckConstraint(
            "relevance_score IS NULL OR relevance_score BETWEEN 0 AND 1",
            name="ck_incident_evidence_relevance_range",
        ),
        Index("ix_incident_evidence_incident_created", "incident_id", "created_at"),
        Index("ix_incident_evidence_batch", "data_batch_id"),
        Index("ix_incident_evidence_job_log", "job_log_id"),
        Index("ix_incident_evidence_quality", "quality_result_id"),
        Index("ix_incident_evidence_consumption", "batch_asset_consumption_id"),
        Index("ix_incident_evidence_lineage", "lineage_relationship_id"),
    )

    incident = relationship("Incident", back_populates="evidence")
    data_batch = relationship(
        "DataBatch",
        back_populates="evidence_records",
        foreign_keys=[data_batch_id],
    )
    job_log = relationship(
        "JobLog",
        back_populates="evidence_records",
        foreign_keys=[job_log_id],
    )
    quality_result = relationship(
        "QualityResult",
        back_populates="evidence_records",
        foreign_keys=[quality_result_id],
    )
    consumption = relationship(
        "BatchAssetConsumption",
        back_populates="evidence_records",
        foreign_keys=[batch_asset_consumption_id],
    )
    lineage_relationship = relationship(
        "LineageRelationship",
        back_populates="evidence_records",
        foreign_keys=[lineage_relationship_id],
    )
    hypothesis_links = relationship("HypothesisEvidence", back_populates="evidence")


class IncidentHypothesis(Base):
    __tablename__ = "incident_hypothesis"

    hypothesis_id = uuid_primary_key()
    incident_id = Column(
        UUID(as_uuid=True),
        ForeignKey("incident.incident_id", ondelete="RESTRICT"),
        nullable=False,
    )
    analysis_id = Column(
        UUID(as_uuid=True),
        ForeignKey("rca_analysis.analysis_id", ondelete="RESTRICT"),
        nullable=True,
    )
    cause_code = Column(Text, nullable=False)
    explanation = Column(Text, nullable=False)
    confidence = Column(Numeric(5, 4), nullable=False)
    state = Column(String, nullable=False)
    generated_by = Column(String, nullable=False)
    created_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at = created_at_column()
    updated_at = updated_at_column()

    __table_args__ = (
        CheckConstraint("confidence BETWEEN 0 AND 1", name="ck_hypothesis_confidence_range"),
        CheckConstraint(
            "state IN ('proposed', 'confirmed', 'rejected')",
            name="ck_incident_hypothesis_state",
        ),
        CheckConstraint(
            "generated_by IN ('rule', 'human', 'model')",
            name="ck_incident_hypothesis_generated_by",
        ),
        Index("ix_hypothesis_incident_confidence", "incident_id", text("confidence DESC")),
        Index("ix_hypothesis_analysis_confidence", "analysis_id", text("confidence DESC")),
        Index("ix_hypothesis_created_by", "created_by_user_id"),
    )

    incident = relationship("Incident", back_populates="hypotheses")
    analysis = relationship("RCAAnalysis", back_populates="hypotheses")
    created_by = relationship(
        "AppUser",
        back_populates="created_hypotheses",
        foreign_keys=[created_by_user_id],
    )
    evidence_links = relationship("HypothesisEvidence", back_populates="hypothesis")
    review_decisions = relationship(
        "RCAReviewDecision",
        back_populates="hypothesis",
        order_by="RCAReviewDecision.sequence_no",
    )


class HypothesisEvidence(Base):
    __tablename__ = "hypothesis_evidence"

    hypothesis_id = Column(
        UUID(as_uuid=True),
        ForeignKey("incident_hypothesis.hypothesis_id", ondelete="RESTRICT"),
        primary_key=True,
        nullable=False,
    )
    evidence_id = Column(
        UUID(as_uuid=True),
        ForeignKey("incident_evidence.evidence_id", ondelete="RESTRICT"),
        primary_key=True,
        nullable=False,
    )
    stance = Column(String, nullable=False)
    weight = Column(Numeric(5, 4), nullable=True)
    created_at = created_at_column()

    __table_args__ = (
        CheckConstraint(
            "stance IN ('supports', 'contradicts')",
            name="ck_hypothesis_evidence_stance",
        ),
        CheckConstraint(
            "weight IS NULL OR weight BETWEEN 0 AND 1",
            name="ck_hypothesis_evidence_weight_range",
        ),
        Index("ix_hypothesis_evidence_evidence", "evidence_id"),
    )

    hypothesis = relationship("IncidentHypothesis", back_populates="evidence_links")
    evidence = relationship("IncidentEvidence", back_populates="hypothesis_links")


@event.listens_for(IncidentHypothesis, "before_update")
def _prevent_automated_rca_hypothesis_update(*args):
    target = args[-1]
    if target.analysis_id is not None and target.generated_by == "rule":
        raise ValueError("Automated RCA findings are immutable.")


@event.listens_for(IncidentHypothesis, "before_delete")
def _prevent_automated_rca_hypothesis_delete(*args):
    target = args[-1]
    if target.analysis_id is not None and target.generated_by == "rule":
        raise ValueError("Automated RCA findings are immutable.")
