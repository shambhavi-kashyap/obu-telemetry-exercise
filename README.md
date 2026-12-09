# OBU Telemetry Platform (JT/T 808)

Ingestion, deduplication, storage, and visualization slice for city bus On-Board Unit (OBU) telemetry using the **JT/T 808** protocol over TCP.

## Prerequisites
- **Docker** and **Docker Compose** (no local Python or PostgreSQL installation required).

## Quickstart (3 Commands)

1. **Set up** (build containers and initialize PostgreSQL schema):
       docker compose up -d --build db && docker compose build app

2. **Ingest** telemetry logs into PostgreSQL (idempotent — safe to run multiple times or across overlapping captures):
       docker compose run --rm app python -m src.ingest --data-dir data --db-url postgresql://obu:obu_password@db:5432/telemetry

3. **Serve** the web dashboard on http://localhost:8000:
       docker compose up -d app

## Running Tests
    docker compose run --rm app pytest -v
