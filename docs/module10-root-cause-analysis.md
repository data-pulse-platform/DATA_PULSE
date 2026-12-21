# Module 10: Root Cause Analysis

Module 10 runs deterministic, rule-based investigations for an existing incident.
It reads persisted batch, reconciliation, freshness, field-quality, ingestion-job,
and job-log data. It does not infer a cause from incident prose or generate a
hypothesis without a persisted supporting observation.

## Evidence and findings

Each execution creates a new `RCAAnalysis` row with a per-incident sequence
number, conclusion, rule version, summary, evidence count, and timestamp. The
execution stores an `RCAAnalysisEvidence` row for each distinct source identity,
including a per-run source snapshot. RCA analyses and their evidence snapshots
are append-only through the application ORM.

The source identity is `(source_type, source_id)`. An incident's existing
`IncidentEvidence` reference is reused. If a relevant batch, job log, or quality
result is not yet linked to the incident, the service creates one minimal
`IncidentEvidence` reference after checking for an existing link. It does not
copy full log or quality-result contents into that reference. Repeated analyses
reuse that reference and preserve separate per-analysis snapshots.

Each generated cause is stored as a separate `IncidentHypothesis` associated
with its `RCAAnalysis`. `HypothesisEvidence` links it to each supporting or
contradicting `IncidentEvidence` source. The automated state remains `proposed`;
human decisions do not edit it.

An analysis is `inconclusive` when no supported cause meets the minimum
evidence-strength threshold below. The analysis and its evidence manifest are
still persisted; no unsupported or insufficiently supported hypothesis is
created.

## Rule version and cause rules

The current rule version is **`rca-rules-v1`**. Every analysis stores the version
used so future rule changes remain distinguishable.

| Cause code | Supported by |
|---|---|
| `INGESTION_EXECUTION_FAILURE` | A failed ingestion job or `INGESTION_FAILED` log without a recognized specific failure code |
| `SOURCE_DATA_QUALITY_ISSUE` | A recognized source-validation failure code, or persisted field-quality evidence of null, empty, or invalid values |
| `CONFLICTING_RETRY_DATA` | Ingestion failure code `ORDER_CONFLICT` |
| `DESTINATION_WRITE_FAILURE` | Ingestion failure code `DATABASE_WRITE_FAILED` |
| `INCOMPLETE_DATA_TRANSFER` | Expected records exceed received records in the batch or reconciliation result |
| `DUPLICATE_RECORDS` | A positive duplicate count or explicit duplicate anomaly in reconciliation or field-quality evidence |
| `STALE_SOURCE_DATA` | Module 8 freshness state `stale` or `STALE_DATA` issue |
| `DELAYED_SOURCE_UPDATE` | Module 8 freshness state `delayed` or `DELAYED_DATA` issue |
| `SCHEMA_INCONSISTENCY` | Persisted missing, unexpected, or inconsistent schema-field evidence |
| `UNEXPECTED_VOLUME_CHANGE` | A stored reconciliation anomaly for significant volume drop or unexpected increase |

Known ingestion failure codes are mapped explicitly: `CSV_VALIDATION_FAILED` to
source data quality, `ORDER_CONFLICT` to conflicting retry data, and
`DATABASE_WRITE_FAILED` to destination write failure. Other explicit failure
codes support the general ingestion-failure cause. Job messages and incident
descriptions are retained as evidence context but are not parsed to invent
causes.

`DELAYED_SOURCE_UPDATE` describes source freshness relative to the validation
time. It does not claim that ingestion itself was delayed: Modules 6–9 do not
define a general ingestion-latency SLA.

## Evidence weights and scoring

Weights indicate how directly an observation supports or contradicts a cause;
they are deterministic rule weights, not calibrated probabilities.

| Signal | Weight |
|---|---:|
| Failed attempt with an explicit failure code | 0.95 |
| Failed attempt without a specific failure code | 0.85 |
| Persisted reconciliation or field-quality finding | 0.85 |
| Persisted freshness finding | 0.80 |
| Persisted volume anomaly | 0.80 |
| Batch expected/received count discrepancy | 0.65 |
| Explicit passing check contradicting a cause | 0.40 |
| Uncertainty smoothing constant | 0.25 |

