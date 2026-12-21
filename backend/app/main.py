
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from app.database import initialize_database, test_db_connection
from app.routers.ingestion import router as ingestion_router
from app.routers.reconciliation import router as reconciliation_router
from app.routers.quality_validation import router as quality_validation_router
from app.routers.ingestion_logs import router as ingestion_logs_router
from app.routers.root_cause_analysis import router as root_cause_analysis_router
from app.routers.overview import router as overview_router
from app.routers.assets import router as assets_router
from app.routers.lineage import router as lineage_router
from app.routers.monitoring import router as monitoring_router
from app.routers.incidents import router as incidents_router
from app.routers.trust import router as trust_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        initialize_database()
    except Exception:
        logger.error("Database initialization failed; application startup aborted.")
        raise RuntimeError("Database initialization failed.") from None
    yield


app = FastAPI(
    title="Intelligent Data Trust Platform",
    description="Backend API for data ingestion, investigation and governance.",
    version="1.0.0",
    lifespan=lifespan,
)
app.include_router(ingestion_router)
app.include_router(reconciliation_router)
app.include_router(quality_validation_router)
app.include_router(ingestion_logs_router)
app.include_router(root_cause_analysis_router)
app.include_router(overview_router)
app.include_router(assets_router)
app.include_router(lineage_router)
app.include_router(monitoring_router)
app.include_router(incidents_router)
app.include_router(trust_router)


@app.get("/")
def root():
    return {
        "message": "Intelligent Data Trust Platform API is running!"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


@app.get("/db-check")
def database_check():
    try:
        test_db_connection()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection failed",
        ) from None
    return {"database": "connected"}
