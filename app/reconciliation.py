"""RC-05 reconciliation journal. Never stored in the restorable application volume.

The journal is not a substitute for an independently preserved, validated copy.
All restore operations must run offline on a candidate database and fail closed.
"""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

VERSION=1
ACTIONS={'delete','purge','suspend','activate','password'}
PHASES={'intent','confirm'}

def configuration():
    path=os.environ.get('DELETION_LEDGER_PATH','')
    key=os.environ.get('DELETION_LEDGER_KEY','')
    if not path or len(key)<32:
        raise RuntimeError('RC05_JOURNAL_CONFIG_MISSING')
    file=Path(path).resolve()
    db=Path(os.environ.get('DB_PATH','data/bolao.sqlite3')).resolve()
    if file==db or db.parent==file.parent or db.parent in file.parents:
        raise RuntimeError('RC05_JOURNAL_MUST_BE_INDEPENDENT')
    return file,key.encode()

def _signature(key,seq,txid,uid,action,phase,ts,previous):
    data=json.dumps([VERSION,seq,txid,uid,action,phase,ts,previous],separators=(',',':'))
    return hmac.new(key,data.encode(),hashlib.sha256).hexdigest()

@contextmanager
def journal():
    file,key=configuration()
    if not file.is_file() or file.is_symlink():
        raise RuntimeError('RC05_JOURNAL_NOT_AVAILABLE')
    with closing(sqlite3.connect('file:'+file.as_posix()+'?mode=rw',uri=True,timeout=10)) as db:
        with db:
            # Only the explicit provisioning command may create tables.
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise RuntimeError('RC05_JOURNAL_CORRUPTED')
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'").fetchone():
                raise RuntimeError('RC05_JOURNAL_SCHEMA_MISSING')
            yield db,key

def provision(file):
    file,key=configuration()
    os.umask(0o077)
    file.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with file.open('xb'): pass
    file.chmod(0o600)
    with sqlite3.connect(file) as db:
        db.execute("""CREATE TABLE events (
            seq INTEGER PRIMARY KEY, txid TEXT NOT NULL,
            account_uuid TEXT NOT NULL, action TEXT NOT NULL,
            phase TEXT NOT NULL, ts INTEGER NOT NULL, version INTEGER NOT NULL,
            previous TEXT NOT NULL, signature TEXT NOT NULL
        )""")
        db.execute('CREATE UNIQUE INDEX event_phase ON events(txid,phase)')
        db.execute('CREATE TABLE enrolled_identifiers (account_uuid TEXT PRIMARY KEY, signature TEXT NOT NULL)')

def legacy_identity(salt,key):
    # The original 128-bit random salt (not the password or its hash) permits
    # deterministic recovery of a legacy identity when the original snapshot
    # belongs to an account enrolled during the one-time migration.
    try:
        entropy=bytes.fromhex(salt)
    except (TypeError,ValueError):
        raise RuntimeError('RC05_LEGACY_IDENTITY_AMBIGUOUS')
    if len(entropy)!=16:
        raise RuntimeError('RC05_LEGACY_IDENTITY_AMBIGUOUS')
    return hmac.new(key,b'legacy-account-v1:'+entropy,hashlib.sha256).hexdigest()[:32]

def known_enrollments(db,key):
    rows=db.execute('SELECT account_uuid,signature FROM enrolled_identifiers').fetchall()
    for uid,digest in rows:
        expected=hmac.new(key,('enrolled-v1:'+uid).encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected,digest):
            raise RuntimeError('RC05_ENROLLMENT_INTEGRITY_INVALID')
    return {r[0] for r in rows}

def read_events(db,key):
    records=db.execute('SELECT seq,txid,account_uuid,action,phase,ts,version,previous,signature FROM events ORDER BY seq').fetchall()
    known_enrollments(db,key)
    previous='0'*64
    for position,(seq,txid,uid,action,phase,ts,version,prev,digest) in enumerate(records,1):
        if seq!=position or version!=VERSION or action not in ACTIONS or phase not in PHASES or not uid or prev!=previous:
            raise RuntimeError('RC05_JOURNAL_SEQUENCE_INVALID')
        if not hmac.compare_digest(_signature(key,seq,txid,uid,action,phase,ts,previous),digest):
            raise RuntimeError('RC05_JOURNAL_SIGNATURE_INVALID')
        previous=digest
    intentions={}
    for row in records:
        seq,txid,uid,action,phase,ts,version,prev,digest=row
        if phase=='intent':
            if txid in intentions: raise RuntimeError('RC05_JOURNAL_DUPLICATE_INTENT')
            intentions[txid]=(uid,action,False)
        else:
            prior=intentions.get(txid)
            if not prior or prior[0]!=uid or prior[1]!=action or prior[2]:
                raise RuntimeError('RC05_JOURNAL_INVALID_CONFIRMATION')
            intentions[txid]=(uid,action,True)
    return records, intentions

