"""Source-scoped recovery never treats paraphrases or reviewer PASS as facts."""
from copy import deepcopy
import hashlib
import json

from code_engine.extraction_assets.experimental_core.assembly import assemble_v3, MACHINE_VERSION
from code_engine.research.machine_component_recovery import recover_source_components
from code_engine.research.machine_facts import preflight_experimental_fact, validate_experimental_fact
from code_engine.research.machine_facts import _literal_components
from code_engine.research.machine_policy import POLICY_SHA256, POLICY_V2_SHA256
from code_engine.research.machine_review import request_body
from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_links import materialize_reviewed_links
from code_engine.research.machine_pipeline import evidence_for
from code_engine.research.machine_review import dual_review
from code_engine.research.storage import atomic
from tests.test_machine_facts_v2 import authorize, edit
from tests.test_system_a_machine_pipeline import synthetic_record
from tests.test_system_a_machine_pipeline import ReviewTransport, model_call


def assemble(record):
    envelope = json.loads(record['core'].read_text())
    formal = envelope['ExperimentalObservationV3']
    article = json.loads(open(record['source']['article_path']).read())
    return assemble_v3(formal, source_artifact=record['core'],
        source_blocks={article['sections'][0]['block_id']: article['sections'][0]['text']},
        separate_raw_values=True)['envelope']