For each cause, supporting and contradicting signals are deduplicated by
underlying observation group. Multiple findings from the same ingestion attempt
count once for that cause; multiple checks describing the same cause for one
batch count once at the strongest weight. The score is:

```text
evidence_strength = min(0.95, support_weight_sum /
                        (support_weight_sum + contradiction_weight_sum + 0.25))
```

Scores are rounded to four decimal places. A cause is persisted only when its
score is at least **0.45** and it has supporting, traceable evidence. If no
candidate meets that minimum, the analysis is persisted as `inconclusive` with
no hypotheses. Eligible scores are labeled **low** from 0.45 through 0.5999,
**medium** from 0.60 through 0.7499, and **high** at 0.75 or above. The score is
an evidence-strength indicator, not a probability, correctness guarantee, or
automatic human decision.

Findings are ordered by score descending, then cause code. Evidence links retain
their stance and rule weight so a reviewer can inspect both support and
contradiction.

## Human review and authentication limitation

Review actions are `accepted`, `rejected`, and `inconclusive`. Each submission
appends an `RCAReviewDecision` with a per-hypothesis sequence number, reviewer
user ID, action, optional note, and timestamp. Rejected and inconclusive actions
require a non-empty note. Review history is exposed separately from automated
findings, and the original hypothesis state and explanation are not overwritten.
RCA-generated findings are guarded against ORM instance updates/deletes.
ORM and bulk SQLAlchemy update/delete paths reject review-decision mutations.
These application-level guards do not prevent a database owner from issuing
direct SQL changes outside the application.

The API currently has no authentication or authorization middleware. A supplied
reviewer ID is checked against an active `AppUser`, but this is only an existence
check: it does not authenticate the caller or authorize that person to review.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/incidents/{incident_id}/rca` | Run and persist a new analysis |
| `GET` | `/incidents/{incident_id}/rca` | Retrieve the latest analysis |
| `GET` | `/incidents/{incident_id}/rca/analyses` | List retained analyses, newest sequence first |
| `GET` | `/rca/analyses/{analysis_id}` | Retrieve a specific analysis and ranked findings |
| `GET` | `/rca/analyses/{analysis_id}/evidence` | Retrieve that run's evidence snapshots |
| `POST` | `/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews` | Append a human review decision |
| `GET` | `/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews` | Retrieve decision history |

Review request example:

```json
{
  "reviewer_user_id": "00000000-0000-0000-0000-000000000000",
  "action": "rejected",
  "note": "The evidence does not support this explanation."
}
```

## PostgreSQL migration

The migration is additive and idempotent. It creates the RCA tables, adds a
nullable `analysis_id` foreign key to `incident_hypothesis`, and backfills
sequence numbers if an earlier partial deployment created analysis rows without
that column. It does not drop or reset existing tables or production records.
Application startup uses SQLAlchemy `create_all`, which will not add the
`incident_hypothesis.analysis_id` column; apply the migration before deploying
the Module 10 application code.

From `backend` in PowerShell, first take the normal database backup, then apply:

```powershell
psql "$env:DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/2026_12_21_module10_root_cause_analysis.sql
```

`psql` does not load the application's `.env` file. Export `DATABASE_URL` in the
current PowerShell session first, or pass connection options for the same
configured development database.

The migration is wrapped in a transaction and can be reapplied safely. Rollback
is intentionally guarded and only removes Module 10 schema when no RCA analyses,
analysis evidence, findings, or review decisions exist:

```powershell
psql "$env:DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/2026_12_21_module10_root_cause_analysis_rollback.sql
```

If RCA records exist, the rollback script aborts without deleting them. In that
case, roll back the application code while retaining the additive schema; do not
remove the RCA data as part of a code rollback.

## Tests

Unit tests:

```powershell
python -m unittest discover -s tests -p "test_root_cause_analysis.py" -v
```

Real PostgreSQL integration tests (using isolated `module10` fixtures):

```powershell
$env:RUN_POSTGRESQL_INTEGRATION="1"
python -m unittest discover -s tests -p "test_root_cause_analysis_postgresql_integration.py" -v
Remove-Item Env:RUN_POSTGRESQL_INTEGRATION
```
