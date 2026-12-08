# SABEI STUDIO v1.2 — Lightweight Production Container (Render Free Tier / USD 0.00)
# Server-side video processing & FFmpeg intentionally removed for low memory and small image size.
# Includes Myanmar Unicode font (fonts-padauk) for Burmese PDF exports and libpq5 for PostgreSQL.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-sil-padauk \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8080
CMD ["sh", "-c", "python app.py serve --host 0.0.0.0 --port ${PORT:-8080}"]
