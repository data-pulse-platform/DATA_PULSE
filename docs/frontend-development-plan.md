# DATA_PULSE Frontend Inspection and Development Plan

**Status:** Phase 2 implemented; later phases remain planning  
**Scope:** Frontend architecture, backend API mapping, missing capabilities, and staged implementation  
**Inspection:** The original inspection was planning-only; implementation updates are recorded below.

## 1. Existing frontend architecture

The frontend foundation uses React, Vite, JavaScript, Tailwind CSS, React Router,
Axios, Recharts, and Lucide icons. The app shell and seven routes are present;
the feature pages remain placeholders.

- Routing: [`frontend/src/App.jsx`](../frontend/src/App.jsx)
- Shared layout: `frontend/src/components/layout/`
- Common UI: `frontend/src/components/common/`
- Axios client: [`frontend/src/services/api.js`](../frontend/src/services/api.js)
- Overview placeholder: [`frontend/src/pages/Overview/OverviewPage.jsx`](../frontend/src/pages/Overview/OverviewPage.jsx)
- Package scripts and dependencies: [`frontend/package.json`](../frontend/package.json)

Reusable components include `PageHeader`, `StatCard`, `StatusBadge`, `DataTable`,
`EmptyState`, `LoadingState`, and `ErrorState`. Recharts is installed but not
currently used. The frontend has no test script or frontend test framework.

## 2. Registered backend API inventory

Inspection of [`backend/app/main.py`](../backend/app/main.py) and the FastAPI
OpenAPI schema confirmed the following 21 operations:

| Area | Registered operations |
|---|---|
| Service status | `GET /`, `GET /health`, `GET /db-check` |
| Assets and ingestion | `POST /assets`, `POST /ingestions` |
| Batches and jobs | `GET /batches/{batch_id}`, `GET /ingestion-jobs?batch_id=&limit=` |
| Reconciliation | `POST` and `GET /batches/{batch_id}/reconciliation` |
| Quality and freshness | `POST` and `GET /batches/{batch_id}/quality-validation` |
| Logs | `GET /batches/{batch_id}/logs` |
| Incident evidence | `GET` and `POST /incidents/{incident_id}/evidence` |
| RCA | `POST` and `GET /incidents/{incident_id}/rca`; `GET /incidents/{incident_id}/rca/analyses`; `GET /rca/analyses/{analysis_id}`; `GET /rca/analyses/{analysis_id}/evidence` |
| RCA reviews | `POST` and `GET /rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews` |

### Relevant response fields

- `GET /ingestion-jobs` returns `ingestion_job_id`, `batch_id`, `attempt_no`,
  `status`, `queued_at`, `started_at`, `completed_at`, record counts, and
  failure code/summary. It is the only existing collection-style operations
  read endpoint. Results are limited to at most 500 and have no offset/cursor.
- `GET /batches/{batch_id}` returns the batch key, counts, status, timestamps,
  and source/target asset IDs.
- Reconciliation returns status, missing and duplicate counts, missing
  percentage, volume change, anomalies, and evaluation time.
- Quality validation returns overall status, freshness state/timestamps/delay,
  field-quality counts/issues, and evaluation time.
- Batch logs return event code, severity, message, context, and timestamps.
- RCA returns conclusion, findings, evidence references, and confidence
  interpretation. Review history is exposed separately.

## 3. API-to-page mapping

### Overview

`GET /ingestion-jobs?limit=...` can power a recent-ingestion-attempts table from
real job data. It does not include batch or asset names.

There is no API for total assets, health distribution, incidents, or a
cross-batch operations summary. A complete Overview requires a new read-only
aggregate endpoint, for example `GET /overview`, backed by existing tables.
Potential response sections include asset/evaluation counts, health
distributions, bounded recent jobs, recent incidents with related batch/asset
labels, and latest reconciliation/quality summaries.

The backend must define how check results roll up to asset health and how
unevaluated assets are represented. Unevaluated must not be presented as
healthy.

### Data Assets

`POST /assets` creates or reuses one asset; there is no asset list or detail
read endpoint. Batch details and ingestion jobs also require a known ID.

Needed capabilities: paginated/searchable `GET /assets`, `GET /assets/{asset_id}`,
and a way to browse related batches and their latest ingestion and validation
status.

### Lineage

The `LineageRelationship` model stores upstream/downstream assets,
relationship type, and validity timestamps. There is no lineage API.

