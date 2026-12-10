"""GER-095: consolidated lock-center regression using isolated, synthetic SQLite."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main as m


class ConsolidatedLockCenter(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.original_db=m.DB
        m.DB=Path(self.tmp.name)/"lock-center.sqlite3"
        self.env=patch.dict(os.environ,{
            "ADMIN_USER":"test-admin","ADMIN_PASSWORD":"test-password-123",
            "INVITE_CODE":"test-invite","COOKIE_SECURE":"0",
            "DELETION_LEDGER_REQUIRED":"0","DELETION_LEDGER_PATH":""})
        self.env.start()
        self.admin=TestClient(m.app)
        self.player=TestClient(m.app)
        r=self.admin.post("/api/login",json={
            "nick":"test-admin","password":"test-password-123"})
        self.assertEqual(r.status_code,200,r.text)
        old=self.admin.get("/api/state").json()
        r=self.admin.put("/api/state",json={
            "revision":old["revision"],"state":{
                "reference":["Justiça","Saúde"],"official":[],
                "locked":False,"final":False,"total":2,"extras":{}}})
        self.assertEqual(r.status_code,200,r.text)
        r=self.player.post("/api/register",json={
            "nick":"Participante","password":"test-password-participant",
            "invite":"test-invite","ageConfirmed":True})
        self.assertEqual(r.status_code,200,r.text)

    def tearDown(self):
        self.player.close()
        self.admin.close()
        self.env.stop()
        m.DB=self.original_db
        self.tmp.cleanup()

    def center(self):
        r=self.admin.get("/api/lock-center")
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def change(self,action,name=None):
        params={"revision":self.center()["revision"],
                "action":action,"confirm":True}
        if name is not None:params["name"]=name
        return self.admin.post("/api/lock-center",json=params)

    def row(self,name="Justiça",person="Pessoa"):
        return {"n":name,"a":"Manter","origin":"","person":person,
                "party":"PT","status":"Novo titular"}

    def save(self,rows):
        previous=self.player.get("/api/own").json()
        bet={"rows":rows,"nick":"Participante","total":2,"extras":{}}
        return self.player.put("/api/own",json={
            "revision":previous["revision"],"state":{"draft":bet,"bet":bet}})

    def test_full_lock_indicators_and_partial_locks_survive_unlock(self):
        self.assertEqual(self.change("lock","Saúde").status_code,200)
        before=self.center()
        self.assertEqual(before["open"],1)
        self.assertEqual(before["blocked"],1)
        self.assertEqual(before["temporaryBlocked"],1)
        self.assertEqual(self.change("lock_all").status_code,200)
        whole=self.center()
        self.assertEqual(whole["open"],0)
        self.assertEqual(whole["blocked"],len(whole["ministries"]))
        self.assertEqual(whole["individualBlocked"],1)
        self.assertEqual(whole["temporaryBlocked"],1)
        self.assertEqual(self.save([self.row()]).status_code,409)
        self.assertEqual(self.change("unlock_all").status_code,200)
        after=self.center()
        self.assertEqual(after["open"],1)
        self.assertEqual(after["blocked"],1)
        self.assertTrue(next(r for r in after["ministries"] if r["key"]=="saude")["blocked"])

    def test_published_lock_never_becomes_temporary_or_unlockable(self):
        before=self.admin.get("/api/state").json()
        official={**self.row(),"source":"Fonte experimental",
                  "structureConfirmed":True}
        saved=self.admin.put("/api/state",json={
            "revision":before["revision"],
            "state":{**before["state"],"official":[official]}})
        self.assertEqual(saved.status_code,200,saved.text)
        revision=self.admin.get("/api/state").json()["revision"]
        pub=self.admin.post("/api/publish",json={"revision":revision,"index":0})
        self.assertEqual(pub.status_code,200,pub.text)
        viewed=self.center()
        item=next(r for r in viewed["ministries"] if r["key"]=="justica")
        self.assertTrue(item["definitive"])
        self.assertEqual(self.change("unlock","Justiça").status_code,409)
        self.assertEqual(self.change("lock_all").status_code,200)
        self.assertEqual(self.change("unlock_all").status_code,200)
        self.assertTrue(next(r for r in self.center()["ministries"]
                             if r["key"]=="justica")["blocked"])

    def test_structure_lock_enforced_for_bets_admin_and_proposals(self):
        self.assertEqual(self.save([self.row()]).status_code,200)
        self.assertEqual(self.change("lock_structure").status_code,200)
        self.assertEqual(self.save([self.row(person="Nome novo")]).status_code,200)
        changed={**self.row(),"a":"Renomear"}
        self.assertEqual(self.save([changed]).status_code,409)
        old=self.admin.get("/api/state").json()
        attempt=self.admin.put("/api/state",json={
            "revision":old["revision"],
            "state":{**old["state"],"reference":["Justiça","Saúde","Nova"]}})
        self.assertEqual(attempt.status_code,409,attempt.text)
        proposal=self.player.post("/api/ministry-proposals",json={"name":"Nova Pasta"})
        self.assertEqual(proposal.status_code,409,proposal.text)
        self.assertEqual(self.change("unlock_structure").status_code,200)
        proposal=self.player.post("/api/ministry-proposals",json={"name":"Nova Pasta"})
        self.assertEqual(proposal.status_code,200,proposal.text)

    def test_effective_indicators_include_permanent_and_temporary_under_full_lock(self):
        state=self.admin.get("/api/state").json()
        protected={**self.row("Justiça"),"source":"Fonte sintética",
                   "structureConfirmed":True}
        saved=self.admin.put("/api/state",json={
            "revision":state["revision"],
            "state":{**state["state"],"official":[protected]}})
        self.assertEqual(saved.status_code,200,saved.text)
        publish=self.admin.post("/api/publish",json={
            "revision":saved.json()["revision"],"index":0})
        self.assertEqual(publish.status_code,200,publish.text)
        self.assertEqual(self.change("lock","Saúde").status_code,200)
        before=self.center()
        self.assertEqual(before["definitiveBlocked"],1)
        self.assertEqual(before["temporaryBlocked"],1)
        self.assertEqual(before["individualBlocked"],2)
        self.assertEqual(self.change("lock_all").status_code,200)
        during=self.center()
        self.assertEqual(during["open"],0)
        self.assertEqual(during["blocked"],len(during["ministries"]))
        self.assertEqual(during["definitiveBlocked"],1)
        self.assertEqual(during["temporaryBlocked"],1)
        self.assertEqual(self.change("unlock_all").status_code,200)
        after=self.center()
        self.assertEqual(after["individualBlocked"],2)
        self.assertEqual(after["open"],0)
        self.assertEqual(self.change("unlock","Justiça").status_code,409)

    def test_structure_lock_prevents_administrative_alias_approval(self):
        current=self.admin.get("/api/state").json()
        official={**self.row("Justiça"),"source":"Fonte sintética",
                  "structureConfirmed":True}
        self.assertEqual(self.admin.put("/api/state",json={
            "revision":current["revision"],
            "state":{**current["state"],"official":[official]}}).status_code,200)
        request=self.player.post("/api/ministry-proposals",json={
            "name":"Secretaria Nacional de Justiça"})
        self.assertEqual(request.status_code,200,request.text)
        self.assertEqual(self.change("lock_structure").status_code,200)
        rev=self.admin.get("/api/state").json()["revision"]
        denied=self.admin.post("/api/ministry-review",json={
            "revision":rev,"official":"Justiça",
            "name":"Secretaria Nacional de Justiça","approve":True})
        self.assertEqual(denied.status_code,409,denied.text)
        distinct=self.admin.post("/api/ministry-proposal-review",json={
            "revision":rev,"name":"Secretaria Nacional de Justiça",
            "decision":"distinct"})
        self.assertEqual(distinct.status_code,409,distinct.text)
        self.assertEqual(self.admin.get("/api/state").json()["revision"],rev)
        self.assertEqual(self.change("unlock_structure").status_code,200)
        allowed=self.admin.post("/api/ministry-review",json={
            "revision":self.admin.get("/api/state").json()["revision"],
            "official":"Justiça","name":"Secretaria Nacional de Justiça",
            "approve":True})
        self.assertEqual(allowed.status_code,200,allowed.text)

    def test_participant_sees_blocked_ministry_without_creating_a_bet(self):
        before=self.player.get("/api/own").json()
        self.assertIsNone(before["state"]["bet"])
        self.assertEqual(self.change("lock","Saúde").status_code,200)
        displayed=self.player.get("/api/own").json()
        self.assertEqual(displayed["revision"],before["revision"])
        names={r["key"]:r["name"] for r in displayed["state"]["blockedMinistries"]}
        self.assertEqual(names["saude"],"Saúde")
        self.assertIn("saude",displayed["state"]["lockedPastas"])
        self.assertIsNone(displayed["state"]["bet"])
        self.assertIsNone(displayed["state"]["draft"])
        refused=self.save([self.row("Saúde")])
        self.assertEqual(refused.status_code,409,refused.text)
        after=self.player.get("/api/own").json()
        self.assertIsNone(after["state"]["bet"])

    def test_proposals_have_pending_and_review_history_without_reopening(self):
        proposed=self.player.post("/api/ministry-proposals",json={
            "name":"Ministério da Segurança Pública"})
        self.assertEqual(proposed.status_code,200,proposed.text)
        first=self.admin.get("/api/ministry-proposals")
        self.assertEqual(first.status_code,200,first.text)
        self.assertEqual(len([r for r in first.json() if r["status"]=="pending"]),1)
        rev=self.admin.get("/api/state").json()["revision"]
        rejected=self.admin.post("/api/ministry-proposal-review",json={
            "revision":rev,"name":"Ministério da Segurança Pública","decision":"reject"})
        self.assertEqual(rejected.status_code,200,rejected.text)
        final=self.admin.get("/api/ministry-proposals")
        self.assertEqual(final.status_code,200,final.text)
        self.assertEqual(len([r for r in final.json() if r["status"]=="pending"]),0)
        self.assertEqual(len([r for r in final.json() if r["status"]=="rejected"]),1)
        again=self.player.post("/api/ministry-proposals",json={
            "name":"Ministério da Segurança Pública"})
        self.assertEqual(again.status_code,200,again.text)
        self.assertEqual(again.json()["status"],"rejected")
        self.assertEqual(self.save([self.row("Ministério da Segurança Pública")]).status_code,409)

    def test_equivalence_decisions_persist_and_revocation_keeps_published_lock(self):
        old=self.admin.get("/api/state").json()
        official={**self.row("Justiça"),"source":"Fonte sintética",
                  "structureConfirmed":True}
        prepared=self.admin.put("/api/state",json={
            "revision":old["revision"],"state":{**old["state"],"official":[official]}})
        self.assertEqual(prepared.status_code,200,prepared.text)
        proposal=self.player.post("/api/ministry-proposals",json={
            "name":"Secretaria de Justiça"})
        self.assertEqual(proposal.status_code,200,proposal.text)
        publish=self.admin.post("/api/publish",json={
            "revision":self.admin.get("/api/state").json()["revision"],"index":0})
        self.assertEqual(publish.status_code,200,publish.text)
        decision=self.admin.post("/api/ministry-review",json={
            "revision":self.admin.get("/api/state").json()["revision"],
            "official":"Justiça","name":"Secretaria de Justiça","approve":True})
        self.assertEqual(decision.status_code,200,decision.text)
        confirmed=self.admin.get("/api/ministry-review-history")
        self.assertEqual(confirmed.status_code,200,confirmed.text)
        self.assertEqual([event["action"] for event in confirmed.json()],["approve"])
        reviewed=self.admin.get("/api/ministry-review").json()
        self.assertTrue(any(r["status"]=="approved" for r in reviewed
                            if r["name"]=="Secretaria de Justiça"))
        revoked=self.admin.post("/api/ministry-review",json={
            "revision":self.admin.get("/api/state").json()["revision"],
            "official":"Justiça","name":"Secretaria de Justiça","approve":False})
        self.assertEqual(revoked.status_code,200,revoked.text)
        history=self.admin.get("/api/ministry-review-history").json()
        self.assertEqual([event["action"] for event in history],["approve","revoke"])
        latest=self.admin.get("/api/state").json()
        self.assertIn(m.norm("Secretaria de Justiça"),latest["state"]["lockedPastas"])
        self.assertEqual(len(latest["state"]["ministryReviewHistory"]),2)
        review=self.admin.get("/api/ministry-review").json()
        self.assertTrue(any(r["status"]=="revoked" for r in review
                            if r["name"]=="Secretaria de Justiça"))
        # Direct API bypass remains forbidden after an alias is revoked.
        self.assertEqual(self.save([self.row("Secretaria de Justiça")]).status_code,409)

    def test_rejected_equivalence_stays_decided_without_synthetic_history(self):
        state=self.admin.get("/api/state").json()
        official={**self.row("Justiça"),"source":"Fonte sintética",
                  "structureConfirmed":True}
        self.assertEqual(self.admin.put("/api/state",json={
            "revision":state["revision"],"state":{**state["state"],
            "official":[official]}}).status_code,200)
        proposed=self.player.post("/api/ministry-proposals",json={
            "name":"Secretaria de Justiça"})
        self.assertEqual(proposed.status_code,200,proposed.text)
        self.assertEqual(self.admin.get("/api/ministry-review-history").json(),[])
        denied=self.admin.post("/api/ministry-review",json={
            "revision":self.admin.get("/api/state").json()["revision"],
            "official":"Justiça","name":"Secretaria de Justiça","approve":False})
        self.assertEqual(denied.status_code,200,denied.text)
        history=self.admin.get("/api/ministry-review-history").json()
        self.assertEqual([event["action"] for event in history],["reject"])
        self.assertEqual(self.admin.get("/api/ministry-review-history").json(),history)
        proposals=self.admin.get("/api/ministry-proposals").json()
        self.assertTrue(any(x["status"]=="rejected" for x in proposals
                            if x["name"]=="Secretaria de Justiça"))
        review=self.admin.get("/api/ministry-review").json()
        self.assertTrue(any(r["status"]=="rejected" for r in review
                            if r["name"]=="Secretaria de Justiça"))
        repeated=self.admin.post("/api/ministry-review",json={
            "revision":self.admin.get("/api/state").json()["revision"],
            "official":"Justiça","name":"Secretaria de Justiça","approve":False})
        self.assertEqual(repeated.status_code,409,repeated.text)
        self.assertEqual(self.admin.get("/api/ministry-review-history").json(),history)
        # Ordinary admin state writes must not erase historical decisions.
        current=self.admin.get("/api/state").json()
        saved=self.admin.put("/api/state",json={
            "revision":current["revision"],
            "state":{**current["state"],"ministryReviewHistory":[]}})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.admin.get("/api/ministry-review-history").json(),history)


    def test_inf040_explicit_low_similarity_proposal_and_decision_lifecycle(self):
        current=self.admin.get("/api/state").json()
        official={**self.row("Justiça"),"source":"Fonte sintética","structureConfirmed":True}
        self.assertEqual(self.admin.put("/api/state",json={
            "revision":current["revision"],"state":{**current["state"],"official":[official]}}).status_code,200)
        name="XYZ"
        self.assertEqual(self.player.post("/api/ministry-proposals",json={"name":name}).status_code,200)
        def record():
            return next(r for r in self.admin.get("/api/ministry-review").json()
                        if m.norm(r["name"])==m.norm(name) and m.norm(r["official"])==m.norm("Justiça"))
        first=record()
        self.assertTrue(first["explicitProposal"])
        self.assertLess(first["similarity"],60)
        self.assertEqual(first["count"],0)
        self.assertEqual(first["status"],"pending")
        def decide(approve):
            return self.admin.post("/api/ministry-review",json={
                "revision":self.admin.get("/api/state").json()["revision"],
                "official":"Justiça","name":name,"approve":approve})
        for approve,status in [(False,"rejected"),(True,"approved"),(False,"revoked"),(True,"approved")]:
            response=decide(approve)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(record()["status"],status)
            history=self.admin.get("/api/ministry-review-history").json()
            self.assertEqual(decide(approve).status_code,409)
            self.assertEqual(self.admin.get("/api/ministry-review-history").json(),history)
        self.assertEqual([e["action"] for e in history],["reject","approve","revoke","approve"])


    def test_inf040b_full_lock_persists_and_restores_only_allowed_changes(self):
        current=self.admin.get("/api/state").json()
        official={**self.row("Justiça"),"source":"Fonte sintética","structureConfirmed":True}
        saved=self.admin.put("/api/state",json={"revision":current["revision"],
            "state":{**current["state"],"reference":["Justiça","Saúde","Educação"],"official":[official]}})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.save([self.row("Educação")]).status_code,200)
        published=self.admin.post("/api/publish",json={"revision":saved.json()["revision"],"index":0})
        self.assertEqual(published.status_code,200,published.text)
        self.assertEqual(self.change("lock","Saúde").status_code,200)
        self.assertEqual(self.change("lock_structure").status_code,200)
        before=self.center()
        self.assertEqual(self.change("lock_all").status_code,200)
        self.assertTrue(self.center()["temporaryFullLock"])
        self.assertTrue(self.player.get("/api/own").json()["state"]["locked"])
        old=self.player.get("/api/own").json()
        self.assertEqual(self.save([self.row("Educação",person="Alteração")]).status_code,409)
        self.assertEqual(self.player.get("/api/own").json(),old)
        self.assertEqual(self.change("unlock_all").status_code,200)
        after=self.center()
        for key in ("individualBlocked","definitiveBlocked","temporaryBlocked","structureLock","open"):
            self.assertEqual(after[key],before[key])
        self.assertFalse(self.player.get("/api/own").json()["state"]["locked"])
        self.assertEqual(self.save([self.row("Educação",person="Alteração permitida")]).status_code,200)
        self.assertEqual(self.save([self.row("Educação",person="Alteração permitida"),self.row("Saúde")]).status_code,409)
        self.assertEqual(self.change("unlock","Justiça").status_code,409)

    def test_ger104_reference_creation_selection_and_persistence(self):
        original=self.admin.get("/api/state").json()["state"]
        self.assertEqual(self.save([self.row("Justiça")]).status_code,200)
        own=self.player.get("/api/own").json()
        def propose(name):
            response=self.player.post("/api/ministry-proposals",json={"name":name})
            self.assertEqual(response.status_code,200,response.text)
        def create(name,principal):
            return self.admin.post("/api/ministry-proposal-review",json={
                "revision":self.center()["revision"],"name":name,
                "decision":"create-reference","referenceName":principal})
        def catalog():
            response=self.admin.get("/api/ministry-reference-catalog")
            self.assertEqual(response.status_code,200,response.text)
            return response.json()
        propose("Secretaria Digital")
        propose("Departamento Digital")
        propose("Outra Secretaria")
        self.assertEqual(create("Secretaria Digital","Ministério Digital").status_code,200)
        ref=next(r for r in catalog() if r["name"]=="Ministério Digital")
        self.assertEqual(create("Outra Secretaria","  MINISTERIO   DIGITAL ").status_code,409)
        proposals=self.admin.get("/api/ministry-proposals").json()
        pending=next(r for r in proposals if r["name"]=="Departamento Digital")
        self.assertIn(ref["id"],[x["referenceId"] for x in pending["suggestions"]])
        def link(reference_id,revision=None):
            return self.admin.post("/api/ministry-review",json={
                "revision":self.center()["revision"] if revision is None else revision,
                "referenceId":reference_id,"name":"Departamento Digital","approve":True})
        self.assertEqual(link("ref-invalid").status_code,422)
        self.assertEqual(link(ref["id"],pending["revision"]-1).status_code,409)
        self.assertEqual(self.change("lock_structure").status_code,200)
        denied=link(ref["id"])
        self.assertEqual(denied.status_code,409)
        self.assertIn("Estrutura ministerial bloqueada",denied.text)
        self.assertEqual(self.change("unlock_structure").status_code,200)
        self.assertEqual(link(ref["id"]).status_code,200)
        self.assertEqual(link(ref["id"]).status_code,409)
        from fastapi.testclient import TestClient
        with TestClient(m.app) as other:
            self.assertEqual(other.post("/api/login",json={"nick":"test-admin","password":"test-password-123"}).status_code,200)
            restored=next(r for r in other.get("/api/ministry-reference-catalog").json() if r["id"]==ref["id"])
            self.assertEqual(set(restored["aliases"]),{m.norm("Secretaria Digital"),m.norm("Departamento Digital")})
        state=self.admin.get("/api/state").json()["state"]
        for key in ("reference","official","published","total"):
            self.assertEqual(state.get(key),original.get(key))
        response=self.player.get("/api/own")
        self.assertEqual(response.status_code,200,response.text)
        updated=response.json()
        # Administrative catalog and game revision are dynamic metadata;
        # every other field of the participant response remains invariant.
        self.assertEqual(updated["revision"],own["revision"])
        self.assertEqual(updated["state"]["draft"],own["state"]["draft"])
        self.assertEqual(updated["state"]["bet"],own["state"]["bet"])
        metadata={"knownMinistryKeys","gameRevision"}
        def without_admin_metadata(payload):
            return {**payload,"state":{k:v for k,v in payload["state"].items()
                                       if k not in metadata}}
        self.assertEqual(without_admin_metadata(updated),without_admin_metadata(own))
        self.assertEqual(own["state"]["knownMinistryKeys"],sorted(map(m.norm,("Justiça","Saúde"))))
        expected_keys=set(own["state"]["knownMinistryKeys"])|{
            m.norm("Ministério Digital"),m.norm("Secretaria Digital"),m.norm("Departamento Digital")}
        self.assertEqual(updated["state"]["knownMinistryKeys"],sorted(expected_keys))
        self.assertNotIn(m.norm("Outra Secretaria"),updated["state"]["knownMinistryKeys"])
        self.assertGreater(updated["state"]["gameRevision"],own["state"]["gameRevision"])
        self.assertEqual(updated["state"]["gameRevision"],self.center()["revision"])
        self.assertTrue(any(e["action"]=="ministry_reference_create" for e in self.admin.get("/api/audit").json()))

    def test_ger104_creation_blocked_by_total_and_individual_locks(self):
        name="Nova Secretaria"
        self.assertEqual(self.player.post("/api/ministry-proposals",json={"name":name}).status_code,200)
        def create():
            return self.admin.post("/api/ministry-proposal-review",json={
                "revision":self.center()["revision"],"name":name,
                "decision":"create-reference","referenceName":"Nova Referência"})
        self.assertEqual(self.change("lock_all").status_code,200)
        self.assertEqual(create().status_code,409)
        self.assertEqual(self.change("unlock_all").status_code,200)
        self.assertEqual(self.change("lock",name).status_code,200)
        self.assertEqual(create().status_code,409)
        self.assertEqual(self.change("unlock",name).status_code,200)
        self.assertEqual(create().status_code,200)

    def test_dev041_legacy_security_groups_and_original_records(self):
        names=["Segurança Pública","Ministério da Segurança Pública",
               "Justiça e Segurança Pública","Ministério da Justiça e Segurança Pública"]
        current=self.admin.get("/api/state").json()
        row=lambda name: {**self.row(name,person="Geraldo Alckmin"),"party":"PSB"}
        official={**row(names[0]),"source":"Fonte sintética","structureConfirmed":True}
        variants=[official,{**row(names[1]),"source":"Fonte sintética","structureConfirmed":True},
                  {**row(names[2]),"source":"Fonte sintética","structureConfirmed":True}]
        saved=self.admin.put("/api/state",json={"revision":current["revision"],
            "state":{**current["state"],"reference":names,"official":variants}})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.save([row(names[1])]).status_code,200)
        def original():
            with m.connect() as c:
                return (c.execute("SELECT revision,draft,bet FROM users WHERE nick='Participante'").fetchone(),
                        c.execute("SELECT ts,detail FROM audit WHERE action='bet_update'").fetchall())
        before=original()
        def decide(target,alias,approve=True):
            return self.admin.post("/api/ministry-review",json={
                "revision":self.center()["revision"],"referenceId":m._reference_id(target),
                "name":alias,"approve":approve})
        records=self.admin.get("/api/ministry-review").json()
        self.assertTrue(any(m.norm(r["name"])==m.norm(names[1]) and r["official"]==names[0] for r in records))
        self.assertEqual(self.admin.post("/api/publish",json={"revision":self.center()["revision"],"index":0}).status_code,200)
        self.assertEqual(self.admin.get("/api/ranking").json()["ranking"][0]["pts"],0)
        initial={r["key"]:r["blocked"] for r in self.center()["ministries"]}
        self.assertTrue(initial[m.norm(names[0])])
        self.assertFalse(initial[m.norm(names[1])])
        self.assertFalse(initial[m.norm(names[2])])
        after_publication=self.admin.get("/api/ministry-review").json()
        self.assertTrue(any(m.norm(r["name"])==m.norm(names[1]) and r["official"]==names[0]
                            and r["status"]=="pending" for r in after_publication))
        for a in names[:2]:
            for b in names[2:]:
                self.assertEqual(decide(a,b).status_code,409)
        response=decide(names[0],names[1])
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.admin.get("/api/ranking").json()["ranking"][0]["pts"],20)
        self.assertEqual(original(),before)
        self.assertEqual(decide(names[2],names[3]).status_code,200)
        locks={r["key"]:r["blocked"] for r in self.center()["ministries"]}
        self.assertTrue(locks[m.norm(names[0])])
        self.assertTrue(locks[m.norm(names[1])])
        self.assertFalse(locks[m.norm(names[2])])
        self.assertFalse(locks[m.norm(names[3])])
        state=self.admin.get("/api/state").json()["state"]
        bet={"rows":[row(names[0]),row(names[1])],"total":2,"extras":{}}
        projected=m.canonical_bet_for_scoring(bet,state)
        self.assertEqual(len(projected["rows"]),1)
        self.assertEqual(m.score(projected,state)["pts"],20)
        created=m.canonical_bet_for_scoring({"rows":[{**row(names[1]),"a":"Criar"}]},state)
        self.assertEqual(created["rows"][0]["a"],"Criar")
        self.assertEqual(decide(names[0],names[1],False).status_code,200)
        self.assertIn(m.norm(names[1]),self.admin.get("/api/state").json()["state"]["lockedPastas"])
        self.assertEqual(original(),before)

    def test_dev041_published_results_cannot_be_merged(self):
        names=["Segurança Pública","Ministério da Segurança Pública","Justiça e Segurança Pública"]
        current=self.admin.get("/api/state").json()
        rows=[{**self.row(name),"source":"Fonte sintética","structureConfirmed":True} for name in names]
        saved=self.admin.put("/api/state",json={"revision":current["revision"],
            "state":{**current["state"],"reference":names,"official":rows}})
        self.assertEqual(saved.status_code,200,saved.text)
        for index in (0,1):
            response=self.admin.post("/api/publish",json={"revision":self.center()["revision"],"index":index})
            self.assertEqual(response.status_code,200,response.text)
        before=self.admin.get("/api/state").json()
        for target,alias in ((names[0],names[1]),(names[1],names[0])):
            denied=self.admin.post("/api/ministry-review",json={"revision":before["revision"],
                "referenceId":m._reference_id(target),"name":alias,"approve":True})
            self.assertEqual(denied.status_code,409,denied.text)
        self.assertEqual(self.admin.get("/api/state").json(),before)

    def test_dev041_collective_projection_and_privacy(self):
        import json
        import sqlite3
        principal="Segurança Pública"
        variant="Ministério da Segurança Pública"
        distinct="Justiça e Segurança Pública"
        row=lambda name,person="Geraldo Alckmin": {**self.row(name,person),"party":"PSB"}
        published=[{**row(principal),"ministryAliases":[m.norm(variant)]},row(distinct)]
        state={"reference":[principal,variant,distinct],"official":published+[row(variant)],
               "published":published,"lockedPastas":[m.norm(principal),m.norm(variant),m.norm(distinct)]}
        with sqlite3.connect(":memory:") as c:
            c.execute("CREATE TABLE users (status TEXT, bet TEXT, draft TEXT)")
            bets=[[row(principal),row(variant),row(distinct)],
                  [row(variant),row(distinct)]]
            for rows in bets:
                c.execute("INSERT INTO users VALUES (?,?,?)",("active",json.dumps({"rows":rows}),None))
            c.execute("INSERT INTO users VALUES (?,?,?)",("inactive",json.dumps({"rows":bets[0]}),None))
            c.execute("INSERT INTO users VALUES (?,?,?)",("active",None,json.dumps({"rows":bets[0]})))
            result={x["ministry"]:x for x in m.collective_ministry_counts(c,state)}
            self.assertEqual(set(result),{principal,distinct})
            for name in (principal,distinct):
                self.assertEqual(result[name]["participantCount"],2)
                self.assertEqual(result[name]["titulars"],[{"name":"Geraldo Alckmin","count":2}])
            c.execute("INSERT INTO users VALUES (?,?,?)",("active",json.dumps({"rows":[row(principal,"Outro nome")]}),None))
            suppressed={x["ministry"]:x for x in m.collective_ministry_counts(c,state)}
            self.assertNotIn(principal,suppressed)
            self.assertIn(distinct,suppressed)
        with TestClient(m.app) as anonymous:
            self.assertEqual(anonymous.get("/api/collective-quotations").status_code,401)
        self.assertEqual(self.player.get("/api/collective-quotations").json(),{"ministries":[]})
        self.assertEqual(self.change("lock","Saúde").status_code,200)
        self.assertEqual(self.player.get("/api/collective-quotations").json(),{"ministries":[]})

    def test_exp004_native_trace_and_dev041_projection(self):
        principal="Segurança Pública"
        variant="Ministério da Segurança Pública"
        other="Justiça e Segurança Pública"
        row=lambda name,person="Geraldo Alckmin": {**self.row(name,person),"party":"PSB"}
        official={**row(principal),"source":"Fonte sintética","structureConfirmed":True,
                  "ministryAliases":[m.norm(variant)]}
        second={**row(other,"Outra pessoa"),"source":"Fonte sintética","structureConfirmed":True}
        state={"published":[official,second],"total":2,"final":True}
        bet={"rows":[row(principal),row(variant),row(other)],"total":2,"extras":{}}
        result=m.individual_apuration(bet,state)
        expected=m.score(m.canonical_bet_for_scoring(bet,state),state)["pts"]
        self.assertEqual(result["rawPoints"],expected)
        self.assertEqual(result["points"],max(0,expected))
        self.assertEqual(sum(r["points"] for r in result["rows"])+sum(e["points"] for e in result["generalCriteria"]),expected)
        self.assertEqual(sum(r["status"]=="not-counted" for r in result["rows"]),1)
        self.assertEqual(next(r for r in result["rows"] if r["original"]["n"]==principal)["points"],20)
        self.assertTrue(any(e["reason"]=="Titular em outra pasta" for r in result["rows"] for e in r["criteria"]))
        self.assertEqual(result["generalCriteria"][0]["points"],50)
        legacy=m.individual_apuration({"rows":[row(variant)],"total":2},state)
        self.assertEqual(legacy["rows"][0]["canonicalName"],principal)
        self.assertEqual(legacy["rows"][0]["points"],20)
        self.assertEqual(legacy["rows"][0]["original"]["n"],variant)
        wrong=m.individual_apuration({"rows":[{**row(principal,"Desconhecido"),"party":"PT","status":"Mantido","a":"Criar"}],"total":99},state)
        self.assertLess(wrong["rawPoints"],0)
        self.assertEqual(wrong["points"],0)
        self.assertEqual(wrong["floorAdjustment"],-wrong["rawPoints"])
        created={**official,"a":"Criar"}
        structural=m.individual_apuration({"rows":[{**row(principal),"a":"Criar"}]},{"published":[created]})
        self.assertTrue(any(e["criterion"]=="structure" and e["points"]==15 for e in structural["rows"][0]["criteria"]))

    def test_exp004_authenticated_own_bet_and_ranking(self):
        self.assertEqual(self.admin.get("/api/my-apuration").status_code,403)
        with TestClient(m.app) as anonymous:
            self.assertEqual(anonymous.get("/api/my-apuration").status_code,401)
        self.assertFalse(self.player.get("/api/my-apuration").json()["hasBet"])
        self.assertEqual(self.save([self.row("Justiça")]).status_code,200)
        current=self.admin.get("/api/state").json()
        published={**self.row("Justiça"),"source":"Fonte sintética","structureConfirmed":True}
        secret={**self.row("Saúde","Titular não publicado"),"source":"Fonte sintética","structureConfirmed":True}
        saved=self.admin.put("/api/state",json={"revision":current["revision"],"state":{**current["state"],"official":[published,secret]}})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.admin.post("/api/publish",json={"revision":saved.json()["revision"],"index":0}).status_code,200)
        result=self.player.get("/api/my-apuration")
        self.assertEqual(result.status_code,200,result.text)
        self.assertNotIn("Titular não publicado",result.text)
        self.assertEqual(result.json()["points"],self.player.get("/api/ranking").json()["ranking"][0]["pts"])
        self.assertEqual(result.json()["rows"][0]["points"],20)

    def test_exp004_residual_duplicate_identity_and_equivalence_lifecycle(self):
        import json
        from copy import deepcopy
        principal="Segurança Pública"
        variant="Ministério da Segurança Pública"
        other="Justiça e Segurança Pública"
        original=self.row(variant)
        bet={"rows":[original.copy(),original.copy(),self.row(other)],"total":2}
        before=deepcopy(bet)
        official={**self.row(principal),"source":"Fonte sintética","structureConfirmed":True}
        other_official={**self.row(other),"source":"Fonte sintética","structureConfirmed":True}
        state={"published":[official,other_official]}
        def projection(g,identity="account-a",p=bet):
            return m.individual_apuration(p,g,identity)
        def index(result):
            return {r["rowId"]:r for r in result["rows"]}
        initial=projection(state)
        ids=index(initial)
        self.assertEqual(len(ids),3)
        self.assertEqual(len({r["ministryId"] for r in initial["rows"]}),2)
        self.assertEqual(set(ids),set(index(projection(json.loads(json.dumps(state)),p=json.loads(json.dumps(bet))))))
        self.assertFalse(set(ids)&set(index(projection(state,"account-b"))))
        linked={"published":[{**official,"ministryAliases":[m.norm(variant)]},other_official]}
        approved=projection(linked)
        self.assertEqual(set(ids),set(index(approved)))
        self.assertEqual(sum(r["status"]=="not-counted" for r in approved["rows"]),1)
        self.assertEqual(approved["points"],m.score(m.canonical_bet_for_scoring(bet,linked),linked)["pts"])
        # Exact matches are projected before aliases and unmatched rows.
        # The distinct published ministry stays at index zero in this fixture.
        # Add an unrelated unpublished legacy row BEFORE the variants, and
        # publish it in both states only via finalization (not a new result).
        # Its final penalties are identical, but the approved alias moves ahead
        # of it, changing its projected index without changing its calculation.
        unaffected=self.row("Pasta legada independente")
        shifted_bet={**bet,"rows":[unaffected,*bet["rows"]]}
        initial_shift=projection({**state,"final":True},p=shifted_bet)
        approved_shift=projection({**linked,"final":True},p=shifted_bet)
        a=next(r for r in initial_shift["rows"] if r["original"]["n"]==unaffected["n"])
        b=next(r for r in approved_shift["rows"] if r["original"]["n"]==unaffected["n"])
        self.assertEqual(a["criteria"][0]["rowIndex"],1)
        self.assertEqual(b["criteria"][0]["rowIndex"],2)
        self.assertNotEqual(a["criteria"][0]["rowIndex"],b["criteria"][0]["rowIndex"])
        self.assertEqual(a["rowId"],b["rowId"])
        self.assertEqual(a["points"],b["points"])
        self.assertEqual([{k:v for k,v in e.items() if k!="rowIndex"} for e in a["criteria"]],
                         [{k:v for k,v in e.items() if k!="rowIndex"} for e in b["criteria"]])
        self.assertEqual(a["apurationRevisionId"],b["apurationRevisionId"])
        self.assertTrue(any(ids[k]["apurationRevisionId"]!=index(approved)[k]["apurationRevisionId"] for k in ids))
        self.assertEqual(index(projection(state)),ids)
        self.assertEqual(bet,before)

    def test_exp004_residual_history_privacy_and_irrelevant_revision(self):
        from copy import deepcopy
        principal="Segurança Pública"
        variant="Ministério da Segurança Pública"
        distinct="Justiça e Segurança Pública"
        current=self.admin.get("/api/state").json()
        rows=[{**self.row(n),"source":"Fonte sintética","structureConfirmed":True}
              for n in (principal,distinct)]
        saved=self.admin.put("/api/state",json={"revision":current["revision"],
            "state":{**current["state"],"reference":[principal,variant,distinct],"official":rows}})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.save([self.row(variant)]).status_code,200)
        original=self.player.get("/api/own").json()["state"]["bet"]
        published=self.admin.post("/api/publish",json={"revision":self.center()["revision"],"index":0})
        self.assertEqual(published.status_code,200,published.text)
        def apuration(client=self.player):
            r=client.get("/api/my-apuration")
            self.assertEqual(r.status_code,200,r.text)
            return r.json()
        initial=apuration()
        self.assertEqual(initial["equivalenceHistory"],[])
        def decide(approve):
            response=self.admin.post("/api/ministry-review",json={
                "revision":self.center()["revision"],"referenceId":m._reference_id(principal),
                "name":variant,"approve":approve})
            self.assertEqual(response.status_code,200,response.text)
        decide(True)
        approved=apuration()
        self.assertEqual(approved["rows"][0]["rowId"],initial["rows"][0]["rowId"])
        self.assertNotEqual(approved["apurationRevisionId"],initial["apurationRevisionId"])
        self.assertEqual([e["action"] for e in approved["equivalenceHistory"]],["approve"])
        self.assertEqual(approved["points"],self.player.get("/api/ranking").json()["ranking"][0]["pts"])
        # An unrelated lock changes the game revision but not the actual apuration.
        self.assertEqual(self.change("lock",distinct).status_code,200)
        unrelated=apuration()
        self.assertNotEqual(unrelated["revision"],approved["revision"])
        self.assertEqual(unrelated["apurationRevisionId"],approved["apurationRevisionId"])
        self.assertEqual(unrelated["rows"][0]["apurationRevisionId"],approved["rows"][0]["apurationRevisionId"])
        with TestClient(m.app) as other:
            registered=other.post("/api/register",json={"nick":"Outro participante",
                "password":"test-password-other","invite":"test-invite","ageConfirmed":True})
            self.assertEqual(registered.status_code,200,registered.text)
            own=other.get("/api/own").json()
            bet={"rows":[self.row("Justiça e Segurança Pública")],"total":2,"extras":{}}
            # Use an unrelated, unlocked reference by removing only its temporary lock.
            self.assertEqual(self.change("unlock",distinct).status_code,200)
            # Extras were locked on publication; use the isolated synthetic fixture
            # to represent a definitive legacy bet already recorded before publication.
            import json
            with m.connect() as c:
                c.execute("UPDATE users SET bet=? WHERE nick=?", (json.dumps(bet),"Outro participante"))
            observed=apuration(other)
            self.assertEqual(observed["equivalenceHistory"],[])
            self.assertNotEqual(observed["rows"][0]["rowId"],approved["rows"][0]["rowId"])
            self.assertNotIn(variant,json.dumps(observed,ensure_ascii=False))
        decide(False)
        revoked=apuration()
        self.assertEqual(revoked["rows"][0]["rowId"],initial["rows"][0]["rowId"])
        self.assertEqual([e["action"] for e in revoked["equivalenceHistory"]],["approve","revoke"])
        events=self.admin.get("/api/ministry-review-history").json()
        self.assertEqual(revoked["equivalenceHistory"],
            [{k:e[k] for k in ("at","action","name","official")} for e in events])
        self.assertEqual(self.player.get("/api/own").json()["state"]["bet"],original)
        self.assertIn(m.norm(variant),self.admin.get("/api/state").json()["state"]["lockedPastas"])
        # Reopen the client session against the same persistent synthetic database.
        with TestClient(m.app) as reopened:
            self.assertEqual(reopened.post("/api/login",json={"nick":"Participante",
                "password":"test-password-participant"}).status_code,200)
            self.assertEqual(apuration(reopened)["apurationRevisionId"],revoked["apurationRevisionId"])
            self.assertEqual(apuration(reopened)["rows"][0]["rowId"],revoked["rows"][0]["rowId"])

    def test_inf085_open_registration_preserves_conflicting_draft_and_locked_definitive(self):
        import json
        old=self.row("Justiça","Titular definitivo")
        opened=self.row("Saúde","Titular anterior")
        self.assertEqual(self.save([old,opened]).status_code,200)
        # Synthetic divergence predates the definitive lock.
        draft={"rows":[self.row("Justiça","Titular divergente"),self.row("Saúde","Titular novo")],"total":2,"extras":{}}
        with m.connect() as c:
            c.execute("UPDATE users SET draft=? WHERE nick='Participante'",(json.dumps(draft),))
        current=self.admin.get("/api/state").json()
        official={**old,"source":"Fonte sintética","structureConfirmed":True}
        saved=self.admin.put("/api/state",json={"revision":current["revision"],"state":{**current["state"],"official":[official]}})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.admin.post("/api/publish",json={"revision":saved.json()["revision"],"index":0}).status_code,200)
        before=self.player.get("/api/own").json()
        payload={"revision":before["revision"],"gameRevision":before["state"]["gameRevision"],"confirm":True,"bet":{**draft,"total":99,"extras":{"0":9}}}
        response=self.player.post("/api/own/register",json=payload)
        self.assertEqual(response.status_code,200,response.text)
        after=self.player.get("/api/own").json()
        self.assertEqual(after["state"]["draft"],before["state"]["draft"])
        self.assertEqual(after["state"]["bet"]["total"],before["state"]["bet"]["total"])
        self.assertEqual(after["state"]["bet"]["extras"],before["state"]["bet"]["extras"])
        self.assertEqual({r["n"]:r for r in after["state"]["bet"]["rows"]},{"Justiça":old,"Saúde":draft["rows"][1]})
        self.assertEqual(self.player.post("/api/own/register",json=payload).status_code,409)
        with TestClient(m.app) as reopened:
            login=reopened.post("/api/login",json={"nick":"Participante","password":"test-password-participant"})
            self.assertEqual(login.status_code,200,login.text)
            self.assertEqual(reopened.get("/api/own").json(),after)

    def test_inf085_unknown_name_rejection_preserves_draft_and_definitive(self):
        import json
        self.assertEqual(self.save([self.row("Justiça")]).status_code,200)
        with m.connect() as c:
            c.execute("UPDATE users SET draft=? WHERE nick='Participante'",(json.dumps({"rows":[self.row("Pasta desconhecida")],"total":2,"extras":{}}),))
        before=self.player.get("/api/own").json()
        self.assertNotIn(m.norm("Pasta desconhecida"),before["state"]["knownMinistryKeys"])
        payload={"revision":before["revision"],"gameRevision":before["state"]["gameRevision"],"confirm":True,"bet":before["state"]["draft"]}
        denied=self.player.post("/api/own/register",json=payload)
        self.assertEqual(denied.status_code,409,denied.text)
        self.assertIn("Pasta desconhecida",denied.json()["detail"])
        self.assertEqual(self.player.get("/api/own").json(),before)
        proposed=self.player.post("/api/ministry-proposals",json={"name":"Pasta desconhecida"})
        self.assertEqual(proposed.status_code,200,proposed.text)
        self.assertEqual(proposed.json()["status"],"pending")

    def test_inf085_first_registration_respects_preexisting_locks(self):
        current=self.admin.get("/api/state").json()
        official={**self.row("Justiça"),"source":"Fonte sintética","structureConfirmed":True}
        saved=self.admin.put("/api/state",json={"revision":current["revision"],"state":{**current["state"],"official":[official]}})
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.admin.post("/api/publish",json={"revision":saved.json()["revision"],"index":0}).status_code,200)
        before=self.player.get("/api/own").json()
        self.assertIsNone(before["state"]["bet"])
        payload={"revision":before["revision"],"gameRevision":before["state"]["gameRevision"],"confirm":True,
                 "bet":{"rows":[self.row("Justiça"),self.row("Saúde")],"total":99,"extras":{"0":9}}}
        response=self.player.post("/api/own/register",json=payload)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["bet"]["rows"],[self.row("Saúde")])
        self.assertEqual(response.json()["bet"]["total"],40)
        self.assertEqual(response.json()["bet"]["extras"],{})
        self.assertIsNone(self.player.get("/api/own").json()["state"]["draft"])

    def test_revision_confirmation_and_permissions(self):
        self.assertIn(self.player.get("/api/lock-center").status_code,(401,403))
        self.assertIn(self.player.post("/api/lock-center",json={
            "action":"lock_all","revision":0,"confirm":True}).status_code,(401,403))
        rev=self.center()["revision"]
        self.assertEqual(self.admin.post("/api/lock-center",json={
            "action":"lock_all","revision":rev,"confirm":False}).status_code,422)
        self.assertEqual(self.change("lock","Saúde").status_code,200)
        self.assertEqual(self.admin.post("/api/lock-center",json={
            "action":"lock_all","revision":rev,"confirm":True}).status_code,409)

    def test_audit_and_state_snapshot_do_not_clear_locks(self):
        self.assertEqual(self.change("lock","Saúde").status_code,200)
        self.assertEqual(self.change("lock_structure").status_code,200)
        before=self.center()
        op=before["operations"][0]
        self.assertEqual(op["actor"],"admin")
        self.assertGreater(op["at"],0)
        old=self.admin.get("/api/state").json()
        state={**old["state"],"temporaryLockedPastas":[],
               "temporaryStructureLock":False,"temporaryFullLock":False}
        saved=self.admin.put("/api/state",json={
            "revision":old["revision"],"state":state})
        self.assertEqual(saved.status_code,200,saved.text)
        now=self.center()
        self.assertTrue(now["structureLock"])
        self.assertEqual(now["temporaryBlocked"],1)


if __name__=="__main__":
    unittest.main()
