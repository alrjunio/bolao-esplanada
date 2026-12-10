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

    def test_inf047_single_explicit_card_filtered_suggestions_full_catalog(self):
        isolated=fixture.ConsolidatedLockCenter()
        isolated.setUp()
        self.addCleanup(isolated.tearDown)
        original=isolated.admin.get("/api/state").json()
        names=["Justiça","Saúde","Educação","Fazenda","Transportes","Cultura","Defesa","Pesca"]
        saved=isolated.admin.put("/api/state",json={"revision":original["revision"],
            "state":{**original["state"],"reference":names}})
        self.assertEqual(saved.status_code,200,saved.text)
        for name in ("XYZ","QZX"):
            self.assertEqual(isolated.player.post("/api/ministry-proposals",json={"name":name}).status_code,200)
        self.assertEqual(isolated.change("lock","Saúde").status_code,200)
        before=isolated.admin.get("/api/state").json()["state"]
        own=isolated.player.get("/api/own").json()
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
                card=page.locator('[data-ministry-proposal-card="xyz"]')
                expect(card).to_have_count(1)
                expect(page.locator("#realMinistryReview [data-ministry-pending-approve]")).to_have_count(0)
                expect(card.locator("[data-proposal-suggestion]")).to_have_count(0)
                expect(card.locator("[data-proposal-automatic]")).to_contain_text("Nenhuma sugestão")
                for selector in ("[data-proposal-alias]","[data-proposal-distinct]","[data-proposal-reject]"):
                    expect(card.locator(selector)).to_be_visible()
                expect(card.locator("[data-proposal-target] option")).to_have_count(len(names)+1)
                page.locator("#ministrySimilarityMinimum").fill("0")
                page.locator("#applyMinistrySimilarity").click()
                expect(card.locator("[data-proposal-suggestion]")).to_have_count(len(names))
                expect(card).to_have_count(1)
                page.locator("#ministrySimilarityMinimum").fill("60")
                page.locator("#applyMinistrySimilarity").click()
                expect(card.locator("[data-proposal-suggestion]")).to_have_count(0)
                card.locator("[data-proposal-search]").fill("saude")
                expect(card.locator("[data-proposal-target] option")).to_have_count(2)
                card.locator("[data-proposal-reference]").fill("Ministério Digital")
                card.locator("[data-proposal-distinct]").click()
                page.locator("[data-ministry-confirm]").click()
                expect(page.locator("#realMinistryProposalsMessage")).to_contain_text("Decisão administrativa registrada")
                second=page.locator('[data-ministry-proposal-card="qzx"]')
                second.locator("[data-proposal-search]").fill("ministerio digital")
                expect(second.locator("[data-proposal-target] option")).to_have_count(2)
                ref=next(x for x in isolated.admin.get("/api/ministry-reference-catalog").json() if x["name"]=="Ministério Digital")
                second.locator("[data-proposal-target]").select_option(ref["id"])
                second.locator("[data-proposal-alias]").click()
                page.locator("[data-ministry-confirm]").click()
                expect(page.locator("#realMinistryProposalsMessage")).to_contain_text("Decisão administrativa registrada")
                page.reload()
                expect(page.locator('[data-ministry-proposal-card="qzx"]')).to_have_count(0)
                restored=next(x for x in isolated.admin.get("/api/ministry-reference-catalog").json() if x["id"]==ref["id"])
                self.assertIn("qzx",restored["aliases"])
                after=isolated.admin.get("/api/state").json()["state"]
                for key in ("reference","official","published","total","lockedPastas","temporaryLockedPastas","temporaryStructureLock","temporaryFullLock"):
                    self.assertEqual(after.get(key),before.get(key))
                response=isolated.player.get("/api/own")
                self.assertEqual(response.status_code,200,response.text)
                updated=response.json()
                self.assertEqual(updated["revision"],own["revision"])
                self.assertEqual(updated["state"]["draft"],own["state"]["draft"])
                self.assertEqual(updated["state"]["bet"],own["state"]["bet"])
                metadata={"knownMinistryKeys","gameRevision"}
                def without_admin_metadata(payload):
                    return {**payload,"state":{k:v for k,v in payload["state"].items()
                                               if k not in metadata}}
                self.assertEqual(without_admin_metadata(updated),without_admin_metadata(own))
                initial_keys={fixture.m.norm(name) for name in names}
                self.assertEqual(own["state"]["knownMinistryKeys"],sorted(initial_keys))
                expected_keys=initial_keys|{fixture.m.norm("Ministério Digital"),"xyz","qzx"}
                self.assertEqual(updated["state"]["knownMinistryKeys"],sorted(expected_keys))
                self.assertGreater(updated["state"]["gameRevision"],own["state"]["gameRevision"])
                self.assertEqual(updated["state"]["gameRevision"],isolated.admin.get("/api/state").json()["revision"])
                self.assertEqual(updated["state"]["gameRevision"],isolated.center()["revision"])
            finally:
                browser.close()


if __name__=="__main__":
    unittest.main()
