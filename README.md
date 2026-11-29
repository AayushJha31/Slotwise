# SlotWise

![CI](https://github.com/AayushJha31/slotwise/actions/workflows/ci.yml/badge.svg)

Appointment booking and queue management for clinics, built with Django REST Framework.
It prevents double bookings under concurrent load, sends reminders automatically, and gives
front-desk staff a live queue.

**Live demo:** [REPLACE: https://your-domain/api/docs/]
**Demo logins:** `demo_patient`, `demo_doctor`, `demo_reception` (password: [REPLACE])

## Command cheat sheet

| I want to | Command |
|---|---|
| Run everything in Docker | `docker compose up -d --build` |
| Run in dev mode (API, worker and Beat in their own windows) | `.\dev.ps1 up` |
| Stop dev mode | `.\dev.ps1 down` |
| Run the tests | `.\dev.ps1 test` |
| Run the full quality gate | `.\dev.ps1 check` |
| Open a Django shell | `.\dev.ps1 shell` |
| Watch background jobs in Docker | `docker compose logs -f worker beat` |
| Fire the concurrency load test | `python manage.py loadtest_race --contenders 50` |
| Open the API docs | http://localhost:8000/api/docs/ |

First time on a new machine? See [Setup](#setup).

## Contents

- [The problem](#the-problem)
- [What it does](#what-it-does)
- [Architecture](#architecture)
- [How double booking is prevented](#how-double-booking-is-prevented)
- [Design decisions](#design-decisions)
- [Setup](#setup)
- [Running it](#running-it)
- [API overview](#api-overview)
- [Tests and quality](#tests-and-quality)
- [Deployment](#deployment)
- [Stack](#stack)
- [Known limitations and future work](#known-limitations-and-future-work)

## The problem

Small clinics often manage appointments by phone and paper. That leads to double bookings,
long and unpredictable waits, patients forgetting appointments, and no visibility for the owner.

[REPLACE: one or two sentences about the real person or clinic you spoke to and what they told you.]

## What it does

- Patients view live availability and book, cancel or reschedule
- A slot can never be booked twice, even with simultaneous requests
- Email confirmations, 24-hour and 2-hour reminders, and cancellation notices, sent by background jobs
- Doctors and receptionists record completed and no-show outcomes
- Receptionists mark arrivals, and a per-doctor queue is ordered by arrival time
- Appointments nobody closed out are flagged for review automatically
- Role-based access (patient, doctor, receptionist) with JWT authentication

## Architecture

```mermaid
flowchart LR
    Client --> Caddy[Caddy: HTTPS]
    Caddy --> API[Gunicorn + Django REST Framework]
    API --> PG[(PostgreSQL)]
    API --> Redis[(Redis)]
    Redis --> Worker[Celery worker]
    Beat[Celery Beat] --> Redis
    Worker --> PG
    Worker --> SMTP[Email provider]
```

Business logic lives in a service layer (`scheduling/services/`), separate from the views, so it
can be tested without HTTP and reused by background jobs.

## How double booking is prevented

Three layers, each covering a failure of the one before it:

1. **Application level.** Booking runs inside a transaction that locks the doctor's row with
   `select_for_update()` and re-checks availability inside the lock.
2. **Database level.** A partial unique constraint on `(doctor, start_time)` where the status is
   `booked` rejects a duplicate even if the application code has a bug.
3. **API level.** An `IntegrityError` is translated into a clean `409 Conflict` response.

This is verified by tests that fire parallel requests, both directly at the service and through the
full HTTP stack, and by a load test against the Dockerised server:

| Scenario | Result |
|---|---|
| 50 concurrent requests for 1 slot | [REPLACE: 1 x 201, 49 x 409, 1 booking in the database] |
| 32 concurrent requests for 32 different slots | [REPLACE: 32 x 201] |
| Latency (p50 / p95) | [REPLACE: x ms / y ms on your machine, Gunicorn in Docker] |

## Design decisions

- **Slots are generated on demand** from weekly working hours instead of being stored, so a
  schedule change takes effect immediately and there are no thousands of empty rows.
- **Reminders use a periodic sweep**, not one scheduled task per appointment, so rescheduling or
  cancelling can never leave orphaned tasks.
- **Notifications are idempotent.** A unique constraint on `(appointment, kind, channel)` turns
  Celery's at-least-once delivery into effectively-once sending.
- **Tasks are queued with `transaction.on_commit`**, so a rolled-back booking never sends a
  confirmation.
- **Other people's appointments return 404, not 403**, so appointment IDs cannot be probed.
- **Nobody can self-register as a doctor.** `role` is not a writable field, and a test proves it.
- **Login and registration are rate limited**, with counters in Redis so they are shared between
  Gunicorn workers.

## Setup

You need Python 3.14, Docker, and Git.

```powershell
git clone https://github.com/YOUR-USERNAME/slotwise.git
cd slotwise

python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

copy .env.example .env      # then edit .env and fill in the values
```

Generate a secret key for `.env`:

```powershell
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

On Linux or macOS, activate with `source venv/bin/activate` and copy with `cp`.

## Running it

### Option 1: everything in Docker

```powershell
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_demo --password "your-demo-password"
```

This starts five services: the API, a Celery worker, Celery Beat, PostgreSQL and Redis.
Run exactly one Beat process. Two would queue every periodic job twice.

### Option 2: dev mode with auto-reload

Postgres and Redis run in Docker. The API, worker and Beat each open in their own window.

```powershell
.\dev.ps1 up
python manage.py migrate        # first time only
.\dev.ps1 down                  # when you are finished
```

If PowerShell blocks the script, allow it for the current session only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
```

Don't run Option 1 and Option 2 at the same time. Both would start a worker and a Beat.
`.\dev.ps1 up` stops the Docker versions for you.

### Emails in development

Without SMTP settings, emails are printed to the worker's output instead of being sent. To send
real mail, set `SMTP_HOST`, `SMTP_USER` and `SMTP_PASSWORD` in `.env`.

## API overview

Interactive docs: `/api/docs/` (Swagger). Log in through `/api/auth/login/`, click **Authorize**,
and paste the access token.

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| POST | `/api/auth/register/` | Register (always creates a patient) | Public |
| POST | `/api/auth/login/` | Get access and refresh tokens | Public |
| POST | `/api/auth/refresh/` | Refresh the access token | Public |
| POST | `/api/auth/logout/` | Invalidate a refresh token | Authenticated |
| GET | `/api/auth/me/` | Current user | Authenticated |
| GET | `/api/doctors/` | List doctors (`?specialization=`) | Authenticated |
| GET | `/api/doctors/{id}/slots/?date=YYYY-MM-DD` | Available slots | Authenticated |
| GET, POST | `/api/appointments/` | List own appointments, book | Role-scoped |
| POST | `/api/appointments/{id}/cancel/` | Cancel | Owner, receptionist |
| POST | `/api/appointments/{id}/reschedule/` | Atomic cancel and rebook | Owner, receptionist |
| POST | `/api/appointments/{id}/complete/` | Mark completed | Doctor, receptionist |
| POST | `/api/appointments/{id}/no-show/` | Mark no-show | Doctor, receptionist |
| POST | `/api/appointments/{id}/arrive/` | Mark patient arrived | Receptionist |
| GET | `/api/schedule/today/` | Today's schedule and queue | Doctor, receptionist |
| GET | `/health/` | Health check | Public |

Errors use a consistent shape, `{"detail": "...", "code": "slot_unavailable"}`, with status codes
400 (invalid), 404 (not found or not yours), and 409 (conflict).

## Tests and quality

```powershell
.\dev.ps1 test      # pytest with coverage
.\dev.ps1 check     # ruff, django check, migration check, tests
```

- [REPLACE: N] tests, [REPLACE: XX]% branch coverage, with an 80% minimum enforced
- Service-level tests for business rules, API-level tests for permissions and status codes
- Concurrency tests at both levels, using real threads against PostgreSQL
- Tests need PostgreSQL but not Redis, because Celery runs tasks inline during tests

GitHub Actions runs lint, migration checks, OpenAPI schema validation, tests with coverage, and a
Docker build on every push and pull request.

## Deployment

The whole stack runs on a single small Linux VM with Docker Compose, with Caddy in front for
automatic HTTPS.

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Production needs these in `.env`: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_SECURE=1`,
`DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `NUM_PROXIES=1`, `DOMAIN` and
`POSTGRES_PASSWORD`. See `.env.example`. Back up the database with `pg_dump`.

## Stack

Python, Django 6.1, Django REST Framework, PostgreSQL, Celery, Redis, SimpleJWT, drf-spectacular,
Gunicorn, WhiteNoise, Docker, GitHub Actions, Caddy.

## Known limitations and future work

- Email only. SMS and WhatsApp would be new notification channels.
- The queue is a polled endpoint. Websockets would push live updates.
- Single clinic. Multi-tenant support is the natural next step.
- One lock per doctor is right at clinic scale. Much higher scale would need slot-level locking.
- No password reset or email verification yet.
