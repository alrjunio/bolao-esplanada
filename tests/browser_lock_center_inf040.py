"""INF-040-B real Chromium integration. Run explicitly:
python -m unittest discover -s tests -p 'browser_lock_center_inf040.py' -v
Requires playwright and its Chromium binary. Never connects to beta/production.
"""
import socket
import threading
import time
import unittest

import uvicorn
from playwright.sync_api import sync_playwright, expect
import test_lock_center_ger095 as fixture


class LockCenterBrowser(unittest.TestCase):
    def test_all_controls_confirmation_revision_and_reload(self):
        isolated=fixture.ConsolidatedLockCenter()
        isolated.setUp()
        self.addCleanup(isolated.tearDown)
        self.assertEqual(isolated.save([isolated.row()]).status_code,200)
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
                admin=browser.new_context(base_url=base)
                player=browser.new_context(base_url=base)
                self.assertEqual(admin.request.post("/api/login",data={"nick":"test-admin","password":"test-password-123"}).status,200)
                self.assertEqual(player.request.post("/api/login",data={"nick":"Participante","password":"test-password-participant"}).status,200)
                page=admin.new_page()
                participant=player.new_page()
                page.goto(base+"/v3#bloqueios")
                status=page.locator("#lockCenterMessage")
                def action(kind, name=None, cancel=False):
                    selector=f'[data-lock-action="{kind}"]'
                    button=page.locator(selector) if name is None else page.locator("[data-lock-row]").filter(has_text=name).locator(selector)
                    button.click()
                    expect(page.locator("#lockCenterConfirmation")).to_be_visible()
                    if cancel:
                        page.locator("#lockCenterCancel").click()
                        expect(status).to_contain_text("Operação cancelada")
                        return
                    with page.expect_response(lambda r: r.url.endswith("/api/lock-center") and r.request.method=="POST") as response:
                        page.locator("#lockCenterConfirm").click()
                    self.assertEqual(response.value.status,200)
                    data=response.value.request.post_data_json
                    self.assertEqual(data["action"],kind)
                    self.assertIs(data["confirm"],True)
                    self.assertIs(type(data["revision"]),int)
                    if name:
                        self.assertEqual(data["name"],name)
                    expect(status).to_contain_text("com sucesso")
                action("lock_all",cancel=True)
                self.assertFalse(isolated.center()["fullLock"])
                action("lock","Saúde")
                action("lock_structure")
                action("lock_all")
                expect(page.locator("#lockCenterFullStatus")).to_have_text("Bloqueio total ativo")
                self.assertEqual(isolated.center()["open"],0)
                page.reload()
                expect(page.locator('[data-lock-action="unlock_all"]')).to_be_visible()
                participant.goto(base+"/v3#palpites")
                expect(participant.locator("#realSave")).to_be_disabled()
                expect(participant.locator("#realBet")).to_be_disabled()
                expect(participant.locator("#realAdd")).to_be_disabled()
                self.assertEqual(isolated.save([isolated.row(person="Bloqueado")]).status_code,409)
                action("unlock_all")
                expect(page.locator("#lockCenterFullStatus")).to_have_text("Bloqueio total desativado")
                self.assertTrue(isolated.center()["structureLock"])
                self.assertEqual(isolated.center()["individualBlocked"],1)
                participant.reload()
                expect(participant.locator("#realSave")).to_be_enabled()
                expect(participant.locator("#realBet")).to_be_enabled()
                expect(participant.locator("#realAdd")).to_be_disabled()
                self.assertEqual(isolated.save([isolated.row(person="Permitido")]).status_code,200)
                action("unlock_structure")
                action("unlock","Saúde")
                # A concurrent administrative change must invalidate confirmation.
                page.locator('[data-lock-action="lock_all"]').click()
                expect(page.locator("#lockCenterConfirmation")).to_be_visible()
                self.assertEqual(isolated.change("lock","Saúde").status_code,200)
                with page.expect_response(lambda r:r.url.endswith("/api/lock-center") and r.request.method=="POST") as response:
                    page.locator("#lockCenterConfirm").click()
                self.assertEqual(response.value.status,409)
                expect(status).to_contain_text("Operação não confirmada")
                self.assertFalse(isolated.center()["fullLock"])
                expect(page.locator('[data-lock-action="lock_all"]')).to_be_enabled()
                action("lock_all")
                action("unlock_all")
                self.assertEqual(isolated.center()["individualBlocked"],1)
            finally:
                browser.close()


if __name__=="__main__":
    unittest.main()