Needed capability: a read endpoint returning actual active edges and node
details, filtered by selected asset and relationship direction. Do not draw
fabricated lineage.

### Monitoring

`GET /ingestion-jobs` supports a basic job table. Batch details, reconciliation,
quality, and logs require known batch IDs, so rendering a broad monitoring view
would otherwise require repeated per-batch requests.

Recommended capability: a paginated monitoring/batch summary read endpoint
joining recent job data with the latest reconciliation and quality results.
Existing response statuses and fields can then support filters and tables.

### Incidents

There are no incident list/detail endpoints. Evidence and RCA routes require a
known incident ID, so the UI cannot discover incidents.

Needed capabilities: paginated/filterable `GET /incidents` and
`GET /incidents/{incident_id}` with related batch/asset summaries. Existing
evidence and RCA routes can serve details after discovery. RCA execution and
review submission exist, but no incident status update/resolution route exists;
the UI must not imply that it can resolve incidents.

Reviewer IDs are caller-supplied and checked for existence, not authenticated
or authorized. The prototype has no authentication.

### Trust Center

The `TrustScore` model stores a score and four dimensions: freshness, quality,
lineage, and governance. Its database constraint requires the score to equal
the arithmetic mean of those components. There is no score-calculation service
or read endpoint, and the component scoring semantics are not defined by the
API.

Before displaying scores, define and approve transparent component calculations
and expose persisted scores with supporting information. Until then, show an
explicit unavailable state rather than inventing scores.

### Governance

Governance review and decision models exist, including append-only decisions,
but no governance service or router is registered. There is no HTTP access to
governance review or decision history.

Needed capabilities: read endpoints for reviews and their decision history.
Any decision-writing endpoint and workflow require design and approval.
RCA reviews are not a substitute for governance reviews.

## 4. Cross-cutting backend gaps

1. Overview aggregation and recent-incident retrieval.
2. Asset list/detail and batch discovery.
3. Lineage read API.
4. Incident list/detail APIs.
5. Monitoring/batch summaries with pagination and filters.
6. Trust-score calculation and read API with defined methodology.
7. Governance review and decision read APIs.
8. CORS configuration or a Vite development proxy. FastAPI currently has no
   CORS middleware, so browser calls from the frontend origin to the backend
   origin will be blocked unless addressed.

Quality validation accepts `source_updated_at`, but ingestion does not capture
an actual source-update timestamp. The UI should display persisted freshness
results or “unknown/not available”; it must not trigger validation during page
load or infer the timestamp.

## 5. Staged implementation roadmap

Implement incrementally and pause for review after each phase:

1. **Phase 1 — Inspection and mapping:** complete; this document records the
   findings.
2. **Phase 2 — Overview:** implemented and verified; details are recorded in
   the Phase 2 implementation update below.
3. **Phase 3 — Data Assets:** implemented and verified; details are recorded
   in the Phase 3 implementation update below.
4. **Phase 4 — Lineage:** lineage service and graph only after the backend
   returns real relationships.
5. **Phase 5 — Monitoring:** jobs, batch summaries, reconciliation/quality,
   logs, filters, and pagination.
6. **Phase 6 — Incidents and RCA:** incident list/detail, evidence, analysis
   history, and supported human review actions.
7. **Phase 7 — Trust Center:** backend-calculated scores and dimensions only
   after methodology and APIs are agreed.
8. **Phase 8 — Governance:** real governance reviews and append-only decisions
   after APIs exist.
9. **Phase 9 — Cross-page consistency:** shared error handling, formatting,
   filters, and refresh patterns.
10. **Phase 10 — Final integration verification:** routes, API errors,
    responsive behavior, accessibility, browser console, and production build.

## 6. Expected files

### Frontend

- Update `frontend/src/pages/Overview/OverviewPage.jsx` and the other existing
  page placeholders.
- Add page-oriented service modules under `frontend/src/services/`.
- Add chart, filter, pagination, or detail components only where needed.
- Update `frontend/src/App.jsx` for detail routes, such as asset and incident
  detail.
- Update `frontend/src/components/layout/Topbar.jsx` if placeholder controls
  are retained or made functional.

### Backend, subject to approval

Limit backend work to missing read capabilities and CORS/proxy requirements.
Likely changes would be routers and small query services under
`backend/app/`, plus router registration in `backend/app/main.py`. No schema
change is currently indicated.

