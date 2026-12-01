"""GER-091-A: isolated administrative lock-center functional regression."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main as m


class LockCenterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.previous=m.DB
        m.DB=Path(self.tmp.name)/'lock-center.sqlite3'
        self.env=patch.dict(os.environ,{
            'ADMIN_USER':'synthetic-admin',
            'ADMIN_PASSWORD':'synthetic-password',
            'INVITE_CODE':'synthetic-invite',
            'COOKIE_SECURE':'0','DELETION_LEDGER_REQUIRED':'0',
            'DELETION_LEDGER_PATH':''})
        self.env.start()
        self.admin=TestClient(m.app)
        self.user=TestClient(m.app)
        self.assertEqual(self.admin.post('/api/login',json={
            'nick':'synthetic-admin','password':'synthetic-password'}).status_code,200)
        initial=self.admin.get('/api/state').json()
        self.assertEqual(self.admin.put('/api/state',json={
            'revision':initial['revision'],'state':{
                'reference':['Justiça','Saúde'],'official':[],
                'published':[],'locked':False,'final':False,'total':2,
                'extras':{}}}).status_code,200)
        self.assertEqual(self.user.post('/api/register',json={
            'nick':'Player','password':'synthetic-user-password',
            'invite':'synthetic-invite','ageConfirmed':True}).status_code,200)

    def tearDown(self):
        self.user.close()
        self.admin.close()
        self.env.stop()
        m.DB=self.previous
        self.tmp.cleanup()

    def row(self,name='Justiça',action='Manter',origin='',person='Alguém'):
        return {'n':name,'a':action,'origin':origin,'person':person,
                'party':'PT','status':'Novo titular'}

    def save(self,rows,register=True):
        own=self.user.get('/api/own').json()
        new={'nick':'Player','total':2,'extras':{},'rows':rows}
        previous=own['state']['bet']
        return self.user.put('/api/own',json={
            'revision':own['revision'],
            'state':{'draft':new,'bet':new if register else previous}})

    def center(self):
        result=self.admin.get('/api/lock-center')
        self.assertEqual(result.status_code,200,result.text)
        return result.json()

    def action(self,action,name='',confirm=True,revision=None):
        current=self.center()
        return self.admin.post('/api/lock-center',json={
            'revision':current['revision'] if revision is None else revision,
            'action':action,'name':name,'confirm':confirm})

    def test_auto_inventory_includes_reference_and_draft_only_names(self):
        self.assertEqual(self.save([self.row('Justiça')]).status_code,200)
        with m.connect() as conn:
            draft={'nick':'Player','total':2,'extras':{},
                   'rows':[self.row('Pasta Legada')]}
            conn.execute('UPDATE users SET draft=? WHERE nick=?',
                         (m.json.dumps(draft),'Player'))
        rows=self.center()['ministries']
        self.assertIn('Justiça',[r['name'] for r in rows])
        custom=next(r for r in rows if r['name']=='Pasta Legada')
        self.assertEqual(custom['participantCount'],1)
        self.assertIn('participant',custom['origins'])

    def test_individual_lock_unlock_guards_api_and_keeps_existing_data(self):
        original=self.row('Justiça')
        self.assertEqual(self.save([original]).status_code,200)
        locked=self.action('lock','Justiça')
        self.assertEqual(locked.status_code,200,locked.text)
        self.assertIn('justica',[r['key'] for r in self.center()['ministries']])
        self.assertIn('justica',self.user.get('/api/own').json()['state']['lockedPastas'])
        changed=self.save([{**original,'person':'Outro'}])
        self.assertEqual(changed.status_code,409,changed.text)
        self.assertEqual(self.user.get('/api/own').json()['state']['bet']['rows'],[original])
        released=self.action('unlock','Justiça')
        self.assertEqual(released.status_code,200,released.text)
        self.assertEqual(self.save([{**original,'person':'Outro'}]).status_code,200)

    def test_total_lock_is_reversible_without_unlocking_individual(self):
        original=self.row('Justiça')
        self.assertEqual(self.save([original]).status_code,200)
        self.assertEqual(self.action('lock','Justiça').status_code,200)
        self.assertEqual(self.action('lock_all').status_code,200)
        self.assertTrue(self.center()['temporaryFullLock'])
        self.assertTrue(self.user.get('/api/own').json()['state']['locked'])
        self.assertEqual(self.save([original]).status_code,409)
        self.assertEqual(self.action('unlock_all').status_code,200)
        center=self.center()
        self.assertFalse(center['temporaryFullLock'])
        self.assertTrue(next(x for x in center['ministries'] if x['key']=='justica')['blocked'])
        self.assertEqual(self.save([{**original,'person':'Outro'}]).status_code,409)
        self.assertEqual(self.action('unlock','Justiça').status_code,200)
        self.assertEqual(self.save([{**original,'person':'Outro'}]).status_code,200)

    def test_structure_lock_rejects_structural_change_but_allows_person_edit(self):
        original=self.row('Justiça')
        self.assertEqual(self.save([original]).status_code,200)
        self.assertEqual(self.action('lock_structure').status_code,200)
        self.assertTrue(self.user.get('/api/own').json()['state']['structureLocked'])
        self.assertEqual(self.save([{**original,'person':'Nome corrigido'}]).status_code,200)
        for row in ({**original,'a':'Renomear'},
                    {**original,'n':'Saúde'},
                    {**original,'origin':'Saúde'}):
            with self.subTest(row=row):
                self.assertEqual(self.save([row]).status_code,409)
        self.assertEqual(self.action('unlock_structure').status_code,200)
        self.assertEqual(self.save([{**original,'a':'Renomear'}]).status_code,200)

    def test_structure_lock_rejects_admin_edits_and_keeps_ordinary_controls(self):
        self.assertEqual(self.action('lock_structure').status_code,200)
        before=self.admin.get('/api/state').json()
        changed_reference=self.admin.put('/api/state',json={
            'revision':before['revision'],
            'state':{**before['state'],'reference':['Justiça','Saúde','Nova pasta']}})
        self.assertEqual(changed_reference.status_code,409,changed_reference.text)
        candidate={**self.row('Nova pasta'),'source':'Fonte experimental',
                   'structureConfirmed':True}
        changed_official=self.admin.put('/api/state',json={
            'revision':before['revision'],
            'state':{**before['state'],'official':[candidate]}})
        self.assertEqual(changed_official.status_code,409,changed_official.text)
        nonstructural=self.admin.put('/api/state',json={
            'revision':before['revision'],
            'state':{**before['state'],'total':3}})
        self.assertEqual(nonstructural.status_code,200,nonstructural.text)
        self.assertEqual(self.admin.get('/api/state').json()['state']['reference'],
                         ['Justiça','Saúde'])
        self.assertEqual(self.action('unlock_structure').status_code,200)

    def test_published_and_legacy_locks_cannot_be_undone(self):
        state=self.admin.get('/api/state').json()
        candidate={**self.row('Justiça'),'source':'Fonte experimental',
                   'structureConfirmed':True}
        self.assertEqual(self.admin.put('/api/state',json={
            'revision':state['revision'],
            'state':{**state['state'],'official':[candidate]}}).status_code,200)
        current=self.admin.get('/api/state').json()
        published=self.admin.post('/api/publish',json={
            'revision':current['revision'],'index':0})
        self.assertEqual(published.status_code,200,published.text)
        self.assertEqual(self.action('unlock','Justiça').status_code,409)
        self.assertEqual(self.action('unlock_all').status_code,200)
        self.assertTrue(next(x for x in self.center()['ministries']
                             if x['key']=='justica')['definitive'])

    def test_lock_center_requires_admin_confirmation_and_fresh_revision(self):
        self.assertIn(self.user.get('/api/lock-center').status_code,(401,403))
        self.assertIn(self.user.post('/api/lock-center',json={
            'revision':0,'action':'lock_all','confirm':True}).status_code,(401,403))
        self.assertEqual(self.action('lock_all',confirm=False).status_code,422)
        snapshot=self.center()
        self.assertEqual(self.action('lock_all').status_code,200)
        stale=self.action('unlock_all',revision=snapshot['revision'])
        self.assertEqual(stale.status_code,409,stale.text)
        self.assertTrue(self.center()['temporaryFullLock'])

    def test_alias_group_lock_cannot_be_bypassed_through_canonical_name(self):
        original=self.row('Justiça')
        self.assertEqual(self.save([original]).status_code,200)
        state=self.admin.get('/api/state').json()
        record={**original,'source':'Fonte experimental','structureConfirmed':True}
        self.assertEqual(self.admin.put('/api/state',json={
            'revision':state['revision'],
            'state':{**state['state'],'official':[record]}}).status_code,200)
        alias='Secretaria Nacional de Justiça'
        self.assertEqual(self.user.post('/api/ministry-proposals',json={
            'name':alias}).status_code,200)
        current=self.admin.get('/api/state').json()
        reviewed=self.admin.post('/api/ministry-review',json={
            'revision':current['revision'],'official':'Justiça',
            'name':alias,'approve':True})
        self.assertEqual(reviewed.status_code,200,reviewed.text)
        self.assertEqual(self.action('lock',alias).status_code,200)
        reported=self.center()['ministries']
        self.assertTrue(next(r for r in reported if r['key']=='justica')['blocked'])
        self.assertTrue(next(r for r in reported if r['key']==m.norm(alias))['blocked'])
        self.assertEqual(self.save([{**original,'person':'Novo nome'}]).status_code,409)
        self.assertEqual(self.action('unlock',alias).status_code,200)
        self.assertEqual(self.save([{**original,'person':'Novo nome'}]).status_code,200)

    def test_audit_has_timestamp_actor_and_action(self):
        self.assertEqual(self.action('lock','Saúde').status_code,200)
        report=self.center()
        event=report['operations'][0]
        self.assertEqual(event['action'],'lock_center_lock')
        self.assertEqual(event['actor'],'admin')
        self.assertEqual(event['ministry'],'saude')
        self.assertIsInstance(event['at'],int)
        self.assertGreater(event['at'],0)

    def test_admin_state_write_cannot_clear_temporary_locks(self):
        self.assertEqual(self.action('lock','Saúde').status_code,200)
        self.assertEqual(self.action('lock_structure').status_code,200)
        state=self.admin.get('/api/state').json()
        modified={**state['state'],'temporaryLockedPastas':[],
                  'temporaryFullLock':False,'temporaryStructureLock':False}
        self.assertEqual(self.admin.put('/api/state',json={
            'revision':state['revision'],'state':modified}).status_code,200)
        center=self.center()
        self.assertTrue(center['structureLock'])
        self.assertTrue(next(x for x in center['ministries']
                             if x['key']=='saude')['blocked'])


if __name__=='__main__':
    unittest.main()
