import os
import time
from flask import Flask, jsonify
import psycopg
from psycopg.rows import dict_row

app = Flask(__name__)

APP_VERSION = "1.1"

DB_HOST = os.getenv("DB_HOST", "postgres")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.environ["POSTGRES_DB"]
DB_USER = os.environ["POSTGRES_USER"]
DB_PASSWORD = os.environ["POSTGRES_PASSWORD"]


def connect():
    return psycopg.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        connect_timeout=3,
        row_factory=dict_row
    )


def initialize_database():
    for attempt in range(30):
        try:
            with connect() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS visits (
                        id BIGSERIAL PRIMARY KEY,
                        visited_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                """)
            print("Database schema is ready")
            return
        except Exception as exc:
            print(
                f"Database not ready "
                f"(attempt {attempt + 1}/30): {exc}"
            )
            time.sleep(2)

    raise RuntimeError("Could not connect to PostgreSQL after retries")


@app.get("/healthz")
def health():
    return {
        "status": "ok",
        "version": APP_VERSION
    }


@app.get("/version")
def version():
    return {
        "application": "three-tier-backend",
        "version": APP_VERSION
    }


@app.get("/")
def index():
    with connect() as conn:
        row = conn.execute(
            "INSERT INTO visits DEFAULT VALUES RETURNING id"
        ).fetchone()

        count = conn.execute(
            "SELECT COUNT(*) AS total FROM visits"
        ).fetchone()

    return jsonify({
        "greeting": os.getenv(
            "GREETING",
            "Hello from Kubernetes"
        ),
        "environment": os.getenv(
            "APP_ENV",
            "development"
        ),
        "visits": count["total"],
        "latest_visit_id": row["id"],
        "app_version": APP_VERSION
    })


if __name__ == "__main__":
    initialize_database()
    print(f"Starting backend version {APP_VERSION}")
    app.run(host="0.0.0.0", port=5000)