## 7. Testing strategy

- Keep `npm run build` as the frontend production-build check.
- Add a minimal frontend test setup only if needed for route rendering, API
  success/error/empty states, and user interactions.
- Use PostgreSQL-backed FastAPI HTTP integration tests for any new backend
  endpoints.
- Verify request parameters and response mapping against actual OpenAPI
  schemas.
- Test search/filter/sort, incident evidence and RCA review interactions, and
  data formatting.
- Check browser console, keyboard/focus behavior, and desktop/tablet/mobile
  layouts.
- Run relevant backend suites only if backend code changes.

## 8. Phase 2 implementation update

### Endpoint

Added read-only `GET /overview?limit=10` (`limit` range: 1–100). It returns:

- `generated_at`
- `asset_health`: `total_assets`, `healthy`, `warning`, `failed`,
  `unevaluated`, `in_progress`, and a human-readable `method`
- `active_incidents`: count of incidents in `open` or `investigating` status
- `recent_ingestion_jobs`: latest jobs with job/batch/asset IDs and names,
  status, attempt, timestamps, record counts, and failure fields
- `recent_incidents`: latest incidents with title, description, category,
  severity, status, detection time, and related batch/asset details where
  available

Asset health uses the latest-created batch for each asset. Pending/ingesting
batches are `in_progress`; failed batches and batches with failed/error checks
are `failed`; partial batches and batches with warning/skipped checks are
`warning`. A completed batch is `healthy` only when it has at least one
persisted quality result from a check associated with that asset and every
such result passed. Assets without a batch or without matching results for the
latest batch are `unevaluated`. No model or schema changes were required.

The Overview page now displays actual counts, a health distribution, recent
ingestion jobs, and recent incidents. It has loading, empty, retryable error,
and missing-endpoint states. No metric is generated from placeholder data.

### Browser API connection and limitations

Axios uses `/api` by default, and Vite proxies `/api/*` to the local FastAPI
server, so local browser requests are same-origin and do not require permissive
development CORS. A deployed frontend using a direct backend URL still requires
the deployment to configure an appropriate CORS allowlist.

### Phase 2 verification

- PostgreSQL-backed endpoint test: passed; covers latest-batch health
  aggregation, all five health states, related job/incident fields, and invalid
  limit validation.
- Full backend suite with PostgreSQL integrations: **83 passed**.
- Frontend production build: passed.
- Browser: `/overview` loaded through the Vite proxy; real empty state from the connected database,
  simulated API-error state, and loading state were observed. Responsive layout
  had no horizontal overflow; sidebar computed color was `#191820`. The live
  API load produced no JavaScript runtime errors.

## 9. Phase 3 implementation update

### Read-only API contracts

Added `GET /assets` with `search`, `asset_type`, `source_system`,
`criticality`, `classification`, `limit` (default 25, max 100), and `offset`
(default 0) query parameters. Search is case-insensitive and partial across
qualified name, source system, description, and UUID. Field filters match
stored values. The response is `{ items, total, limit, offset }`; items include
asset metadata, owner ID/name/email, creation/update timestamps, and the latest
target-batch ID/status/timestamp when a target batch exists.

Added `GET /assets/{asset_id}` with `batch_limit` (default 10, max 100) and
`batch_offset` (default 0). It returns asset metadata, paginated batches where
the asset is either source or target (including its role), the newest ingestion
job, latest persisted reconciliation
result, and latest persisted freshness/field-quality validation. The validation
fields are the same response models used by the existing batch APIs.

Missing batch, job, reconciliation, or quality-validation data is returned as
`null` or an empty batch list. The latest batch status is the stored lifecycle
status; `completed` is not presented as healthy. Validation APIs are only read
and never execute checks during page load. Unknown IDs return 404 and invalid
query parameters return 422.

The backend reuses the existing models and `get_reconciliation` /
`get_quality_validation` services. The reconciliation response conversion was
extracted and shared with its existing routes without changing their response
shape. No database tables or columns were added.

### Frontend

The Data Assets page provides search, asset-type/criticality/classification
filters, pagination, owner and latest-batch metadata, and clickable asset names.
The detail route shows metadata, paginated batches, the latest job, and actual
reconciliation/freshness/field-quality results. Missing evaluations are
explicitly shown as unevaluated. Empty, no-match, loading, retryable API error,
and asset-not-found states are handled.

