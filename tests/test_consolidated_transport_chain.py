"""V11 source-to-publication engineering chain; only provider IO is replaced.

The two JATS papers and model responses are declared synthetic engineering
fixtures. All parsing, source mapping, gates, review receipts, Context, L4 and
publication use production implementations. This does not validate real science.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import socket

import pytest

from code_engine.corpus.historical_seen import HistoricalSeen
from code_engine.fulltext.source_windows import jats_source_view
from code_engine.orchestration.pilot_backend import ExistingStagesBackend
from code_engine.orchestration.pilot_budget import ModelBudget
from code_engine.orchestration.pilot_case import PilotCaseExecutor
from code_engine.research.machine_authority import MachineAuthority
from code_engine.research.machine_policy import POLICY_V2, POLICY_V2_SHA256
from code_engine.research.machine_publication import PublicationStore
from code_engine.research.question_answer import build_answer
from code_engine.research.storage import atomic, digest, file_hash
from code_engine.schemas.fulltext_observation_draft import live_draft_prompt_examples, LIVE_DRAFT_SCHEMA_VERSION
from code_engine.query.intake import parse_research_intake, ResearchIntakeResult
from tests.pilot_offline_support import fixture_budget
from tests.test_system_a_layered_v2 import ReviewTransportV2, identity_pin


@pytest.fixture(autouse=True)
def no_external_io(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError('ENGINEERING_TRANSPORT_FIXTURE_FORBIDS_REAL_NETWORK')
    for name in ('connect', 'connect_ex'):
        monkeypatch.setattr(socket.socket, name, deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)


def sentence(direction):
    return (f'Quercetin treatment at 10 nM for 24 h {direction} cell viability versus vehicle '
        'in human HepG2 cultured cells, with healthy wild-type cells maintained in culture medium and measured by MTT.')


class EngineeringCatalog:
    def __init__(self, root):
        self.specs = []
        for index, direction in enumerate(('decreased', 'increased')):
            identity = {'pmid': str(900010001 + index), 'pmcid': f'PMC{900010001 + index}',
                'doi': f'10.9999/synthetic-engineering-{index}'}
            source = root / str(index)
            source.mkdir(parents=True)
            xml = source / 'article.xml'
            xml.write_text('<article article-type="research-article"><front><article-meta>'
                '<title-group><article-title>SYNTHETIC ENGINEERING FIXTURE</article-title></title-group>'
                '</article-meta></front><body><sec sec-type="results"><title>Results</title><p>'
                + sentence(direction) + '</p></sec></body></article>')
            article = source / 'article.json'
            atomic(article, jats_source_view(xml, identity))
            self.specs.append({'identity': identity, 'article_path': str(article), 'jats_path': str(xml),
                'binding': {'source_sha256': file_hash(article)}, 'complete_source_windows': True,
                'source_token': 'src_' + hashlib.sha256(f'SYNTHETIC SOURCE {index}'.encode()).hexdigest()})
        self.fingerprint = digest(self.specs)

    def select_sources(self, request):
        return self.specs

    def window_source(self, spec):
        return {'article': json.loads(Path(spec['article_path']).read_text()), 'token': spec['source_token']}

    def coverage(self, case_id):
        return {'case_id': case_id, 'partial': False, 'sources': len(self.specs),
            'fixture_inventory_exhausted': True, 'acquisition_execution': 'synthetic_local_JATS_fixture'}


def draft_response(anchor, direction):
    _, payload = live_draft_prompt_examples()
    row = payload['experimental_observations'][0]
    row['experiment'].update(experiment_label_raw='Quercetin treatment', evidence_family_label_raw='Quercetin treatment',
        experimental_design_raw=sentence(direction), design_type_raw='in_vitro', species_raw='human',
        model_system_raw='cultured cells', cell_line_or_type_raw='HepG2', tissue_raw=None,
        disease_model_raw='healthy', genotype_raw='wild-type', cohort_raw=None, sample_raw=None,
        comparison_arm_raw='Quercetin treatment', control_arm_raw='vehicle')
    row['interventions'] = [row['interventions'][0]]
    row['interventions'][0].update(role_raw='primary', intervention_type_raw='drug_treatment',
        intervention_target_mention=None, agent_or_drug_mention='Quercetin', intervention_method_raw='treatment',
        dose_raw='10 nM', duration_raw='24 h', route_raw='culture medium', condition_raw='culture medium')
    row['measurement'].update(measurement_dimension_raw='viability', measured_entity_mention='cell viability',
        outcome_mention='cell viability', endpoint_raw='cell viability', assay_or_readout_raw='MTT')
    row['observation'].update(observed_result=direction + ' cell viability', lexical_direction_raw='negative' if direction == 'decreased' else 'positive',
        quantitative_result_raw=None, statistical_support_raw=None, uncertainty_raw=None,
        comparison_raw='versus vehicle', negation=False)
    row['candidate_relation'].update(subject_mention='Quercetin', object_mention='cell viability',
        relation_wording_raw=direction, lexical_direction_raw='negative' if direction == 'decreased' else 'positive',
        evidence_design_raw='drug treatment compared with vehicle', confidence_or_qualification_raw=None)
    row.update(combination_mode_raw='single', statement_role='current_study_experiment',
        interpretation_raw=None, interpretation_evidence=None, extraction_warnings_raw=[])
    for reference in [*row['evidence_references'], row['observation']['evidence'], row['measurement']['evidence'],
            row['interventions'][0]['evidence'], row['candidate_relation']['evidence']]:
        reference.update(evidence_anchor_ids=[anchor], model_selected_excerpt_raw=sentence(direction))
    return payload


class ChainTransport(ReviewTransportV2):
    """External-byte fixtures only: no validator or authority is replaced."""
    def __init__(self, fault=None):
        super().__init__(fault)
        self.external_stages = []

    def send(self, provider, body, *, raw_response_sink=None):
        user = body['messages'][-1]['content']
        try:
            payload = json.loads(user)
        except ValueError:
            payload = None
        if isinstance(payload, dict) and 'kind' in payload:
            self.external_stages.append('machine_scientific_review:' + payload['kind'])
            raw = super().send(provider, body, raw_response_sink=None)
            if payload['kind'] == 'fact':
                value = json.loads(raw['choices'][0]['message']['content'])
                core = payload['candidate']['ExperimentalCore']
                measurement, result = core['measurements'][0], core['results'][0]
                refs = [e['review_evidence_id'] for e in payload['source_evidence']]
                for factor in core['factors']:
                    if factor['role'] not in ('intervention', 'treatment', 'exposure', 'genetic_manipulation', 'control'):
                        continue
                    control = factor['role'] == 'control'
                    value['link_proposals'].append({'relation_type': 'result_compared_against_factor' if control else 'factor_applies_to_measurement',
                        'source_ref': result['observed_result_id'] if control else factor['factor_id'],
                        'target_ref': factor['factor_id'] if control else measurement['measurement_id'],
                        'evidence_refs': refs, 'rationale': 'Explicit SYNTHETIC treatment/measurement/vehicle source relation.'})
                raw['choices'][0]['message']['content'] = json.dumps(value)
        elif LIVE_DRAFT_SCHEMA_VERSION in body['messages'][0]['content']:
            self.external_stages.append('experimental_v3_core')
            anchored = body['messages'][0]['content'].split('FULLTEXT_BLOCK:\n')[-1]
            anchor = re.search(r'\[([^\]]+:S\d+)\]', anchored).group(1)
            direction = 'decreased' if 'decreased cell viability' in anchored else 'increased'
            value = draft_response(anchor, direction)
            raw = self.envelope(body, value)
        elif user.startswith('Source token: '):
            self.external_stages.append('builder_v4')
            token = user.splitlines()[0].split(': ', 1)[1]
            direction = 'decreased' if 'decreased cell viability' in user else 'increased'
            value = {'source_record_token': token, 'candidates': [{
                'actor_or_intervention': 'Quercetin', 'action': 'treatment',
                'relation_direction': 'DECREASES' if direction == 'decreased' else 'INCREASES',
                'response_or_endpoint': 'cell viability', 'biological_unit': 'HepG2', 'species': 'human',
                'intrinsic_conditioning': '10 nM for 24 h', 'intrinsic_therapy_context': None,
                'intrinsic_disease_or_genotype_context': 'healthy wild-type',
                'neutral_proposition': 'Quercetin ' + ('lowers' if direction == 'decreased' else 'raises') + ' cell viability in HepG2.',
                'construction_evidence_span': {'exact_text': sentence(direction)}}]}
            raw = self.envelope(body, value)
        else:
            self.external_stages.append('quality_v2')
            group = re.search(r'Source-local group ID: (\S+)', user).group(1)
            packet_text = user.split('Candidate packets JSON (each candidate has its own evidence span and bounded context):\n')[1]
            packets = json.JSONDecoder().raw_decode(packet_text)[0]
            frozen = json.loads(Path('runs/20261012_code_pilot_bound_quality_v2_request_freeze_offline/quality_request_manifest.json').read_text())
            criteria = frozen['expected_response_schema']['properties']['judgments']['items']['properties']['criteria']['required']
            value = {'schema_version': 'PropositionQualityAdjudicationV2', 'source_group_id': group,
                'judgments': [{'schema_version': 'PropositionQualityAdjudicationV2', 'candidate_id': p['candidate_id'],
                    'criteria': {name: 'PASS' for name in criteria},
                    'evidence_support_reference': p['evidence']['exact_evidence_span'][:240]} for p in packets]}
            raw = self.envelope(body, value)
        if isinstance(payload, dict) and payload.get('required_field_audit'):
            # Only external response bytes are supplied. The actual field
            # contract, review receipt and scientific gates run unchanged.
            value = json.loads(raw['choices'][0]['message']['content'])
            value['field_audit'] = [{'field_path': item['field_path'],
                'observed_candidate_value': item['candidate_value'], 'status': 'PASS',
                'rationale': 'Explicit SYNTHETIC source field; not real scientific validation.',
                'evidence_refs': [e['review_evidence_id'] for e in payload['source_evidence']]}
                for item in payload['required_field_audit']]
            raw['choices'][0]['message']['content'] = json.dumps(value)
        if raw_response_sink:
            raw_response_sink(json.dumps(raw).encode())
        return raw

    @staticmethod
    def envelope(body, value):
        return {'model': body['model'], 'usage': {'prompt_tokens': 100, 'completion_tokens': 50},
            'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(value)}}]}


def execute_chain(root, *, fault=None, request_updates=None, review_field_contract=None):
    root.mkdir(parents=True, exist_ok=True)
    catalog = EngineeringCatalog(root / 'sources')
    excluded = {'certified': True, 'coverage': {'opaque_captures': []},
        'source_identity_sets': {key: [s['identity'][key] for s in catalog.specs] for key in ('pmid', 'pmcid', 'doi')},
        'candidate_tracking': {'candidate_id': [], 'candidate_payload_sha256': []}, 'file_inventory': []}
    excluded['source_identity_sets']['untyped_ncbi_uid'] = []
    excluded['root_sha256'] = digest(excluded)
    registry = root / 'synthetic_seen.json'
    atomic(registry, excluded)
    seen = HistoricalSeen(registry, excluded['root_sha256'], admission_ledger=root / 'exposures.sqlite')
    config = fixture_budget('20', '20')
    settings = config['models'].pop('fixture')
    settings.update(provider='DeepSeek', model='deepseek-flash', max_output_tokens=32768)
    config['models'] = {'batch': settings, 'machine_scientific_review': deepcopy(settings)}
    config['scientific_policy'] = {'id': POLICY_V2['id'], 'sha256': POLICY_V2_SHA256}
    budget = ModelBudget(root / 'fixture_budget.sqlite', config, offline=True)
    transport = ChainTransport(fault)
    backend = ExistingStagesBackend(repository=Path.cwd(), catalog=catalog, transport=transport,
        pricing={stage: settings for stage in ('builder_v4', 'quality_v2', 'experimental_v3_core', 'machine_scientific_review')},
        machine_reviewed=True, scientific_policy=POLICY_V2['id'], live_quality_contract=True, consolidated_repair=True,
        review_field_contract=review_field_contract)
    authority = MachineAuthority(root / 'authority', fixture=True, policy_id=POLICY_V2['id'], identity_resources=identity_pin(root),
        review_field_contract=review_field_contract)
    request = {'case_id': 'CONSOLIDATED_ENGINEERING', 'question': 'How does Quercetin affect cell viability in cultured cells?',
        'scope': {'fixture': True}, 'scientific_scope': {'entity': 'cell viability'},
        'evidence_mode': 'authentic_seen_replay', 'execution_profile': 'machine-reviewed-v2',
        'recovery_contract': 'targeted_pipeline_recovery_v2', 'assessment_generation': 'native_source_assessment_generation_v1',
        'preserve_extraction_assets': True, 'max_pairs': None,
        'model_stages': {stage: 'machine_scientific_review' if stage == 'machine_scientific_review' else 'batch'
            for stage in ('builder_v4', 'quality_v2', 'experimental_v3_core', 'machine_scientific_review')}}
    # This test begins at a declared frozen planning input, as the real
    # post-discovery executor does. It does not claim to test an LLM planner or
    # treat planning labels as entity authority. Schema/question hashes and
    # scope projection still run; no intake function is replaced.
    planned = parse_research_intake(request['question'], execute=False, use_api=False).model_dump(mode='json')
    concepts = [{'concept_id': digest(label)[:12], 'text': label, 'concept_type': kind,
        'source': 'SYNTHETIC_FROZEN_PLANNING_FIXTURE', 'importance': 1.0, 'warnings': []}
        for label, kind in (('Quercetin', 'compound'), ('cultured cells', 'cell_line'), ('cell viability', 'endpoint'))]
    for intent in (planned['research_intent'], planned['semantic_intake']['research_intent']):
        intent.update(primary_entities=['Quercetin', 'cultured cells'], outcome_entities=['cell viability'])
    planned.update(search_concepts=[c['text'] for c in concepts], semantic_search_concepts=concepts, seed_triples=[])
    planned['semantic_intake'].update(search_concepts=concepts, seed_triples=[])
    intake = root / 'frozen_planning_fixture.json'
    atomic(intake, ResearchIntakeResult.model_validate(planned).model_dump(mode='json'))
    request['frozen_semantic_intake'] = {'path': str(intake), 'sha256': file_hash(intake)}
    request.update(request_updates or {})
    executor = PilotCaseExecutor(root / 'cases', seen, budget, backend)
    with authority.active():
        package = executor.run(request)
    return package, authority, transport, budget, executor, request


@pytest.mark.parametrize('field_contract', ['candidate-field-audit-v1', 'candidate-field-audit-v2'])
def test_explicit_field_contract_real_gates_context_l4_and_publication(tmp_path, field_contract):
    package, authority, transport, budget, executor, request = execute_chain(tmp_path,
        review_field_contract=field_contract)
    assert package['terminal_state'] == 'MACHINE_FORMAL_CONFLICT_PUBLISHED', package['reason']
    admission = package['run_manifest']['machine_admission_summary']
    assert admission['fact_admitted_records'] == admission['strict_causal_records'] == 2
    for row in admission['observations']:
        for name in ('fact_review', 'core_review'):
            assert all(value['field_audit'] for value in row[name]['reviews'])
        assert row['fact_gate']['eligible']
    snapshot = PublicationStore(tmp_path / 'machine_results_offline', authority).publish([])
    assert len(snapshot['experimental_facts']) == 2
    assert len(snapshot['formal_conflicts']) == 1
    before = len(transport.external_stages), budget.snapshot()
    with authority.active():
        assert executor.run(request) == package
    assert (len(transport.external_stages), budget.snapshot()) == before


def test_v11_transport_extraction_through_context_l4_publication_and_answer(tmp_path):
    package, authority, transport, budget, executor, request = execute_chain(tmp_path)
    manifest = package['run_manifest']
    assert manifest['stage_contract_version'] == 'case_stages_v11_consolidated_repair'
    assert package['terminal_state'] == 'MACHINE_FORMAL_CONFLICT_PUBLISHED', package['reason']
    assert manifest['machine_admission_summary']['fact_admitted_records'] == 2
    assert manifest['machine_admission_summary']['strict_causal_records'] == 2
    assert all(row['fact_preflight']['eligible_for_review'] and row['fact_gate']['eligible']
        for row in manifest['machine_admission_summary']['observations'])
    assert all(coverage['source_processing_complete']
        for coverage in manifest['fulltext_coverage'].values())
    statuses = {stage['stage']: stage['status'] for stage in manifest['stages']}
    for stage in ('builder_v4', 'quality_v2', 'experimental_v3_core', 'machine_scientific_admission',
            'machine_experimental_fact_publication', 'formal_qualification_dispatch', 'machine_publication'):
        assert statuses[stage] == 'executed'
    result = json.loads((tmp_path / 'cases/CONSOLIDATED_ENGINEERING/formal_qualification_dispatch.json').read_text())
    assert result['decisions'][0]['status'] == 'FORMAL_CONFLICT_CONFIRMED'
    assert result['decisions'][0]['context_applicability']['ready_for_effect_review']
    publisher = PublicationStore(tmp_path / 'machine_results_offline', authority)
    snapshot = publisher.publish(result['decisions'])
    assert len(snapshot['experimental_facts']) == 2
    assert len(snapshot['formal_conflicts']) == len(snapshot['hypotheses']) == 1
    assert snapshot['hypotheses'][0]['status'] == 'UNVALIDATED_HYPOTHESIS'
    assert not snapshot['production_publication'] and not snapshot['human_gold']
    case = tmp_path / 'cases/CONSOLIDATED_ENGINEERING'
    intake_pin = {'path': str(case / 'intake.json'), 'sha256': file_hash(case / 'intake.json')}
    answer = build_answer(request['question'], authority=authority, facts=snapshot['experimental_facts'],
        decisions=result['decisions'], intake_pin=intake_pin)
    assert answer['answer_status'] == 'SUPPORTED_WITHIN_REVIEWED_COMPARISONS', answer
    assert len(answer['evidence_rows']) == 2 and len(answer['comparisons']) == 1
    assert {'builder_v4', 'quality_v2', 'experimental_v3_core', 'machine_scientific_review:fact',
        'machine_scientific_review:core', 'machine_scientific_review:context',
        'machine_scientific_review:applicability', 'machine_scientific_review:pair'} <= set(transport.external_stages)
    before = len(transport.external_stages), budget.snapshot()
    with authority.active():
        assert executor.run(request) == package
    assert (len(transport.external_stages), budget.snapshot()) == before
    assert publisher.publish(result['decisions'])['history_count'] == 1


@pytest.mark.parametrize('fault,fact_count', [('fact_disagreement', 0),
    ('applicability_unknown', 2), ('major', 2), ('potentially_explanatory', 2)])
def test_v11_transport_negative_science_states_cannot_publish_conflict(tmp_path, fault, fact_count):
    package, authority, transport, budget, executor, request = execute_chain(tmp_path, fault=fault)
    assert package['run_manifest']['stage_contract_version'] == 'case_stages_v11_consolidated_repair'
    admission = package['run_manifest']['machine_admission_summary']
    assert admission['fact_admitted_records'] == admission['strict_causal_records'] == fact_count
    snapshot = PublicationStore(tmp_path / 'machine_results_offline', authority).publish([])
    assert len(snapshot['experimental_facts']) == fact_count
    assert not snapshot['formal_conflicts'] and not snapshot['hypotheses']
    assert transport.external_stages.count('experimental_v3_core') == 2
