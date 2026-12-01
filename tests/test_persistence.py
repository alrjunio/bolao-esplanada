import tempfile, unittest, json
from pathlib import Path
from fastapi import HTTPException
from app import main as m

class Persistence(unittest.TestCase):
    def test_legacy_party_and_new_ministry(self):
        with tempfile.TemporaryDirectory() as tmp:
            old=m.DB; m.DB=Path(tmp)/'test.sqlite'
            try:
                m.write(m.Update(revision=0,state={'reference':['Educação'],'official':[]}))
                row=dict(n='Educação',a='Manter',origin='',person='Teste',
                         party='pmdf',status='Novo titular')
                bet=dict(nick='Teste',total=40,rows=[row],extras={})
                with m.connect() as c:
                    uid=c.execute(
                        'INSERT INTO users(nick,status,bet,draft) VALUES(?,?,?,?)',
                        ('Teste','active',json.dumps(bet),json.dumps(bet))
                    ).lastrowid
                new=dict(n='Ministério Digital',a='Criar',origin='',
                         person='Pessoa teste',party='PT',status='Novo titular')
                draft=dict(bet,rows=[row,new])

                # The P0 guard must reject an unreviewed new ministry,
                # including drafts. Neither the legacy bet nor the legacy
                # party spelling may be altered by the rejected request.
                with self.assertRaises(HTTPException) as rejected:
                    m.save_own(m.Update(revision=0,state={
                        'draft':draft,'bet':bet}),uid)
                self.assertEqual(rejected.exception.status_code,409)
                current=m.own(uid)
                self.assertEqual(current['revision'],0)
                self.assertEqual(current['state']['bet']['rows'],[row])
                self.assertEqual(current['state']['draft']['rows'],[row])
                self.assertEqual(m.custom_ministries(),[])

                proposed=m.propose_ministry({'name':'Ministério Digital'},uid=uid)
                self.assertEqual(proposed['status'],'pending')
                with self.assertRaises(HTTPException) as pending:
                    m.save_own(m.Update(revision=0,state={
                        'draft':draft,'bet':bet}),uid)
                self.assertEqual(pending.exception.status_code,409)

                with m.connect() as c:
                    proposal_revision,_=m.game(c)
                decision=m.decide_ministry_proposal({
                    'revision':proposal_revision,'name':'Ministério Digital',
                    'decision':'distinct'})
                self.assertEqual(decision['status'],'approved-distinct')

                # Old registered bet remains exactly as submitted. Only the
                # draft gains the newly authorised ministry.
                first=m.save_own(m.Update(revision=0,state={
                    'draft':draft,'bet':bet}),uid)
                self.assertEqual(first['revision'],1)
                own=m.own(uid)['state']
                self.assertEqual(len(own['draft']['rows']),2)
                self.assertEqual(own['bet']['rows'],[row])
                self.assertEqual(own['bet']['rows'][0]['party'],'pmdf')
                self.assertEqual(m.custom_ministries(),[])

                # A new registered bet is still subject to the approved
                # party list, even though the original legacy bet is not.
                with self.assertRaises(HTTPException) as invalid_party:
                    m.save_own(m.Update(revision=1,state={
                        'draft':draft,'bet':draft}),uid)
                self.assertEqual(invalid_party.exception.status_code,422)
                self.assertEqual(m.own(uid)['revision'],1)

                fixed=dict(draft,rows=[dict(row,party='MDB'),new])
                second=m.save_own(m.Update(revision=1,state={
                    'draft':fixed,'bet':fixed}),uid)
                self.assertEqual(second['revision'],2)
                persisted=m.own(uid)['state']
                self.assertEqual(persisted['bet']['rows'][0]['party'],'MDB')
                self.assertEqual(persisted['bet']['rows'][1]['n'],'Ministério Digital')
                self.assertEqual(m.custom_ministries()[0]['name'],'Ministério Digital')
            finally:
                m.DB=old