def append(db,key,txid,uid,action,phase):
    records,intentions=read_events(db,key)
    if action not in ACTIONS or phase not in PHASES or not uid:
        raise RuntimeError('RC05_JOURNAL_INVALID_EVENT')
    if phase=='intent' and txid in intentions:
        raise RuntimeError('RC05_JOURNAL_DUPLICATE_TX')
    if phase=='confirm':
        prior=intentions.get(txid)
        if not prior or prior!=(uid,action,False): raise RuntimeError('RC05_JOURNAL_CONFIRM_MISMATCH')
    seq=len(records)+1
    previous=records[-1][-1] if records else '0'*64
    ts=int(time.time())
    signature=_signature(key,seq,txid,uid,action,phase,ts,previous)
    db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?)',
               (seq,txid,uid,action,phase,ts,VERSION,previous,signature))
    return seq

def inspect():
    with journal() as (db,key):
        records,tx=read_events(db,key)
    return len(records),sum(not v[2] for v in tx.values()),records

def schema(c):
    cols={row[1] for row in c.execute('PRAGMA table_info(users)')}
    if 'account_uuid' not in cols:
        c.execute('ALTER TABLE users ADD COLUMN account_uuid TEXT')
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS account_uuid_uq ON users(account_uuid)')
    c.execute('CREATE TABLE IF NOT EXISTS reconciliation_state (id INTEGER PRIMARY KEY CHECK(id=1), applied_seq INTEGER NOT NULL)')
    c.execute('INSERT OR IGNORE INTO reconciliation_state(id,applied_seq) VALUES(1,0)')

def watermark(c):
    row=c.execute('SELECT applied_seq FROM reconciliation_state WHERE id=1').fetchone()
    if not row: raise RuntimeError('RC05_WATERMARK_NOT_INITIALIZED')
    return row[0]

def healthy(c):
    # Read-only check: never leave a transaction open before caller BEGIN IMMEDIATE.
    head,pending,_=inspect()
    if pending or watermark(c)!=head:
        raise RuntimeError('RC05_RECONCILIATION_REQUIRED')
    if c.execute('SELECT 1 FROM users WHERE account_uuid IS NULL LIMIT 1').fetchone():
        raise RuntimeError('RC05_LEGACY_IDENTITY_ENROLLMENT_REQUIRED')
    return head

def begin(c,uid,action):
    if action not in ACTIONS: raise RuntimeError('RC05_JOURNAL_BAD_ACTION')
    # The application transaction has exclusive write access before intent.
    current=healthy(c)
    txid=secrets.token_hex(16)
    with journal() as (db,key):
        seq=append(db,key,txid,uid,action,'intent')
    if seq!=current+1: raise RuntimeError('RC05_JOURNAL_RACE')
    return txid,seq

def complete(c,txid,uid,action,intent_seq):
    # Called after the actual application commit. The DB watermark advances
    # only after the matching confirmed event is durable.
    with journal() as (db,key):
        confirmed=append(db,key,txid,uid,action,'confirm')
    if confirmed!=intent_seq+1: raise RuntimeError('RC05_JOURNAL_RACE')
    c.execute('BEGIN IMMEDIATE')
    c.execute('UPDATE reconciliation_state SET applied_seq=? WHERE id=1',(confirmed,))
    c.commit()
    return confirmed

def scrub(c,uid,account_uuid,nick):
    for aid,action,detail in c.execute('SELECT id,action,detail FROM audit').fetchall():
        try: payload=json.loads(detail or '{}')
        except (ValueError,TypeError): continue
        if not isinstance(payload,dict): continue
        tagged=payload.get('account_uuid')
        # Old rows lack UUID. Never let reused numeric IDs contaminate
        # audit events carrying a DIFFERENT account identity.
        belongs=(tagged==account_uuid) if tagged else (
            (payload.get('uid')==uid and action=='bet_update') or
            (payload.get('id')==uid and action.startswith('participant_')))
        if belongs:
            c.execute('DELETE FROM audit WHERE id=?',(aid,))
    row=c.execute('SELECT state FROM game WHERE id=1').fetchone()
    if row:
        g=json.loads(row[0])
        items=g.get('players',[])
        if isinstance(items,list):
            kept=[p for p in items if not(isinstance(p,dict) and str(p.get('nick','')).casefold()==nick.casefold())]
            if len(kept)!=len(items):
                g['players']=kept
                c.execute('UPDATE game SET state=?,revision=revision+1 WHERE id=1',(json.dumps(g,ensure_ascii=False),))
    c.execute('DELETE FROM sessions WHERE uid=?',(uid,))
    c.execute('DELETE FROM users WHERE id=?',(uid,))

