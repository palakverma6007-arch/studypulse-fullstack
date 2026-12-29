# StudyPulse — full-stack starter
Python standard-library HTTP server, SQLite, HTML/CSS/JS. Run `python server.py` and visit http://127.0.0.1:8000. Run `python -m unittest -v` for tests. No credentials needed.

Frontend submits JSON to POST /api/tasks; GET retrieves records; PATCH toggles completion; DELETE removes a task. SQL uses bound parameters. Data stays local. This is not a deployed multi-user app or production system.

## Your authentic extension work
1. Add priority and a filter for overdue tasks. Introduce a migration safely.
2. Add search by subject and due date.
3. Create weekly completion chart and CSV export.
4. Add validation for invalid dates and useful error states.
5. Write regression tests for each feature; demo and explain your changes.

Commit only real completed changes. Maintain a contribution log. This is an AI-assisted starting point; do not claim independent authorship of starter code.