### Phase 3 verification

- PostgreSQL HTTP integration tests cover filtering, UUID/name search,
  pagination, detail lookup, latest job/reconciliation/quality results,
  unavailable validation data, 404, and invalid input.
- Complete backend suite with PostgreSQL integrations: **84 passed**.
- Frontend production build: passed.
- Browser checks verified live API access through the Vite proxy, mocked list
  and detail rendering, search no-match behavior, detail navigation, unavailable
  results, retry after a transient 503, and asset-not-found handling. No
  horizontal overflow or JavaScript runtime errors were observed.
- Test fixtures were cleaned up by ID; no schema migration was needed.

## 10. Phase 4 implementation update: Data Lineage

### Read-only API

Added `GET /lineage` with these query parameters:

- `asset_id`: filter to one existing asset; missing assets return 404.
- `direction`: `upstream`, `downstream`, or `both` (default). With an asset
  filter, upstream means relationships whose downstream endpoint is that
  asset; downstream means relationships whose upstream endpoint is that asset.
  A narrowed direction without `asset_id` returns 422.
- `relationship_type`: exact filter for `derived_from`, `copied_from`,
  `joins_with`, or `references`.
- `include_inactive`: defaults to `false`; `true` includes historical and
  future relationships.
- `search`: partial, case-insensitive match over endpoint asset names, source
  systems, and IDs.
- `limit` (default 50, max 100) and `offset` (default 0).

The response is `{ items, total, limit, offset, as_of }`. Each relationship
includes its ID, endpoint IDs, nullable nested asset metadata and owner,
relationship type, creation time, `valid_from`, `valid_to`, and `is_active`.
`is_active` is computed at the returned database timestamp `as_of`: a
relationship is active when `valid_from <= as_of` and `valid_to` is null or
later than `as_of`. The default response includes active relationships only.
Malformed UUIDs, unsupported filters, and invalid pagination return 422. An
existing asset with no matching relationships returns an empty 200 response.

The service queries the persisted relationship model and joins both endpoint
assets and owners in one query. It does not derive edges from batches or names.
Outer joins preserve relationship IDs if related metadata is absent; the
existing foreign keys with `ON DELETE RESTRICT` prevent such orphaned rows
under normal database operation. No schema changes were made.

### Frontend

The Lineage page now uses a custom responsive SVG graph; no visualization
dependency was added. Nodes are deduplicated by asset ID, stored relationship
records are represented as directed edges with arrowheads and type labels, and
separate connected components are laid out independently. Distinct persisted
relationship records remain distinct edges. Inactive edges use a dashed style.
The graph is internally scrollable for panning and has a reset-view action.

Search, relationship-type filtering, inactive visibility, and pagination use
the API. Direction filtering is relative to the selected asset. Selecting a
node reveals its available asset metadata, owner, and incoming/outgoing
relationships from the displayed page. Loading, no-active-data, filter
no-match, unavailable metadata, API error, and retry states are handled.

### Phase 4 verification and limitations

- PostgreSQL-backed lineage HTTP tests cover direction, multiple edges,
  active/expired/future validity, filtering, pagination, empty results,
  invalid parameters, not-found assets, and the existing foreign-key
  protection against invalid asset references.
- Complete backend suite with PostgreSQL integrations: **89 passed**, 9
  subtests passed; one existing Starlette/httpx TestClient deprecation warning.
- Frontend production build: passed.
- Browser: live `GET /lineage` through the Vite proxy returned 200 and rendered
  the real empty state. Mocked relationship records verified graph direction,
  disconnected components, node selection/details, search and type filters,
  inactive edges, loading, empty, and retry after an API error. Keyboard
  selection worked and no JavaScript runtime errors were observed.
- Desktop, tablet, and mobile viewport checks found no horizontal page
  overflow. The graph itself remains horizontally scrollable for panning.
- PostgreSQL test fixtures were removed; no lineage test owners, assets, or
  relationships remain.
- Assets with no stored lineage edge are not included by this relationship-only
  endpoint. Detail-panel relationship counts describe the current paginated
  page, not all relationships for that asset.

## 11. Phase 5 implementation update: Monitoring

### Read-only API

Added `GET /monitoring` because the existing API has no batch inventory and
the individual batch, evaluation, and log reads do not support an efficient
filterable monitoring list.

Supported query parameters:

