"""RC-05 synthetic integration/regression tests for institutional corrections.

These tests exercise application functions and the offline reconciliation code,
not any productive environment or live data.
"""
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
from app import reconciliation as rec


class InstitutionalCorrections(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old_db=m.DB
        root=Path(self.tmp.name)
        m.DB=root/'application'/'bolao.sqlite3'
        self.ledger=root/'independent-private'/'journal.sqlite3'
        self.ledger.parent.mkdir()
        self.environment=patch.dict(os.environ,{
            'DB_PATH':str(m.DB),
            'DELETION_LEDGER_PATH':str(self.ledger),
            'DELETION_LEDGER_KEY':'test-only-private-journal-key-64-chars-2026-2027-do-not-use',
            'DELETION_LEDGER_REQUIRED':'1',
            'INVITE_CODE':'test-invite',
            'ADMIN_USER':'admin-test'
        })
        self.environment.start()
        rec.provision(None)

    def tearDown(self):
        self.environment.stop()
        m.DB=self.old_db
        self.tmp.cleanup()

    @staticmethod
    def request():
        return Request({'type':'http','method':'POST','path':'/api/register',
                        'headers':[],'query_string':b'',
                        'client':('127.0.0.1',1234),
                        'server':('localhost',80),'scheme':'http'})

    def register(self,nick,confirmed=True):
        return m.register(m.Login(nick=nick,password='example-valid-password',
                                  invite='test-invite',ageConfirmed=confirmed),
                          Response(),self.request())

    def snapshot(self):
        path=Path(self.tmp.name)/'snapshot.sqlite3'
        with sqlite3.connect(m.DB) as src,sqlite3.connect(path) as dst:
            src.backup(dst)
        return path

    def restore_candidate(self,path):
        shutil.copyfile(path,m.DB)
        with sqlite3.connect(m.DB) as c:
            return rec.offline_reconcile(c)

    def uid(self,nick):
        with m.connect() as c:
            return c.execute('SELECT id FROM users WHERE nick=?',(nick,)).fetchone()[0]

    def test_01_adult_confirmation_required_on_server(self):
        with self.assertRaises(HTTPException) as error:
            self.register('Adult',False)
        self.assertEqual(error.exception.status_code,422)
        with self.assertRaises(ValidationError):
            m.Login(nick='Adult',password='example-valid-password',
                    ageConfirmed='yes')
        self.assertEqual(self.register('Adult',True)['role'],'participant')
        with m.connect() as c:
            self.assertGreater(c.execute("SELECT age_confirmed_at FROM users WHERE nick='Adult'").fetchone()[0],0)
            uuid=c.execute("SELECT account_uuid FROM users WHERE nick='Adult'").fetchone()[0]
        self.assertEqual(len(uuid),32)

    def test_02_purge_scrubs_private_history_and_legacy_players(self):
        self.register('RemoveMe')
        uid=self.uid('RemoveMe')
        bet=dict(nick='RemoveMe',total=40,rows=[],extras={})
        with m.connect() as c:
            c.execute('INSERT INTO audit(ts,action,detail) VALUES(1,?,?)',
                      ('bet_update',json.dumps({'uid':uid,'bet':bet})))
            c.execute('INSERT INTO audit(ts,action,detail) VALUES(1,?,?)',
                      ('public',json.dumps({'message':'unrelated'})))
            g=dict(reference=['Educação'],official=[],players=[bet,dict(nick='KeepMe',rows=[])])
            c.execute('INSERT INTO game VALUES(1,0,?)',(json.dumps(g),))
        m.manage(uid,{'action':'delete'})
        m.manage(uid,{'action':'purge','confirm':'EXCLUIR'})
        with m.connect() as c:
            self.assertIsNone(c.execute('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone())
            audit=' '.join(str(v[0]) for v in c.execute('SELECT detail FROM audit'))
            self.assertNotIn('RemoveMe',audit)
            self.assertIn('unrelated',audit)
            g=json.loads(c.execute('SELECT state FROM game WHERE id=1').fetchone()[0])
            self.assertEqual([p['nick'] for p in g['players']],['KeepMe'])
        head,pending,rows=rec.inspect()
        self.assertEqual((head,pending),(4,0))
        self.assertEqual([r[4] for r in rows],['intent','confirm','intent','confirm'])
        self.assertNotIn('RemoveMe',repr(rows))

    def test_03_restore_old_snapshot_revokes_all_sessions(self):
        self.register('OldUser')
        self.register('KeepUser')
        doomed=self.uid('OldUser')
        with m.connect() as c:
            original=dict(reference=['Educação'],
                          official=[dict(n='Educação',person='Ana',source='DOU')],
                          published=[dict(n='Educação',person='Ana',source='DOU')],
                          radar=[dict(ministry='Educação',person='Ana',
                                      source='Editorial',confidence=40)],
                          players=[])
            c.execute('INSERT INTO game VALUES(1,0,?)',(json.dumps(original),))
            c.execute('INSERT INTO sessions VALUES(?,?,?)',('historic-session',doomed,9999999999))
            c.execute('INSERT INTO sessions VALUES(?,?,?)',('admin-session',0,9999999999))
        snapshot=self.snapshot()
        m.manage(doomed,{'action':'delete'})
        m.manage(doomed,{'action':'purge','confirm':'EXCLUIR'})
        with self.assertRaises(RuntimeError):
            shutil.copyfile(snapshot,m.DB)
            with m.connect(): pass
        changes,seq=self.restore_candidate(snapshot)
        self.assertEqual((changes,seq),(2,4))
        with m.connect() as c:
            self.assertEqual(c.execute('SELECT nick FROM users ORDER BY nick').fetchall(),[('KeepUser',)])
            self.assertEqual(c.execute('SELECT count(*) FROM sessions').fetchone()[0],0)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(c.execute('SELECT applied_seq FROM reconciliation_state').fetchone()[0],4)
            state=json.loads(c.execute('SELECT state FROM game WHERE id=1').fetchone()[0])
            self.assertEqual(state['published'],original['published'])
            self.assertEqual(state['radar'],original['radar'])
        with sqlite3.connect(m.DB) as already_reconciled:
            self.assertEqual(rec.offline_reconcile(already_reconciled),(0,4))

    def test_04_password_rotation_blocks_prior_credentials(self):
        self.register('RotatedUser')
        snapshot=self.snapshot()
        uid=self.uid('RotatedUser')
        m.manage(uid,{'action':'password','password':'a-different-password-2026'})
        self.restore_candidate(snapshot)
        with m.connect() as c:
            row=c.execute('SELECT password FROM users WHERE id=?',(uid,)).fetchone()
            self.assertIsNone(row[0])
        with self.assertRaises(HTTPException) as err:
            m.login(m.Login(nick='RotatedUser',password='example-valid-password'),
                    Response(),self.request())
        self.assertEqual(err.exception.status_code,401)

    def test_05_reused_nickname_does_not_change_new_identity(self):
        self.register('Reusable')
        first=self.uid('Reusable')
        m.manage(first,{'action':'delete'})
        m.manage(first,{'action':'purge','confirm':'EXCLUIR'})
        self.register('Reusable')
        with m.connect() as c:
            before=c.execute("SELECT account_uuid FROM users WHERE nick='Reusable'").fetchone()[0]
        with sqlite3.connect(m.DB) as candidate:
            self.assertEqual(rec.offline_reconcile(candidate)[0],0)
        with m.connect() as c:
            after=c.execute("SELECT account_uuid FROM users WHERE nick='Reusable'").fetchone()[0]
        self.assertEqual(before,after)

    def test_06_integrity_tampering_blocks_reconciliation(self):
        self.register('UserA')
        uid=self.uid('UserA')
        m.manage(uid,{'action':'delete'})
        with sqlite3.connect(self.ledger) as journal:
            journal.execute("UPDATE events SET action='activate' WHERE seq=1")
        with self.assertRaises(RuntimeError):
            rec.inspect()
        with self.assertRaises(RuntimeError):
            with m.connect(): pass

    def test_07_unresolved_intention_blocks_reopening(self):
        self.register('UserB')
        uid=self.uid('UserB')
        with m.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            identity=c.execute('SELECT account_uuid FROM users WHERE id=?',(uid,)).fetchone()[0]
            rec.begin(c,identity,'delete')
        with self.assertRaises(RuntimeError):
            with m.connect(): pass
        with sqlite3.connect(m.DB) as restored:
            with self.assertRaises(RuntimeError):
                rec.offline_reconcile(restored)

    def test_08_legacy_backup_without_uuid_is_blocked(self):
        self.register('UserC')
        with m.connect() as c:
            c.execute('UPDATE users SET account_uuid=NULL')
        with sqlite3.connect(m.DB) as db:
            with self.assertRaises(RuntimeError):
                rec.offline_reconcile(db)

    def test_09_signed_legacy_identity_mapping_on_old_snapshot(self):
        # The initial migration is explicit and only affects the authoritative
        # current database. The snapshot predates account_uuid enrollment.
        os.environ['DELETION_LEDGER_REQUIRED']='0'
        try:
            with m.connect() as c:
                salt='11'*16
                c.execute('INSERT INTO users(nick,salt,password,status) VALUES(?,?,?,?)',
                          ('LegacyA',salt,m.digest('example-valid-password',salt),'active'))
        finally:
            os.environ['DELETION_LEDGER_REQUIRED']='1'
        legacy_snapshot=self.snapshot()
        with sqlite3.connect(m.DB) as c:
            self.assertEqual(rec.enroll_legacy(c),1)
        with m.connect() as c:
            uid=c.execute("SELECT id FROM users WHERE nick='LegacyA'").fetchone()[0]
            stable_id=c.execute('SELECT account_uuid FROM users WHERE id=?',(uid,)).fetchone()[0]
        self.assertEqual(len(stable_id),32)
        m.manage(uid,{'action':'delete'})
        m.manage(uid,{'action':'purge','confirm':'EXCLUIR'})
        replayed,head=self.restore_candidate(legacy_snapshot)
        self.assertEqual((replayed,head),(2,4))
        with m.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM users').fetchone()[0],0)

    def test_09_missing_required_ledger_blocks_access(self):
        self.ledger.unlink()
        with self.assertRaises(RuntimeError):
            with m.connect(): pass


if __name__=='__main__':
    unittest.main()
