"""Idempotent System A results, revocation and one-way Atlas snapshots."""
from pathlib import Path
import json
import sqlite3

from .storage import atomic, digest, file_hash, lock
from .machine_policy import POLICY_SHA256


class PublicationStore:
    def __init__(self, root, authority):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.authority=authority
        self.database=self.root/'results.sqlite'
        with sqlite3.connect(self.database) as db:
            db.execute('CREATE TABLE IF NOT EXISTS results(identity TEXT PRIMARY KEY, lineage_key TEXT NOT NULL, payload TEXT NOT NULL, active INTEGER NOT NULL, invalidation_reason TEXT)')

    def valid(self, decision):
        try:
            pin=decision['authorization'];body={k:v for k,v in decision.items() if k!='authorization'}
            if decision['namespace']!=self.authority.namespace or decision['policy_sha256']!=POLICY_SHA256:return False
            if not self.authority.verify(pin,kind='decision',binding={'decision_sha256':digest(body)}):return False
            for source in decision['source_bindings']:
                for ref in source['pins']:
                    if file_hash(ref['path'])!=ref['sha256']:return False
            return True
        except (KeyError,ValueError,TypeError,OSError):return False

    def publish(self, decisions):
        with lock(self.root/'.publication.lock'):
            with sqlite3.connect(self.database) as db:
                db.execute('BEGIN IMMEDIATE')
                for identity,payload in db.execute('SELECT identity,payload FROM results WHERE active=1').fetchall():
                    if not self.valid(json.loads(payload)):
                        db.execute("UPDATE results SET active=0,invalidation_reason='upstream_or_policy_invalidated' WHERE identity=?",(identity,))
                for decision in decisions:
                    if not decision.get('authorization'):continue
                    if not self.valid(decision):raise ValueError('publication_requires_authenticated_current_decision')
                    identity=digest(decision);key=decision['publication_key']
                    db.execute("UPDATE results SET active=0,invalidation_reason='superseded' WHERE lineage_key=? AND identity!=?",(key,identity))
                    db.execute('INSERT INTO results VALUES(?,?,?,1,NULL) ON CONFLICT(identity) DO UPDATE SET active=1,invalidation_reason=NULL',
                               (identity,key,json.dumps(decision,ensure_ascii=False,sort_keys=True)))
                current=[json.loads(r[0]) for r in db.execute('SELECT payload FROM results WHERE active=1 ORDER BY identity')]
                count=db.execute('SELECT count(*) FROM results').fetchone()[0]
            snapshot={'schema_version':'system_a_machine_results_snapshot_v1','policy_sha256':POLICY_SHA256,
                'namespace':self.authority.namespace,'decisions':current,
                'formal_conflicts':[d for d in current if d['formal_conflict_confirmed']],
                'hypotheses':[h for d in current for h in d.get('hypotheses',[])],
                'history_count':count,'human_gold':False,'system_b_decision_inputs':False}
            atomic(self.root/'atlas_snapshot.json',snapshot)
            return {**snapshot,'snapshot_path':str((self.root/'atlas_snapshot.json').resolve()),
                    'production_publication':not self.authority.fixture,'fixture_namespace':self.authority.fixture}

    def pending(self, rows):
        """System A queue is wholly separate from B's blind-review database."""
        with lock(self.root/'.pending.lock'):
            atomic(self.root/'pending_review.json',{'schema_version':'system_a_pending_review_v1',
                'items':rows,'policy_sha256':POLICY_SHA256,'system_b_inputs':False})
