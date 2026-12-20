
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL or not DATABASE_URL.strip():
    raise ValueError("DATABASE_URL must be set to a non-empty PostgreSQL connection URL.")

engine = create_engine(DATABASE_URL)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


EXPECTED_DATABASE_NAME = "data_trust_db"


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def initialize_database() -> None:
    if engine.url.database != EXPECTED_DATABASE_NAME:
        raise ValueError(
            f"Database initialization is restricted to {EXPECTED_DATABASE_NAME}."
        )

    import app.models

    Base.metadata.create_all(bind=engine, checkfirst=True)


def test_db_connection():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
        return True
