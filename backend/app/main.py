
from fastapi import FastAPI, HTTPException, status
from app.database import test_db_connection
app = FastAPI(
    title="Intelligent Data Trust Platform",
    description="Backend API for data ingestion, investigation and governance.",
    version="1.0.0"
)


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
