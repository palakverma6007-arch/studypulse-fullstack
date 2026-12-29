# StudyPulse — student task and study analytics prototype
AI-assisted educational project, not student-authored work unless actual student contributions are separately recorded. Obtain mentor approval before using for assessment.

## Features
Responsive browser frontend and SQLite-backed Python API for creating, completing and deleting tasks, priority ordering, subject/search filters, overdue filtering, progress tracking and CSV export. All data stays local. No login or actual student data is needed. Not a production multi-user system.

## Run
`python server.py`, then open http://127.0.0.1:8000. Python standard library only. Run `python -m unittest -v`. Use a separate sample database for demonstration.

## Architecture
Browser form -> fetch JSON -> Python HTTP handlers -> parameterized SQLite operations -> returned JSON -> DOM render. GET, POST, PATCH and DELETE cover task functionality; GET /api/export exports the current records.
## Demo
Add sample tasks, mark a task done, filter pending, demonstrate priority order and export CSV. Explain why SQLite is enough for a local prototype, how bound parameters protect the query, why server validation is necessary, and why authentication is not present.
## Scope and attribution
Implementation and tests were generated with AI assistance. The account holder should review the code, verify the actual demo and disclose assistance accurately. No claim is made about any internship, publication or incubation submission.