- `search`: partial case-insensitive match over batch identifiers/keys,
  source/target asset identifiers/names, and any associated ingestion job ID.
- `batch_id`: exact batch filter.
- `asset_id`: batches connected to the asset as source or target.
- `batch_status`: `pending`, `ingesting`, `completed`, `partial`, or `failed`.
- `job_status`: status of the latest attempt, chosen by highest `attempt_no`.
- `start_at` and `end_at`: inclusive bounds on `DataBatch.created_at`. Naive
  timestamps are treated as UTC.
- `limit` (default 25, max 100) and `offset` (default 0).

Unknown batch or asset IDs return 404. Invalid UUIDs, status values, pagination,
or a reversed timestamp range return 422. `total` is the number of matching
batches before pagination. The response `summary` is global and is unaffected
by filters: it includes total batches and all supported batch status counts,
plus total ingestion attempts and all supported job status counts.

Each paginated item includes batch IDs/key/status, source and target asset
references, expected/received/missing counts, shortfall percentage, lifecycle
timestamps, the latest job attempt, persisted reconciliation results, and
persisted quality/freshness results. Evaluation subobjects use the existing
read endpoint response shapes. Missing evaluations are `null` with an explicit
`unevaluated` state; a partial freshness/field-quality pair is `null` with an
`incomplete` state and is never represented as passed.

Example response shape:

```json
{
  "generated_at": "2026-02-02T12:00:00Z",
  "summary": {
    "scope": "global",
    "total_batches": 12,
    "batch_status_counts": {
      "pending": 1,
      "ingesting": 1,
      "completed": 7,
      "partial": 2,
      "failed": 1
    },
    "total_jobs": 14,
    "job_status_counts": {
      "queued": 1,
      "running": 1,
      "succeeded": 8,
      "partial": 1,
      "failed": 2,
      "cancelled": 1
    }
  },
  "items": [
    {
      "batch_id": "UUID",
      "batch_key": "stored-batch-key",
      "status": "completed",
      "source_asset": {
        "asset_id": "UUID",
        "qualified_name": "source.orders",
        "source_system": "warehouse",
        "asset_type": "table"
      },
      "target_asset": {
        "asset_id": "UUID",
        "qualified_name": "target.orders",
        "source_system": "warehouse",
        "asset_type": "table"
      },
      "expected_record_count": 10,
      "received_record_count": 9,
      "missing_record_count": 1,
      "shortfall_percentage": 10.0,
      "created_at": "2026-02-02T10:00:00Z",
      "started_at": "2026-02-02T10:01:00Z",
      "completed_at": "2026-02-02T10:05:00Z",
      "latest_job": {
        "ingestion_job_id": "UUID",
        "batch_id": "UUID",
        "attempt_no": 2,
        "status": "succeeded"
      },
      "reconciliation": null,
      "reconciliation_state": "unevaluated",
      "quality_validation": null,
      "quality_validation_state": "unevaluated"
    }
  ],
  "total": 12,
  "limit": 25,
  "offset": 0
}
```

The abbreviated `latest_job` above is the existing full
`IngestionJobResponse` shape in actual responses. Reconciliation and quality
responses are likewise the complete existing endpoint shapes when stored.
The endpoint bulk-loads page jobs/evaluations and shares the existing
persisted-result parsing helpers; it does not run reconciliation, validation,
or ingestion. No table or column changes were made.

The selected-batch panel uses existing `GET /ingestion-jobs?batch_id=...` for
attempt history and `GET /batches/{batch_id}/logs?offset=&limit=` for
chronological logs and expandable JSON context. The existing reconciliation
and quality GET endpoints are preserved; their no-result responses remain
unchanged.

### Frontend

Replaced the Monitoring placeholder with a live batch inventory, global
summary cards, server-side search/status/asset/batch/date filters, pagination,
and selected-batch details. Attempt history and logs are fetched only after
selection. Monitoring performs reads only.

Recharts was already a project dependency, so no package was added. The
ingestion job status donut and summary cards use global counts. Quality status,
reconciliation missing/duplicate counts, and the activity trend are explicitly
scoped to the displayed batch page. The activity chart uses each batch's latest
attempt timestamp and is omitted behind an informative state unless multiple
queued dates are available. Loading, API error/retry, empty, no-match,
unevaluated, and incomplete-evaluation states are handled.

### Phase 5 verification and limitations

