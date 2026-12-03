"""Real public XML -> catalog -> request rendering -> V3 hydration, HTTP fixtures only."""
import copy
import json
from pathlib import Path

import pytest

from code_engine.acquisition.pilot_source_adapter import CorpusStageCatalog
from code_engine.discovery.ai_review_shadow import content_hash, file_hash
from code_engine.fulltext.source_windows import verify_plan_accounting
from code_engine.orchestration.pilot_backend import ExistingStagesBackend
from code_engine.orchestration.pilot_quality_contract import GROUP_PREFIX, PACKETS_MARKER, SCHEMA_MARKER
from code_engine.research.blind_source_projection import verify_projection
from code_engine.research.machine_pipeline import prepare_records
from code_engine.research.public_oa import resolve_metadata
from code_engine.research.public_source_adapter import materialize_public_oa
from code_engine.research.publication_identity import publication_key, source_work_key
from code_engine.schemas.fulltext_observation_draft import DRAFT_SCHEMA_VERSION
from code_engine.system_b.annotation_schemas.registry import canonical_json
from tests.test_public_oa import DOI, META, Transport, xml, no_real_network

ROOT = Path(__file__).resolve().parents[1]
QUOTE = 'Quercetin at 25 micromolar reduced HepG2 cell viability versus vehicle after 24 hours.'


class ModelTransport:
    fixture = True
    offline = True

    def __init__(self):
        self.sends = []

    def send(self, provider, body):
        self.sends.append(copy.deepcopy(body))
        user = body['messages'][-1]['content']
        if user.startswith('Source token: '):
            self.token = user.split('\n', 1)[0].split(': ', 1)[1]
            assert QUOTE in user
            result = {'source_record_token': self.token, 'candidates': [{
                'actor_or_intervention': 'Quercetin', 'action': 'source-reported exposure',
                'relation_direction': 'DECREASES', 'response_or_endpoint': 'cell viability',
                'biological_unit': 'HepG2', 'species': None, 'intrinsic_conditioning': None,
                'intrinsic_therapy_context': None, 'intrinsic_disease_or_genotype_context': None,
                'neutral_proposition': 'Quercetin reduced HepG2 cell viability (software response fixture).',
                'construction_evidence_span': {'exact_text': QUOTE}}]}
        elif user.startswith(GROUP_PREFIX):
            packets = json.loads(user.split(PACKETS_MARKER, 1)[1].split(SCHEMA_MARKER, 1)[0])
            group = user.split('\n', 1)[0].split(GROUP_PREFIX, 1)[1]
            schema = json.loads((ROOT / 'runs/20261012_code_pilot_bound_quality_v2_request_freeze_offline/quality_request_manifest.json').read_text())['expected_response_schema']
            fields = schema['properties']['judgments']['items']['properties']['criteria']['required']
            result = {'schema_version': 'PropositionQualityAdjudicationV2', 'source_group_id': group,
                'judgments': [{'schema_version': 'PropositionQualityAdjudicationV2', 'candidate_id': p['candidate_id'],
                    'criteria': {name: 'PASS' for name in fields},
                    'evidence_support_reference': p['evidence']['exact_evidence_span'][:200]} for p in packets]}
        else:
            assert len(body['messages']) == 1
            result = {'schema_version': DRAFT_SCHEMA_VERSION, 'experimental_observations': []}
        return {'model': body['model'], 'usage': {'prompt_tokens': 100, 'completion_tokens': 50},
            'choices': [{'finish_reason': 'stop', 'message': {'content': canonical_json(result)}}]}


def materialized(tmp_path, *, pmid='123', doi=DOI, long=False):
    metadata = {**META, 'pmid': pmid, 'doi': doi}
    sentence = QUOTE + ' The investigators measured the response in a controlled cell experiment.'
    if long:
        sentence += ' Other assay details were recorded for this experiment.' * 1500
    raw = xml(doi=doi, pmid=pmid).replace(b'A measured treatment response with evidence. ' * 8,
        ('PMC999 and 10.1234/private are source identities. ' + sentence).encode())
    transport = Transport(mapping=lambda _: [{'pmid': pmid, 'doi': doi}], source=raw, crossref_doi=doi)
    result = resolve_metadata(metadata, tmp_path / ('oa-' + pmid), fetch=transport)
    assert len(result['sources']) == 1
    artifact = materialize_public_oa(result['sources'][0], metadata, tmp_path / 'derived')
    spec = {'identity': artifact['verified_identity'], 'binding': artifact,
        'article_path': artifact['article_path'], 'handoff': artifact['handoff'], 'complete_source_windows': True}
    return spec, artifact


def backend(tmp_path, *, long=False):
    spec, artifact = materialized(tmp_path, long=long)
    catalog = CorpusStageCatalog(None, {})
    transport = ModelTransport()
    pricing = {stage: {'provider': 'DeepSeek', 'model': 'deepseek-flash',
        'max_input_tokens': 500000, 'max_output_tokens': 32768,
        'input_usd_per_million': '0.30', 'output_usd_per_million': '1.20'}
        for stage in ('builder_v4', 'quality_v2', 'experimental_v3_core')}
    instance = ExistingStagesBackend(repository=ROOT, catalog=catalog, transport=transport,
        pricing=pricing, machine_reviewed=True, live_quality_contract=True)
    return instance, catalog, transport, spec, artifact