def apply(c,uid,action):
    rows=c.execute('SELECT id,nick FROM users WHERE account_uuid=?',(uid,)).fetchall()
    if len(rows)>1: raise RuntimeError('RC05_IDENTITY_AMBIGUOUS')
    if not rows: return
    numeric_id,nick=rows[0]
    if action=='purge': scrub(c,numeric_id,uid,nick)
    elif action=='password':
        c.execute('UPDATE users SET password=NULL WHERE id=?',(numeric_id,))
        c.execute('DELETE FROM sessions WHERE uid=?',(numeric_id,))
    elif action in ('delete','suspend','activate'):
        status={'delete':'deleted','suspend':'suspended','activate':'active'}[action]
        c.execute('UPDATE users SET status=? WHERE id=?',(status,numeric_id))
        c.execute('DELETE FROM sessions WHERE uid=?',(numeric_id,))

def offline_reconcile(c):
    """Only for a MAINTENANCE copy with no active writers; never runs in HTTP requests."""
    schema(c)
    head,pending,records=inspect()
    if pending: raise RuntimeError('RC05_PENDING_INTENT_MANUAL_RESOLUTION_REQUIRED')
    prior=watermark(c)
    if prior>head: raise RuntimeError('RC05_LEDGER_BEHIND_DB')
    missing=c.execute('SELECT id,salt FROM users WHERE account_uuid IS NULL').fetchall()
    if missing:
        with journal() as (ledger,key):
            enrolled=known_enrollments(ledger,key)
        derived=[]
        for numeric_id,salt in missing:
            identity=legacy_identity(salt,key)
            if identity not in enrolled:
                raise RuntimeError('RC05_LEGACY_RESTORE_UNMAPPED')
            derived.append((identity,numeric_id))
        # Restore candidates only; no implicit migration on request.
        try:
            c.executemany('UPDATE users SET account_uuid=? WHERE id=?',derived)
        except sqlite3.IntegrityError:
            raise RuntimeError('RC05_LEGACY_RESTORE_IDENTITY_COLLISION')
    # The watermark is recorded with the application snapshot. Old backups
    # replay only completed events newer than that snapshot.
    completions={r[1]:r for r in records if r[4]=='confirm'}
    changes=[r for r in records if r[4]=='intent' and r[1] in completions and completions[r[1]][0]>prior]
    with c:
        for r in changes:
            apply(c,r[2],r[3])
        # Including previously expired admin sessions from a restored copy.
        c.execute('DELETE FROM sessions')
        c.execute('UPDATE reconciliation_state SET applied_seq=? WHERE id=1',(head,))
        if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise RuntimeError('RC05_RESTORED_DB_CORRUPTED')
    return len(changes),head

def enroll_legacy(c):
    """Explicit one-time maintenance migration of the CURRENT authoritative DB.

    The signed enrollment map resolves only unambiguous, previously enrolled
    legacy snapshots. No nickname or SQLite integer ID is written to the journal.
    """
    schema(c)
    if inspect()[0] or watermark(c):
        raise RuntimeError('RC05_ENROLLMENT_REQUIRES_EMPTY_JOURNAL')
    missing=c.execute('SELECT id,salt FROM users WHERE account_uuid IS NULL').fetchall()
    with journal() as (ledger,key):
        known=known_enrollments(ledger,key)
        identities=[]
        for numeric_id,salt in missing:
            identifier=legacy_identity(salt,key)
            signature=hmac.new(key,('enrolled-v1:'+identifier).encode(),hashlib.sha256).hexdigest()
            ledger.execute('INSERT OR IGNORE INTO enrolled_identifiers VALUES(?,?)',(identifier,signature))
            identities.append((identifier,numeric_id))
        # The durable enrollment map commits before identities are written to
        # the restorable DB. A retry is deterministic after interruption.
    with c:
        try:
            c.executemany('UPDATE users SET account_uuid=? WHERE id=?',identities)
        except sqlite3.IntegrityError:
            raise RuntimeError('RC05_ENROLLMENT_IDENTITY_COLLISION')
    return len(identities)
