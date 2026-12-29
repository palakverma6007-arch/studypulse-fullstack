"""Storage tests and black-box HTTP tests against an isolated temporary database."""
import csv
import io
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from datetime import date, timedelta
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server


class LocalDB(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous_db = server.DB
        server.DB = os.path.join(self.tmp.name, "test.db")

    def tearDown(self):
        server.DB = self.previous_db
        self.tmp.cleanup()


class StudyTests(LocalDB):
    def test_create_update_delete(self):
        ident = server.add_task({"title":"Revise arrays","subject":"DSA","due":"2027-01-02"})
        self.assertEqual(server.get_tasks()[0]["priority"], "Normal")
        self.assertEqual(server.finish_task(ident, True), 1)
        self.assertEqual(server.update_task(ident, {"estimate":45,"notes":"Read examples"}), 1)
        task = server.get_tasks()[0]
        self.assertEqual((task["done"],task["estimate"],task["notes"]), (1,45,"Read examples"))
        self.assertEqual(server.remove_task(ident),1)
        self.assertEqual(server.get_tasks(),[])

    def test_priority_and_undated(self):
        server.add_task({"title":"normal","subject":"DSA","due":"2027-01-01"})
        server.add_task({"title":"urgent","subject":"ML","priority":"High","due":"2027-01-02"})
        server.add_task({"title":"not dated","subject":"ML","priority":"Low"})
        self.assertEqual([t["title"] for t in server.get_tasks()], ["urgent","normal","not dated"])

    def test_invalid_task(self):
        invalid = ({}, {"title":"T","subject":"S","due":"bad-date"},
                   {"title":[],"subject":"S"},{"title":"T","subject":"S","estimate":True},
                   {"title":"T","subject":"S","priority":["High"]}, {"title":"T","subject":"S","notes":"x"*1001},
                   {"title":"T","subject":"S","surprise":"no"})
        for data in invalid:
            with self.subTest(data=data):
                with self.assertRaises(server.APIError):
                    server.add_task(data)

    def test_legacy_schema_migration_keeps_rows(self):
        with sqlite3.connect(server.DB) as c:
            c.execute("CREATE TABLE task(id INTEGER PRIMARY KEY,title TEXT,subject TEXT,due TEXT,done INTEGER)")
            c.execute("INSERT INTO task VALUES(1,'Legacy task','Math','',0)")
        rows=server.get_tasks()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["title"],"Legacy task")
        self.assertEqual(rows[0]["priority"], "Normal")
        self.assertEqual(rows[0]["estimate"],30)

    def test_sessions_persist_after_task_deleted(self):
        task_id = server.add_task({"title":"T","subject":"DSA"})
        session_id = server.add_session({"task_id":task_id,"subject":"Ignored","day":date.today().isoformat(),"minutes":30})
        linked = server.get_sessions()[0]
        self.assertEqual((linked["subject"],linked["task_title"]),("DSA","T"))
        server.remove_task(task_id)
        remaining = server.get_sessions()[0]
        self.assertEqual(remaining["id"],session_id)
        self.assertIsNone(remaining["task_id"])
        self.assertEqual(remaining["subject"],"DSA")

    def test_dashboard_zero_fills_days_and_range(self):
        today = date.today()
        day = lambda offset:(today+timedelta(days=offset)).isoformat()
        server.add_task({"title":"Old","subject":"A","due":day(-1),"estimate":45})
        server.add_task({"title":"Next","subject":"A","due":day(1),"estimate":15})
        server.add_task({"title":"Done","subject":"A","done":True})
        server.add_session({"subject":"A","day":day(-1),"minutes":45})
        server.add_session({"subject":"A","day":day(0),"minutes":20})
        server.add_session({"subject":"B","day":day(-8),"minutes":10})
        d=server.dashboard(7,today)
        self.assertEqual((d["total_tasks"],d["completed_tasks"],d["pending_tasks"],d["overdue_tasks"]),(3,1,2,1))
        self.assertEqual((d["range_minutes"],d["all_minutes"],d["planned_minutes"],d["streak_days"]),(65,75,60,2))
        self.assertEqual(len(d["daily"]),7)
        self.assertEqual(d["daily"][0]["minutes"],0)
        self.assertEqual(d["subjects"],[{"subject":"A","minutes":65}])
        self.assertEqual(d["upcoming"][0]["title"],"Next")
        self.assertEqual(server.dashboard(14,today)["range_minutes"],75)

    def test_csv_quarantines_formula_cells(self):
        server.add_task({"title":"=HYPERLINK(\"example\")","subject":"@Test","notes":"ordinary"})
        out = server.build_csv("tasks").decode("utf-8-sig")
        row=list(csv.DictReader(io.StringIO(out)))[0]
        self.assertTrue(row["title"].startswith("'="))
        self.assertEqual(row["subject"],"'@Test")
        self.assertEqual(row["notes"],"ordinary")

    def test_weekly_goal_and_rolling_period(self):
        today=date.today()
        server.update_goal({"weekly_goal_minutes":120})
        server.add_session({"subject":"Math","day":today.isoformat(),"minutes":45})
        server.add_session({"subject":"Math","day":(today-timedelta(days=8)).isoformat(),"minutes":30})
        dash=server.dashboard(14,today)
        self.assertEqual((dash["weekly_minutes"],dash["range_minutes"],dash["weekly_goal_minutes"]),(45,75,120))
        with self.assertRaises(server.APIError):
            server.update_goal({"weekly_goal_minutes":2})
        backup=server.export_workspace()
        server.update_goal({"weekly_goal_minutes":300})
        server.restore_workspace({"confirm":"replace","backup":backup})
        self.assertEqual(server.dashboard(7,today)["weekly_goal_minutes"],120)

    def test_workspace_backup_roundtrip_and_atomic_rejection(self):
        task_id=server.add_task({"title":"Original","subject":"Math","done":True})
        server.add_session({"task_id":task_id,"day":date.today().isoformat(),"minutes":42})
        backup=server.export_workspace()
        server.add_task({"title":"New","subject":"Other"})
        bad=json.loads(json.dumps(backup))
        bad["sessions"][0]["task_id"]=9999
        with self.assertRaises(server.APIError):
            server.restore_workspace({"confirm":"replace","backup":bad})
        self.assertEqual(len(server.get_tasks()),2)
        with self.assertRaises(server.APIError):
            server.restore_workspace({"backup":backup})
        server.restore_workspace({"confirm":"replace","backup":backup})
        self.assertEqual(server.export_workspace(),backup)

    def test_demo_seed_is_sample_only_and_non_destructive(self):
        server.seed_demo()
        self.assertEqual(len(server.get_tasks()),8)
        self.assertEqual(len(server.get_sessions()),8)
        with self.assertRaises(server.APIError):
            server.seed_demo()
        self.assertEqual(len(server.get_tasks()),8)


