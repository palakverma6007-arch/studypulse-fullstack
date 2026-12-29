"""Optional Playwright UI smoke test (install playwright/Chromium separately)."""
import os
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
import server


def run_browser_test():
    previous_db=server.DB
    chrome=os.environ.get("BROWSER_BIN")
    with tempfile.TemporaryDirectory() as tmp:
        server.DB=str(Path(tmp)/"ui-test.db")
        server.seed_demo()
        http=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        thread=threading.Thread(target=http.serve_forever,daemon=True)
        thread.start()
        url=f"http://127.0.0.1:{http.server_port}"
        try:
            with sync_playwright() as p:
                launch_options={"headless":True,"args":["--no-sandbox","--disable-dev-shm-usage"]}
                if chrome: launch_options["executable_path"]=chrome
                browser=p.chromium.launch(**launch_options)
                page=browser.new_page(viewport={"width":1440,"height":1000},accept_downloads=True)
                page_errors=[]
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.goto(url)
                expect(page.locator("#pending-metric")).to_have_text("6")
                expect(page.locator("#time-metric")).to_have_text("5h 10m")
                expect(page.locator("#completion-rate")).to_have_text("25%")
                if os.environ.get("CAPTURE_DOCS")=="1":
                    page.screenshot(path="docs/dashboard.png",full_page=True)
                page.locator("#goal-minutes").fill("360")
                page.get_by_role("button",name="Set target").click()
                expect(page.locator("#goal-status")).to_have_text("5h 10m / 6h")
                page.locator("#goal-minutes").fill("300")
                page.get_by_role("button",name="Set target").click()
                expect(page.locator("#goal-status")).to_have_text("5h 10m / 5h")
                with page.expect_download() as backup_download:
                    page.get_by_role("link",name="Backup JSON").click()
                backup_file=backup_download.value.path()
                page.get_by_role("button",name="Task planner").click()
                page.get_by_role("button",name="Week board").click()
                expect(page.locator("#week-board .week-day")).to_have_count(7)
                old_label=page.locator("#week-label").inner_text()
                page.get_by_role("button",name="Next week").click()
                expect(page.locator("#week-label")).not_to_have_text(old_label)
                page.get_by_role("button",name="This week").click()
                expect(page.locator("#week-label")).to_have_text(old_label)
                page.locator("#week-board .week-add").first.click()
                assert page.locator("#due").input_value()
                page.locator("#task-dialog").get_by_role("button",name="Cancel").click()
                if os.environ.get("CAPTURE_DOCS")=="1":
                    page.screenshot(path="docs/planner.png",full_page=True)
                page.get_by_role("button",name="List view").click()
                page.get_by_role("button",name="Overview").click()
                page.locator("#range").select_option("14")
                expect(page.locator("#chart svg rect")).to_have_count(14)
                page.locator("#add-task-top").click()
                page.locator("#title").fill("<script>alert(1)</script>")
                page.locator("#subject").fill("UI test subject")
                page.locator("#estimate").fill("35")
                page.locator("#notes").fill("Verify safe text rendering")
                page.locator("#save-task").click()
                expect(page.locator("#task-dialog")).not_to_be_visible()
                page.get_by_role("button",name="Task planner").click()
                page.locator("#search").fill("UI test subject")
                expect(page.locator("#task-list .task-row")).to_have_count(1)
                expect(page.locator("#task-list .task-title")).to_have_text("<script>alert(1)</script>")
                page.get_by_role("button",name="Edit <script>alert(1)</script>").click()
                page.locator("#title").fill("Browser workflow")
                page.locator("#save-task").click()
                expect(page.locator("#task-list .task-title")).to_have_text("Browser workflow")
                page.get_by_role("checkbox",name="Complete: Browser workflow").check()
                expect(page.locator("#task-list .task-row")).to_have_class("task-row done")
                page.get_by_role("button",name="Log study for Browser workflow").click()
                expect(page.locator("#session-subject")).to_have_value("UI test subject")
                page.locator("#session-minutes").fill("30")
                page.get_by_role("button",name="Save session").click()
                expect(page.locator("#session-dialog")).not_to_be_visible()
                page.get_by_role("button",name="Study sessions").click()
                page.locator("#session-search").fill("UI test subject")
                expect(page.locator("#session-list .session-row")).to_have_count(1)
                expect(page.locator("#session-list .row-detail")).to_contain_text("Browser workflow")
                page.reload()
                expect(page.locator("#completed-metric")).to_have_text("3")
                page.get_by_role("button",name="Task planner").click()
                page.locator("#search").fill("Browser workflow")
                expect(page.locator("#task-list .task-row")).to_have_count(1)
                with page.expect_download() as download:
                    page.get_by_role("link",name="Export tasks").click()
                downloaded=download.value
                assert downloaded.suggested_filename=="studypulse_tasks.csv"
                assert "Browser workflow" in Path(downloaded.path()).read_text(encoding="utf-8-sig")
                page.get_by_role("button",name="Remove Browser workflow").click()
                page.get_by_role("dialog").get_by_role("button",name="Remove",exact=True).click()
                expect(page.locator("#task-list .task-row")).to_have_count(0)
                page.get_by_role("button",name="Study sessions").click()
                page.locator("#session-search").fill("UI test subject")
                expect(page.locator("#session-list .session-row")).to_have_count(1)
                expect(page.locator("#session-list .row-detail")).not_to_contain_text("Browser workflow")
                page.get_by_role("button",name="Remove study session for UI test subject").click()
                page.get_by_role("dialog").get_by_role("button",name="Remove",exact=True).click()
                expect(page.locator("#session-list .session-row")).to_have_count(0)
                page.get_by_role("button",name="Overview").click()
                page.locator("#timer-toggle").click()
                expect(page.locator("#timer-toggle")).to_have_text("Pause")
                expect(page.locator("#timer-display")).not_to_have_text("00:00")
                page.reload()
                expect(page.locator("#timer-toggle")).to_have_text("Pause")
                page.locator("#timer-toggle").click()
                expect(page.locator("#timer-toggle")).not_to_have_text("Pause")
                page.locator("#timer-reset").click()
                expect(page.locator("#timer-display")).to_have_text("00:00")
                page.locator("#add-task-top").click()
                page.locator("#title").fill("Restore test")
                page.locator("#subject").fill("Temporary")
                page.locator("#save-task").click()
                expect(page.locator("#pending-metric")).to_have_text("7")
                page.locator("#restore-file").set_input_files(backup_file)
                expect(page.locator("#confirm-title")).to_have_text("Replace this workspace?")
                page.get_by_role("button",name="Replace workspace",exact=True).click()
                expect(page.locator("#pending-metric")).to_have_text("6")
                assert not page_errors, page_errors
                mobile=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,device_scale_factor=1)
                mobile.goto(url)
                expect(mobile.locator("#pending-metric")).to_have_text("6")
                assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile viewport overflows"
                if os.environ.get("CAPTURE_DOCS")=="1":
                    mobile.screenshot(path="docs/mobile.png",full_page=True)
                mobile.get_by_role("button",name="Task planner").click()
                assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Planner overflows"
                mobile.get_by_role("button",name="Week board").click()
                expect(mobile.locator("#week-board .week-day")).to_have_count(7)
                assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Week board overflows"
                assert not page_errors, page_errors
                browser.close()
        finally:
            http.shutdown();http.server_close();thread.join(timeout=2)
            server.DB=previous_db
    print("UI PASS: desktop/mobile; metric/range updates, task create/edit/complete/delete, escaped text, linked study session, refresh persistence, CSV and JSON downloads, atomic restore, weekly goals and board, timer state, and no page errors.")


if __name__=="__main__":
    run_browser_test()
