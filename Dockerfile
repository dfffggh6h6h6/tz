# Stage 1: build dependencies
FROM python:3.12-slim AS builder

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Stage 2: minimal runtime image
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    DB_PATH="/data/notes.db"

WORKDIR /app

# Створюємо non-root користувача і директорію для SQLite
RUN groupadd --gid 1000 appuser && \
    useradd --uid 1000 --gid 1000 --shell /usr/sbin/nologin --create-home appuser && \
    mkdir -p /data && \
    chown -R appuser:appuser /app /data

COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appuser app ./app

USER appuser
EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]