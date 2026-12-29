"""Local educational prototype: browser frontend + JSON API + SQLite."""
import json, sqlite3, os, csv, io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
DB=os.environ.get("STUDYPULSE_DB",str(Path(__file__).with_name("tasks.db")))
def connect():
    c=sqlite3.connect(DB);c.row_factory=sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS task(id INTEGER PRIMARY KEY, title TEXT NOT NULL, subject TEXT NOT NULL, due TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, priority TEXT NOT NULL DEFAULT 'Normal')")
    if "priority" not in [r[1] for r in c.execute("PRAGMA table_info(task)")]: c.execute("ALTER TABLE task ADD COLUMN priority TEXT NOT NULL DEFAULT 'Normal'");c.commit()
    return c
def get_tasks():
    with connect() as c:return [dict(x) for x in c.execute("SELECT * FROM task ORDER BY done, CASE priority WHEN 'High' THEN 0 WHEN 'Normal' THEN 1 ELSE 2 END, due,id")]
def add_task(data):
    title=str(data.get("title","")).strip();subject=str(data.get("subject","")).strip();due=str(data.get("due","")).strip();priority=str(data.get("priority","Normal"))
    if priority not in {"High","Normal","Low"}:raise ValueError("Invalid priority")
    if not title or not subject or len(title)>120 or len(subject)>60 or len(due)>10:raise ValueError("Enter a task and subject (within size limits).")
    if due:
        from datetime import date
        date.fromisoformat(due)
    with connect() as c:
        cur=c.execute("INSERT INTO task(title,subject,due,priority) VALUES(?,?,?,?)",(title,subject,due,priority));return cur.lastrowid
def finish_task(task_id,done):
    with connect() as c:return c.execute("UPDATE task SET done=? WHERE id=?",(int(bool(done)),int(task_id))).rowcount
def remove_task(task_id):
    with connect() as c:return c.execute("DELETE FROM task WHERE id=?",(int(task_id),)).rowcount
class Handler(BaseHTTPRequestHandler):
    def respond(self,obj,status=200):
        body=json.dumps(obj).encode();self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
    def do_GET(self):
        path=urlparse(self.path).path
        if path=="/api/tasks":return self.respond(get_tasks())
        if path=="/api/export":
            stream=io.StringIO();writer=csv.DictWriter(stream,fieldnames=["id","title","subject","due","done","priority"]);writer.writeheader();writer.writerows(get_tasks())
            body=stream.getvalue().encode();self.send_response(200);self.send_header("Content-Type","text/csv; charset=utf-8");self.send_header("Content-Disposition","attachment; filename=studypulse_tasks.csv");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body);return
        if path=="/":
            body=(Path(__file__).parent/"static/index.html").read_bytes();self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        else:self.respond({"error":"Not found"},404)
    def read_json(self):
        length=int(self.headers.get("Content-Length","0"))
        if length>10000:raise ValueError("Too much data")
        obj=json.loads(self.rfile.read(length))
        if not isinstance(obj,dict):raise ValueError("Expected JSON object")
        return obj
    def do_POST(self):
        try:
            if self.path!="/api/tasks":return self.respond({"error":"Not found"},404)
            return self.respond({"id":add_task(self.read_json())},201)
        except (ValueError,TypeError):self.respond({"error":"Invalid task; enter a title, subject and optional valid date."},400)
    def do_PATCH(self):
        try:
            if not self.path.startswith("/api/tasks/"):return self.respond({"error":"Not found"},404)
            data=self.read_json()
            if not isinstance(data.get("done"),bool):raise ValueError()
            return self.respond({"updated":finish_task(int(self.path.rsplit("/",1)[1]),data["done"])})
        except (ValueError,TypeError):self.respond({"error":"Invalid update"},400)
    def do_DELETE(self):
        try:
            if not self.path.startswith("/api/tasks/"):return self.respond({"error":"Not found"},404)
            return self.respond({"deleted":remove_task(int(self.path.rsplit("/",1)[1]))})
        except ValueError:self.respond({"error":"Invalid task ID"},400)
if __name__=="__main__":
    print("Open http://127.0.0.1:8000");ThreadingHTTPServer(("127.0.0.1",8000),Handler).serve_forever()
