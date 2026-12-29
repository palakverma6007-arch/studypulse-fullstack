"""StudyPulse's local, dependency-free HTTP API and SQLite persistence."""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).resolve().parent
DB = os.environ.get("STUDYPULSE_DB", str(BASE / "tasks.db"))
PRIORITIES = {"High", "Normal", "Low"}
SCHEMA_LOCK = threading.Lock()
TASK_FIELDS = {"title", "subject", "due", "priority", "estimate", "notes", "done"}
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
MAX_BODY = 16_384


class APIError(ValueError):
    """An expected user-facing API error."""
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@contextmanager
def connect():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA foreign_keys=ON")
        with SCHEMA_LOCK:
            c.execute("""
                CREATE TABLE IF NOT EXISTS task (
                    id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    due TEXT NOT NULL DEFAULT '',
                    done INTEGER NOT NULL DEFAULT 0,
                    priority TEXT NOT NULL DEFAULT 'Normal',
                    estimate INTEGER NOT NULL DEFAULT 30,
                    notes TEXT NOT NULL DEFAULT ''
                )
            """)
            # Upgrade the original prototype's database without deleting records.
            existing = {r[1] for r in c.execute("PRAGMA table_info(task)")}
            for name, spec in {
                "priority": "TEXT NOT NULL DEFAULT 'Normal'",
                "estimate": "INTEGER NOT NULL DEFAULT 30",
                "notes": "TEXT NOT NULL DEFAULT ''",
            }.items():
                if name not in existing:
                    c.execute(f"ALTER TABLE task ADD COLUMN {name} {spec}")
            c.execute("""
                CREATE TABLE IF NOT EXISTS study_session (
                    id INTEGER PRIMARY KEY,
                    task_id INTEGER REFERENCES task(id) ON DELETE SET NULL,
                    subject TEXT NOT NULL,
                    day TEXT NOT NULL,
                    minutes INTEGER NOT NULL CHECK(minutes BETWEEN 1 AND 720),
                    notes TEXT NOT NULL DEFAULT ''
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS workspace_settings (
                    key TEXT PRIMARY KEY,
                    value INTEGER NOT NULL
                )
            """)
            c.execute("CREATE INDEX IF NOT EXISTS session_day_idx ON study_session(day)")
            c.execute("CREATE INDEX IF NOT EXISTS task_due_idx ON task(done, due)")
            c.commit()
        with c:
            yield c
    finally:
        c.close()


def _text(data, key, default="", limit=120, required=False):
    value = data.get(key, default)
    if not isinstance(value, str):
        raise APIError(f"{key.capitalize()} must be text.")
    value = value.strip()
    if (required and not value) or len(value) > limit or "\x00" in value:
        raise APIError(f"{key.capitalize()} must contain {'1' if required else '0'}–{limit} characters.")
    return value


