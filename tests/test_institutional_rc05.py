"""RC-05 regression: express adult registration, purge history and restore reconciliation."""
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException, Request, Response
from pydantic import ValidationError
from app import main as m


class InstitutionalCorrections(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old_db=m.DB
        root=Path(self.tmp.name)
        m.DB=root/'app'/'bolao.sqlite3'
        self.ledger=root/'private'/'deletions.sqlite3'
        self.ledger.parent.mkdir()
        with sqlite3.connect(self.ledger) as c:
            c.execute('CREATE TABLE tombstones (fingerprint TEXT PRIMARY KEY, created INTEGER NOT NULL)')
        self.environment=patch.dict(os.environ,{
            'DELETION_LEDGER_PATH':str(self.ledger),
            'DELETION_LEDGER_KEY':'test-only-unique-secret-more-than-32-chars',
            'DELETION_LEDGER_REQUIRED':'1',
            'INVITE_CODE':'test-invite',
            'ADMIN_USER':'admin-test'
        })
        self.environment.start()

    def tearDown(self):
        self.environment.stop()
        m.DB=self.old_db
        self.tmp.cleanup()

    @staticmethod
    def request():
        return Request({'type':'http','method':'POST','path':'/api/register','headers':[],
                        'query_string':b'', 'client':('127.0.0.1',1234),'server':('localhost',80),'scheme':'http'})

    def register(self,nick,confirmed):
        return m.register(m.Login(nick=nick,password='example-valid-password',
                                  invite='test-invite',ageConfirmed=confirmed),
                          Response(),self.request())

    def test_age_confirmation_required_and_strict(self):
        with self.assertRaises(HTTPException) as error:
            self.register('Adult',False)
        self.assertEqual(error.exception.status_code,422)
        with self.assertRaises(ValidationError):
            m.Login(nick='Adult',password='example-valid-password',
                    ageConfirmed='yes')
        self.assertEqual(self.register('Adult',True)['role'],'participant')
        with m.connect() as c:
            self.assertGreater(c.execute("SELECT age_confirmed_at FROM users WHERE nick='Adult'").fetchone()[0],0)

    def test_purge_scrubs_bet_history_and_legacy_players(self):
        self.register('RemoveMe',True)
        with m.connect() as c:
            uid=c.execute("SELECT id FROM users WHERE nick='RemoveMe'").fetchone()[0]
            bet=dict(nick='RemoveMe',total=40,rows=[],extras={})
            c.execute('INSERT INTO audit(ts,action,detail) VALUES(1,?,?)',
                      ('bet_update',json.dumps({'uid':uid,'bet':bet})))
            c.execute('INSERT INTO audit(ts,action,detail) VALUES(1,?,?)',
                      ('public',json.dumps({'message':'unrelated'})))
            state=dict(reference=['Educação'],official=[],players=[bet,dict(nick='KeepMe',rows=[])])
            c.execute('INSERT INTO game VALUES (1,0,?)',(json.dumps(state),))
        m.manage(uid,{'action':'delete'})
        m.manage(uid,{'action':'purge','confirm':'EXCLUIR'})
        with m.connect() as c:
            self.assertIsNone(c.execute('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone())
            audit=' '.join(str(v[0]) for v in c.execute('SELECT detail FROM audit'))
            self.assertNotIn('RemoveMe',audit)
            self.assertNotIn('"uid": '+str(uid),audit)
            self.assertIn('unrelated',audit)
            state=json.loads(c.execute('SELECT state FROM game WHERE id=1').fetchone()[0])
            self.assertEqual([p['nick'] for p in state['players']],['KeepMe'])
        with sqlite3.connect(self.ledger) as ledger:
            self.assertEqual(ledger.execute('SELECT COUNT(*) FROM tombstones').fetchone()[0],1)

    def test_old_backup_does_not_resurrect_purged_account(self):
        self.register('OldUser',True)
        self.register('KeepUser',True)
        old_backup=Path(self.tmp.name)/'old.sqlite3'
        with m.connect() as c:
            doomed=c.execute("SELECT id FROM users WHERE nick='OldUser'").fetchone()[0]
            c.execute('INSERT INTO sessions VALUES(?,?,?)',('historic-session',doomed,9999999999))
        with sqlite3.connect(m.DB) as src, sqlite3.connect(old_backup) as dst:
            src.backup(dst)
        with m.connect() as c:
            doomed=c.execute("SELECT id FROM users WHERE nick='OldUser'").fetchone()[0]
        m.manage(doomed,{'action':'delete'})
        m.manage(doomed,{'action':'purge','confirm':'EXCLUIR'})
        shutil.copyfile(old_backup,m.DB)
        # Every read or login through connect() first reconciles tombstones.
        with m.connect() as c:
            self.assertEqual(c.execute('SELECT nick FROM users ORDER BY nick').fetchall(),[('KeepUser',)])
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertIsNone(c.execute("SELECT uid FROM sessions WHERE token='historic-session'").fetchone())

    def test_password_rotation_then_restore_old_backup(self):
        self.register('RotatedUser',True)
        snapshot=Path(self.tmp.name)/'before-password-change.sqlite3'
        with sqlite3.connect(m.DB) as src, sqlite3.connect(snapshot) as dst:
            src.backup(dst)
        with m.connect() as c:
            uid=c.execute("SELECT id FROM users WHERE nick='RotatedUser'").fetchone()[0]
        m.manage(uid,{'action':'password','password':'a-different-password-2026'})
        m.manage(uid,{'action':'delete'})
        m.manage(uid,{'action':'purge','confirm':'EXCLUIR'})
        shutil.copyfile(snapshot,m.DB)
        with m.connect() as c:
            self.assertIsNone(c.execute("SELECT id FROM users WHERE nick='RotatedUser'").fetchone())

    def test_missing_required_ledger_fails_closed(self):
        self.ledger.unlink()
        with self.assertRaises((RuntimeError,sqlite3.OperationalError)):
            with m.connect(): pass


if __name__=='__main__':
    unittest.main()