- PostgreSQL HTTP integration tests cover summary/list data, latest-attempt
  selection, full and incomplete evaluations, no evaluations, asset/job search,
  batch/job-status/date filtering, pagination, invalid identifiers/statuses,
  existing log retrieval, and cleanup.
- Backend suite with PostgreSQL integrations: **92 passed**, 9 subtests
  passed; one existing Starlette/httpx TestClient deprecation warning.
- Frontend production build: passed; Vite split the Monitoring chart module
  into a lazy-loaded chunk, with no chunk-size warning.
- Browser verification used the live API through the Vite proxy and temporary
  PostgreSQL fixtures that were removed afterward. Populated and empty states,
  job-status filtering, selected-batch history, evaluation details, log context,
  no-results, and retry after an API outage were exercised. No runtime console
  errors occurred during normal operation. Desktop/mobile-sized checks found
  no document-level horizontal overflow; the wide table remains internally
  scrollable on narrow screens.
- Fixture cleanup was verified: no temporary owners, assets, batches, jobs,
  logs, quality checks, or quality results remained.
- Attempt history uses the existing endpoint's maximum limit of 500; logs use
  the existing offset/limit API. Global summary metrics remain global when the
  batch list is filtered; the chart descriptions distinguish global from
  current-page data.

## 12. Phase 6: Incidents and Root Cause Analysis

The Incidents page now uses persisted incident, evidence, and RCA data. The
implementation adds only incident discovery reads; existing evidence, RCA,
and review contracts remain unchanged. No database tables or columns were
added.

### Backend API

Added:

- `GET /incidents` with `search`, `severity`, `status`, `category`,
  `start_at`, `end_at`, `limit` (default 25, max 100), and `offset`.
  Search is case-insensitive across incident title/description and related
  incident, batch, and asset identifiers/names. Date bounds are inclusive
  against `detected_at`. The response contains filtered `items`/`total` and
  explicitly global summary counts.
- `GET /incidents/{incident_id}` with incident metadata, nullable related
  batch/asset details, and an exact persisted `evidence_count`. When a direct
  incident asset is absent, the batch's target asset is returned where
  available.

Invalid UUIDs, filters, date ranges, and pagination return 422; unknown
incident IDs return 404. List reads use joined batch/asset queries, with no
per-item related-data lookups.

### Frontend

The incident inventory provides global summary cards, search, severity,
status, category and date filters, pagination, and detail navigation. The
detail route displays incident/batch/asset metadata, evidence snapshots,
analysis history, ranked findings, and persisted hypothesis-evidence links.
Evidence is labeled supporting or contradicting only when the selected
analysis contains the corresponding stored link; otherwise it remains general
to that selected analysis.

RCA runs only through the explicit Run RCA action. Scores are presented as
evidence strength using the backend's interpretation, never as probability.
Accept/reject reviews use the existing API, require the client-supplied
reviewer UUID, require a note for rejection, and preserve append-only history.
The interface states that reviewer identity is not authenticated and that
RCA reviews are separate from governance.

### Phase 6 verification and limitations

- PostgreSQL-backed HTTP tests cover list search/filters/date bounds,
  pagination/global summaries, batch-only asset fallback, details/evidence
  counts, invalid and unknown IDs, evidence retrieval, RCA execution/history,
  and append-only accept/reject review behavior.
- Complete backend suite with PostgreSQL integrations: **97 passed**, 9
  subtests passed; one existing Starlette/httpx TestClient deprecation warning.
- `npm run build`: passed.
- Browser checks used the Vite proxy and temporary PostgreSQL fixtures:
  populated listing/search, incident detail, supporting evidence labels,
  review history and rejection note validation, explicit RCA execution and
  analysis history, empty/no-match states, and 404 retry were exercised. No
  JavaScript runtime errors occurred in normal populated/empty flows. At
  requested 390px and desktop viewport sizes, document scroll width matched
  its client width. Expected HTTP 404 resource log entries appeared only in
  the deliberate not-found check.
- Temporary browser fixtures were removed and verified absent.
- Evidence rows expose their stored snapshots; source message, severity, or
  event details are shown only when those values exist in a snapshot. Review
  APIs expose reviewer UUIDs, not display names. No authentication or
  authorization was added.

## 13. Current status

Phases 2–6 are implemented. Phase 6 reuses existing evidence, RCA, and review
services, with no database schema or dependency changes. Do not begin the next
phase without approval.
