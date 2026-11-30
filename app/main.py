import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

DB_PATH = os.getenv("DB_PATH", "/data/notes.db")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
APP_SECRET_KEY = os.getenv("APP_SECRET_KEY", "dev-secret")

logging.basicConfig(level=LOG_LEVEL)
logger = logging.getLogger("notes-api")

# Метрики Prometheus
HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total number of HTTP requests",
    ["method", "endpoint", "status"],
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint"],
)


def get_db_connection() -> sqlite3.Connection:
    db_path = os.getenv("DB_PATH", DB_PATH)
    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    db_path = os.getenv("DB_PATH", DB_PATH)
    parent_dir = os.path.dirname(db_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    with get_db_connection() as conn:
        # WAL-режим дозволяє безпечніше працювати з одним файлом із кількох реплік
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    logger.info("Database initialized at %s", os.getenv("DB_PATH", DB_PATH))
    yield


app = FastAPI(title="Notes API", lifespan=lifespan)


class NoteCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1)


@app.middleware("http")
async def prometheus_middleware(request: Request, call_next):
    # Не рахуємо самі запити Prometheus до /metrics, щоб не спотворювати RPS
    if request.url.path == "/metrics":
        return await call_next(request)

    start_time = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        duration = time.perf_counter() - start_time
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            endpoint=request.url.path,
            status=str(status_code),
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method,
            endpoint=request.url.path,
        ).observe(duration)


@app.get("/healthz")
def healthz():
    try:
        with get_db_connection() as conn:
            conn.execute("SELECT 1;")
        return {"status": "ok"}
    except sqlite3.Error as exc:
        logger.error("Healthcheck failed: %s", exc)
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@app.get("/metrics")
def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/notes")
def list_notes():
    with get_db_connection() as conn:
        rows = conn.execute(
            "SELECT id, title, content, created_at FROM notes ORDER BY id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate):
    with get_db_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO notes (title, content) VALUES (?, ?)",
            (note.title, note.content),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, title, content, created_at FROM notes WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


@app.get("/simulate-error")
def simulate_error():
    """Ендпоінт для демонстрації 5xx помилок на графіку Grafana."""
    raise HTTPException(status_code=500, detail="Simulated internal server error")