class HTTPTests(LocalDB):
    def setUp(self):
        super().setUp()
        self.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base=f"http://127.0.0.1:{self.http.server_port}"

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(timeout=2)
        super().tearDown()

    def request(self, path, method="GET", payload=None, headers=None, raw=None):
        headers = headers or {}
        if payload is not None:
            raw=json.dumps(payload).encode()
            headers={"Content-Type":"application/json",**headers}
        request=Request(self.base+path,data=raw,method=method,headers=headers)
        try:
            response=urlopen(request,timeout=5)
        except HTTPError as exc:
            response=exc
        with response:
            body=response.read()
            result=json.loads(body) if response.headers.get_content_type()=="application/json" else body
            return response.status,result,response.headers

    def test_http_full_workflow(self):
        status,body,_=self.request("/api/tasks","POST",{"title":"Prep","subject":"Math","estimate":50})
        self.assertEqual(status,201)
        task=body["id"]
        self.assertEqual(self.request(f"/api/tasks/{task}","PATCH",{"done":True})[0],200)
        status,body,_=self.request("/api/sessions","POST",{"task_id":task,"minutes":45,"day":date.today().isoformat()})
        self.assertEqual(status,201)
        session=body["id"]
        self.assertEqual(self.request("/api/dashboard?days=7")[1]["range_minutes"],45)
        self.assertEqual(self.request("/api/dashboard")[1]["completed_tasks"],1)
        self.assertEqual(self.request("/api/sessions")[1][0]["task_title"],"Prep")
        self.assertEqual(self.request(f"/api/tasks/{task}","DELETE")[0],200)
        self.assertIsNone(self.request("/api/sessions")[1][0]["task_id"])
        self.assertEqual(self.request(f"/api/sessions/{session}","DELETE")[0],200)
        self.assertEqual(self.request("/api/dashboard")[1]["range_minutes"],0)

    def test_http_static_files_and_headers(self):
        status,body,headers=self.request("/")
        self.assertEqual(status,200)
        self.assertIn(b"StudyPulse",body)
        self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
        self.assertEqual(self.request("/static/app.css")[0],200)
        self.assertEqual(self.request("/static/app.js")[0],200)
        self.assertEqual(self.request("/static/../server.py")[0],404)
        self.assertEqual(self.request("/api/health")[1]["status"],"ok")

    def test_http_errors_and_security(self):
        self.assertEqual(self.request("/api/tasks","POST",{})[0],400)
        self.assertEqual(self.request("/api/tasks/123","PATCH",{"done":True})[0],404)
        self.assertEqual(self.request("/api/tasks/123","DELETE")[0],404)
        self.assertEqual(self.request("/api/sessions","POST",{"subject":"Math","day":"2025-02-30","minutes":10})[0],400)
        self.assertEqual(self.request("/api/sessions","POST",{"subject":"Math","day":(date.today()+timedelta(days=1)).isoformat(),"minutes":10})[0],400)
        self.assertEqual(self.request("/api/dashboard?days=-1")[0],400)
        self.assertEqual(self.request("/api/settings","PATCH",{"weekly_goal_minutes":70})[1]["weekly_goal_minutes"],70)
        self.assertEqual(self.request("/api/settings","PATCH",{"weekly_goal_minutes":True})[0],400)
        self.assertEqual(self.request("/api/tasks","POST",raw=b"x",headers={"Content-Type":"text/plain"})[0],415)
        self.assertEqual(self.request("/api/tasks","POST",raw=b"{",headers={"Content-Type":"application/json"})[0],400)
        self.assertEqual(self.request("/api/tasks","POST",raw=b"x"*17000,headers={"Content-Type":"application/json"})[0],413)
        self.assertEqual(self.request("/api/tasks","POST",{"title":"T","subject":"S"},headers={"Origin":"https://example.invalid"})[0],403)
        self.assertEqual(self.request("/api/tasks",headers={"Host":"example.invalid"})[0],403)
        self.assertEqual(self.request("/api/tasks")[1],[])

    def test_http_workspace_backup_restore(self):
        self.request("/api/tasks","POST",{"title":"Backup","subject":"DSA"})
        status,backup,headers=self.request("/api/backup")
        self.assertEqual(status,200)
        self.assertEqual(backup["version"],1)
        self.assertIn("attachment",headers["Content-Disposition"])
        self.request("/api/tasks","POST",{"title":"New record","subject":"DSA"})
        self.assertEqual(self.request("/api/restore","POST",{"backup":backup})[0],400)
        self.assertEqual(len(self.request("/api/tasks")[1]),2)
        self.assertEqual(self.request("/api/restore","POST",{"confirm":"replace","backup":backup})[0],200)
        self.assertEqual(len(self.request("/api/tasks")[1]),1)

    def test_http_download(self):
        self.request("/api/tasks","POST",{"title":"Review","subject":"DSA"})
        status,body,headers=self.request("/api/export?kind=tasks")
        self.assertEqual(status,200)
        self.assertTrue(headers["Content-Disposition"].endswith("studypulse_tasks.csv"))
        self.assertIn(b"Review",body)
        self.assertEqual(self.request("/api/export?kind=invalid")[0],400)


if __name__=="__main__":
    unittest.main()
