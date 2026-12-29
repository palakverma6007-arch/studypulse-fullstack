# API contract & data model

Base URL: http://127.0.0.1:8000. Requests with a body use `Content-Type: application/json`. Local access only. Errors have `{"error":"..."}` and statuses such as 400 (invalid), 403 (origin/Host), 404 (missing), 413 (body too large), 415 (wrong content type), or 503 (DB unavailable).

| Method | Path | Description |
|---|---|---|
| GET | /api/health | Service and storage status |
| GET | /api/tasks | Task records |
| POST | /api/tasks | Create, returns ID (201) |
| PATCH | /api/tasks/{id} | Edit or change completion |
| DELETE | /api/tasks/{id} | Remove task |
| GET | /api/sessions | Study records, with optional linked task title |
| POST | /api/sessions | Record study, returns ID (201) |
| DELETE | /api/sessions/{id} | Remove session |
| GET | /api/dashboard?days=7 | Analytics for 7/14/30 days |
| PATCH | /api/settings | Update rolling seven-day study target |
| GET | /api/export?kind=tasks | CSV download (or kind=sessions) |
| GET | /api/backup | Versioned JSON backup |
| POST | /api/restore | Validate then atomically replace workspace |

```bash
curl -X POST http://127.0.0.1:8000/api/tasks \
  -H 'Content-Type: application/json' \
  -d '{"title":"Review probability","subject":"Math","priority":"High","estimate":45}'

curl -X PATCH http://127.0.0.1:8000/api/tasks/1 \
  -H 'Content-Type: application/json' -d '{"done":true}'

curl -X PATCH http://127.0.0.1:8000/api/settings \
  -H 'Content-Type: application/json' -d '{"weekly_goal_minutes":420}'
```

Sessions accept `{"task_id":1,"day":"2026-12-29","minutes":45,"notes":"Practice examples"}` with the real activity date, or `task_id:null` with a subject. The linked task's subject is copied into the historical record. Deleting the task sets the link to NULL; the time record remains.

Task titles: 1–120 characters; subject 1–60; notes up to 1000; ISO dates; fixed priority; strict Boolean completion; estimates and sessions 1–720 whole minutes. Weekly goal 15–5040 minutes. Unknown fields are rejected. Ordinary JSON requests are limited to 16 KiB; backup restores to 8 MiB and bounded record counts. Restore requires `{"confirm":"replace","backup":{...}}` and validates all IDs and links before replacing rows in a transaction.

The database tables are task (id,title,subject,due,done,priority,estimate,notes), study_session (id,task_id,subject,day,minutes,notes), and workspace_settings (key,value). Migrations preserve older task records. Study charts zero-fill days inside the selected period; subject totals use the selected range. Weekly target is always the last seven calendar days. Streak counts consecutive days ending today if active, otherwise yesterday, bounded by selected chart range. Upcoming deadlines exclude completed and overdue records.
