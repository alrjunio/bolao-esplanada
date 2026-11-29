#!/usr/bin/env python3
"""HOM-INS-003: explicitly initialize/check a PRIVATE deletion ledger and reconcile restores.

CHAT 02 must mount DELETION_LEDGER_PATH on storage independent from application
SQLite snapshots, preserve DELETION_LEDGER_KEY across deployments, and set
DELETION_LEDGER_REQUIRED=1. Run 'reconcile' BEFORE opening restored service.
Never run 'init' for an existing deployment merely because the ledger is missing.
"""
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))


def config():
    path=os.getenv('DELETION_LEDGER_PATH','')
    key=os.getenv('DELETION_LEDGER_KEY','')
    db=Path(os.getenv('DB_PATH','data/bolao.sqlite3')).resolve()
    if not path or len(key)<32: raise RuntimeError('Provide private DELETION_LEDGER_PATH and long DELETION_LEDGER_KEY')
    ledger=Path(path).resolve()
    if ledger==db or ledger==db.parent or db.parent in ledger.parents:
        raise RuntimeError('Deletion ledger must be outside the restorable database directory')
    return ledger


def main():
    if len(sys.argv)!=2 or sys.argv[1] not in ('init','verify','reconcile'):
        raise SystemExit('Usage: python scripts/deletion-ledger.py init|verify|reconcile')
    command=sys.argv[1]; path=config()
    if command=='init':
        # Intentional one-time provisioning. No silent re-initialization after restore.
        os.umask(0o077)
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with path.open('xb'):
            pass
        path.chmod(0o600)
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE tombstones (fingerprint TEXT PRIMARY KEY, created INTEGER NOT NULL)')
            db.execute('CREATE TABLE credential_lineage (prior TEXT PRIMARY KEY, successor TEXT NOT NULL)')
        print('DELETION_LEDGER_INITIALIZED')
        return
    if not path.is_file(): raise RuntimeError('Missing deletion ledger: stop deployment and recover original ledger')
    with sqlite3.connect('file:'+path.as_posix()+'?mode=ro',uri=True) as ledger:
        if ledger.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise RuntimeError('Deletion ledger integrity error')
        ledger.execute('SELECT fingerprint,created FROM tombstones LIMIT 1').fetchall()
    if command=='verify':
        print('DELETION_LEDGER_VERIFIED')
        return
    # Import only after verifying the durable ledger; connect() reconciles automatically.
    os.environ['DELETION_LEDGER_REQUIRED']='1'
    from app import main as application
    with application.connect() as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise RuntimeError('Application SQLite integrity error after reconciliation')
    print('DELETION_RECONCILIATION_OK')


if __name__=='__main__':
    main()
