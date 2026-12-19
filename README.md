# JanSetu · Shivajinagar, Pune

A constituency operations dashboard for the Siddharth Shirole assessment. Find the ward with the largest backlog, log a field report and verify how its resolution changes the numbers.

**Demonstration only.** The leader and constituency are supplied in the brief. Ward groupings, statistics, contacts, issues and sentiment are fictional. This is an independent assessment project. Use dummy entries only.

## Run with Docker

From the repository root with Docker Compose v2 installed, run

```sh
docker compose up --build
```

Open [the dashboard](http://localhost:8080) or [Swagger UI](http://localhost:8080/docs). The first start seeds eight wards and 184 cases. A named volume keeps changes across restarts. Use `docker compose down` to stop. Set `HOST_PORT=8090` before the command if 8080 is occupied.

## Try the workflow

1. Open **Bopodi** on Overview and filter by **Pending**. A fresh seed has 15 pending cases there.
2. Add a grievance with a fictional name and 0000000000. Reload halfway through and reopen the form to see draft recovery.
3. Save, then **Replay request**. The same case ID appears twice. Search the tracker to verify one record.
4. Resolve it and click the name for the timestamped history. Reports now shows 123 resolved out of 185. Filter to Bopodi or export an aggregate CSV.
5. Sign out at top right and choose **Viewer demo**. Read access remains. The API rejects writes with 403.

## Local development without Docker

Use Python 3.12 and Node 24 with npm. From the repository root on Linux run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
python -m backend.seed
python -m uvicorn backend.main:app --port 8080
```

Rebuild after frontend edits. Startup also runs the seed automatically. Repeating it preserves existing rows and changes. Set DB_PATH to a fresh file to start a separate demo. Local Python reads exported environment variables. Compose reads an optional root .env based on .env.example.

## Verification

```sh
python -m unittest -v backend.test_api
# Optional browser tests against a running disposable demo. These create two cases.
python -m pip install playwright
python -m playwright install chromium
python tests/browser.py
```

The API tests use disposable SQLite databases. They cover simultaneous retries, key conflicts, strict validation, stale updates, JWT access, private sign-in, filtering, analytics and repeatable seeding. Browser tests exercise phone and desktop widths. Set CHROMIUM to a system Chromium path or BASE_URL to a different test instance. GitHub Actions builds the Docker image and runs the API suite and HTTP smoke checks.

## Design

- React uses Context for session, ward scope and invalidation. Search debounces input for 240 ms, aborts stale requests and only renders data for the active query.
- FastAPI serves the compiled frontend and API on one origin. Controllers in backend/main.py handle HTTP, service.py applies validation, authorization helpers and business rules, and repository.py binds SQL parameters. See schema.sql for foreign keys and indexes.
- SQLite WAL keeps the assessment easy to reproduce on one host. BEGIN IMMEDIATE serializes the lookup and insert. UNIQUE(author, request_key) provides a second safeguard. The server fingerprints validated fields, returns the existing case on retry and rejects different content under the same key. A changed draft after an attempted submission gets a new key.
- Status updates compare the version sent by the UI and record an event in the same transaction. A stale version gets 409. A repeated current status creates no extra event.
- Outreach is total reached divided by total voters in the selection. Resolution and each sentiment share use all selected grievances as denominator. Issues rank by case count across both statuses. Percentages round independently. Times are stored in UTC and shown in IST.

## API quick reference

POST /api/login with JSON `{"username":"field"}` for coordinator or `{"username":"office"}` for viewer in demo mode. Copy the token into Swagger's Authorize dialog. All routes below require a Bearer token.

| Method | Path | Use |
|---|---|---|
| GET | /api/constituency | Profile, totals and wards |
| GET | /api/analytics?ward=3 | All wards if ward omitted |
| GET | /api/grievances?q=asha&ward=3&status=Pending&page=1&size=8 | Search and paginate |
| POST | /api/grievances | Coordinator, Idempotency-Key header of 8–128 letters, digits, underscores or hyphens |
| PATCH | /api/grievances/185/status | Coordinator, e.g. `{"status":"Resolved","version":1}` |
| GET | /api/grievances/185/history | Latest event first |

Example creation body

```json
{"citizen":"Riya Demo","mobile":"0000000000","ward_id":3,"category":"Streetlights","sentiment":"Negative","notes":"Lamp out near library entrance."}
```

Responses include 201 for new cases, 200 for reads, updates and replays, 400 for malformed input, 401 for authentication failure, 403 for a forbidden action, 404 for missing records and 409 for conflicts.

## Deployment and limits

Use the included render.yaml or connect the repo as a Docker web service on [Render](https://render.com/docs/docker) with health path /api/health. Use a single instance. On [free ephemeral storage](https://render.com/docs/free), changes can disappear after restarts, spin-downs and redeploys. A fresh database seeds automatically.

Demo mode deliberately lets any visitor assume either test role. Anyone with access can see entered details and edit shared cases. To require authentication set DEMO_MODE=false, supply distinct COORDINATOR_PASSWORD and VIEWER_PASSWORD values of at least 12 characters and set JWT_SECRET with `openssl rand -hex 32`. A blank signing key generates a random key per process. JWTs expire after one hour. CORS allows no extra origins by default.

This prototype uses shared role accounts. Drafts remain in localStorage on the device until discarded or successfully submitted, including after sign-out. Before any real deployment use individual accounts, access logging, protected draft storage, rate limits, retention controls and backed-up persistent storage. For multiple writers across machines migrate to PostgreSQL with transactional uniqueness and conditional version updates.