def _integer(value, label, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise APIError(f"{label} must be a whole number from {low} to {high}.")
    return value


def _day(value, label="Date", required=False):
    if not value and not required:
        return ""
    try:
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError()
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise APIError(f"{label} must be a valid YYYY-MM-DD date.") from None


def _validate_task(data, partial=False):
    if not isinstance(data, dict):
        raise APIError("Expected a JSON object.")
    unknown = set(data) - TASK_FIELDS
    if unknown:
        raise APIError("Unknown task field(s): " + ", ".join(sorted(unknown)))
    if partial and not data:
        raise APIError("No task fields to update.")
    out = {}
    for name, limit, default, required in [
        ("title", 120, "", True), ("subject", 60, "", True),
        ("notes", 1000, "", False),
    ]:
        if name in data or not partial:
            out[name] = _text(data, name, default, limit, required)
    if "due" in data or not partial:
        out["due"] = _day(data.get("due", ""), "Due date")
    if "priority" in data or not partial:
        priority = data.get("priority", "Normal")
        if not isinstance(priority, str) or priority not in PRIORITIES:
            raise APIError("Priority must be High, Normal or Low.")
        out["priority"] = priority
    if "estimate" in data or not partial:
        out["estimate"] = _integer(data.get("estimate", 30), "Estimated minutes", 1, 720)
    if "done" in data:
        if not isinstance(data["done"], bool):
            raise APIError("Done must be true or false.")
        out["done"] = int(data["done"])
    return out


def get_tasks():
    with connect() as c:
        return [dict(row) for row in c.execute("""
            SELECT * FROM task
            ORDER BY done, CASE WHEN due='' THEN 1 ELSE 0 END,
              CASE priority WHEN 'High' THEN 0 WHEN 'Normal' THEN 1 ELSE 2 END,
              due, id DESC
        """)]


def add_task(data):
    fields = _validate_task(data)
    with connect() as c:
        cur = c.execute("""
            INSERT INTO task(title,subject,due,priority,estimate,notes,done)
            VALUES(?,?,?,?,?,?,?)
        """, tuple(fields.get(k, 0) for k in ("title", "subject", "due", "priority", "estimate", "notes", "done")))
        return cur.lastrowid


def update_task(task_id, data):
    fields = _validate_task(data, partial=True)
    # Field names come exclusively from the fixed allow-list in _validate_task.
    sql = ", ".join(f"{field}=?" for field in fields)
    with connect() as c:
        return c.execute(f"UPDATE task SET {sql} WHERE id=?", (*fields.values(), task_id)).rowcount


def finish_task(task_id, done):
    return update_task(task_id, {"done": done})


def remove_task(task_id):
    with connect() as c:
        return c.execute("DELETE FROM task WHERE id=?", (task_id,)).rowcount


def add_session(data):
    if not isinstance(data, dict) or set(data) - {"subject", "task_id", "day", "minutes", "notes"}:
        raise APIError("Invalid study session fields.")
    task_id = data.get("task_id")
    if task_id is not None:
        _integer(task_id, "Task ID", 1, 2**63-1)
    day = _day(data.get("day"), "Study date", required=True)
    if day > date.today().isoformat():
        raise APIError("Study sessions cannot be logged in the future.")
    minutes = _integer(data.get("minutes"), "Minutes", 1, 720)
    notes = _text(data, "notes", limit=1000)
    with connect() as c:
        if task_id is not None:
            task = c.execute("SELECT subject FROM task WHERE id=?", (task_id,)).fetchone()
            if task is None:
                raise APIError("The linked task no longer exists.", 404)
            subject = task["subject"]
        else:
            subject = _text(data, "subject", limit=60, required=True)
        cur = c.execute("""
            INSERT INTO study_session(task_id,subject,day,minutes,notes) VALUES(?,?,?,?,?)
        """, (task_id, subject, day, minutes, notes))
        return cur.lastrowid


def get_sessions():
    with connect() as c:
        return [dict(row) for row in c.execute("""
            SELECT s.*, t.title AS task_title FROM study_session s
            LEFT JOIN task t ON t.id=s.task_id ORDER BY s.day DESC, s.id DESC
        """)]


def remove_session(session_id):
    with connect() as c:
        return c.execute("DELETE FROM study_session WHERE id=?", (session_id,)).rowcount


def get_goal(c):
    row = c.execute("SELECT value FROM workspace_settings WHERE key='weekly_goal_minutes'").fetchone()
    return row[0] if row else 300


def update_goal(data):
    if not isinstance(data,dict) or set(data)!={"weekly_goal_minutes"}:
        raise APIError("Provide weekly_goal_minutes.")
    goal = _integer(data["weekly_goal_minutes"], "Weekly goal", 15, 5040)
    with connect() as c:
        c.execute("""
            INSERT INTO workspace_settings(key,value) VALUES('weekly_goal_minutes',?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """,(goal,))
    return {"weekly_goal_minutes":goal}


def dashboard(days=7, today=None):
    if days not in (7, 14, 30):
        raise APIError("Dashboard range must be 7, 14 or 30 days.")
    today = today or date.today()
    start = today - timedelta(days=days-1)
    with connect() as c:
        task_rows = [dict(r) for r in c.execute("SELECT * FROM task")]
        sessions = [dict(r) for r in c.execute("""
            SELECT subject, day, minutes FROM study_session WHERE day BETWEEN ? AND ?
        """, (start.isoformat(), today.isoformat()))]
        all_minutes = c.execute("SELECT COALESCE(SUM(minutes),0) FROM study_session").fetchone()[0]
        goal_minutes = get_goal(c)

    completed = sum(t["done"] for t in task_rows)
    pending = [t for t in task_rows if not t["done"]]
    overdue = [t for t in pending if t["due"] and t["due"] < today.isoformat()]
    upcoming = sorted(
        (t for t in pending if t["due"] and t["due"] >= today.isoformat()),
        key=lambda t: (t["due"], {"High": 0, "Normal": 1, "Low": 2}.get(t["priority"], 1)),
    )[:5]
    daily = {(start+timedelta(days=i)).isoformat(): 0 for i in range(days)}
    subjects = {}
    for row in sessions:
        daily[row["day"]] += row["minutes"]
        subjects[row["subject"]] = subjects.get(row["subject"], 0) + row["minutes"]
    current_streak = 0
    # Count days ending today or yesterday, limited to the selected reporting period.
    day = today if daily[today.isoformat()] else today-timedelta(days=1)
    while day.isoformat() in daily and daily[day.isoformat()] > 0:
        current_streak += 1
        day -= timedelta(days=1)
    return {
        "today": today.isoformat(), "days": days,
        "total_tasks": len(task_rows), "completed_tasks": completed,
        "pending_tasks": len(pending), "overdue_tasks": len(overdue),
        "planned_minutes": sum(t["estimate"] for t in pending),
        "range_minutes": sum(daily.values()), "all_minutes": all_minutes,
        "streak_days": current_streak,
        "weekly_goal_minutes": goal_minutes,
        "weekly_minutes": sum(list(daily.values())[-7:]),
        "daily": [{"date": d, "minutes": m} for d,m in daily.items()],
        "subjects": [{"subject": s, "minutes": m} for s,m in sorted(subjects.items(), key=lambda item: (-item[1], item[0]))],
        "upcoming": upcoming,
    }


def _csv_safe(value):
    # Avoid spreadsheet formula execution when a cell is opened in Excel.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def build_csv(kind):
    stream = io.StringIO(newline="")
    if kind == "tasks":
        fields = ["id", "title", "subject", "due", "done", "priority", "estimate", "notes"]
        records = get_tasks()
    elif kind == "sessions":
        fields = ["id", "task_id", "task_title", "subject", "day", "minutes", "notes"]
        records = get_sessions()
    else:
        raise APIError("Export type must be tasks or sessions.")
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for row in records:
        writer.writerow({k: _csv_safe(row.get(k, "")) for k in fields})
    return stream.getvalue().encode("utf-8-sig")



def export_workspace():
    """Consistent snapshot; task IDs are preserved for links on restore."""
    with connect() as c:
        c.execute("BEGIN")
        tasks = [dict(r) for r in c.execute("SELECT * FROM task ORDER BY id")]
        sessions = [dict(r) for r in c.execute("SELECT * FROM study_session ORDER BY id")]
        goal = get_goal(c)
    return {"version": 1, "tasks": tasks, "sessions": sessions, "settings": {"weekly_goal_minutes":goal}}


def restore_workspace(data):
    """Validate the whole backup before atomically replacing the workspace."""
    if not isinstance(data, dict) or data.get("confirm") != "replace":
        raise APIError("Restore requires explicit replacement confirmation.")
    backup = data.get("backup")
    if not isinstance(backup, dict) or backup.get("version") != 1:
        raise APIError("Unsupported backup version.")
    tasks, sessions = backup.get("tasks"), backup.get("sessions")
    if not isinstance(tasks, list) or not isinstance(sessions, list) or len(tasks)>1000 or len(sessions)>5000:
        raise APIError("Backup contains invalid lists or too many records.")
    settings = backup.get("settings", {"weekly_goal_minutes": 300})
    if not isinstance(settings,dict) or set(settings)!={"weekly_goal_minutes"}:
        raise APIError("Invalid backup settings.")
    goal = _integer(settings["weekly_goal_minutes"],"Weekly goal",15,5040)
    valid_tasks, valid_sessions, task_ids, session_ids = [], [], set(), set()
    for task in tasks:
        if not isinstance(task, dict):
            raise APIError("Invalid task in backup.")
        ident = _integer(task.get("id"), "Task ID", 1, 2**63-1)
        if ident in task_ids:
            raise APIError("Backup contains duplicate task IDs.")
        if not isinstance(task.get("done"), int) or task["done"] not in (0, 1):
            raise APIError("Invalid task completion status in backup.")
        fields = _validate_task({**{k:v for k,v in task.items() if k!="id"}, "done": bool(task["done"])})
        valid_tasks.append((ident, *(fields.get(k,0) for k in ("title","subject","due","priority","estimate","notes","done"))))
        task_ids.add(ident)
    for session in sessions:
        if not isinstance(session, dict):
            raise APIError("Invalid session in backup.")
        if set(session)-{"id","task_id","subject","day","minutes","notes"}:
            raise APIError("Unknown study session field.")
        ident = _integer(session.get("id"), "Session ID", 1, 2**63-1)
        if ident in session_ids:
            raise APIError("Backup contains duplicate session IDs.")
        task_id = session.get("task_id")
        if task_id is not None:
            _integer(task_id,"Linked task ID",1,2**63-1)
            if task_id not in task_ids:
                raise APIError("Backup contains a session with a missing linked task.")
        day = _day(session.get("day"),"Study date",required=True)
        if day > date.today().isoformat():
            raise APIError("Backup contains a study session in the future.")
        subject = _text(session,"subject",limit=60,required=True)
        minutes = _integer(session.get("minutes"),"Minutes",1,720)
        notes = _text(session,"notes",limit=1000)
        valid_sessions.append((ident,task_id,subject,day,minutes,notes))
        session_ids.add(ident)
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM study_session")
        c.execute("DELETE FROM task")
        c.execute("""
            INSERT INTO workspace_settings(key,value) VALUES('weekly_goal_minutes',?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """,(goal,))
        c.executemany("""
            INSERT INTO task(id,title,subject,due,priority,estimate,notes,done) VALUES(?,?,?,?,?,?,?,?)
        """,valid_tasks)
        c.executemany("""
            INSERT INTO study_session(id,task_id,subject,day,minutes,notes) VALUES(?,?,?,?,?,?)
        """,valid_sessions)
    return {"restored_tasks": len(valid_tasks), "restored_sessions": len(valid_sessions)}


def seed_demo():
    """Populate only an empty demo database; sample data are entirely fictional."""
    with connect() as c:
        if c.execute("SELECT EXISTS(SELECT 1 FROM task) OR EXISTS(SELECT 1 FROM study_session)").fetchone()[0]:
            raise APIError("Database is not empty; use a new demo database.")
    today = date.today()
    entries = [
        ("Finish statistics revision", "Data Science", -1, "High", 60, True),
        ("Build validation notebook", "Data Science", 1, "High", 90, False),
        ("Practice array patterns", "DSA", 0, "High", 45, False),
        ("Review SQL joins", "Databases", 2, "Normal", 45, False),
        ("Read accessibility checklist", "Web development", 3, "Low", 30, False),
        ("Complete Python exercises", "Programming", -2, "Normal", 60, True),
        ("Revise network models", "Computer Networks", -1, "Normal", 40, False),
        ("Prepare project walkthrough", "Web development", 5, "Normal", 45, False),
    ]
    for title, subject, offset, priority, estimate, done in entries:
        add_task({"title": title, "subject": subject, "due": (today+timedelta(days=offset)).isoformat(),
                  "priority": priority, "estimate": estimate, "done": done})
    for offset, subject, minutes in [
        (-6,"DSA",35),(-5,"Data Science",60),(-4,"Databases",25),(-3,"Programming",45),
        (-2,"Data Science",55),(-2,"DSA",20),(-1,"Web development",40),(0,"Data Science",30),
    ]:
        add_session({"day": (today+timedelta(days=offset)).isoformat(), "subject": subject,
                     "minutes": minutes, "notes": "Fictional example session."})


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def send_bytes(self, body, mime, status=200, **headers):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        for key, value in headers.items():
            self.send_header(key.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def respond(self, obj, status=200):
        self.send_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

    def validate_origin(self, writing=False):
        host = self.headers.get("Host", "")
        # Reject DNS-rebinding / cross-origin mutation attempts against a local service.
        if not re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?", host):
            raise APIError("Only localhost access is allowed.", 403)
        origin = self.headers.get("Origin")
        if writing and origin and urlparse(origin).netloc != host:
            raise APIError("Cross-origin writes are not allowed.", 403)
        if writing and self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise APIError("Cross-site writes are not allowed.", 403)

    def read_json(self, max_body=MAX_BODY):
        if self.headers.get_content_type() != "application/json":
            raise APIError("Use application/json for requests.", 415)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise APIError("Invalid content length.") from None
        if not 1 <= length <= max_body:
            raise APIError(f"Body must contain 1–{max_body} bytes.", 413)
        try:
            value = json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise APIError("Request body must be valid JSON.") from None
        if not isinstance(value, dict):
            raise APIError("Expected a JSON object.")
        return value

    def dispatch(self, method):
        try:
            self.validate_origin(method != "GET")
            parsed = urlparse(self.path)
            path, query = parsed.path, parse_qs(parsed.query)
            if method == "GET":
                if path in STATIC:
                    file, mime = STATIC[path]
                    return self.send_bytes((BASE/"static"/file).read_bytes(), mime)
                if path == "/api/health":
                    with connect() as c:
                        c.execute("SELECT 1")
                    return self.respond({"status": "ok", "version": "2.0", "storage": "sqlite"})
                if path == "/api/tasks":
                    return self.respond(get_tasks())
                if path == "/api/sessions":
                    return self.respond(get_sessions())
                if path == "/api/dashboard":
                    raw = query.get("days", ["7"])[0]
                    if raw not in ("7", "14", "30"):
                        raise APIError("Dashboard range must be 7, 14 or 30 days.")
                    return self.respond(dashboard(int(raw)))
                if path == "/api/backup":
                    body = json.dumps(export_workspace(), ensure_ascii=False).encode("utf-8")
                    return self.send_bytes(body, "application/json; charset=utf-8",
                                           Content_Disposition="attachment; filename=studypulse_backup.json")
                if path == "/api/export":
                    kind = query.get("kind", ["tasks"])[0]
                    return self.send_bytes(build_csv(kind), "text/csv; charset=utf-8",
                                           Content_Disposition=f"attachment; filename=studypulse_{kind}.csv")
            elif method == "POST":
                if path == "/api/tasks":
                    return self.respond({"id": add_task(self.read_json())}, 201)
                if path == "/api/sessions":
                    return self.respond({"id": add_session(self.read_json())}, 201)
                if path == "/api/restore":
                    return self.respond(restore_workspace(self.read_json(8 * 1024 * 1024)))
            elif method in ("PATCH", "DELETE"):
                if method == "PATCH" and path == "/api/settings":
                    return self.respond(update_goal(self.read_json()))
                match = re.fullmatch(r"/api/(tasks|sessions)/(\d+)", path)
                if not match:
                    raise APIError("Not found.", 404)
                collection, item_id = match.group(1), int(match.group(2))
                _integer(item_id, "ID", 1, 2**63-1)
                if method == "PATCH" and collection == "tasks":
                    if not update_task(item_id, self.read_json()):
                        raise APIError("Task not found.", 404)
                    return self.respond({"updated": 1})
                if method == "DELETE":
                    count = (remove_task if collection == "tasks" else remove_session)(item_id)
                    if not count:
                        raise APIError("Record not found.", 404)
                    return self.respond({"deleted": 1})
            self.respond({"error": "Not found."}, 404)
        except APIError as exc:
            self.respond({"error": str(exc)}, exc.status)
        except sqlite3.Error:
            self.respond({"error": "Database unavailable. Try again shortly."}, 503)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PATCH(self):
        self.dispatch("PATCH")

    def do_DELETE(self):
        self.dispatch("DELETE")


def main():
    global DB
    parser = argparse.ArgumentParser(description="StudyPulse local study planner")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default=DB, help="SQLite database file")
    parser.add_argument("--seed-demo", action="store_true", help="Add fictional samples to an empty database")
    args = parser.parse_args()
    DB = args.db
    with connect():
        pass
    if args.seed_demo:
        try:
            seed_demo()
        except APIError as exc:
            parser.error(str(exc))
    print(f"StudyPulse → http://127.0.0.1:{args.port}", flush=True)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as http:
        http.serve_forever()


if __name__ == "__main__":
    main()
