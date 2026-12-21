# DATA_PULSE

DATA_PULSE is an intelligent data trust platform for managing data assets, ingestion batches, data quality, incident investigation, lineage, trust scores, and governance decisions.

The current implementation includes a FastAPI backend and deterministic synthetic retail datasets for demonstrating healthy and interrupted ingestion scenarios.

## Features

- PostgreSQL-backed SQLAlchemy data model
- FastAPI health and database endpoints
- Data asset registration and reuse
- Retail batch ingestion
- Healthy and interrupted ingestion scenarios
- Sequential ingestion attempt tracking
- CSV schema and data validation
- Missing-record and shortfall calculations
- Idempotent ingestion retries
- Detection of conflicting stored orders
- Database models for quality, lineage, incidents, trust scores, and governance
- Record reconciliation with missing-count, missing-percentage, duplicate, and volume anomaly detection
- Batch freshness and retail field-quality validation
- Structured ingestion lifecycle logs and incident evidence links
- Deterministic, evidence-linked root cause analysis with append-only human reviews

## Technology Stack

- Python
- FastAPI
- Pydantic
- SQLAlchemy
- PostgreSQL
- psycopg2
- python-dotenv
- unittest

## Project Structure

```text
DATA_PULSE/
|-- backend/
|   |-- app/
|   |   |-- main.py
|   |   |-- database.py
|   |   |-- models/
|   |   |   |-- identity.py
|   |   |   |-- assets.py
|   |   |   |-- ingestion.py
|   |   |   |-- retail.py
|   |   |   |-- quality.py
|   |   |   |-- incidents.py
|   |   `-- governance.py
|   |   |-- routers/
|   |   |   `-- ingestion.py
|   |   |-- services/
|   |   |   `-- retail_ingestion.py
|   |   |-- scripts/
|   |   |   `-- generate_retail_dataset.py
|   |   `-- tests/
|-- data/
|   `-- synthetic/retail/
|-- docs/
|-- frontend/
`-- README.md
```

## Prerequisites

- Python 3.10 or newer
- PostgreSQL
- A PostgreSQL database named `data_trust_db`

## Database Setup

Create the PostgreSQL database:

```sql
CREATE DATABASE data_trust_db;
```

Create a `.env` file in the `backend` directory or set the environment variable in your terminal:

```env
DATABASE_URL=postgresql://<username>:<password>@<host>:<port>/data_trust_db
```

Example:

```env
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/data_trust_db
```

Database initialization is restricted to `data_trust_db`.

## Installation

From the repository root:

```powershell
cd backend
python -m pip install -r requirements.txt
```

If `psycopg2` is not available through the default package installation:

```powershell
python -m pip install psycopg2-binary
```

## Running the API

From the `backend` directory:

```powershell
uvicorn app.main:app --reload
```

Open:

- API root: http://127.0.0.1:8000/
- Swagger UI: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health
- Database check: http://127.0.0.1:8000/db-check

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | API status |
| `GET` | `/health` | Application health |
| `GET` | `/db-check` | PostgreSQL connectivity |
| `POST` | `/assets` | Register or reuse a data asset |
| `POST` | `/ingestions` | Trigger a retail ingestion scenario |
| `GET` | `/batches/{batch_id}` | Retrieve batch details and shortfall metrics |
| `GET` | `/ingestion-jobs` | List ingestion attempts |
| `POST` | `/batches/{batch_id}/reconciliation` | Run record reconciliation and store the result |
| `GET` | `/batches/{batch_id}/reconciliation` | Retrieve a stored reconciliation result |
| `POST` | `/batches/{batch_id}/quality-validation` | Run freshness and field-quality validation and store results |
| `GET` | `/batches/{batch_id}/quality-validation` | Retrieve stored freshness and field-quality results |
| `GET` | `/batches/{batch_id}/logs` | Retrieve chronological ingestion logs for a batch |
| `GET` | `/incidents/{incident_id}/evidence` | Retrieve evidence linked to an incident |
| `POST` | `/incidents/{incident_id}/evidence` | Link an existing batch or ingestion log as incident evidence |
| `POST` | `/incidents/{incident_id}/rca` | Run and persist a deterministic root cause analysis |
| `GET` | `/incidents/{incident_id}/rca` | Retrieve the latest RCA findings |
| `GET` | `/incidents/{incident_id}/rca/analyses` | List retained RCA runs |
| `GET` | `/rca/analyses/{analysis_id}` | Retrieve findings from a specific RCA run |
| `GET` | `/rca/analyses/{analysis_id}/evidence` | Retrieve evidence snapshots collected by an RCA run |
| `POST` | `/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews` | Record an append-only human review |
| `GET` | `/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews` | Retrieve human review history |

## Asset Registration

```json
{
  "asset_type": "table",
  "qualified_name": "retail.orders.healthy_batch",
  "source_system": "data-pulse",
  "owner_user_id": "00000000-0000-0000-0000-000000000000",
  "description": "Logical target for the healthy retail batch",
  "criticality": "high",
  "classification": "internal"
}
```

## Triggering an Ingestion

```json
{
  "scenario": "healthy",
  "owner_user_id": "00000000-0000-0000-0000-000000000000"
}
```

Supported scenarios:

| Scenario | Received | Expected | Result |
|---|---:|---:|---|
| `healthy` | 3,000 | 3,000 | Completed |
| `interrupted` | 3,000 | 10,000 | Partial |

For the interrupted scenario, the platform reports:

- Missing records: 7,000
- Shortfall: 70%
- Job status: `partial`
- Batch status: `partial`

## Synthetic Retail Data

Generate the deterministic synthetic datasets:

```powershell
cd backend
python scripts/generate_retail_dataset.py
```

Generated files:

- `data/synthetic/retail/orders_snapshot_10000.csv`
- `data/synthetic/retail/orders_healthy_3000.csv`
- `data/synthetic/retail/orders_interrupted_received_3000.csv`

The healthy and interrupted batch files contain the same first 3,000 records from the canonical snapshot.

## Database Model

The main model areas are:

- Identity: users and role assignments
- Assets: data assets, batches, runs, consumption, and lineage
- Ingestion: ingestion jobs and job logs
- Quality: quality checks and results
- Incidents: incidents, evidence, hypotheses, and evidence links
- RCA: versioned analyses, per-run evidence snapshots, ranked hypotheses, and review history
- Governance: trust scores, reviews, and append-only decisions
- Retail: retail order records associated with batches

Governance decisions use an append-only model. Updates and deletions are blocked in the ORM and bulk SQL execution.

## Running Tests

From the `backend` directory:

```powershell
python -m unittest discover -s tests -v
```

To run the real PostgreSQL integration tests, configure `DATABASE_URL` for the
development database and enable the integration suite:

```powershell
$env:RUN_POSTGRESQL_INTEGRATION="1"
python -m unittest discover -s tests -p "test_*postgresql_integration.py" -v
Remove-Item Env:RUN_POSTGRESQL_INTEGRATION
```

The integration suite creates uniquely identifiable test users, assets, batches,
orders, quality results, incidents, and evidence, then removes only those isolated
records after verification.

The tests cover:

- Database initialization
- SQLAlchemy model metadata
- PostgreSQL DDL compilation
- Synthetic data generation
- Retail ingestion behavior
- Retry and conflict handling
- API route registration
- Append-only governance decisions
- Deterministic RCA rules, source deduplication, per-run history, inconclusive outcomes, and human reviews

See [Module 10 RCA documentation](docs/module10-root-cause-analysis.md) for
the scoring methodology, authentication limitation, migration/rollback steps,
and PostgreSQL integration-test command.
- Freshness boundaries and quality validation
- PostgreSQL result, incident, and evidence persistence

## Current Status

Implemented:

- FastAPI backend
- PostgreSQL/SQLAlchemy models
- Database initialization
- Synthetic retail data generation
- Retail asset and batch ingestion
- Batch, attempt, retry, and shortfall tracking
- API endpoints
- Unit tests
- Record reconciliation and anomaly detection
- Freshness and retail field-quality validation

Not yet implemented:

- Frontend application
- Authentication and authorization middleware
- Incident creation workflows
- Trust-score calculation service
- Governance workflow API
- Lineage API
- Full database integration test environment

## Project Overview PDF

A PDF summary of the current implementation is available at:

- [DATA_PULSE_Project_Overview.pdf](DATA_PULSE_Project_Overview.pdf)