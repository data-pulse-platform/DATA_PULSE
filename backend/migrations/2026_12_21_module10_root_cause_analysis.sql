-- Module 10: additive RCA schema migration.
-- Safe to apply repeatedly. No existing records or tables are dropped.
BEGIN;

CREATE TABLE IF NOT EXISTS rca_analysis (
    analysis_id UUID PRIMARY KEY,
    sequence_no INTEGER NOT NULL
        CONSTRAINT ck_rca_analysis_sequence_positive CHECK (sequence_no > 0),
    incident_id UUID NOT NULL
        REFERENCES incident (incident_id) ON DELETE RESTRICT,
    rule_version VARCHAR(32) NOT NULL,
    conclusion VARCHAR NOT NULL
        CONSTRAINT ck_rca_analysis_conclusion
        CHECK (conclusion IN ('identified', 'inconclusive')),
    summary TEXT NOT NULL,
    evidence_count INTEGER NOT NULL
        CONSTRAINT ck_rca_analysis_evidence_count_nonnegative
        CHECK (evidence_count >= 0),
    CONSTRAINT uq_rca_analysis_sequence UNIQUE (incident_id, sequence_no),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE rca_analysis
    ADD COLUMN IF NOT EXISTS sequence_no INTEGER;

WITH numbered AS (
    SELECT analysis_id,
           row_number() OVER (
               PARTITION BY incident_id
               ORDER BY created_at, analysis_id
           ) AS assigned_sequence
    FROM rca_analysis
    WHERE sequence_no IS NULL
)
UPDATE rca_analysis AS analysis
SET sequence_no = numbered.assigned_sequence
FROM numbered
WHERE analysis.analysis_id = numbered.analysis_id;

ALTER TABLE rca_analysis
    ALTER COLUMN sequence_no SET NOT NULL;

DO $migration$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'ck_rca_analysis_sequence_positive'
          AND conrelid = 'rca_analysis'::regclass
    ) THEN
        ALTER TABLE rca_analysis
            ADD CONSTRAINT ck_rca_analysis_sequence_positive
            CHECK (sequence_no > 0);
    END IF;
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'uq_rca_analysis_sequence'
          AND conrelid = 'rca_analysis'::regclass
    ) THEN
        ALTER TABLE rca_analysis
            ADD CONSTRAINT uq_rca_analysis_sequence
            UNIQUE (incident_id, sequence_no);
    END IF;
END
$migration$;

CREATE INDEX IF NOT EXISTS ix_rca_analysis_incident_created
    ON rca_analysis (incident_id, created_at DESC);

ALTER TABLE incident_hypothesis
    ADD COLUMN IF NOT EXISTS analysis_id UUID;

DO $migration$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_incident_hypothesis_analysis'
          AND conrelid = 'incident_hypothesis'::regclass
    ) THEN
        ALTER TABLE incident_hypothesis
            ADD CONSTRAINT fk_incident_hypothesis_analysis
            FOREIGN KEY (analysis_id)
            REFERENCES rca_analysis (analysis_id)
            ON DELETE RESTRICT;
    END IF;
END
$migration$;

CREATE INDEX IF NOT EXISTS ix_hypothesis_analysis_confidence
    ON incident_hypothesis (analysis_id, confidence DESC);

CREATE TABLE IF NOT EXISTS rca_analysis_evidence (
    analysis_id UUID NOT NULL
        REFERENCES rca_analysis (analysis_id) ON DELETE RESTRICT,
    evidence_id UUID NOT NULL
        REFERENCES incident_evidence (evidence_id) ON DELETE RESTRICT,
    source_type VARCHAR NOT NULL
        CONSTRAINT ck_rca_analysis_evidence_source_type
        CHECK (
            source_type IN (
                'job_log',
                'data_batch',
                'quality_result',
                'batch_asset_consumption',
                'lineage_relationship'
            )
        ),
    source_id UUID NOT NULL,
    evidence_snapshot JSONB NOT NULL
        CONSTRAINT ck_rca_analysis_evidence_snapshot_object
        CHECK (jsonb_typeof(evidence_snapshot) = 'object'),
    observed_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT pk_rca_analysis_evidence PRIMARY KEY (analysis_id, evidence_id),
    CONSTRAINT uq_rca_analysis_evidence_source
        UNIQUE (analysis_id, source_type, source_id)
);

CREATE INDEX IF NOT EXISTS ix_rca_analysis_evidence_source
    ON rca_analysis_evidence (source_type, source_id);

CREATE TABLE IF NOT EXISTS rca_review_decision (
    review_decision_id UUID PRIMARY KEY,
    hypothesis_id UUID NOT NULL
        REFERENCES incident_hypothesis (hypothesis_id) ON DELETE RESTRICT,
    sequence_no INTEGER NOT NULL
        CONSTRAINT ck_rca_review_decision_sequence_positive CHECK (sequence_no > 0),
    actor_user_id UUID NOT NULL
        REFERENCES app_user (user_id) ON DELETE RESTRICT,
    action VARCHAR NOT NULL
        CONSTRAINT ck_rca_review_decision_action
        CHECK (action IN ('accepted', 'rejected', 'inconclusive')),
    note TEXT NULL
        CONSTRAINT ck_rca_review_decision_note_required
        CHECK (
            action NOT IN ('rejected', 'inconclusive')
            OR (note IS NOT NULL AND length(btrim(note)) > 0)
        ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_rca_review_decision_sequence
        UNIQUE (hypothesis_id, sequence_no)
);

CREATE INDEX IF NOT EXISTS ix_rca_review_decision_actor
    ON rca_review_decision (actor_user_id);

COMMIT;
