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

## 10. Current status

Phases 2 and 3 are complete. No database tables were added and the existing
Overview and batch API contracts remain unchanged. The other five feature
pages remain placeholders; stop here until Phase 4 is separately approved.
