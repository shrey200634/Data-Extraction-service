# 🗂️ Data Extraction Service

A production-ready, asynchronous Django REST API backend for extracting and managing contact/record data from third-party services. Built with clean layered architecture, full job lifecycle management, Swagger UI documentation, and a comprehensive test suite.

---

## 📋 Table of Contents

- [Overview](#overview)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Setup & Installation](#setup--installation)
- [Environment Variables](#environment-variables)
- [Running the Server](#running-the-server)
- [API Documentation](#api-documentation-swagger-ui)
- [API Endpoints Reference](#api-endpoints-reference)
- [Job Lifecycle](#job-lifecycle)
- [Running Tests](#running-tests)
- [Docker Setup](#docker-setup)
- [Architecture](#architecture)

---

## Overview

This service provides a complete asynchronous data extraction pipeline:

1. A client submits an API token via `POST /api/v1/scan/start`
2. The service validates the token and queues a background extraction job
3. The client polls `GET /api/v1/scan/status/<job_id>` until the job completes
4. Results are fetched via `GET /api/v1/scan/result/<job_id>` with pagination
5. Jobs can be cancelled or permanently removed at any time

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Web Framework | Django 4.2 + Django REST Framework |
| Async Tasks | Celery 5 |
| Message Broker | Redis |
| Database | SQLite (dev) / PostgreSQL (production) |
| API Docs | drf-yasg (Swagger UI / ReDoc) |
| Validation | DRF Serializers + custom validators |
| Testing | Django TestCase + DRF APIClient |

---

## Project Structure

```
des/
├── manage.py                        # Django CLI entry point
├── requirements.txt                 # Python dependencies
├── .env.example                     # Environment variable template
├── Dockerfile                       # Container definition
├── docker-compose.yml               # Full stack orchestration
│
├── core/                            # Django project configuration
│   ├── settings.py                  # All Django settings
│   ├── urls.py                      # Root URL routing + Swagger
│   └── celery_app.py                # Celery application instance
│
└── extraction/                      # Main Django application
    ├── models.py                    # ExtractionJob + ExtractedRecord models
    ├── views.py                     # All 8 API endpoint views
    ├── serializers.py               # Request/response schemas
    ├── urls.py                      # App-level URL patterns
    ├── tasks.py                     # Celery async extraction task
    ├── tests.py                     # Full test suite
    │
    ├── migrations/
    │   └── 0001_initial.py          # Initial DB migration
    │
    ├── services/
    │   ├── orchestration.py         # Business logic / job lifecycle
    │   └── external_api.py          # Third-party API client with retries
    │
    └── utils/
        ├── exceptions.py            # Domain exceptions + DRF error handler
        └── validators.py            # Input sanitization helpers
```

---

## Setup & Installation

### Prerequisites

- Python 3.11+
- pip
- Redis *(optional — only needed for real async job execution via Celery)*
- Docker *(optional — for the full production-like stack)*

---

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git
cd YOUR_REPO_NAME
```

---

### 2. Create & Activate a Virtual Environment

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS / Linux
source venv/bin/activate
```

---

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

---

### 4. Configure Environment Variables

```bash
cp .env.example .env
```

> The defaults in `.env.example` work out of the box for local development with SQLite. No changes needed to run locally.

---

### 5. Run Database Migrations

```bash
python manage.py migrate
```

Expected output:
```
Operations to perform:
  Apply all migrations: extraction
Running migrations:
  Applying extraction.0001_initial... OK
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SECRET_KEY` | insecure default | Django secret key — **change in production** |
| `DEBUG` | `True` | Set `False` in production |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated list of allowed hosts |
| `DB_NAME` | `db.sqlite3` | SQLite database filename |
| `DATABASE_URL` | — | Full PostgreSQL URL — overrides SQLite when set |
| `REDIS_URL` | `redis://localhost:6379/1` | Redis URL for caching |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | Celery message broker |
| `CELERY_RESULT_BACKEND` | `redis://localhost:6379/0` | Celery result storage |
| `EXTERNAL_API_BASE_URL` | `https://api.example.com` | Base URL of the third-party service |
| `EXTERNAL_API_TIMEOUT` | `30` | HTTP timeout in seconds |
| `MAX_RETRIES` | `3` | Retry attempts for failed external API calls |
| `BATCH_SIZE` | `100` | Records per page when fetching from external API |
| `PAGE_SIZE` | `20` | Default pagination size |
| `LOG_LEVEL` | `INFO` | Logging level (`DEBUG`, `INFO`, `WARNING`) |
| `EXTERNAL_API_TOKEN` | — | Set to enable real end-to-end extraction tests |

---

## Running the Server

```bash
python manage.py runserver
```

Server starts at: **`http://127.0.0.1:8000`**

### Start Celery worker (optional)

Open a **second terminal**, activate the venv, then:

```bash
celery -A core.celery_app worker --loglevel=info
```

> Without Celery, jobs are created and persisted but the background extraction won't execute. All API endpoints still respond correctly for testing.

---

## API Documentation (Swagger UI)

| URL | Description |
|-----|-------------|
| `http://127.0.0.1:8000/swagger/` | Interactive Swagger UI |
| `http://127.0.0.1:8000/redoc/` | ReDoc documentation |
| `http://127.0.0.1:8000/swagger/?format=openapi` | Raw OpenAPI JSON schema |

---

## API Endpoints Reference

All endpoints are prefixed with `/api/v1/`

---

### `POST /api/v1/scan/start` — Start Extraction Job

Validates the API token and enqueues a new async extraction job.

**Request body:**
```json
{
  "api_token": "your-external-service-api-token"
}
```

**Response `202 Accepted`:**
```json
{
  "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "status": "pending",
  "token_hint": "ken1",
  "record_count": 0,
  "progress": 0,
  "created_at": "2026-03-02T12:00:00Z",
  "started_at": null,
  "completed_at": null,
  "duration_seconds": null,
  "error_message": ""
}
```

| Code | Reason |
|------|--------|
| `400` | Missing or invalid `api_token` |
| `401` | Token rejected by external service |

---

### `GET /api/v1/scan/status/<job_id>` — Get Job Status

Poll this endpoint to track job progress until `status` is `completed` or `failed`.

**Response `200 OK`:**
```json
{
  "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "status": "running",
  "token_hint": "ken1",
  "record_count": 45,
  "progress": 60,
  "created_at": "2026-03-02T12:00:00Z",
  "started_at": "2026-03-02T12:00:05Z",
  "completed_at": null,
  "duration_seconds": null,
  "error_message": ""
}
```

**Status values:** `pending` → `running` → `completed` | `failed` | `cancelled`

| Code | Reason |
|------|--------|
| `400` | Invalid UUID format for `job_id` |
| `404` | Job not found |

---

### `GET /api/v1/scan/result/<job_id>` — Get Extracted Records

Returns paginated records for a **completed** job only.

**Query parameters:**

| Param | Type | Default | Max |
|-------|------|---------|-----|
| `page` | integer | `1` | — |
| `page_size` | integer | `20` | `100` |

**Response `200 OK`:**
```json
{
  "job_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "total": 150,
  "page": 1,
  "page_size": 20,
  "has_next": true,
  "records": [
    {
      "id": "a1b2c3d4-...",
      "id_from_service": "hs-contact-001",
      "email": "jane.doe@example.com",
      "first_name": "Jane",
      "last_name": "Doe",
      "created_at": "2026-03-02T12:01:30Z"
    }
  ]
}
```

| Code | Reason |
|------|--------|
| `400` | Invalid UUID or pagination params |
| `404` | Job not found |
| `409` | Job is not `completed` yet |

---

### `POST /api/v1/scan/cancel/<job_id>` — Cancel Job

Cancels a `pending` or `running` job. Cannot cancel a job that is already in a terminal state.

**Response `200 OK`:** Returns the updated job object with `"status": "cancelled"`

| Code | Reason |
|------|--------|
| `404` | Job not found |
| `409` | Job is already `completed`, `failed`, or `cancelled` |

---

### `DELETE /api/v1/scan/remove/<job_id>` — Remove Job

Permanently deletes the job and **all** its extracted records. Irreversible.

**Response `204 No Content`**

| Code | Reason |
|------|--------|
| `404` | Job not found |

---

### `GET /api/v1/jobs/jobs` — List All Jobs

Paginated, filterable list of all extraction jobs.

**Query parameters:**

| Param | Type | Description |
|-------|------|-------------|
| `status` | string | Filter: `pending`, `running`, `completed`, `failed`, `cancelled` |
| `page` | integer | Page number (default: 1) |
| `page_size` | integer | Results per page (default: 20, max: 100) |

**Response `200 OK`:**
```json
{
  "total": 42,
  "page": 1,
  "page_size": 20,
  "has_next": true,
  "jobs": [ ... ]
}
```

---

### `GET /api/v1/jobs/statistics` — Job Statistics

Aggregate metrics across all extraction jobs.

**Response `200 OK`:**
```json
{
  "total": 42,
  "pending": 2,
  "running": 1,
  "completed": 35,
  "failed": 3,
  "cancelled": 1,
  "total_records": 18500,
  "avg_duration_seconds": 47.3
}
```

---

### `GET /api/v1/health` — Health Check

Checks that the service and database are operational.

**Response `200 OK`:**
```json
{
  "status": "ok",
  "database": "ok",
  "timestamp": "2026-03-02T12:00:00Z"
}
```

Returns `503 Service Unavailable` if the database is unreachable.

---

## Job Lifecycle

```
           ┌─────────┐
  start ──▶│ PENDING │
           └────┬────┘
                │  Celery worker picks up task
           ┌────▼────┐
           │ RUNNING │◀── progress 0–95%
           └────┬────┘
       ┌────────┼──────────┐
  ┌────▼────┐  ┌▼──────┐  ┌▼──────────┐
  │COMPLETED│  │FAILED │  │ CANCELLED │
  └─────────┘  └───────┘  └───────────┘
```

- **Results** are only accessible when status is `completed`
- Only `pending` and `running` jobs can be cancelled
- Any job can be permanently removed regardless of status

---

## Running Tests

```bash
# Full test suite
python manage.py test extraction.tests

# With verbose output
python manage.py test extraction.tests -v 2
```

### Test categories

| Category | What it tests |
|----------|--------------|
| **Seeded Data Tests** | All endpoints using pre-populated DB records. Fast, no external calls. Covers status, results, pagination, cancel, remove, list, statistics, health. |
| **Edge Case Tests** | Invalid UUIDs, SQL injection strings, malformed JSON body, wrong state transitions (e.g. cancelling a completed job), pagination boundary values. |
| **Real Extraction Tests** | Full end-to-end pipeline against the actual external service. Auto-skipped unless `EXTERNAL_API_TOKEN` env var is set. |

**Run real extraction tests:**
```bash
# Windows
set EXTERNAL_API_TOKEN=your-real-token
python manage.py test extraction.tests.RealExtractionTests

# macOS / Linux
EXTERNAL_API_TOKEN=your-real-token python manage.py test extraction.tests.RealExtractionTests
```

---

## Docker Setup

Run Django + Celery + PostgreSQL + Redis with one command:

```bash
cp .env.example .env
docker compose up --build
```

| Service | URL |
|---------|-----|
| Django API | `http://localhost:8000` |
| Swagger UI | `http://localhost:8000/swagger/` |
| PostgreSQL | `localhost:5432` |
| Redis | `localhost:6379` |

Stop all services:
```bash
docker compose down
```

---

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                      API Layer                           │
│          Views · Serializers · URL Routes                │
│                 extraction/views.py                      │
├──────────────────────────────────────────────────────────┤
│                    Service Layer                         │
│  OrchestrationService · ExternalApiService · Celery      │
│               extraction/services/                       │
├──────────────────────────────────────────────────────────┤
│                     Data Layer                           │
│          ExtractionJob · ExtractedRecord                 │
│                extraction/models.py                      │
├──────────────────────────────────────────────────────────┤
│                  External Services                       │
│          Third-party API · Redis · SQLite/PostgreSQL     │
└──────────────────────────────────────────────────────────┘
```

### Key design decisions

- **Layered architecture** — strict separation of API, service, and data concerns
- **Deferred imports** — model imports inside method bodies to prevent `AppRegistryNotReady` on startup
- **Configuration-driven** — all behaviour via environment variables, zero hardcoded values
- **Atomic cleanup** — `DELETE /scan/remove` cascades to all related records in a single transaction
- **Input validation** — UUID format validated before any DB query; injection-pattern detection on all string inputs
- **Retry with back-off** — external API calls retry up to `MAX_RETRIES` times with exponential back-off
- **Rate limit aware** — respects `Retry-After` response headers from the external service
