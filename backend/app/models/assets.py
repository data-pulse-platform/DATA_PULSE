from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.common import created_at_column, updated_at_column, uuid_primary_key


class DataAsset(Base):
    __tablename__ = "data_asset"

    asset_id = uuid_primary_key()
    asset_type = Column(String, nullable=False)
    qualified_name = Column(Text, nullable=False)
    source_system = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    owner_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    )
    criticality = Column(Text, nullable=True)
    classification = Column(Text, nullable=True)
    created_at = created_at_column()
    updated_at = updated_at_column()

    __table_args__ = (
        UniqueConstraint("source_system", "qualified_name", name="uq_data_asset_source_name"),
        CheckConstraint(
            "asset_type IN ('source_dataset', 'table', 'view', 'report', 'file', 'stream')",
            name="ck_data_asset_type",
        ),
        CheckConstraint(
            "criticality IS NULL OR criticality IN ('low', 'medium', 'high', 'critical')",
            name="ck_data_asset_criticality",
        ),
        CheckConstraint(
            "classification IS NULL OR classification IN "
            "('public', 'internal', 'confidential', 'restricted')",
            name="ck_data_asset_classification",
        ),
        Index("ix_data_asset_owner", "owner_user_id"),
    )

    owner = relationship("AppUser", back_populates="owned_assets", foreign_keys=[owner_user_id])
    target_batches = relationship(
        "DataBatch",
        back_populates="target_asset",
        foreign_keys="DataBatch.target_asset_id",
    )
    source_batches = relationship(
        "DataBatch",
        back_populates="source_asset",
        foreign_keys="DataBatch.source_asset_id",
    )
    asset_runs = relationship("AssetRun", back_populates="asset")
    lineage_as_upstream = relationship(
        "LineageRelationship",
        back_populates="upstream_asset",
        foreign_keys="LineageRelationship.upstream_asset_id",
    )
    lineage_as_downstream = relationship(
        "LineageRelationship",
        back_populates="downstream_asset",
        foreign_keys="LineageRelationship.downstream_asset_id",
    )
    quality_checks = relationship("QualityCheck", back_populates="asset")
    incidents = relationship(
        "Incident",
        back_populates="asset",
        foreign_keys="Incident.asset_id",
    )


class DataBatch(Base):
    __tablename__ = "data_batch"

    batch_id = uuid_primary_key()
    target_asset_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_asset.asset_id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_asset_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_asset.asset_id", ondelete="RESTRICT"),
        nullable=True,
    )
    batch_key = Column(Text, nullable=False)
    source_snapshot_key = Column(Text, nullable=True)
    source_scope_key = Column(Text, nullable=True)
    expected_record_count = Column(BigInteger, nullable=True)
    received_record_count = Column(BigInteger, nullable=False, default=0, server_default="0")
    status = Column(String, nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = created_at_column()
    updated_at = updated_at_column()

    __table_args__ = (
        UniqueConstraint("target_asset_id", "batch_key", name="uq_data_batch_target_key"),
        CheckConstraint(
            "status IN ('pending', 'ingesting', 'completed', 'partial', 'failed')",
            name="ck_data_batch_status",
        ),
        CheckConstraint(
            "expected_record_count IS NULL OR expected_record_count >= 0",
            name="ck_data_batch_expected_nonnegative",
        ),
        CheckConstraint("received_record_count >= 0", name="ck_data_batch_received_nonnegative"),
        Index("ix_data_batch_target_created", "target_asset_id", text("created_at DESC")),
        Index("ix_data_batch_source_snapshot", "source_asset_id", "source_snapshot_key"),
    )

    target_asset = relationship(
        "DataAsset",
        back_populates="target_batches",
        foreign_keys=[target_asset_id],
    )
    source_asset = relationship(
        "DataAsset",
        back_populates="source_batches",
        foreign_keys=[source_asset_id],
    )
    ingestion_jobs = relationship("IngestionJob", back_populates="batch")
    producing_run = relationship(
        "AssetRun",
        back_populates="output_batch",
        foreign_keys="AssetRun.output_batch_id",
        uselist=False,
    )
    consumption_records = relationship("BatchAssetConsumption", back_populates="batch")
    quality_results = relationship("QualityResult", back_populates="batch")
    incidents = relationship("Incident", back_populates="batch", foreign_keys="Incident.batch_id")
    retail_orders = relationship("RetailOrder", back_populates="batch")
    evidence_records = relationship(
        "IncidentEvidence",
        back_populates="data_batch",
        foreign_keys="IncidentEvidence.data_batch_id",
    )
    trust_scores = relationship("TrustScore", back_populates="batch")


class AssetRun(Base):
    __tablename__ = "asset_run"

    asset_run_id = uuid_primary_key()
    asset_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_asset.asset_id", ondelete="RESTRICT"),
        nullable=False,
    )
    run_key = Column(Text, nullable=False)
    run_kind = Column(String, nullable=False)
    status = Column(String, nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    output_batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_batch.batch_id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )
    external_run_ref = Column(Text, nullable=True)
    started_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at = created_at_column()
    updated_at = updated_at_column()

    __table_args__ = (
        UniqueConstraint("asset_id", "run_key", name="uq_asset_run_key"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')",
            name="ck_asset_run_status",
        ),
        Index("ix_asset_run_asset_started", "asset_id", "started_at"),
        Index("ix_asset_run_started_by", "started_by_user_id"),
    )

    asset = relationship("DataAsset", back_populates="asset_runs")
    output_batch = relationship(
        "DataBatch",
        back_populates="producing_run",
        foreign_keys=[output_batch_id],
    )
    started_by = relationship(
        "AppUser",
        back_populates="started_asset_runs",
        foreign_keys=[started_by_user_id],
    )
    consumptions = relationship("BatchAssetConsumption", back_populates="consumer_run")


