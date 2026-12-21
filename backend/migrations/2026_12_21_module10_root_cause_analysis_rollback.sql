-- Module 10 rollback. Refuses to remove schema while RCA data exists.
-- Run only when the application has been rolled back and RCA data is not needed.
BEGIN;

DO $rollback$
BEGIN
    IF EXISTS (SELECT 1 FROM rca_review_decision LIMIT 1)
       OR EXISTS (SELECT 1 FROM rca_analysis_evidence LIMIT 1)
       OR EXISTS (SELECT 1 FROM rca_analysis LIMIT 1)
       OR EXISTS (
           SELECT 1
           FROM incident_hypothesis
           WHERE analysis_id IS NOT NULL
       )
       OR EXISTS (
           SELECT 1
           FROM incident_evidence
           WHERE evidence_role = 'rca_source_reference'
       ) THEN
        RAISE EXCEPTION
            'RCA rollback refused: analysis, evidence, findings, or review records exist.';
    END IF;
END
$rollback$;

DROP TABLE rca_review_decision;
DROP TABLE rca_analysis_evidence;
ALTER TABLE incident_hypothesis
    DROP CONSTRAINT fk_incident_hypothesis_analysis;
DROP INDEX ix_hypothesis_analysis_confidence;
ALTER TABLE incident_hypothesis
    DROP COLUMN analysis_id;
ALTER TABLE rca_analysis
    DROP CONSTRAINT uq_rca_analysis_sequence;
ALTER TABLE rca_analysis
    DROP CONSTRAINT ck_rca_analysis_sequence_positive;
ALTER TABLE rca_analysis
    DROP COLUMN sequence_no;
DROP INDEX ix_rca_analysis_incident_created;
DROP TABLE rca_analysis;

COMMIT;
