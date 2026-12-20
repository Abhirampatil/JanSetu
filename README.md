# JanSetu

[![API and container checks](https://github.com/Abhirampatil/JanSetu/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/Abhirampatil/JanSetu/actions/workflows/check.yml)

JanSetu helps a constituency office answer two questions. **Which wards have the largest backlog? What happened to a particular grievance?** Select a ward to see its cases, record a field report, then follow the case from intake to resolution.

**[🚀 Live Demo](https://jansetu-atkx.onrender.com/)**

> Access is restricted to authorized users. Demo credentials are provided privately to evaluators.

[Run locally](#quick-start-with-docker) · [Try the demo](#try-the-workflow) · [Architecture](#architecture) · [API](#api-reference) · [Tests](#verification) · [Security](SECURITY.md)

| Light theme | Dark theme |
| --- | --- |
| [![Light dashboard with outreach, grievance totals and ward breakdown](docs/light.png)](docs/light.png) | [![Dark dashboard showing the same eight wards](docs/dark.png)](docs/dark.png) |

The demo uses the Shivajinagar constituency and Siddharth Shirole profile from the project brief. The eight ward records, figures and 184 grievances are synthetic. **Use fictional citizen data only.**

## What you can do

| Task | How it works |
| --- | --- |
| Prioritize field visits | Compare pending cases by ward, open the filtered tracker and search by citizen or ward. |
| Capture a grievance | Save an encrypted draft that survives a refresh within the same session. A retry with the same request key and payload returns the original case. |
| Coordinate updates | Each status change records an event. If another coordinator has already updated the case, the server rejects the stale edit. |
| Review outcomes | Compare outreach, sentiment and resolution rates. Export aggregate CSV reports without citizen contact details. |
| Switch devices or themes | Use the responsive dashboard on mobile or desktop. The browser remembers the light or dark theme locally. |

## Architecture

```mermaid
flowchart TD
    UI["React dashboard and tracker"] -->|Same-origin HTTP| API["FastAPI controllers"]
    API --> Auth["Session, role and CSRF checks"]
    API --> Service["Service layer"]
    Service --> Repo["Repository"]
    Repo --> DB[("SQLite in WAL mode")]
```

| Layer | Technology and entry points |
| --- | --- |
| Interface | React, Context, CSS and esbuild · [Dashboard](frontend/src/Dashboard.jsx) · [Tracker](frontend/src/Tracker.jsx) |
| HTTP and access | Python, FastAPI, Argon2id and JWT · [Routes](backend/main.py) · [Security](backend/security.py) |
| Case handling | [Validation and transactions](backend/service.py) · [SQL queries](backend/repository.py) · [Schema](backend/schema.sql) |
| Delivery | [Docker Compose](compose.yaml) · [GitHub Actions](.github/workflows/check.yml) · [Render Blueprint](render.yaml) |

## Quick start with Docker

From the repository root, install Docker Compose v2. Create the local credentials first. There is no default password or open demo account.

```bash
docker build -t jansetu:local .
docker run --rm -it --user "$(id -u):$(id -g)" -v "$PWD:/work" -w /work jansetu:local python -m backend.configure
docker compose up --build
```

The one-time setup asks for two distinct passphrases of 15–256 characters and writes a private local `.env`. If you already provisioned this file with the Python setup, skip the first two commands. The Linux bind mount above is used only for writing the configuration. The app stores SQLite in the `cases` volume. Use `docker compose down` to stop and retain it.

Visit [localhost on port 8080](http://localhost:8080). Use the exact host and port from `APP_ORIGIN`. The local server accepts HTTP only for loopback origins. The application checks the host, and the cookie belongs to that host. For a public site use a single HTTPS origin and a TLS-terminating reverse proxy.

## Try the workflow

1. Choose **Coordinator** and enter the coordinator password. Select **Bopodi**, then **Pending**. A fresh seed shows 15 pending cases.
2. Open **Add grievance**, enter a fictional name and 0000003456, select a category and sentiment, and add notes. Wait for the encrypted draft confirmation. Refresh, then reopen the form to recover it.
3. Save and choose **Replay request**. Confirm the same ID and only one row in the tracker.
4. Resolve the case. Click the citizen name to check the history and masked number. Filter Reports to Bopodi or download an aggregate CSV.
5. Sign out. Use **Viewer** and its own password. This account can read reports and case history. It cannot view notes, create cases or change statuses.

## Local development

Use Python 3.12 and Node 24 with npm. From the repository root on Linux, run the following commands. Skip the configure step if an existing secure `.env` is in place.

```bash
umask 077
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m backend.configure
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8080 --workers 1 --no-access-log --no-proxy-headers
```

The server seeds eight wards and 184 cases automatically. Running `python -m backend.seed` repeats the seed safely. Rebuild the frontend after editing it. The database defaults to `jansetu.db` in the current directory. An exported `DB_PATH` can select a separate database.

## How requests work

React Context carries session and ward state. Search waits 240 ms, cancels outdated fetches and renders the active result only. FastAPI serves the UI and API on one origin. Controllers in `backend/main.py` enforce HTTP rules. The service layer handles validation and case transactions. The repository binds query parameters and masks phone numbers in the shared SQL projection.

SQLite uses WAL and a unique constraint on the author and request key. A write transaction begins before checking the key. An identical retry returns the existing case. Different content with the same key returns 409. Status updates require the latest row version and save their audit event in the same transaction.

Outreach equals total people reached divided by total voters. Resolution and each sentiment share use all selected cases as the denominator. Percentages round to one decimal place. Timestamps are stored in UTC and displayed in IST.

## API reference

The browser sends JSON with the exact configured `Origin` and `X-JanSetu: 1` for writes. Login accepts `username` and `password`. The coordinator username is `field` and the viewer username is `office`. Keep the returned HttpOnly cookie. Send the session's `csrf` value as `X-CSRF-Token` for authenticated writes. All business endpoints require a session. The interactive documentation and cross-origin API access are disabled.

| Method | Path | Purpose |
|---|---|---|
| GET | /api/health | Public readiness probe |
| POST | /api/login | Verify password and set a session cookie |
| GET | /api/session | Recover active session metadata after reload |
| POST | /api/logout | Send an empty JSON object to revoke the session |
| GET | /api/constituency | Profile, totals and wards |
| GET | /api/analytics?ward=3 | Ward statistics or all wards when omitted |
| GET | /api/grievances?q=asha&ward=3&status=Pending&page=1&size=8 | Search and paginate |
| POST | /api/grievances | Coordinator only. Include an Idempotency-Key of 8–128 letters, digits, underscores or hyphens |
| PATCH | /api/grievances/185/status | Coordinator only. Send the desired status and current version |
| GET | /api/grievances/185/history | Latest event first |

Example intake payload

```json
{"citizen":"Riya Demo","mobile":"0000003456","ward_id":3,"category":"Streetlights","sentiment":"Negative","notes":"Lamp out near the library."}
```

A new intake returns 201. Reads, updates and replays return 200. Other responses include 400 for invalid data, 401 for missing or expired authentication, 403 for disallowed actions, 404 for missing records, 409 for conflicts, 413 for oversized writes, 415 for invalid content types and 429 with Retry-After for throttled requests.

## Verification

From the repository root with your Python environment active, run

```bash
python -m unittest -v backend.test_api
python -m pip install playwright
python -m playwright install chromium
python tests/browser.py
```

The 20 backend tests use temporary databases. The optional browser tests need OpenSSL and a built frontend. They start their own isolated servers with generated passwords and use mobile HTTP and desktop HTTPS, including a disposable self-signed certificate. Set `CHROMIUM` to an installed Chromium executable if needed. GitHub Actions includes Compose startup, API tests inside the image and separate browser tests.

## Hosting and security

Passwords are hashed with Argon2id. Authentication uses HttpOnly cookies, and logout revokes the session on the server. The API masks mobile numbers, but SQLite retains the original values. Protect the database and keep `.env` out of Git.

For Render, run `python -m backend.configure --render` with the local Python environment active. Supply `COORDINATOR_HASH`, `VIEWER_HASH` and `JWT_SECRET` privately when creating the Blueprint. Sessions and rate limits live in process memory. Restarting the app signs users out.

See [SECURITY.md](SECURITY.md) for configuration, rotation, draft privacy, known limits and the migration checklist. The Render Blueprint expects three private values. Use one instance and one worker. Treat the free filesystem as disposable. Keep a walkthrough available if the deployment is asleep or has reset.
