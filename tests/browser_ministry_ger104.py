"""GER-104-A/C: Chromium integration against isolated SQLite and local server.
Run: python -m unittest discover -s tests -p 'browser_ministry_ger104.py' -v
Requires Playwright Chromium; no connection to beta or production.
"""
import socket
import threading
import time
import unittest
import uvicorn
from playwright.sync_api import sync_playwright, expect
import test_lock_center_ger095 as fixture


class MinistryReferenceBrowser(unittest.TestCase):
    def test_create_select_link_reload_revoke_reapprove(self):
        isolated=fixture.ConsolidatedLockCenter()
        isolated.setUp()
        self.addCleanup(isolated.tearDown)
        for name in ("Secretaria Digital","Departamento Digital"):
            self.assertEqual(isolated.player.post("/api/ministry-proposals",json={"name":name}).status_code,200)
        sock=socket.socket()
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(fixture.m.app,log_level="error",lifespan="off"))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        def stop():
            server.should_exit=True
            thread.join(timeout=10)
            sock.close()
        self.addCleanup(stop)
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:
            time.sleep(.05)
        self.assertTrue(server.started)
        base=f"http://127.0.0.1:{port}"
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            try:
                context=browser.new_context(base_url=base)
                self.assertEqual(context.request.post("/api/login",data={"nick":"test-admin","password":"test-password-123"}).status,200)
                page=context.new_page()
                page.goto(base+"/v3#admin")
                proposals=page.locator("#realMinistryProposals")
                def card(name):
                    return proposals.locator(".card").filter(has=page.get_by_text(name,exact=True))
                first=card("Secretaria Digital")
                first.locator("[data-proposal-reference]").fill("Ministério Digital")
                first.locator("[data-proposal-distinct]").click()
                page.locator("[data-ministry-confirm]").click()
                expect(page.locator("#realMinistryProposalsMessage")).to_contain_text("Decisão administrativa registrada")
                second=card("Departamento Digital")
                second.locator("[data-proposal-search]").fill("ministerio digital")
                target=second.locator("[data-proposal-target]")
                expect(target.locator("option")).to_have_count(2)
                ref=next(x for x in isolated.admin.get("/api/ministry-reference-catalog").json() if x["name"]=="Ministério Digital")
                target.select_option(ref["id"])
                second.locator("[data-proposal-alias]").click()
                with page.expect_response(lambda r:r.url.endswith("/api/ministry-review") and r.request.method=="POST") as sent:
                    page.locator("[data-ministry-confirm]").click()
                self.assertEqual(sent.value.status,200)
                self.assertEqual(sent.value.request.post_data_json["referenceId"],ref["id"])
                expect(page.locator("#realMinistryProposalsMessage")).to_contain_text("Decisão administrativa registrada")
                def decision_card():
                    return page.locator("#realMinistryReview .card").filter(has=page.get_by_text("Departamento Digital",exact=True)).filter(has_text="Ministério Digital")
                page.reload()
                expect(decision_card()).to_contain_text("Aprovada")
                def review(selector):
                    decision_card().locator("[data-ministry-review-toggle]").click()
                    decision_card().locator(selector).click()
                    page.locator("[data-ministry-confirm]").click()
                self.assertEqual(isolated.change("lock_structure").status_code,200)
                page.reload()
                review("[data-ministry-history-reject]")
                expect(page.locator("#realMinistryReviewMessage")).to_contain_text("Operação proibida pelo bloqueio estrutural")
                self.assertEqual(isolated.change("unlock_structure").status_code,200)
                page.reload()
                review("[data-ministry-history-reject]")
                expect(page.locator("#realMinistryReviewMessage")).to_contain_text("Aprovação revogada")
                page.reload()
                expect(decision_card()).to_contain_text("Revogada")
                review("[data-ministry-history-approve]")
                expect(page.locator("#realMinistryReviewMessage")).to_contain_text("Equivalência confirmada")
                page.reload()
                expect(decision_card()).to_contain_text("Aprovada")
                restored=next(x for x in isolated.admin.get("/api/ministry-reference-catalog").json() if x["id"]==ref["id"])
                self.assertIn(fixture.m.norm("Departamento Digital"),restored["aliases"])
                self.assertEqual(isolated.admin.get("/api/state").json()["state"]["published"],[])
            finally:
                browser.close()


if __name__=="__main__":
    unittest.main()
