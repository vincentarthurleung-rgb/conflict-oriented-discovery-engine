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
            if authority.policy['version']==2:
                db.execute('CREATE TABLE IF NOT EXISTS experimental_facts(identity TEXT PRIMARY KEY, lineage_key TEXT NOT NULL, payload TEXT NOT NULL, active INTEGER NOT NULL, invalidation_reason TEXT)')

    def valid(self, decision):
        try:
            pin=decision['authorization'];body={k:v for k,v in decision.items() if k!='authorization'}
            if decision['namespace']!=self.authority.namespace or decision['policy_sha256']!=self.authority.policy_sha256:return False
            if not self.authority.verify(pin,kind='decision',binding={'decision_sha256':digest(body)}):return False
            for source in decision['source_bindings']:
                if not self.authority.current_binding(source):return False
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
                    # Artifact paths and reissued credentials may differ on a
                    # zero-API resume. Scientific input/version identity does not.
                    identity=digest({'key':decision['publication_key'],'policy':decision['policy_sha256'],
                        'runtime':self.authority.runtime_sha256,'namespace':decision['namespace'],
                        'qualification':decision['qualification']['qualification_identity'],
                        'difference':(decision.get('context_difference') or {}).get('context_difference_identity'),
                        'status':decision['status'],'caveats':decision.get('caveats',[]),
                        'reviews':decision['pair_review']['reviews'],
                        'sources':[{k:v for k,v in s.items() if k!='pins'} for s in decision['source_bindings']]})
                    key=decision['publication_key']
                    db.execute("UPDATE results SET active=0,invalidation_reason='superseded' WHERE lineage_key=? AND identity!=?",(key,identity))
                    db.execute('INSERT INTO results VALUES(?,?,?,1,NULL) ON CONFLICT(identity) DO UPDATE SET payload=excluded.payload,active=1,invalidation_reason=NULL',
                               (identity,key,json.dumps(decision,ensure_ascii=False,sort_keys=True)))
                current=[json.loads(r[0]) for r in db.execute('SELECT payload FROM results WHERE active=1 ORDER BY identity')]
                count=db.execute('SELECT count(*) FROM results').fetchone()[0]
                facts=[];fact_history=0
                if self.authority.policy['version']==2:
                    for ident,raw in db.execute('SELECT identity,payload FROM experimental_facts WHERE active=1').fetchall():
                        if not self.valid_fact(json.loads(raw)):
                            db.execute("UPDATE experimental_facts SET active=0,invalidation_reason='upstream_or_policy_invalidated' WHERE identity=?",(ident,))
                    facts=[json.loads(r[0]) for r in db.execute('SELECT payload FROM experimental_facts WHERE active=1 ORDER BY identity')]
                    fact_history=db.execute('SELECT count(*) FROM experimental_facts').fetchone()[0]
            snapshot={'schema_version':'system_a_machine_results_snapshot_v1','policy_sha256':self.authority.policy_sha256,
                'namespace':self.authority.namespace,'runtime_sha256':self.authority.runtime_sha256,'decisions':current,
                'formal_conflicts':[d for d in current if d['formal_conflict_confirmed']],
                'hypotheses':[h for d in current for h in d.get('hypotheses',[])],
                'history_count':count,'human_gold':False,'system_b_decision_inputs':False}
            if self.authority.policy['version']==2:
                snapshot.update(schema_version='system_a_layered_results_snapshot_v2',experimental_facts=facts,
                    public_verification={'schema_version':'system_a_public_snapshot_verification_v1',
                        'runtime_inputs':self.authority.runtime_files,
                        'identity_resources':self.authority.identity_resources,
                        'scientific_policy_binding':self.authority.policy_binding,
                        'policy_id':self.authority.policy_id},
                    fact_history_count=fact_history,layer_counts={'reviewed_experimental_facts':len(facts),
                    'formal_conflicts':len(snapshot['formal_conflicts'])})
            atomic(self.root/'atlas_snapshot.json',snapshot)
            return {**snapshot,'snapshot_path':str((self.root/'atlas_snapshot.json').resolve()),
                    'production_publication':not self.authority.fixture,'fixture_namespace':self.authority.fixture}

    def valid_fact(self, payload):
        try:
            from .machine_facts import build_fact_payload
            refs=payload['record_refs']
            record={**refs,'experimental_fact_authorization':payload['experimental_fact_authorization']}
            from .machine_authority import native_binding
            sources=payload['source_bindings']
            if len(sources)!=1:return False
            binding=sources[0];native=native_binding(payload)
            if (any(binding.get(k)!=v for k,v in native.items()) or not self.authority.current_binding(binding)
                    or not self.authority.verify(payload['experimental_fact_authorization'],kind='fact',binding=binding)):
                return False
            # A read/new batch need not have registered every historical record.
            # Rehydrate only the exact authenticated binding, in memory.
            oid=native['observation_id'];previous=self.authority.bindings.get(oid)
            if previous is not None and previous!=binding:return False
            self.authority.bindings[oid]=binding
            try:expected=build_fact_payload(record,self.authority)
            finally:
                if previous is None:self.authority.bindings.pop(oid,None)
                else:self.authority.bindings[oid]=previous
            return expected=={k:v for k,v in payload.items() if k!='record_refs'}
        except (KeyError,ValueError,TypeError,OSError):
            return False

    def publish_facts(self, records):
        if self.authority.policy['version']!=2:
            raise ValueError('experimental_fact_layer_requires_v2')
        from .machine_facts import build_fact_payload
        prepared=[]
        for record in records:
            if not record.get('experimental_fact_authorization'):continue
            try:payload=build_fact_payload(record,self.authority)
            except ValueError:
                if record.get('experimental_fact_status')=='ADMITTED_EXPERIMENTAL_FACT':raise
                continue
            refs={k:str(record[k]) for k in ('core','packet')}
            refs['source']=record['source']
            if record.get('v3_lineage'):refs['v3_lineage']=record['v3_lineage']
            if record.get('v3_lineage_material'):refs['v3_lineage_material']=record['v3_lineage_material']
            payload['record_refs']=refs
            if not self.valid_fact(payload):raise ValueError('fact_publication_binding_drift')
            scientific={'native':payload['source_binding'],'policy':payload['policy_sha256'],
                'runtime':self.authority.runtime_sha256,'namespace':self.authority.namespace}
            prepared.append((digest(scientific),payload['ExperimentalObservationV3']['observation_id'],payload))
        with lock(self.root/'.publication.lock'):
            with sqlite3.connect(self.database) as db:
                db.execute('BEGIN IMMEDIATE')
                for ident,key,payload in prepared:
                    db.execute("UPDATE experimental_facts SET active=0,invalidation_reason='superseded' WHERE lineage_key=? AND identity!=?",(key,ident))
                    db.execute('INSERT INTO experimental_facts VALUES(?,?,?,1,NULL) ON CONFLICT(identity) DO UPDATE SET payload=excluded.payload,active=1,invalidation_reason=NULL',
                        (ident,key,json.dumps(payload,ensure_ascii=False,sort_keys=True)))
        return self.publish([])

    def pending(self, rows, *, merge=False, resolved_ids=()):
        """System A queue is wholly separate from B's blind-review database."""
        with lock(self.root/'.pending.lock'):
            path=self.root/'pending_review.json'
            previous=json.loads(path.read_text()).get('items',[]) if merge and path.exists() else []
            def identity(row):
                return row.get('pair_id') or row.get('observation_id') or digest(row)
            merged={identity(row):row for row in previous if identity(row) not in resolved_ids}
            merged.update({identity(row):row for row in rows})
            atomic(path,{'schema_version':'system_a_pending_review_v1',
                'items':list(merged.values()),'policy_sha256':self.authority.policy_sha256,'system_b_inputs':False})
