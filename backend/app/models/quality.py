from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.common import created_at_column, updated_at_column, uuid_primary_key


class QualityCheck(Base):
    __tablename__ = "quality_check"

    quality_check_id = uuid_primary_key()
    asset_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_asset.asset_id", ondelete="RESTRICT"),
        nullable=False,
    )
    check_code = Column(Text, nullable=False)
    name = Column(Text, nullable=False)
    check_type = Column(String, nullable=False)
    severity = Column(String, nullable=False)
    version = Column(Integer, nullable=False)
    rule_definition = Column(JSONB, nullable=False)
    is_enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = created_at_column()
    updated_at = updated_at_column()

    __table_args__ = (
        UniqueConstraint("asset_id", "check_code", "version", name="uq_quality_check_version"),
        CheckConstraint(
            "check_type IN ('completeness', 'freshness', 'volume', 'validity', 'uniqueness', 'consistency')",
            name="ck_quality_check_type",
        ),
        CheckConstraint(
            "severity IN ('info', 'low', 'medium', 'high', 'critical')",
            name="ck_quality_check_severity",
        ),
        CheckConstraint("version > 0", name="ck_quality_check_version_positive"),
    )

    asset = relationship("DataAsset", back_populates="quality_checks")
    results = relationship("QualityResult", back_populates="quality_check")


class QualityResult(Base):
    __tablename__ = "quality_result"

    quality_result_id = uuid_primary_key()
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_batch.batch_id", ondelete="RESTRICT"),
        nullable=False,
    )
    quality_check_id = Column(
        UUID(as_uuid=True),
        ForeignKey("quality_check.quality_check_id", ondelete="RESTRICT"),
        nullable=False,
    )
    evaluation_key = Column(Text, nullable=False)
    outcome = Column(String, nullable=False)
    observed_value = Column(JSONB, nullable=True)
    expected_value = Column(JSONB, nullable=True)
    details = Column(Text, nullable=True)
    evaluated_at = Column(DateTime(timezone=True), nullable=False)
    created_at = created_at_column()

    __table_args__ = (
        UniqueConstraint(
            "batch_id",
            "quality_check_id",
            "evaluation_key",
            name="uq_quality_result_evaluation",
        ),
        Index("ix_quality_result_check", "quality_check_id"),
        CheckConstraint(
            "outcome IN ('passed', 'failed', 'warning', 'error', 'skipped')",
            name="ck_quality_result_outcome",
        ),
        Index("ix_quality_result_batch_evaluated", "batch_id", text("evaluated_at DESC")),
        Index("ix_quality_result_outcome_batch", "outcome", "batch_id"),
    )

    batch = relationship("DataBatch", back_populates="quality_results")
    quality_check = relationship("QualityCheck", back_populates="results")
    evidence_records = relationship(
        "IncidentEvidence",
        back_populates="quality_result",
        foreign_keys="IncidentEvidence.quality_result_id",
    )
