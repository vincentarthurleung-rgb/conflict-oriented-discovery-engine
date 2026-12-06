"""Case-scoped, content-addressed work. Leases recover; paid-send safety is the budget ledger."""
from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3
from .storage import canonical, digest


class WorkQueue:
    def __init__(self, path):
        self.path = Path(path); self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS work(kind TEXT, identity TEXT, payload TEXT, state TEXT, result TEXT, reason TEXT, PRIMARY KEY(kind,identity))')
            db.execute('CREATE INDEX IF NOT EXISTS work_state ON work(kind,state,identity)')
            db.execute('CREATE TABLE IF NOT EXISTS work_priority(kind TEXT,identity TEXT,priority INTEGER,evidence TEXT,PRIMARY KEY(kind,identity))')
            db.execute('CREATE TABLE IF NOT EXISTS work_lease_history(sequence INTEGER PRIMARY KEY,kind TEXT,identity TEXT,previous_state TEXT,state TEXT,reason TEXT,recorded_at TEXT DEFAULT CURRENT_TIMESTAMP)')

    def prioritize(self,kind,key,assessment):
        if type(assessment.get('priority')) is not int or assessment.get('queue_action')!='retain':raise ValueError('non_excluding_priority_required')
        with self.tx() as db:
            db.execute('INSERT INTO work_priority VALUES(?,?,?,?) ON CONFLICT(kind,identity) DO UPDATE SET priority=excluded.priority,evidence=excluded.evidence',
                       (kind,key,assessment['priority'],canonical(assessment)))

    @contextmanager
    def tx(self):
        with sqlite3.connect(self.path, timeout=30) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA journal_mode=WAL'); db.execute('BEGIN IMMEDIATE')
            yield db

    def put(self, kind, payload):
        key = digest(payload)
        with self.tx() as db:
            db.execute("INSERT OR IGNORE INTO work VALUES(?,?,?,'PENDING',NULL,NULL)", (kind,key,canonical(payload)))
        return key

    def put_many(self, kind, payloads):
        """One bounded transaction; publication and budget semantics are separate."""
        rows=[(kind,digest(p),canonical(p)) for p in payloads]
        with self.tx() as db:
            db.executemany("INSERT OR IGNORE INTO work VALUES(?,?,?,'PENDING',NULL,NULL)",rows)
        return [r[1] for r in rows]

    def recover(self):
        # Called only under the case execution lock. External model unknowns
        # remain in the independent cumulative ledger and still block sending.
        return self.release_leases(reason='execution_restart_recovered_lease')

    def release_leases(self, *, reason):
        """Release execution ownership only, under the case execution lock.

        Failure/results and model ledger entries are never reset. The transition
        history distinguishes a recovered crash lease from unattempted work.
        """
        with self.tx() as db:
            rows=db.execute("SELECT kind,identity FROM work WHERE state='LEASED'").fetchall()
            for kind,key in rows:
                db.execute("INSERT INTO work_lease_history(kind,identity,previous_state,state,reason) VALUES(?,?,'LEASED','PENDING',?)",(kind,key,reason))
            db.execute("UPDATE work SET state='PENDING' WHERE state='LEASED'")
        return len(rows)

    def claim(self, kind, size, *, identities=None):
        with self.tx() as db:
            condition = '' if identities is None else ' AND w.identity IN (' + ','.join('?' for _ in identities) + ')'
            if identities is not None and not identities:return []
            args = [kind, *(identities or []), size]
            rows = [dict(r) for r in db.execute("SELECT w.* FROM work w LEFT JOIN work_priority p ON p.kind=w.kind AND p.identity=w.identity WHERE w.kind=? AND w.state='PENDING'"+condition+" ORDER BY coalesce(p.priority,20),w.identity LIMIT ?", args)]
            for row in rows:
                if digest(json.loads(row['payload'])) != row['identity']: raise ValueError('work_payload_hash_drift')
                db.execute("UPDATE work SET state='LEASED' WHERE kind=? AND identity=?", (kind,row['identity']))
                db.execute("INSERT INTO work_lease_history(kind,identity,previous_state,state,reason) VALUES(?,?,'PENDING','LEASED','execution_claim')",(kind,row['identity']))
        return rows

    def settle(self, kind, key, state, result=None, reason=None):
        if state not in ('DONE','FAILED','PENDING','PENDING_REVIEW','EXCLUDED'): raise ValueError('invalid_work_state')
        with self.tx() as db:
            if db.execute('UPDATE work SET state=?,result=?,reason=? WHERE kind=? AND identity=? AND state=\'LEASED\'',
                          (state,canonical(result) if result is not None else None,reason,kind,key)).rowcount != 1:
                raise ValueError('work_lease_required')
            db.execute("INSERT INTO work_lease_history(kind,identity,previous_state,state,reason) VALUES(?,?,'LEASED',?,?)",(kind,key,state,reason))

    def rows(self, kind, state=None):
        # Bounded DB cursor; caller must not mutate this iterator's connection.
        with sqlite3.connect(self.path) as db:
            db.row_factory = sqlite3.Row
            sql = 'SELECT * FROM work WHERE kind=?' + (' AND state=?' if state else '') + ' ORDER BY identity'
            for row in db.execute(sql,(kind,state) if state else (kind,)): yield dict(row)

    def snapshot(self):
        with self.tx() as db:
            return {kind:{s:n for s,n in db.execute('SELECT state,count(*) FROM work WHERE kind=? GROUP BY state',(kind,))}
                    for kind, in db.execute('SELECT DISTINCT kind FROM work').fetchall()}

    def checkpoint(self, kind, payload, state, reason=None):
        """Persist controller window progress; never used as admission evidence."""
        if state not in ('DONE','FAILED','PENDING','EXCLUDED'): raise ValueError('invalid_checkpoint_state')
        key=digest(payload)
        with self.tx() as db:
            db.execute('INSERT INTO work VALUES(?,?,?,?,NULL,?) ON CONFLICT(kind,identity) DO UPDATE SET state=excluded.state,reason=excluded.reason',
                       (kind,key,canonical(payload),state,reason))
        return key
