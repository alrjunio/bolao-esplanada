"""GER-088-A: official write and user-approved ministry equivalences, isolated SQLite."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main as m
from app.scoring import score


class OfficialMinistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.old_db=m.DB
        m.DB=Path(self.temp.name)/'isolated.sqlite3'
        self.patch=patch.dict(os.environ,{
            'ADMIN_USER':'trial-admin',
            'ADMIN_PASSWORD':'local-test-password',
            'INVITE_CODE':'test-invite','COOKIE_SECURE':'0',
            'DELETION_LEDGER_REQUIRED':'0','DELETION_LEDGER_PATH':''})
        self.patch.start()
        self.client=TestClient(m.app)
        self.admin=TestClient(m.app)
        login=self.admin.post('/api/login',json={'nick':'trial-admin','password':'local-test-password'})
        self.assertEqual(login.status_code,200,login.text)
        initial=self.admin.get('/api/state').json()
        payload={'revision':initial['revision'],
                 'state':{'reference':['Justiça'],'official':[],'published':[],
                          'locked':False,'final':False,'total':2,'extras':{}}}
        created=self.admin.put('/api/state',json=payload)
        self.assertEqual(created.status_code,200,created.text)

    def tearDown(self):
        self.client.close()
        self.admin.close()
        self.patch.stop()
        m.DB=self.old_db
        self.temp.cleanup()

    def register_bet(self,nick,rows,legacy=False):
        client=TestClient(m.app)
        response=client.post('/api/register',json={
            'nick':nick,'password':'local-player-password',
            'invite':'test-invite','ageConfirmed':True})
        self.assertEqual(response.status_code,200,response.text)
        info=client.get('/api/own').json()
        bet={'nick':nick,'rows':rows,'total':2,'extras':{}}
        if legacy:
            # Simulate an existing pre-P0 bet in the isolated test database.
            # The production API must NOT accept new unknown names without review.
            with m.connect() as db:
                db.execute('UPDATE users SET draft=?,bet=? WHERE nick=?',
                           (m.json.dumps(bet),m.json.dumps(bet),nick))
        else:
            saved=client.put('/api/own',json={'revision':info['revision'],
                                             'state':{'draft':bet,'bet':bet}})
            self.assertEqual(saved.status_code,200,saved.text)
        client.close()

    def row(self,name,action='Criar',origin='Justiça',person='Geraldo Alckmin'):
        return {'n':name,'a':action,'origin':origin,'person':person,
                'party':'PSB','status':'Novo titular'}

    def save_official(self,name,action='Criar',origin='Justiça'):
        state=self.admin.get('/api/state').json()
        official=state['state'].get('official',[])
        entry={**self.row(name,action,origin),'source':'Fonte de teste (não oficial)',
               'structureConfirmed':True}
        stored=self.admin.put('/api/state',json={
            'revision':state['revision'],
            'state':{**state['state'],'official':[ *official,entry ]}})
        self.assertEqual(stored.status_code,200,stored.text)
        return stored

    def publish_official(self,index=0):
        state=self.admin.get('/api/state').json()
        published=self.admin.post('/api/publish',json={'revision':state['revision'],'index':index})
        self.assertEqual(published.status_code,200,published.text)
        return published

    def test_created_ministry_not_in_reference_or_participants_can_be_saved(self):
        self.save_official('Segurança Pública')
        self.save_official('Ministério Experimental Inédito')
        rows=self.admin.get('/api/state').json()['state']['official']
        self.assertEqual([r['n'] for r in rows],
                         ['Segurança Pública','Ministério Experimental Inédito'])
        self.assertEqual(rows[0]['origin'],'Justiça')

    def test_ministry_review_requires_explicit_approval_and_preserves_original_bet(self):
        self.register_bet('PlayerOne',[self.row('Secretaria Estadual de Seguranca Publica')],legacy=True)
        self.save_official('Secretaria de Segurança Pública')
        self.publish_official()
        proposed=self.admin.get('/api/ministry-review')
        self.assertEqual(proposed.status_code,200,proposed.text)
        candidate=next(x for x in proposed.json() if x['name']=='Secretaria Estadual de Seguranca Publica')
        self.assertFalse(candidate['approved'])
        # No unofficial name is matched before an explicit decision.
        before=self.admin.get('/api/ranking')
        self.assertEqual(before.status_code,200,before.text)
        before_points=before.json()['ranking'][0]['pts']
        state=self.admin.get('/api/state').json()
        approved=self.admin.post('/api/ministry-review',json={
            'revision':state['revision'],
            'official':'Secretaria de Segurança Pública',
            'name':'Secretaria Estadual de Seguranca Publica','approve':True})
        self.assertEqual(approved.status_code,200,approved.text)
        after_rank=self.admin.get('/api/ranking')
        self.assertEqual(after_rank.status_code,200,after_rank.text)
        self.assertGreater(after_rank.json()['ranking'][0]['pts'],before_points)
        with m.connect() as db:
            raw=db.execute("SELECT bet FROM users WHERE nick='PlayerOne'").fetchone()[0]
        self.assertEqual(m.json.loads(raw)['rows'][0]['n'],'Secretaria Estadual de Seguranca Publica')
        self.assertIn(m.norm('Secretaria Estadual de Seguranca Publica'),
                      self.admin.get('/api/state').json()['state']['published'][0]['ministryAliases'])
        self.assertIn(m.norm('Secretaria Estadual de Seguranca Publica'),
                      self.admin.get('/api/state').json()['state']['lockedPastas'])
        fresh=self.admin.get('/api/state').json()
        stale=self.admin.post('/api/ministry-review',json={
            'revision':state['revision'],
            'official':'Secretaria de Segurança Pública',
            'name':'Secretaria Estadual de Seguranca Publica','approve':False})
        self.assertEqual(stale.status_code,409)
        revoked=self.admin.post('/api/ministry-review',json={
            'revision':fresh['revision'],
            'official':'Secretaria de Segurança Pública',
            'name':'Secretaria Estadual de Seguranca Publica','approve':False})
        self.assertEqual(revoked.status_code,200,revoked.text)
        latest=self.admin.get('/api/state').json()['state']
        self.assertIn(m.norm('Secretaria Estadual de Seguranca Publica'),
                      latest['published'][0]['ministryRejected'])
        self.assertEqual(self.admin.get('/api/ranking').json()['ranking'][0]['pts'],before_points)
        # Rejecting equivalence must not silently reopen the published lock.
        self.assertIn(m.norm('Secretaria Estadual de Seguranca Publica'),
                      latest['lockedPastas'])

    def test_equivalent_names_score_once_with_no_scoring_engine_changes(self):
        # Register before publishing: published ministries become locked.
        self.register_bet('PlayerTwo',[
            self.row('Segurança Pública'),
            self.row('Secretaria de Seguranca Publica'),
            self.row('Justiça e Segurança')],legacy=True)
        self.save_official('Segurança Pública')
        self.publish_official()
        before=self.admin.get('/api/state').json()
        # A distinct alternative name requires an explicit admin equivalence.
        aliases=[m.norm('Secretaria de Seguranca Publica')]
        state=before['state']
        state['published'][0]['ministryAliases']=aliases
        # Local in-memory scoring view only; no persisted bet mutation.
        bet={'rows':[self.row('Segurança Pública'),
                     self.row('Secretaria de Seguranca Publica'),
                     self.row('Justiça e Segurança')],'total':2,'extras':{}}
        resolved=m.canonical_bet_for_scoring(bet,state)
        self.assertEqual(len([r for r in resolved['rows']
                          if m.norm(r['n'])==m.norm('Segurança Pública')]),1)
        # Scoring is applied to the projection and not twice to the equivalent.
        one={'rows':[self.row('Segurança Pública'),
                     self.row('Justiça e Segurança')],'total':2,'extras':{}}
        self.assertEqual(score(resolved,state),score(one,state))
        self.assertEqual(len(bet['rows']),3)

    def test_preview_is_read_only_and_does_not_publish_or_lock(self):
        self.register_bet('PreviewParticipant',[self.row('Segurança Pública')],legacy=True)
        self.save_official('Segurança Pública')
        before=self.admin.get('/api/state').json()
        report=self.admin.get('/api/official-preview?index=0')
        self.assertEqual(report.status_code,200,report.text)
        summary=report.json()
        self.assertTrue(summary['previewOnly'])
        self.assertEqual(summary['participants'],1)
        self.assertEqual(summary['affected'],1)
        self.assertGreater(summary['projectedPoints'],summary['currentPoints'])
        after=self.admin.get('/api/state').json()
        self.assertEqual(after,before)
        self.assertEqual(after['state'].get('published',[]),[])
        self.assertEqual(after['state'].get('lockedPastas',[]),[])

    def make_player(self,nick):
        player=TestClient(m.app)
        registered=player.post('/api/register',json={
            'nick':nick,'password':'local-player-password',
            'invite':'test-invite','ageConfirmed':True})
        self.assertEqual(registered.status_code,200,registered.text)
        return player

    def submit_rows(self,player,rows,draft_only=False):
        current=player.get('/api/own').json()
        state={'nick':current['state']['nick'],'rows':rows,'total':2,'extras':{}}
        previous=current['state']['bet']
        return player.put('/api/own',json={'revision':current['revision'],
                  'state':{'draft':state,'bet':previous if draft_only else state}})

    def approve_new_distinct_name(self,player,name):
        proposed=player.post('/api/ministry-proposals',json={'name':name})
        self.assertEqual(proposed.status_code,200,proposed.text)
        revision=self.admin.get('/api/state').json()['revision']
        approved=self.admin.post('/api/ministry-proposal-review',json={
            'revision':revision,'name':name,'decision':'distinct'})
        self.assertEqual(approved.status_code,200,approved.text)

    def test_direct_api_rejects_locked_edit_delete_and_rename(self):
        player=self.make_player('DirectLock')
        try:
            original=self.row('Justiça',action='Manter')
            saved=self.submit_rows(player,[original])
            self.assertEqual(saved.status_code,200,saved.text)
            self.save_official('Justiça',action='Manter')
            self.publish_official()
            cases=[
                [],
                [{**original,'person':'Pessoa alterada'}],
                [{**original,'n':'Justiça Renomeada'}],
                [{**original,'a':'Renomear','origin':'Justiça'}],
                [original,{**self.row('Justiça',action='Criar'),'n':'Justica'}],
            ]
            for rows in cases:
                with self.subTest(rows=rows):
                    # Deleting or duplicating an existing locked row is tested
                    # through the draft API path to bypass strict bet shape checks.
                    result=self.submit_rows(player,rows,draft_only=(not rows or len(rows)>1))
                    self.assertEqual(result.status_code,409,result.text)
            after=player.get('/api/own').json()
            self.assertEqual(after['state']['bet']['rows'],[original])
        finally:player.close()

    def test_structural_origin_cannot_bypass_locked_pasta(self):
        player=self.make_player('DirectStructural')
        try:
            self.approve_new_distinct_name(player,'Saúde')
            original=self.row('Justiça',action='Manter')
            self.assertEqual(self.submit_rows(player,[original]).status_code,200)
            self.save_official('Justiça',action='Manter')
            self.publish_official()
            for action in ('Criar','Extinguir','Fundir','Dividir','Renomear'):
                with self.subTest(action=action):
                    candidate=self.row('Saúde',action=action,origin='Justiça')
                    request=self.submit_rows(player,[original,candidate])
                    self.assertEqual(request.status_code,409,request.text)
                    # An unreviewed alternate spelling of the locked origin
                    # must also be rejected even for a recognised new ministry.
                    disguised={**candidate,'origin':'Ministerio da Justica'}
                    disguised_response=self.submit_rows(player,[original,disguised])
                    self.assertEqual(disguised_response.status_code,409,disguised_response.text)
            self.assertEqual(player.get('/api/own').json()['state']['bet']['rows'],[original])
        finally:player.close()

    def test_unknown_names_require_proposal_then_admin_can_approve_distinct(self):
        player=self.make_player('DistinctProposal')
        try:
            candidate=self.row('Instituto de Transportes')
            refused=self.submit_rows(player,[candidate])
            self.assertEqual(refused.status_code,409,refused.text)
            refused_draft=self.submit_rows(player,[candidate],draft_only=True)
            self.assertEqual(refused_draft.status_code,409,refused_draft.text)
            self.assertIsNone(player.get('/api/own').json()['state']['bet'])
            self.approve_new_distinct_name(player,'Instituto de Transportes')
            saved=self.submit_rows(player,[candidate])
            self.assertEqual(saved.status_code,200,saved.text)
            self.assertEqual(player.get('/api/own').json()['state']['bet']['rows'],[candidate])
        finally:player.close()

    def test_pending_proposal_has_no_competitive_effect_and_rejection_blocks(self):
        player=self.make_player('PendingProposal')
        try:
            name='Secretaria do Interior'
            before=self.admin.get('/api/ranking')
            self.assertEqual(before.status_code,200)
            self.assertEqual(player.post('/api/ministry-proposals',json={'name':name}).status_code,200)
            after=self.admin.get('/api/ranking')
            self.assertEqual(before.json(),after.json())
            self.assertIsNone(player.get('/api/own').json()['state']['bet'])
            self.assertEqual(self.submit_rows(player,[self.row(name)]).status_code,409)
            current=self.admin.get('/api/state').json()
            rejected=self.admin.post('/api/ministry-proposal-review',json={
                'revision':current['revision'],'name':name,'decision':'reject'})
            self.assertEqual(rejected.status_code,200,rejected.text)
            self.assertEqual(self.submit_rows(player,[self.row(name)]).status_code,409)
        finally:player.close()

    def test_explicit_alias_of_locked_ministry_cannot_be_submitted(self):
        player=self.make_player('AliasProposal')
        try:
            self.save_official('Justiça',action='Manter')
            self.publish_official()
            alias='Ministério da Justiça Nacional'
            proposed=player.post('/api/ministry-proposals',json={'name':alias})
            self.assertEqual(proposed.status_code,200,proposed.text)
            pending=self.admin.get('/api/ministry-proposals')
            self.assertEqual(pending.status_code,200,pending.text)
            self.assertTrue(any(p['name']==alias for p in pending.json()))
            revision=self.admin.get('/api/state').json()['revision']
            approval=self.admin.post('/api/ministry-review',json={
                'revision':revision,'official':'Justiça',
                'name':alias,'approve':True})
            self.assertEqual(approval.status_code,200,approval.text)
            state=self.admin.get('/api/state').json()['state']
            self.assertIn(m.norm(alias),state['lockedPastas'])
            attempted=self.submit_rows(player,[self.row(alias)])
            self.assertEqual(attempted.status_code,409,attempted.text)
            self.assertIsNone(player.get('/api/own').json()['state']['bet'])
        finally:player.close()

    def test_locked_alias_from_old_bet_cannot_be_modified_or_duplicated(self):
        self.register_bet('LegacyAlias',[self.row('Secretaria de Justiça')],legacy=True)
        self.save_official('Justiça',action='Manter')
        self.publish_official()
        revision=self.admin.get('/api/state').json()['revision']
        approved=self.admin.post('/api/ministry-review',json={
            'revision':revision,'official':'Justiça',
            'name':'Secretaria de Justiça','approve':True})
        self.assertEqual(approved.status_code,200,approved.text)
        player=TestClient(m.app)
        try:
            self.assertEqual(player.post('/api/login',json={
                'nick':'LegacyAlias','password':'local-player-password'}).status_code,200)
            original=self.row('Secretaria de Justiça')
            self.assertEqual(self.submit_rows(player,[original]).status_code,200)
            for rows in ([{**original,'party':'PT'}],[original,original],[]):
                with self.subTest(rows=rows):
                    self.assertEqual(self.submit_rows(player,rows,draft_only=(len(rows)!=1)).status_code,409)
            self.assertEqual(player.get('/api/own').json()['state']['bet']['rows'],[original])
        finally:player.close()

    def test_pending_legacy_guess_has_no_competitive_effect(self):
        self.register_bet('LegacyUnreviewed',[self.row('Ministério Pendente')],legacy=True)
        player=TestClient(m.app)
        try:
            login=player.post('/api/login',json={
                'nick':'LegacyUnreviewed','password':'local-player-password'})
            self.assertEqual(login.status_code,200,login.text)
            response=player.post('/api/ministry-proposals',json={'name':'Ministério Pendente'})
            self.assertEqual(response.status_code,200,response.text)
            state=self.admin.get('/api/state').json()['state']
            projected={**state,'final':True,'total':2}
            raw={'rows':[self.row('Ministério Pendente')],'total':2,'extras':{}}
            pending=m.canonical_bet_for_scoring(raw,projected)
            self.assertEqual(pending['rows'],[])
            self.assertEqual(score(pending,projected),
                             score({'rows':[],'total':2,'extras':{}},projected))
            with m.connect() as db:
                stored=db.execute(
                    "SELECT bet FROM users WHERE nick='LegacyUnreviewed'").fetchone()[0]
            self.assertEqual(m.json.loads(stored)['rows'][0]['n'],'Ministério Pendente')
        finally:player.close()

    def test_admin_state_put_cannot_erase_proposal_or_approved_distinct_names(self):
        player=self.make_player('StateProtect')
        try:
            self.approve_new_distinct_name(player,'Pasta Distinta')
            self.assertEqual(player.post('/api/ministry-proposals',
                                         json={'name':'Pasta Ainda Pendente'}).status_code,200)
            before=self.admin.get('/api/state').json()
            mutated={**before['state'],'ministryApprovedDistinct':[],
                     'ministryProposals':[]}
            saved=self.admin.put('/api/state',json={
                'revision':before['revision'],'state':mutated})
            self.assertEqual(saved.status_code,200,saved.text)
            after=self.admin.get('/api/state').json()['state']
            self.assertIn(m.norm('Pasta Distinta'),after['ministryApprovedDistinct'])
            self.assertTrue(any(p['status']=='pending' for p in after['ministryProposals']))
        finally:player.close()

    def test_reject_conflicting_reference_and_distinct_alias_decisions(self):
        player=self.make_player('AliasConflict')
        try:
            self.approve_new_distinct_name(player,'Saúde')
            self.save_official('Segurança Pública')
            self.register_bet('KnownReference',[self.row('Justiça')])
            self.register_bet('KnownDistinct',[self.row('Saúde')])
            state=self.admin.get('/api/state').json()
            for forbidden in ('Justiça','Saúde'):
                with self.subTest(name=forbidden):
                    decision=self.admin.post('/api/ministry-review',json={
                        'revision':state['revision'],
                        'official':'Segurança Pública',
                        'name':forbidden,'approve':True})
                    self.assertEqual(decision.status_code,409,decision.text)
            self.assertEqual(self.admin.get('/api/state').json(),state)
        finally:player.close()

    def test_prepublication_lock_extends_to_explicit_approved_alias(self):
        player=self.make_player('AliasPrelock')
        try:
            self.save_official('Segurança Pública')
            proposed=player.post('/api/ministry-proposals',json={
                'name':'Secretaria de Segurança'})
            self.assertEqual(proposed.status_code,200,proposed.text)
            revision=self.admin.get('/api/state').json()['revision']
            approved=self.admin.post('/api/ministry-review',json={
                'revision':revision,'official':'Segurança Pública',
                'name':'Secretaria de Segurança','approve':True})
            self.assertEqual(approved.status_code,200,approved.text)
            latest=self.admin.get('/api/state').json()
            locked=self.admin.post('/api/lock-pasta',json={
                'revision':latest['revision'],'names':['Segurança Pública']})
            self.assertEqual(locked.status_code,200,locked.text)
            blocked=self.submit_rows(player,[self.row('Secretaria de Segurança')])
            self.assertEqual(blocked.status_code,409,blocked.text)
            self.assertIsNone(player.get('/api/own').json()['state']['bet'])
        finally:player.close()

    def test_structural_actions_keep_original_data_and_validated_revisions(self):
        for action in ('Criar','Extinguir','Fundir','Dividir','Renomear'):
            with self.subTest(action=action):
                state=self.admin.get('/api/state').json()
                entry={**self.row('Pasta '+action,action),'source':'Fonte experimental',
                       'structureConfirmed':True}
                response=self.admin.put('/api/state',json={
                    'revision':state['revision'],
                    'state':{**state['state'],'official':state['state']['official']+[entry]}})
                self.assertEqual(response.status_code,200,response.text)
                stale=self.admin.put('/api/state',json={
                    'revision':state['revision'],
                    'state':{**state['state'],'official':[entry]}})
                self.assertEqual(stale.status_code,409,stale.text)
        result=self.admin.get('/api/state').json()['state']
        self.assertEqual(len(result['official']),5)
        self.assertEqual(result['reference'],['Justiça'])


if __name__=='__main__':
    unittest.main()
