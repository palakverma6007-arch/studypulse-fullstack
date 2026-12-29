# StudyPulse

**Plan your tasks, track focus time, and understand where your study effort goes.**

StudyPulse is a responsive full-stack study workspace: browser frontend, Python JSON API and SQLite. It runs on your computer without accounts, external APIs, paid services or runtime dependencies.

![StudyPulse dashboard with fictional sample records](docs/dashboard.png)

## Features

- **Dashboard:** completion, overdue and upcoming tasks, estimated workload, 7/14/30-day study activity, subject breakdown and activity streak.
- **Task planner:** create, update, complete, reopen or remove tasks; search, filter and sort by priority, due date or subject. Estimate time and save notes.
- **Weekly schedule:** navigate weeks, add tasks on a given date, inspect daily workload and schedule an undated backlog.
- **Study journal:** record minutes linked to a task or subject; deleting a task retains its historical study sessions.
- **Focus tools:** stopwatch survives refresh; explicit session logging and adjustable rolling seven-day study goal.
- **Data ownership:** CSV exports and versioned JSON backup. Restore validates records and links, requires explicit confirmation and atomically replaces the workspace.

![Weekly schedule board with fictional tasks](docs/planner.png)

## Run

Python **3.10+**; standard-library runtime.

```bash
python server.py
```

Open http://127.0.0.1:8000. The database file (`tasks.db`) is created if missing. For a disposable workspace with completely fictional sample records:

```bash
python server.py --db demo.db --seed-demo
```

Seed refuses to overwrite a nonempty database; use a fresh filename for another demo. If port 8000 is unavailable, use `--port 8010`.

## Architecture

```mermaid
flowchart LR
  UI[HTML / CSS / JS browser] -->|fetch JSON| HTTP[Python HTTP API]
  HTTP -->|Validation and parameterized SQL| DB[(SQLite)]
  DB -->|Durable tasks and sessions| HTTP
  HTTP -->|JSON / CSV / Backup| UI
  UI -->|Timer persistence| LS[Browser local storage]
```

- **Frontend:** semantic HTML, responsive CSS Grid/Flexbox, safe DOM rendering and SVG charts. No framework or CDN.
- **Backend:** Python threaded local HTTP server, endpoint dispatch, strict validation, bounded JSON requests, and standard status codes.
- **Database:** SQLite with foreign-key integrity, additive schema migrations, transactional restore and persistent weekly goal.
- **Quality:** storage tests, live HTTP integration tests, and an optional Playwright desktop/mobile smoke test.

See [API documentation](docs/API.md) for request examples and analytics definitions.

## Test

```bash
python -m unittest -v
node --check static/app.js  # optional syntax check
```

Optional browser tests:

```bash
python -m pip install playwright
python -m playwright install chromium
python browser_smoke.py
```

Set `BROWSER_BIN` to use an existing Chromium executable. Tests use real temporary SQLite databases and an actual loopback HTTP server without touching your workspace. The browser exercises normal user flows and responsiveness; it is not a comprehensive accessibility, security or multi-browser audit.

<details>
<summary>Mobile layout</summary>

<img src="docs/mobile.png" width="360" alt="Responsive StudyPulse dashboard">

</details>

## Demo walkthrough

1. Start with sample data, then compare 7-day and 14-day study activity.
2. Create a task with an estimate, and move its deadline in the week board.
3. Complete it and log a linked study session. Reload to verify persistence and dashboard updates.
4. Set a study target, export tasks and take a JSON backup.
5. Restore a backup only in a disposable demo database.

## Scope and security

This is a local single-user educational project, not a cloud multi-user service. The server binds to loopback and rejects non-local Host headers and off-origin writes. Input is validated server-side, SQL values are bound parameters, browser text is rendered safely, assets use a restrictive Content Security Policy, CSV formula-like cells are neutralized, and restore is atomic. Database and backups are not encrypted. Production use would require HTTPS, authentication, authorization, monitoring, pagination and independent security review.

## Acknowledgement

Created with AI assistance; the Git history records AI-assisted changes. Review and demonstrate the application and disclose assistance accurately in accordance with course requirements. Screenshots show actual rendering from explicitly fictional demo data, not student records.