def test_declared_arm_references_recovered_without_inferring_links(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    rebuilt = assemble(record)
    core = rebuilt['ExperimentalCore']
    arm = next(f for f in core['factors'] if f['role'] == 'control')
    assert arm['raw_text'] == 'vehicle'
    assert arm['evidence_anchor_ids'] == ['SOFTWARE_ANCHOR']
    assert arm['authority_status'] == 'candidate_only'
    assert not core['results'][0]['comparison_factor_refs']
    assert not any(l['relation_type'] == 'factor_applies_to_measurement' for l in core['linkages'])
    atomic(record['core'], rebuilt)
    preflight = preflight_experimental_fact(record)
    assert preflight['eligible_for_review'], preflight
    assert 'fact_comparative_result_comparator_missing' in preflight['review_requirements']
    assert 'fact_explicit_intervention_measurement_link_missing' in preflight['review_requirements']
    assert not preflight['scientific_authorization'] and not preflight['fact_eligible']


def test_paraphrased_arm_remains_unknown_not_substring_rewritten(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    edit(record, lambda formal, core: formal['experiment'].update(control_arm_raw='vehicle treated group'))
    rebuilt = assemble(record)
    arm = next(f for f in rebuilt['ExperimentalCore']['factors'] if f['role'] == 'control')
    assert arm['raw_text'] is None and arm['evidence_anchor_ids'] == []
    assert arm['extracted_value']['raw_text'] == 'vehicle treated group'
    atomic(record['core'], rebuilt)
    preflight = preflight_experimental_fact(record)
    assert not preflight['eligible_for_review']
    assert 'fact_factor_raw_identity_missing' in preflight['blockers']


def test_unreferenced_span_cannot_recover_arm_or_measurement(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    envelope = json.loads(record['core'].read_text())
    formal = envelope['ExperimentalObservationV3']
    span = deepcopy(formal['provenance']['evidence_spans'][0])
    span.update(evidence_span_id='UNDECLARED_ANCHOR', anchor_id='UNDECLARED_ANCHOR')
    formal['provenance']['evidence_spans'].append(span)
    declared = formal['provenance']['evidence_spans'][0]
    start = declared['text'].index('AKT1 knockout in healthy')
    declared.update(char_start=start, text=declared['text'][start:])
    declared['text_hash'] = hashlib.sha256(declared['text'].encode()).hexdigest()
    # The full original paragraph exists under an undeclared anchor. Citation
    # existence alone cannot supply vehicle/TP53 missing from the declared one.
    atomic(record['core'], envelope)
    rebuilt = assemble(record)['ExperimentalCore']
    control = next(f for f in rebuilt['factors'] if f['role'] == 'control')
    assert control['raw_text'] is None and not control['evidence_anchor_ids']
    assert rebuilt['measurements'][0]['property_or_endpoint_raw'] is None


def test_endpoint_alternative_is_literal_and_extracted_label_is_preserved(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    edit(record, lambda formal, core: formal['measurement'].update(
        endpoint_raw='TP53 protein expression outcome', outcome_mention='TP53'))
    measurement = assemble(record)['ExperimentalCore']['measurements'][0]
    assert measurement['property_or_endpoint_raw'] == 'TP53'
    assert measurement['property_or_endpoint_extracted'] == 'TP53 protein expression outcome'


def test_recovery_writes_new_version_and_does_not_inherit_authorization(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    edit(record, lambda formal, core: core['revision']['provenance'].update(
        producer='v3_explicit_component_assembly_v2_raw_extracted_separation'))
    parent = record['core'].read_bytes()
    record['experimental_fact_authorization'] = {'fake': 'parent_receipt'}
    recovered = recover_source_components(record, tmp_path / 'recovered')
    assert recovered is not None and record['core'].read_bytes() == parent
    assert not recovered.get('experimental_fact_authorization')
    envelope = json.loads(recovered['core'].read_text())
    assert envelope['ExperimentalCore']['revision']['provenance']['producer'] == MACHINE_VERSION
    assert envelope['component_recovery']['formal_unchanged']
    assert not envelope['component_recovery']['inherited_review_authorizations']
    assert recover_source_components({**record, **recovered}, tmp_path / 'again') is None
    assert recover_source_components(record, tmp_path / 'recovered') == recovered


def test_preflight_does_not_allow_review_pass_to_replace_missing_links(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    def remove_link(formal, core):
        core['linkages'] = [l for l in core['linkages'] if l['relation_type'] != 'factor_applies_to_measurement']
        core['revision']['linkage_record_ids'] = [l['linkage_id'] for l in core['linkages']]
    edit(record, remove_link)
    preflight = preflight_experimental_fact(record)
    assert preflight['eligible_for_review']
    store, review = authorize(tmp_path, record)
    postflight = validate_experimental_fact(record, store, review)
    assert not postflight['eligible']
    assert set(preflight['review_requirements']) <= set(postflight['reasons'])


def test_preflight_source_drift_blocks_before_any_review(tmp_path):
    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    article = record['source']['article_path']
    open(article, 'w').write('{}')
    preflight = preflight_experimental_fact(record)
    assert not preflight['eligible_for_review']
    assert preflight['blockers'] == ['B3_native_source_hash_mismatch']


def test_v2_fact_request_requires_explicit_source_bound_link_proposals():
    prompt = request_body({'policy_sha256': POLICY_V2_SHA256}, model='fixture',
        max_output_tokens=1024)['messages'][0]['content']
    assert 'For core review only' not in prompt
    assert 'For core and fact review' in prompt
    assert 'type_specific_linkage may PASS only when link_proposals supplies that exact relation' in prompt
    assert 'A comparator factor merely existing in the array does not link it to the result' in prompt
    legacy = request_body({'policy_sha256': POLICY_SHA256}, model='fixture',
        max_output_tokens=1024)['messages'][0]['content']
    assert 'For core review only' in legacy
    assert 'For core and fact review' not in legacy


def test_physical_segments_preserve_each_cell_without_fabricating_continuous_quote():
    core = {'factors': [{'raw_text': 'vehicle', 'evidence_anchor_ids': ['TABLE_PARENT']}],
        'measurements': [], 'results': [], 'linkages': []}
    texts = {'TABLE_PARENT': ['vehicle', 'treated']}
    assert _literal_components(core, texts) == []
    core['factors'][0]['raw_text'] = 'vehicle treated'
    assert _literal_components(core, texts) == ['fact_component_not_literal_source_bound:factors.raw_text']


def test_source_reassembled_candidate_requires_new_real_fact_review_and_links(tmp_path):
    class FactLinksTransport(ReviewTransport):
        def send(self, provider, body, *, raw_response_sink=None):
            raw = super().send(provider, body, raw_response_sink=None)
            payload = json.loads(body['messages'][-1]['content'])
            if payload['kind'] == 'fact':
                core = payload['candidate']['ExperimentalCore']
                measurement, result = core['measurements'][0], core['results'][0]
                refs = [e['review_evidence_id'] for e in payload['source_evidence']]
                value = json.loads(raw['choices'][0]['message']['content'])
                value['link_proposals'] = []
                for factor in core['factors']:
                    if factor['role'] not in ('intervention', 'treatment', 'exposure', 'genetic_manipulation', 'control'):
                        continue
                    control = factor['role'] == 'control'
                    value['link_proposals'].append({
                        'relation_type': 'result_compared_against_factor' if control else 'factor_applies_to_measurement',
                        'source_ref': result['observed_result_id'] if control else factor['factor_id'],
                        'target_ref': factor['factor_id'] if control else measurement['measurement_id'],
                        'evidence_refs': refs, 'rationale': 'Explicit synthetic knockout versus vehicle comparison.'})
                raw['choices'][0]['message']['content'] = json.dumps(value)
            if raw_response_sink:
                raw_response_sink(json.dumps(raw).encode())
            return raw

    record = synthetic_record(tmp_path / 'record', 0, 'decreased')
    atomic(record['core'], assemble(record))
    assert preflight_experimental_fact(record)['eligible_for_review']
    authority = MachineAuthority(tmp_path / 'authority', fixture=True, policy_id='machine-dual-review-v2')
    transport = FactLinksTransport()
    with authority.active():
        binding = authority.register(record)
        candidate = json.loads(record['core'].read_text())
        evidence = evidence_for(record, 'observation')
        review = dual_review('fact', binding, candidate, evidence,
            model_call(tmp_path / 'raw', transport), authority, record['record_key'])
        assert review['status'] == 'APPROVED'
        assert not validate_experimental_fact(record, authority, review)['eligible']
        materialized = materialize_reviewed_links(record, review, evidence, authority,
            tmp_path / 'reviewed', review_kind='fact')
        parent = review['authorization']
        record.update({k: materialized[k] for k in ('core', 'packet', 'prepared')})
        binding = authority.register(record, reviewed_parent=parent)
        review['authorization'] = authority.from_review('fact', binding, parent)
        record['experimental_fact_authorization'] = review['authorization']
        gate = validate_experimental_fact(record, authority, review)
        assert gate['eligible'], gate
        assert not gate['causal_eligible'] and not gate['publication_eligible']
        assert POLICY_V2_SHA256 in json.loads(record['core'].read_text())['ExperimentalCore']['revision']['provenance']['deterministic_rule_refs']
        assert len(transport.sends) == 2