class BatchAssetConsumption(Base):
    __tablename__ = "batch_asset_consumption"

    consumption_id = uuid_primary_key()
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_batch.batch_id", ondelete="RESTRICT"),
        nullable=False,
    )
    consumer_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("asset_run.asset_run_id", ondelete="RESTRICT"),
        nullable=False,
    )
    consumed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    consumed_record_count = Column(BigInteger, nullable=True)
    execution_evidence = Column(JSONB, nullable=True)
    created_at = created_at_column()

    __table_args__ = (
        UniqueConstraint("batch_id", "consumer_run_id", name="uq_consumption_batch_run"),
        CheckConstraint(
            "consumed_record_count IS NULL OR consumed_record_count >= 0",
            name="ck_consumption_count_nonnegative",
        ),
        Index("ix_consumption_consumer_run", "consumer_run_id"),
    )

    batch = relationship("DataBatch", back_populates="consumption_records")
    consumer_run = relationship("AssetRun", back_populates="consumptions")
    governance_reviews = relationship("GovernanceReview", back_populates="consumption")
    evidence_records = relationship(
        "IncidentEvidence",
        back_populates="consumption",
        foreign_keys="IncidentEvidence.batch_asset_consumption_id",
    )


class LineageRelationship(Base):
    __tablename__ = "lineage_relationship"

    lineage_relationship_id = uuid_primary_key()
    upstream_asset_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_asset.asset_id", ondelete="RESTRICT"),
        nullable=False,
    )
    downstream_asset_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_asset.asset_id", ondelete="RESTRICT"),
        nullable=False,
    )
    relationship_type = Column(String, nullable=False)
    valid_from = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    valid_to = Column(DateTime(timezone=True), nullable=True)
    created_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at = created_at_column()
    updated_at = updated_at_column()

    __table_args__ = (
        UniqueConstraint(
            "upstream_asset_id",
            "downstream_asset_id",
            "relationship_type",
            "valid_from",
            name="uq_lineage_edge_version",
        ),
        CheckConstraint(
            "upstream_asset_id <> downstream_asset_id",
            name="ck_lineage_no_self_link",
        ),
        CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from",
            name="ck_lineage_valid_period",
        ),
        CheckConstraint(
            "relationship_type IN ('derived_from', 'copied_from', 'joins_with', 'references')",
            name="ck_lineage_relationship_type",
        ),
        Index("ix_lineage_upstream", "upstream_asset_id"),
        Index("ix_lineage_downstream", "downstream_asset_id"),
        Index("ix_lineage_created_by", "created_by_user_id"),
        Index(
            "uq_lineage_active_edge",
            "upstream_asset_id",
            "downstream_asset_id",
            "relationship_type",
            unique=True,
            postgresql_where=text("valid_to IS NULL"),
        ),
    )

    upstream_asset = relationship(
        "DataAsset",
        back_populates="lineage_as_upstream",
        foreign_keys=[upstream_asset_id],
    )
    downstream_asset = relationship(
        "DataAsset",
        back_populates="lineage_as_downstream",
        foreign_keys=[downstream_asset_id],
    )
    created_by = relationship(
        "AppUser",
        back_populates="created_lineage_relationships",
        foreign_keys=[created_by_user_id],
    )
    evidence_records = relationship(
        "IncidentEvidence",
        back_populates="lineage_relationship",
        foreign_keys="IncidentEvidence.lineage_relationship_id",
    )
