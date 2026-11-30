"""MEL-003: Radar editorial, provenance, history and legacy preservation.
Runs exclusively against a temporary SQLite database.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main as m


class RadarHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.previous_db=m.DB
        m.DB=Path(self.temp.name)/'radar.sqlite3'
        self.env=patch.dict(os.environ,{
            'INVITE_CODE':'local-test-invite',
            'ADMIN_USER':'local-test-admin',
            'ADMIN_PASSWORD':'local-admin-password-only',
            'COOKIE_SECURE':'0',
            'DELETION_LEDGER_REQUIRED':'0',
            'DELETION_LEDGER_PATH':''})
        self.env.start()
        self.client=TestClient(m.app)

    def tearDown(self):
        self.client.close()
        self.env.stop()
        m.DB=self.previous_db
        self.temp.cleanup()

    def initialize_competition(self, reference):
        admin=TestClient(m.app)
        try:
            login=admin.post('/api/login',json={
                'nick':'local-test-admin','password':'local-admin-password-only'})
            self.assertEqual(login.status_code,200,login.text)
            current=admin.get('/api/state').json()
            state={'reference':reference,'official':[],
                   'locked':False,'final':False,'total':40,'extras':{}}
            result=admin.put('/api/state',json={
                'revision':current['revision'],'state':state})
            self.assertEqual(result.status_code,200,result.text)
        finally:
            admin.close()

    def test_legacy_entries_preserved_without_backfilled_history(self):
        self.initialize_competition(['Educação'])
        client=TestClient(m.app)
        try:
            self.assertEqual(client.post('/api/login',json={
                'nick':'local-test-admin','password':'local-admin-password-only'}).status_code,200)
            # This legacy fixture predates MEL-003. The public /api/state writer
            # deliberately protects the Radar field against unrelated updates.
            # Seed only the isolated test database, never an external database.
            legacy={'ministry':'Educação','person':'Pessoa antiga',
                    'source':'Fonte legada','confidence':30,'updatedAt':1690000000}
            with m.connect() as conn:
                revision,state=m.game(conn)
                self.assertIsNotNone(state)
                # Initial setup may populate an empty MEL-003 history field.
                # Remove it explicitly to reproduce a genuinely legacy snapshot.
                state.pop('radarHistory',None)
                self.assertNotIn('radarHistory',state)
                state['radar']=[legacy]
                conn.execute('UPDATE game SET state=? WHERE id=1',
                             (m.json.dumps(state,ensure_ascii=False),))
                stored=m.json.loads(conn.execute(
                    'SELECT state FROM game WHERE id=1').fetchone()[0])
                self.assertEqual(stored['radar'],[legacy])
                self.assertNotIn('radarHistory',stored)
            previous=client.get('/api/radar').json()
            self.assertEqual(len(previous['entries']),1)
            self.assertEqual(previous['history'],[])
            addition=client.post('/api/radar',json={
                'revision':previous['revision'],'action':'add','ministry':'Saúde',
                'person':'Pessoa nova','source':'Jornal teste',
                'headline':'Notícia simulada','url':'https://example.org/noticia',
                'category':'speculation','confidence':45})
            self.assertEqual(addition.status_code,200,addition.text)
            data=addition.json()
            self.assertEqual(data['entries'][0],previous['entries'][0])
            self.assertEqual(len(data['history']),1)
            self.assertEqual(data['history'][0]['confidence'],45)
            self.assertEqual(data['entries'][1]['headline'],'Notícia simulada')
            self.assertEqual(data['entries'][1]['url'],'https://example.org/noticia')
            self.assertEqual(data['entries'][1]['category'],'speculation')
            self.assertTrue(data['entries'][1]['updatedAt'])
        finally:
            client.close()

    def test_edit_and_remove_keep_historical_events(self):
        self.initialize_competition(['Educação'])
        client=TestClient(m.app)
        try:
            client.post('/api/login',json={
                'nick':'local-test-admin','password':'local-admin-password-only'})
            before=client.get('/api/radar').json()
            base={'ministry':'Educação','person':'Nome sintético',
                  'source':'Jornal teste','headline':'Manchete',
                  'url':'https://example.org/noticia','category':'speculation'}
            first=client.post('/api/radar',json={**base,'action':'add',
                'revision':before['revision'],'confidence':30})
            self.assertEqual(first.status_code,200,first.text)
            first=first.json()
            uid=first['entries'][0]['id']
            update=client.post('/api/radar',json={**base,'action':'update','index':0,
                'revision':first['revision'],'confidence':55,'category':'official'})
            self.assertEqual(update.status_code,200,update.text)
            updated=update.json()
            self.assertEqual(updated['entries'][0]['id'],uid)
            self.assertEqual([x['confidence'] for x in updated['history']],[30,55])
            self.assertEqual(updated['entries'][0]['category'],'official')
            snapshot=client.get('/api/state').json()
            self.assertEqual(client.put('/api/state',json={
                'revision':snapshot['revision'],'state':snapshot['state']}).status_code,200)
            current_radar=client.get('/api/radar').json()
            self.assertEqual(len(current_radar['history']),2)
            self.assertGreater(current_radar['revision'],updated['revision'])
            # The unrelated /api/state write advanced the shared revision:
            # explicitly verify stale writes are still refused with HTTP 409.
            stale=client.post('/api/radar',json={
                'revision':updated['revision'],'action':'remove','index':0})
            self.assertEqual(stale.status_code,409,stale.text)
            self.assertEqual(client.get('/api/radar').json(),current_radar)
            removed=client.post('/api/radar',json={
                'revision':current_radar['revision'],'action':'remove','index':0})
            self.assertEqual(removed.status_code,200,removed.text)
            after=removed.json()
            self.assertEqual(after['entries'],[])
            self.assertEqual([x['action'] for x in after['history']],['add','update','remove'])
            self.assertEqual(client.get('/api/radar').json()['history'],after['history'])
        finally:
            client.close()

    def test_editorial_writes_require_admin_and_valid_https(self):
        self.initialize_competition(['Educação'])
        before=self.client.get('/api/radar').json()
        payload={'action':'add','revision':before['revision'],'ministry':'Educação',
                 'person':'Pessoa sintética','source':'Fonte teste',
                 'confidence':50,'url':'javascript:alert(1)'}
        self.assertIn(self.client.post('/api/radar',json=payload).status_code,(401,403))
        administrator=TestClient(m.app)
        try:
            self.assertEqual(administrator.post('/api/login',json={
                'nick':'local-test-admin','password':'local-admin-password-only'}).status_code,200)
            invalid=administrator.post('/api/radar',json=payload)
            self.assertEqual(invalid.status_code,422,invalid.text)
            bad_date=administrator.post('/api/radar',json={
                **payload,'url':'https://example.org/article','publishedAt':'2026-13-01'})
            self.assertEqual(bad_date.status_code,422,bad_date.text)
            self.assertEqual(administrator.get('/api/radar').json()['history'],[])
        finally:
            administrator.close()


if __name__=='__main__':
    unittest.main()
