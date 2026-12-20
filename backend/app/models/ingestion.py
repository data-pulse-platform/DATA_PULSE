from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.common import created_at_column, updated_at_column, uuid_primary_key


class IngestionJob(Base):
    __tablename__ = "ingestion_job"

    ingestion_job_id = uuid_primary_key()
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_batch.batch_id", ondelete="RESTRICT"),
        nullable=False,
    )
    attempt_no = Column(Integer, nullable=False)
    status = Column(String, nullable=False)
    initiated_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=True,
    )
    queued_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    records_read_count = Column(BigInteger, nullable=False, default=0, server_default="0")
    records_written_count = Column(BigInteger, nullable=False, default=0, server_default="0")
    failure_code = Column(Text, nullable=True)
    failure_summary = Column(Text, nullable=True)
    created_at = created_at_column()
    updated_at = updated_at_column()

    __table_args__ = (
        UniqueConstraint("batch_id", "attempt_no", name="uq_ingestion_job_attempt"),
        CheckConstraint("attempt_no > 0", name="ck_ingestion_attempt_positive"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')",
            name="ck_ingestion_job_status",
        ),
        CheckConstraint("records_read_count >= 0", name="ck_ingestion_read_nonnegative"),
        CheckConstraint("records_written_count >= 0", name="ck_ingestion_written_nonnegative"),
        Index("ix_ingestion_job_status_queued", "status", "queued_at"),
        Index("ix_ingestion_job_initiated_by", "initiated_by_user_id"),
    )

    batch = relationship("DataBatch", back_populates="ingestion_jobs")
    initiated_by = relationship(
        "AppUser",
        back_populates="initiated_jobs",
        foreign_keys=[initiated_by_user_id],
    )
    logs = relationship("JobLog", back_populates="ingestion_job")


class JobLog(Base):
    __tablename__ = "job_log"

    job_log_id = uuid_primary_key()
    ingestion_job_id = Column(
        UUID(as_uuid=True),
        ForeignKey("ingestion_job.ingestion_job_id", ondelete="RESTRICT"),
        nullable=False,
    )
    severity = Column(String, nullable=False)
    event_code = Column(Text, nullable=False)
    message = Column(Text, nullable=False)
    context = Column(JSONB, nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_at = created_at_column()

    __table_args__ = (
        Index("ix_job_log_job_occurred", "ingestion_job_id", "occurred_at"),
    )

    ingestion_job = relationship("IngestionJob", back_populates="logs")
    evidence_records = relationship(
        "IncidentEvidence",
        back_populates="job_log",
        foreign_keys="IncidentEvidence.job_log_id",
    )
