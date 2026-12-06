"""Run-scoped, authenticated System A review receipts; flags grant no authority."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from .publication_identity import publication_key
import hashlib
import hmac
import json
import os

from .storage import canonical, digest, file_hash, atomic, lock
from .machine_policy import POLICY_SHA256, POLICY_ID, policy_for

_CURRENT = ContextVar("system_a_machine_authority", default=None)


def current_authority():
    return _CURRENT.get()


def runtime_inputs():
    from code_engine.orchestration.pilot_dependencies import DEPENDENCIES
    root=Path(__file__).resolve().parents[3]
    scientific_dependencies=[p for group in ('v3_parser_hydration','core_and_candidate_contracts',
        'projection_and_semantics','review_shadow_alignment_context','extraction_asset_lifecycle')
        for p in DEPENDENCIES[group] if not p.startswith(('system_b/','discovery/ai_review_shadow'))]
    paths=[*Path(__file__).parent.glob('machine*.py'),
        *[Path(__file__).parent/name for name in ('adapters.py','exhaustive.py','record_store.py','work_queue.py','task_scope.py','official_metadata_transport.py','public_oa.py','public_source_adapter.py','publication_identity.py','blind_source_projection.py','acquisition_coordinator.py','paid_io.py','reconciliation.py','scientific_binding.py','scientific_identity.py','context_applicability.py','evidence_recovery.py','review_material_v2.py','answer_pilot.py','execution_accounting.py','source_scope_context.py','review_field_audit.py','retained_revalidation.py')],
        *[root/'src/code_engine/orchestration'/name for name in ('pilot_case.py','pilot_delivery.py','pilot_replay.py','pilot_assessment_generation.py','pilot_comparison.py')],
        *[root/'src/code_engine'/p for p in scientific_dependencies],
        *[root/'src/code_engine'/p for p in ('orchestration/pilot_formal_dispatch.py',
            'orchestration/pilot_context_assets.py','orchestration/pilot_native_representation.py',
            'orchestration/pilot_backend.py','orchestration/pilot_quality_contract.py','orchestration/pilot_attempt_evidence.py',
            'fulltext/source_windows.py','fulltext/structural_table_source.py',
            'fulltext/source_window_replanning.py',
            'domain/extraction_routing.py',
            'construction/source_quote_localization.py','acquisition/pilot_source_adapter.py',
            'construction/segmented_quality_bridge.py',
            'hypothesis/reasoning.py')],
        *[root/'src/code_engine/normalization'/name for name in ('core_eligibility.py','experimental_admission.py',
            'intervention_semantics.py','resolver.py','hub.py','adjudicator.py','providers/local_cache.py')],
        root/'src/code_engine/fulltext/experimental_projection_handoff.py',
        root/'src/code_engine/fulltext/evidence_projection.py',
        root/'src/code_engine/extraction_assets/experimental_core/comparator_linkage.py',
        root/'scripts/search_plan_v24_alpha318a1_source_contracts.py',
        root/'configs/normalization/entity_registry.json',root/'data/index/entity_cache/accepted_mappings.jsonl']
    return {str(p.relative_to(root)):file_hash(p) if p.exists() else None for p in sorted(set(paths))}


def runtime_fingerprint():
    return digest(runtime_inputs())


def native_binding(row):
    formal = row.get("ExperimentalObservationV3") or row.get("formal_v3_native_payload") or row.get("fulltext_l1_v2_observation")
    core = row.get("ExperimentalCore") or row.get("experimental_core")
    if not formal or not core:
        raise ValueError("review_requires_native_core_components")
    return {"observation_id": formal["observation_id"], "formal_sha256": digest(formal), "core_sha256": digest(core)}


class MachineAuthority:
    def __init__(self, root, *, fixture=False, policy_id=POLICY_ID, identity_resources=None, policy_binding=None,
                 review_field_contract=None):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.fixture = fixture
        self.policy = policy_for(policy_id)
        self.policy_id = self.policy['id']
        self.policy_sha256 = digest(self.policy)
        self.identity_resources = identity_resources
        self.policy_binding = policy_binding
        if review_field_contract not in (None,'candidate-field-audit-v1','candidate-field-audit-v2'):
            raise ValueError('unknown_review_field_contract')
        if review_field_contract and self.policy['version']!=2:
            raise ValueError('field_audit_requires_version_two_authority')
        self.review_field_contract = review_field_contract
        self.namespace = "offline_machine_review_test" if fixture else "system_a_machine_review"
        if self.policy['version'] == 2:
            self.namespace += '_v2'
        self.runtime_files=self._runtime_inputs()
        self.runtime_sha256=digest(self.runtime_files)
        key_path = self.root / ".issuer_key"
        with lock(self.root / ".issuer.lock"):
            if not key_path.exists():
                fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as f: f.write(os.urandom(32)); f.flush(); os.fsync(f.fileno())
            self._key = key_path.read_bytes()
        self.bindings = {}

    def _runtime_inputs(self):
        values = runtime_inputs()
        if getattr(self,'review_field_contract',None) is not None:
            values['explicit_review_field_contract'] = self.review_field_contract
        if self.identity_resources is not None:
            from .scientific_identity import validate_identity_resources
            validate_identity_resources(self.identity_resources)
            values['explicit_identity_resources'] = self.identity_resources['sha256']
        if self.policy_binding is not None:
            values['scientific_policy_binding'] = self.policy_binding['sha256']
            if file_hash(self.policy_binding['path']) != self.policy_binding['sha256']:
                raise ValueError('scientific_policy_binding_drift')
        return values

    @contextmanager
    def active(self):
        token = _CURRENT.set(self)
        try: yield self
        finally: _CURRENT.reset(token)

    def register(self, record, *, reviewed_parent=None):
        row = json.loads(Path(record["core"]).read_text())
        binding = native_binding(row)
        source = Path(record["source"].get("origin_article_path") or record["source"]["article_path"]).resolve()
        if file_hash(source) != record["source"]["binding"]["source_sha256"]:
            raise ValueError("machine_review_source_hash_drift")
        pins = [{"path": str(source), "sha256": file_hash(source)},
                {"path": str(Path(record["core"]).resolve()), "sha256": file_hash(record["core"])},
                {"path": str(Path(record["packet"]).resolve()), "sha256": file_hash(record["packet"])}]
        value = {**binding, "source_sha256": pins[0]["sha256"], "pins": pins,
            'publication_identity':publication_key(record['source']['identity'])}
        old = self.bindings.get(binding["observation_id"])
        if old and {k:v for k,v in old.items() if k!='pins'} != {k:v for k,v in value.items() if k!='pins'}:
            if (not reviewed_parent or not any(self.verify(reviewed_parent,kind=k,binding=old) for k in (('core','fact') if self.policy['version']==2 else ('core',)))
                    or old['formal_sha256']!=value['formal_sha256'] or old['source_sha256']!=value['source_sha256']):
                raise ValueError("machine_review_observation_collision")
        self.bindings[binding["observation_id"]] = value
        with lock(self.root/'.sources.lock'):
            frontier_path=self.root/'source_frontier.json'
            frontier=json.loads(frontier_path.read_text()) if frontier_path.exists() else {}
            changed=frontier.get(value['publication_identity']) not in (None,value['source_sha256'])
            frontier[value['publication_identity']]=value['source_sha256']
            atomic(frontier_path,frontier)
            revision_path=self.root/'revision_frontier.json'
            revisions=json.loads(revision_path.read_text()) if revision_path.exists() else {}
            revision={k:value[k] for k in ('formal_sha256','core_sha256','source_sha256')}
            revision_changed=revisions.get(value['observation_id']) not in (None,revision)
            revisions[value['observation_id']]=revision
            atomic(revision_path,revisions)
        if changed or revision_changed:
            from .machine_publication import PublicationStore
            PublicationStore(self.root.parent/('machine_results_offline' if self.fixture else 'machine_results'),self).publish([])
        return value

    def current_source(self, binding):
        try:
            frontier=json.loads((self.root/'source_frontier.json').read_text())
            return frontier.get(binding['publication_identity'])==binding['source_sha256']
        except (OSError,ValueError,KeyError):return False

    def observe_source(self,source):
        """A new source version invalidates history even if extraction is empty."""
        path=Path(source.get('origin_article_path') or source['article_path'])
        expected=source['binding']['source_sha256'];pmcid=publication_key(source['identity'])
        if file_hash(path)!=expected or publication_key(json.loads(path.read_text()))!=pmcid:
            raise ValueError('machine_source_frontier_binding_mismatch')
        with lock(self.root/'.sources.lock'):
            target=self.root/'source_frontier.json'
            frontier=json.loads(target.read_text()) if target.exists() else {}
            changed=frontier.get(pmcid) not in (None,expected)
            frontier[pmcid]=expected;atomic(target,frontier)
        if changed:
            from .machine_publication import PublicationStore
            PublicationStore(self.root.parent/('machine_results_offline' if self.fixture else 'machine_results'),self).publish([])

    def current_binding(self,binding):
        try:
            revisions=json.loads((self.root/'revision_frontier.json').read_text())
            return self.current_source(binding) and revisions.get(binding['observation_id'])=={
                k:binding[k] for k in ('formal_sha256','core_sha256','source_sha256')}
        except (OSError,ValueError,KeyError):return False

    def _mac(self, value):
        return hmac.new(self._key, canonical(value).encode(), hashlib.sha256).hexdigest()

    def issue(self, kind, binding, lanes, decision):
        if len(lanes) != 2 or {x["lane"] for x in lanes} != {"A", "B"}:
            raise ValueError("two_isolated_review_lanes_required")
        if lanes[0]["request_sha256"] == lanes[1]["request_sha256"]:
            raise ValueError("review_lanes_not_isolated")
        if len({x["model"] for x in lanes}) != 1:
            raise ValueError("same_model_policy_required")
        for lane in lanes:
            if lane["fixture"] != self.fixture:
                raise ValueError("review_receipt_namespace_mismatch")
            for pin in lane["pins"]:
                if file_hash(pin["path"]) != pin["sha256"]:
                    raise ValueError("machine_review_receipt_hash_drift")
        return self._persist(kind,binding,lanes,decision)

    def _persist(self,kind,binding,lanes,decision,*,manual=None):
        payload = {"schema_version": "system_a_machine_authorization_v1", "kind": kind,
                   "policy_id": self.policy_id, "policy_sha256": self.policy_sha256, "namespace": self.namespace,
                   "binding": binding, "lanes": lanes, "decision": decision, "human_gold": False,'runtime_sha256':self.runtime_sha256}
        if manual is not None:payload['system_a_manual_resolution']=manual
        identity = digest(payload)
        value = {**payload, "identity": identity, "signature": self._mac(payload)}
        path = self.root / "authorizations" / (identity + ".json")
        with lock(self.root / ".issuer.lock"):
            if path.exists() and json.loads(path.read_text()) != value:
                raise ValueError("immutable_machine_authorization_drift")
            if not path.exists(): atomic(path, value)
        return {"identity": identity, "path": str(path), "sha256": file_hash(path)}

    def from_review(self,kind,binding,review_pin):
        value=json.loads(Path(review_pin['path']).read_text())
        if not self.verify(review_pin,kind=value['kind'],binding=value['binding']):raise ValueError('upstream_review_not_authorized')
        if self.policy['version']==2 and value['kind']=='fact' and kind!='fact':
            raise ValueError('experimental_fact_cannot_grant_causal_or_publication_authority')
        return self._persist(kind,binding,value['lanes'],'approved',manual=value.get('system_a_manual_resolution'))

    def has_machine_consensus(self,pin):
        """An operator resolution never masquerades as two isolated model lanes."""
        try:
            value=json.loads(Path(pin['path']).read_text());lanes=value['lanes']
            return (not value.get('system_a_manual_resolution') and len(lanes)==2
                and {l['lane'] for l in lanes}=={'A','B'}
                and len({l['model'] for l in lanes})==1
                and len({l['request_sha256'] for l in lanes})==2
                and self.verify(pin,kind=value['kind'],binding=value['binding']))
        except (OSError,ValueError,KeyError,TypeError):return False

    def submit_manual(self,kind,binding,review,*,reviewer):
        """Only the local System A operator entrypoint invokes this, never a model."""
        import getpass
        content={'kind':kind,'binding':binding,'review':review,'reviewer':reviewer,
                 'os_user':getpass.getuser(),'os_uid':os.getuid(),'scope':'SYSTEM_A_OPERATOR_REVIEW_NOT_HUMAN_GOLD'}
        path=self.root/'operator_reviews'/(digest(content)+'.json')
        if not path.exists():atomic(path,content)
        ref={'path':str(path.resolve()),'sha256':file_hash(path)}
        pin=self._persist(kind,binding,[],'approved' if review['overall']=='PASS' else 'pending_review',manual=ref)
        semantic={k:v for k,v in binding.items() if k!='pins'}
        atomic(self.root/'operator_index'/(digest([kind,semantic])+'.json'),pin)
        return pin

    def manual_for(self,kind,binding):
        semantic={k:v for k,v in binding.items() if k!='pins'}
        path=self.root/'operator_index'/(digest([kind,semantic])+'.json')
        if not path.exists():return None
        pin=json.loads(path.read_text());value=json.loads(Path(pin['path']).read_text())
        if not self.verify(pin,kind=kind,binding=value['binding']):return None
        manual=value.get('system_a_manual_resolution')
        if not manual:return None
        review=json.loads(Path(manual['path']).read_text())['review']
        rebound=self._persist(kind,binding,[],'approved',manual=manual)
        return {'status':'APPROVED','authorization':rebound,'reviews':[review],
                'review_mode':'SYSTEM_A_OPERATOR_RESOLUTION','human_gold':False}

    def verify(self, pin, *, kind, binding):
        try:
            if self._runtime_inputs()!=self.runtime_files:return False
            path = Path(pin["path"]).resolve()
            if path.parent != self.root / "authorizations" or file_hash(path) != pin["sha256"]: return False
            value = json.loads(path.read_text())
            signature = value.pop("signature"); identity = value.pop("identity")
            if identity != pin["identity"] or digest(value) != identity or not hmac.compare_digest(signature,self._mac(value)): return False
            if value["kind"] != kind or value["binding"] != binding or value["namespace"] != self.namespace or value["policy_sha256"] != self.policy_sha256 or value.get('runtime_sha256')!=self.runtime_sha256: return False
            for lane in value["lanes"]:
                for ref in lane["pins"]:
                    if file_hash(ref["path"]) != ref["sha256"]: return False
            manual=value.get('system_a_manual_resolution')
            if manual and file_hash(manual['path'])!=manual['sha256']:return False
            for ref in binding.get("pins", []):
                if file_hash(ref["path"]) != ref["sha256"]: return False
            if 'publication_identity' in binding and not self.current_source(binding):return False
            return value["decision"] == "approved"
        except (OSError,ValueError,KeyError,TypeError): return False

    def accepts_native(self, row):
        try:
            native = native_binding(row)
            binding = self.bindings.get(native["observation_id"])
            if not binding or any(binding[k] != v for k,v in native.items()): return False
            if not self.current_binding(binding):return False
            return self.verify(row.get("machine_review_authorization") or {}, kind="core", binding=binding)
        except (ValueError,KeyError,TypeError): return False

    def accepts_fact(self, row):
        if self.policy['version'] != 2:
            return False
        try:
            native = native_binding(row)
            binding = self.bindings.get(native['observation_id'])
            return bool(binding and all(binding.get(k)==v for k,v in native.items())
                and self.current_binding(binding)
                and self.verify(row.get('experimental_fact_authorization') or {},kind='fact',binding=binding))
        except (OSError,ValueError,KeyError,TypeError):
            return False