def test_public_xml_catalog_builder_live_quality_and_empty_v3_hydration(tmp_path):
    instance, catalog, transport, spec, artifact = backend(tmp_path)
    source = catalog.window_source(spec)
    article = source['article']
    assert article['pmcid'] is None
    assert source['envelope']['schema_version'] == 'PublicOAConstructionInputV1'
    original, mapping = verify_projection(article)
    assert file_hash(Path(article['original_xml_path'])) == article['original_xml_sha256']
    assert original['pmcid'] is None
    assert 'PMC999' not in article['sections'][0]['text']
    assert '10.1234/private' not in article['sections'][0]['text']
    bundles = instance.construction_bundles(spec)
    assert bundles
    assert instance._windowplans[source_work_key(spec['identity'])]
    assert verify_plan_accounting(article, instance._windowplans[source_work_key(spec['identity'])])['accounting_percent'] == 100
    bundle = next(b for b in bundles if QUOTE in b['document']['body_text'])
    builder = instance.builder_request(bundle)
    builder_body = instance.prepare_model_request('builder_v4', builder['request'], provider=builder['provider'],
        model=builder['request']['model'], max_output_tokens=32768)
    builder_response = instance.dispatch_raw(builder['provider'], builder_body)
    quality = instance.quality_request(bundle, builder, builder_response)
    assert quality['live_quality_contract']['version'] == 'live_quality_contract_v1'
    quality_body = instance.prepare_model_request('quality_v2', quality['request'], provider=quality['provider'],
        model=quality['request']['model'], max_output_tokens=32768)
    assert 'Return JSON only' in quality_body['messages'][-1]['content']
    assert quality['quality_payload']['candidate_packets'][0]['evidence']['exact_evidence_span'] == QUOTE
    quality_response = instance.dispatch_raw(quality['provider'], quality_body)
    assert json.loads(quality_response['choices'][0]['message']['content'])['judgments']
    payload = {'article': article, 'window': bundle['window'], 'source_sha256': artifact['source_sha256'],
        'source_artifact': artifact['article_path']}
    v3_body, block, route = instance.prepare_v3_request(payload, model='deepseek-flash', max_output_tokens=32768)
    assert block['paper_metadata']['pmcid'] is None
    assert block['paper_metadata']['pmid'] == '123'
    assert block['block_id'] == bundle['window']['window_id']
    assert route['preflight']['preflight_decision'] == 'execute_as_is'
    assert route['provider_body_sha256'] == content_hash(v3_body)
    response = instance.dispatch_raw('DeepSeek', v3_body)
    derived = instance.derive_response('experimental_v3_core', payload, response, request_body=v3_body)
    assert derived['records'] == []
    assert derived['incomplete']['formal_v3']['experimental_observations'] == []
    assert derived['incomplete']['scientific_authorization'] is False
    assert len(transport.sends) == 3
    assert 'machine_review_authorization' not in artifact
    # This real A gate still refuses unreviewed source artifacts; no transport or
    # Core admission is mocked into existence by source validation or Quality PASS.
    with pytest.raises(ValueError, match='system_a_review_authority_not_active'):
        prepare_records([{'source': spec}], lambda *args: pytest.fail('review must not run'), tmp_path / 'admission')


def test_optional_pmcids_do_not_merge_distinct_pubmed_publications(tmp_path):
    spec1, artifact1 = materialized(tmp_path, pmid='123', doi=DOI)
    spec2, artifact2 = materialized(tmp_path, pmid='456', doi='10.1234/other')
    assert spec1['identity']['pmcid'] is None and spec2['identity']['pmcid'] is None
    assert publication_key(spec1['identity']) == 'pubmed:123'
    assert publication_key(spec2['identity']) == 'pubmed:456'
    assert source_work_key(spec1['identity']) != source_work_key(spec2['identity'])
    assert artifact1['source_work_key'] == source_work_key(spec1['identity'])
    assert artifact2['source_work_key'] == source_work_key(spec2['identity'])


def test_catalog_backend_accounts_for_complete_large_public_source(tmp_path):
    instance, catalog, transport, spec, artifact = backend(tmp_path, long=True)
    source = catalog.window_source(spec)
    assert sum(len(s['text']) for s in source['article']['sections']) > 60000
    bundles = instance.construction_bundles(spec)
    plan = instance._windowplans[source_work_key(spec['identity'])]
    assert len(bundles) > 1
    assert all(len(b['document']['body_text']) <= 16000 for b in bundles)
    assert verify_plan_accounting(source['article'], plan)['accounting_percent'] == 100
    assert not source['envelope']['construction_scope']['source_processing_complete']
    assert not transport.sends


def test_materialized_source_hash_drift_blocks_backend_before_any_request(tmp_path):
    instance, catalog, transport, spec, artifact = backend(tmp_path)
    path = Path(spec['article_path'])
    article = json.loads(path.read_bytes())
    article['sections'][0]['text'] += ' invented source text'
    path.write_text(canonical_json(article))
    with pytest.raises(ValueError, match='blinding_source_mapping_drift'):
        instance.construction_bundles(spec)
    assert not transport.sends
