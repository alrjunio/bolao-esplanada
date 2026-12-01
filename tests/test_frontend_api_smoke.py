"""GER-055-A: end-to-end synthetic API smoke checks for the launch frontend.
No production credentials, databases or network dependencies are used.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main as m

class LaunchFrontendAPI(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.previous_db=m.DB
        m.DB=Path(self.temp.name)/"frontend-smoke.sqlite3"
        self.env=patch.dict(os.environ,{
            "INVITE_CODE":"local-test-invite",
            "ADMIN_USER":"local-test-admin",
            "ADMIN_PASSWORD":"local-admin-password-only",
            "COOKIE_SECURE":"0",
            "DELETION_LEDGER_REQUIRED":"0",
            "DELETION_LEDGER_PATH":""
        })
        self.env.start()
        self.client=TestClient(m.app)

    def tearDown(self):
        self.client.close()
        self.env.stop()
        m.DB=self.previous_db
        self.temp.cleanup()

    def register(self):
        response=self.client.post("/api/register",json={
            "nick":"IntegrationTest","password":"local-test-password-123",
            "invite":"local-test-invite","ageConfirmed":True})
        self.assertEqual(response.status_code,200,response.text)
        return self.client

    def initialize_competition(self, reference=None):
        """Explicit administrative setup required before participants submit bets."""
        admin=TestClient(m.app)
        try:
            response=admin.post("/api/login",json={
                "nick":"local-test-admin","password":"local-admin-password-only"})
            self.assertEqual(response.status_code,200,response.text)
            current=admin.get("/api/state").json()
            state={"reference":reference or ["Educação","Saúde"],"official":[],
                   "locked":False,"final":False,"total":40,"extras":{}}
            created=admin.put("/api/state",json={
                "revision":current["revision"],"state":state})
            self.assertEqual(created.status_code,200,created.text)
            return created.json()["revision"]
        finally:
            admin.close()

    def test_registration_login_logout_and_age_requirement(self):
        blocked=self.client.post("/api/register",json={
            "nick":"Minor","password":"local-test-password-123",
            "invite":"local-test-invite","ageConfirmed":False})
        self.assertEqual(blocked.status_code,422,blocked.text)
        self.register()
        self.assertEqual(self.client.get("/api/me").json()["role"],"participant")
        r=self.client.post("/api/logout",json={})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.client.get("/api/me").status_code,401)
        login=self.client.post("/api/login",json={"nick":"IntegrationTest","password":"local-test-password-123"})
        self.assertEqual(login.status_code,200,login.text)

    def test_draft_and_bet_persist_across_reads(self):
        self.register()
        self.initialize_competition(["Educação"])
        state=self.client.get("/api/own").json()
        revision=state["revision"]
        row={"n":"Educação","a":"Manter","origin":"","person":"Teste",
             "party":"PT","status":"Novo titular"}
        draft={"nick":"IntegrationTest","total":1,"rows":[row],"extras":{}}
        first=self.client.put("/api/own",json={"revision":revision,"state":{"draft":draft,"bet":None}})
        self.assertEqual(first.status_code,200,first.text)
        own=self.client.get("/api/own").json()
        self.assertEqual(own["state"]["draft"]["rows"][0]["person"],"Teste")
        self.assertIsNone(own["state"]["bet"])
        second=self.client.put("/api/own",json={"revision":own["revision"],
                "state":{"draft":draft,"bet":draft}})
        self.assertEqual(second.status_code,200,second.text)
        other=TestClient(m.app)
        try:
            self.assertEqual(other.post("/api/login",json={
                "nick":"IntegrationTest","password":"local-test-password-123"}).status_code,200)
            stored=other.get("/api/own").json()
            self.assertEqual(stored["state"]["bet"]["rows"][0]["n"],"Educação")
            self.assertEqual(stored["state"]["draft"]["total"],1)
            ranked=other.get("/api/ranking")
            self.assertEqual(ranked.status_code,200)
            self.assertEqual(ranked.json()["ranking"][0]["nick"],"IntegrationTest")
        finally: other.close()

    def test_admin_users_radar_and_state(self):
        self.register()
        admin=TestClient(m.app)
        try:
            login=admin.post("/api/login",json={"nick":"local-test-admin",
                                                   "password":"local-admin-password-only"})
            self.assertEqual(login.status_code,200,login.text)
            self.assertEqual(admin.get("/api/me").json()["role"],"admin")
            self.assertEqual(len(admin.get("/api/users").json()),1)
            initial=admin.get("/api/state").json()
            g={"reference":["Educação"],"official":[],"locked":False,"final":False}
            update=admin.put("/api/state",json={"revision":initial["revision"],"state":g})
            self.assertEqual(update.status_code,200,update.text)
            radar=admin.get("/api/radar").json()
            addition=admin.post("/api/radar",json={
                "action":"add","revision":radar["revision"],"ministry":"Educação",
                "person":"Pessoa fictícia","source":"Fonte sintética","confidence":45})
            self.assertEqual(addition.status_code,200,addition.text)
            public=self.client.get("/api/radar")
            self.assertEqual(public.status_code,200,public.text)
            self.assertEqual(public.json()["entries"][0]["confidence"],45)
        finally: admin.close()

    def test_custom_ministries_and_name_review_reach_real_admin_apis(self):
        self.register()
        self.initialize_competition(["Educação"])
        bet={"nick":"IntegrationTest","total":2,"extras":{},"rows":[
            {"n":"Educação","a":"Manter","origin":"","person":"Mara",
             "party":"PT","status":"Novo titular"},
            {"n":"Ministério Digital","a":"Criar","origin":"","person":"Teste",
             "party":"PT","status":"Novo titular"}]}
        current=self.client.get("/api/own").json()
        before=current["state"]
        # New names must not bypass the P0 review gate, even via a direct
        # PUT /api/own; a rejected submission cannot mutate user records.
        unreviewed=self.client.put("/api/own",json={
            "revision":current["revision"],"state":{"draft":bet,"bet":bet}})
        self.assertEqual(unreviewed.status_code,409,unreviewed.text)
        unchanged=self.client.get("/api/own").json()
        self.assertEqual(unchanged["revision"],current["revision"])
        self.assertEqual(unchanged["state"]["draft"],before["draft"])
        self.assertEqual(unchanged["state"]["bet"],before["bet"])

        request=self.client.post("/api/ministry-proposals",json={
            "name":"Ministério Digital"})
        self.assertEqual(request.status_code,200,request.text)
        self.assertEqual(request.json()["status"],"pending")
        still_pending=self.client.put("/api/own",json={
            "revision":current["revision"],"state":{"draft":bet,"bet":bet}})
        self.assertEqual(still_pending.status_code,409,still_pending.text)

        administrator=TestClient(m.app)
        try:
            login=administrator.post("/api/login",json={"nick":"local-test-admin",
                                                        "password":"local-admin-password-only"})
            self.assertEqual(login.status_code,200,login.text)
            pending=administrator.get("/api/ministry-proposals")
            self.assertEqual(pending.status_code,200,pending.text)
            self.assertTrue(any(p["name"]=="Ministério Digital" and p["status"]=="pending"
                                for p in pending.json()))
            version=administrator.get("/api/state").json()["revision"]
            approved=administrator.post("/api/ministry-proposal-review",json={
                "revision":version,"name":"Ministério Digital",
                "decision":"distinct"})
            self.assertEqual(approved.status_code,200,approved.text)
            self.assertEqual(approved.json()["status"],"approved-distinct")

            stored=self.client.put("/api/own",json={
                "revision":current["revision"],"state":{"draft":bet,"bet":bet}})
            self.assertEqual(stored.status_code,200,stored.text)
            persisted=self.client.get("/api/own").json()["state"]
            self.assertEqual(persisted["bet"]["rows"],bet["rows"])
            self.assertEqual(persisted["draft"]["rows"],bet["rows"])
            custom=administrator.get("/api/custom-ministries")
            self.assertEqual(custom.status_code,200,custom.text)
            self.assertIn("Ministério Digital",[r["name"] for r in custom.json()])
            initial=administrator.get("/api/state").json()
            g={**initial["state"],"official":[{
                "n":"Educação","a":"Manter","origin":"","person":"Maria",
                "party":"PT","status":"Novo titular","source":"DOU — exemplo",
                "structureConfirmed":True}]}
            write=administrator.put("/api/state",json={"revision":initial["revision"],"state":g})
            self.assertEqual(write.status_code,200,write.text)
            pub=administrator.post("/api/publish",json={"revision":write.json()["revision"],"index":0})
            self.assertEqual(pub.status_code,200,pub.text)
            differences=administrator.get("/api/name-review")
            self.assertEqual(differences.status_code,200,differences.text)
            match=next(r for r in differences.json() if r["name"]=="Mara")
            self.assertFalse(match["approved"])
            approved=administrator.post("/api/name-review",json={**match,"approve":True})
            self.assertEqual(approved.status_code,200,approved.text)
        finally:
            administrator.close()

    def test_partial_lock_keeps_registered_bet_while_editing_draft(self):
        self.register()
        self.initialize_competition(["Educação","Saúde"])
        row_a={"n":"Educação","a":"Manter","origin":"","person":"Pessoa A",
               "party":"PT","status":"Novo titular"}
        row_b={"n":"Saúde","a":"Manter","origin":"","person":"Pessoa B",
               "party":"MDB","status":"Permanece"}
        original={"nick":"IntegrationTest","total":2,"rows":[row_a,row_b],"extras":{}}
        rev=self.client.get("/api/own").json()["revision"]
        self.assertEqual(self.client.put("/api/own",json={"revision":rev,
                         "state":{"draft":original,"bet":original}}).status_code,200)
        administrator=TestClient(m.app)
        try:
            self.assertEqual(administrator.post("/api/login",json={
                "nick":"local-test-admin","password":"local-admin-password-only"}).status_code,200)
            current=administrator.get("/api/state").json()
            base={**(current.get("state") or {}),"reference":["Educação","Saúde"],
                  "official":[],"locked":False,"final":False}
            set_game=administrator.put("/api/state",json={
                "revision":current["revision"],"state":base})
            self.assertEqual(set_game.status_code,200,set_game.text)
            lock=administrator.post("/api/lock-pasta",json={
                "revision":set_game.json()["revision"],"names":["Educação"]})
            self.assertEqual(lock.status_code,200,lock.text)
        finally:
            administrator.close()
        updated=self.client.get("/api/own").json()
        changed={**row_b,"person":"Pessoa C"}
        draft={"nick":"IntegrationTest","total":2,"rows":[row_a,changed],"extras":{}}
        saved=self.client.put("/api/own",json={
            "revision":updated["revision"],"state":{
                "draft":draft,"bet":updated["state"]["bet"]}})
        self.assertEqual(saved.status_code,200,saved.text)
        after=self.client.get("/api/own").json()["state"]
        self.assertEqual(after["draft"]["rows"][1]["person"],"Pessoa C")
        self.assertEqual(after["bet"]["rows"][1]["person"],"Pessoa B")
        self.assertEqual(after["draft"]["rows"][0]["person"],"Pessoa A")

    def test_admin_publishes_extras_and_finalizes_existing_competition(self):
        self.initialize_competition(["Educação"])
        administrator=TestClient(m.app)
        try:
            login=administrator.post("/api/login",json={
                "nick":"local-test-admin","password":"local-admin-password-only"})
            self.assertEqual(login.status_code,200,login.text)
            current=administrator.get("/api/state").json()
            state={"reference":["Educação"],"official":[{
                "n":"Educação","a":"Manter","origin":"","person":"Pessoa oficial",
                "party":"PT","status":"Novo titular","source":"Fonte sintética",
                "structureConfirmed":True}],"locked":False,"final":False,
                "total":1,"extras":{"0":1}}
            saved=administrator.put("/api/state",json={
                "revision":current["revision"],"state":{**current["state"],**state}})
            self.assertEqual(saved.status_code,200,saved.text)
            published=administrator.post("/api/publish",json={
                "revision":saved.json()["revision"],"index":0})
            self.assertEqual(published.status_code,200,published.text)
            extras=administrator.post("/api/publish",json={
                "revision":published.json()["revision"],"extras":True})
            self.assertEqual(extras.status_code,200,extras.text)
            self.assertEqual(extras.json()["state"]["publishedExtras"]["0"],1)
            final_state=extras.json()["state"]
            closed=administrator.put("/api/state",json={
                "revision":extras.json()["revision"],
                "state":{**final_state,"final":True}})
            self.assertEqual(closed.status_code,200,closed.text)
            self.assertTrue(administrator.get("/api/state").json()["state"]["final"])
        finally:
            administrator.close()

    def test_empty_state_requires_explicit_administrative_initialization(self):
        self.register()
        before=self.client.get("/api/own")
        self.assertEqual(before.status_code,200,before.text)
        self.assertFalse(before.json()["state"]["initialized"])
        provisional={"nick":"IntegrationTest","total":40,"extras":{},
                     "rows":[{"n":"Educação","a":"Manter","origin":"",
                              "person":"Alguém","party":"PT","status":"Novo titular"}]}
        denied=self.client.put("/api/own",json={
            "revision":before.json()["revision"],
            "state":{"draft":provisional,"bet":provisional}})
        self.assertEqual(denied.status_code,409,denied.text)
        operator=TestClient(m.app)
        try:
            self.assertEqual(operator.post("/api/login",json={
                "nick":"local-test-admin","password":"local-admin-password-only"}).status_code,200)
            first=operator.get("/api/state")
            self.assertEqual(first.status_code,200,first.text)
            self.assertIsNone(first.json()["state"])
            invalid=operator.put("/api/state",json={
                "revision":first.json()["revision"],"state":{"reference":[],"official":[]}})
            self.assertEqual(invalid.status_code,422,invalid.text)
            untouched=operator.get("/api/state")
            self.assertIsNone(untouched.json()["state"])
            initial={"reference":["Educação","Saúde"],"official":[],
                     "published":[],"publishedExtras":{},"lockedPastas":[],
                     "extrasLocked":False,"locked":False,"final":False,
                     "radar":[],"total":40,"extras":{},"players":[]}
            created=operator.put("/api/state",json={
                "revision":untouched.json()["revision"],"state":initial})
            self.assertEqual(created.status_code,200,created.text)
            self.assertEqual(created.json()["revision"],1)
            initialized=operator.get("/api/state").json()
            self.assertEqual(initialized["state"]["reference"],["Educação","Saúde"])
            self.assertEqual(initialized["state"]["radar"],[])
            repeat=operator.put("/api/state",json={
                "revision":0,"state":initial})
            self.assertEqual(repeat.status_code,409,repeat.text)
            radar=operator.post("/api/radar",json={
                "revision":initialized["revision"],"action":"add",
                "ministry":"Educação","person":"Pessoa sintética",
                "source":"Referência sintética","confidence":20})
            self.assertEqual(radar.status_code,200,radar.text)
            locked=operator.post("/api/lock-pasta",json={
                "revision":radar.json()["revision"],"names":["Saúde"]})
            self.assertEqual(locked.status_code,200,locked.text)
            self.assertIn("saude",locked.json()["state"]["lockedPastas"])
        finally:
            operator.close()
        state=self.client.get("/api/own").json()["state"]
        self.assertTrue(state["initialized"])
        self.assertEqual(state["reference"],["Educação","Saúde"])
        new_save=self.client.put("/api/own",json={
            "revision":self.client.get("/api/own").json()["revision"],
            "state":{"draft":provisional,"bet":None}})
        self.assertEqual(new_save.status_code,200,new_save.text)

    def test_official_save_publish_and_ranking_updates_through_http(self):
        """Regression for HOM-DEF-003: real state write, publish and score update."""
        self.register()
        self.initialize_competition(["Educação"])
        row={"n":"Educação","a":"Manter","origin":"",
             "person":"Pessoa Confirmada","party":"PT","status":"Novo titular"}
        bet={"nick":"IntegrationTest","total":1,"rows":[row],"extras":{}}
        participant=self.client.get("/api/own").json()
        placed=self.client.put("/api/own",json={
            "revision":participant["revision"],"state":{"draft":bet,"bet":bet}})
        self.assertEqual(placed.status_code,200,placed.text)
        before=self.client.get("/api/ranking")
        self.assertEqual(before.status_code,200,before.text)
        self.assertEqual(before.json()["ranking"][0]["pts"],0)

        operator=TestClient(m.app)
        try:
            login=operator.post("/api/login",json={
                "nick":"local-test-admin","password":"local-admin-password-only"})
            self.assertEqual(login.status_code,200,login.text)
            current=operator.get("/api/state").json()
            official={"n":"Educação","a":"Manter","origin":"",
                      "person":"Pessoa Confirmada","party":"PT",
                      "status":"Novo titular","source":"DOU sintético",
                      "structureConfirmed":True}
            updated={**current["state"],"official":[official]}
            saved=operator.put("/api/state",json={
                "revision":current["revision"],"state":updated})
            self.assertEqual(saved.status_code,200,saved.text)
            persisted=operator.get("/api/state").json()
            self.assertEqual(persisted["revision"],saved.json()["revision"])
            self.assertEqual(persisted["state"]["official"][0]["source"],"DOU sintético")
            publish=operator.post("/api/publish",json={
                "revision":persisted["revision"],"index":0})
            self.assertEqual(publish.status_code,200,publish.text)
            self.assertEqual(publish.json()["state"]["published"][0]["n"],"Educação")
            after=self.client.get("/api/ranking")
            self.assertEqual(after.status_code,200,after.text)
            self.assertGreater(after.json()["ranking"][0]["pts"],0)
            self.assertEqual(after.json()["published"][0]["person"],"Pessoa Confirmada")
        finally:
            operator.close()

    def test_modular_ui_and_adapter_assets(self):
        html=self.client.get("/v3")
        self.assertEqual(html.status_code,200,html.text)
        self.assertIn("v3-integration.js",html.text)
        self.assertIn('id="palpites"',html.text)
        js=self.client.get("/v3-assets/js/v3-integration.js")
        self.assertEqual(js.status_code,200,js.text)
        # Registration and login use one handler that constructs /api/<action>
        # dynamically. Verify both actions and the actual dispatch expression,
        # instead of requiring URL literals that the frontend does not contain.
        self.assertIn("for(const action of ['login','register'])",js.text)
        self.assertIn("send('/api/'+action,data)",js.text)
        self.assertIn("data.ageConfirmed=by('realAdult').checked",js.text)
        for endpoint in ("/api/own","/api/ranking","/api/radar","/api/users",
                         "/api/custom-ministries","/api/name-review",
                         "/api/state","/api/publish"):
            self.assertIn(endpoint,js.text)

if __name__=="__main__":
    unittest.main()
