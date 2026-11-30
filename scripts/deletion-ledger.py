#!/usr/bin/env python3
"""RC-05 offline journal tooling. All recovery writes require an isolated candidate.

Commands:
  init       Provision journal once on independent private storage.
  verify     Verify journal integrity, sequence and pending intentions.
  enroll     Explicitly enroll the current authoritative legacy SQLite in maintenance.
  reconcile  Replay completed events on an isolated restorable candidate, revoke sessions.

Requires DELETION_LEDGER_PATH, DELETION_LEDGER_KEY; maintenance operations
also require RC05_MAINTENANCE=1. 'reconcile' requires RC05_CANDIDATE_DB=1.
The CHAT 02 operator must stop or isolate writers before invoking any command
that changes databases. Never point 'reconcile' at production.
"""
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from app import reconciliation as rec


def open_db():
    name=os.environ.get('DB_PATH','')
    if not name or not Path(name).is_absolute():
        raise RuntimeError('RC05_DB_PATH_ABSOLUTE_REQUIRED')
    path=Path(name).resolve()
    if not path.is_file(): raise RuntimeError('RC05_DB_NOT_FOUND')
    return sqlite3.connect(path,timeout=10)


def main():
    if len(sys.argv)!=2 or sys.argv[1] not in ('init','verify','enroll','reconcile'):
        raise SystemExit('Usage: python scripts/deletion-ledger.py init|verify|enroll|reconcile')
    operation=sys.argv[1]
    if operation=='init':
        if os.getenv('RC05_MAINTENANCE')!='1':
            raise RuntimeError('RC05_MAINTENANCE_REQUIRED')
        rec.provision(None)
        print('RC05_JOURNAL_INITIALIZED')
        return
    head,pending,_=rec.inspect()
    if operation=='verify':
        if pending: raise RuntimeError('RC05_UNRESOLVED_INTENTS')
        with open_db() as db:
            try:
                applied=db.execute('SELECT applied_seq FROM reconciliation_state WHERE id=1').fetchone()[0]
            except (sqlite3.OperationalError,TypeError):
                raise RuntimeError('RC05_WATERMARK_NOT_INITIALIZED')
            if applied!=head: raise RuntimeError('RC05_WATERMARK_MISMATCH')
        print('RC05_JOURNAL_VERIFIED seq=%d watermark=%d'%(head,applied))
        return
    if os.getenv('RC05_MAINTENANCE')!='1':
        raise RuntimeError('RC05_MAINTENANCE_REQUIRED')
    if pending: raise RuntimeError('RC05_UNRESOLVED_INTENTS')
    if operation=='reconcile' and os.getenv('RC05_CANDIDATE_DB')!='1':
        raise RuntimeError('RC05_CANDIDATE_DB_REQUIRED')
    with open_db() as c:
        if operation=='enroll':
            count=rec.enroll_legacy(c)
            print('RC05_IDENTITY_ENROLLMENT_OK count=%d'%(count,))
        else:
            events,watermark=rec.offline_reconcile(c)
            print('RC05_RECONCILED events=%d watermark=%d'%(events,watermark))


if __name__=='__main__':
    main()
