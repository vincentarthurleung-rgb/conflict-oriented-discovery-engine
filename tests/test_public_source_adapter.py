"""Public source construction materialization is local and grants no authority."""
import hashlib
import json
from pathlib import Path

import pytest

from code_engine.construction.handoff_adapter import validate_construction_document
from code_engine.fulltext.source_windows import grouped_plan_windows, verify_plan_accounting
from code_engine.research.blind_source_projection import verify_projection, resolve_original_span
from code_engine.research.public_oa import resolve_metadata
from code_engine.research.public_source_adapter import materialize_public_oa
from tests.test_public_oa import DOI, META, Transport, xml, no_real_network


def package(tmp_path, *, raw=None, metadata=None, transport=None):
    return resolve_metadata(metadata or META, tmp_path / 'oa', fetch=transport or Transport(source=raw or xml()))['sources'][0]


def test_materialization_is_complete_blind_local_idempotent_and_no_pmc_fabrication(tmp_path):
    raw = xml().replace(b'A measured', b'PMCID PMC999 and DOI 10.1234/identity identify this reference. A measured')
    source = package(tmp_path, raw=raw)
    result = materialize_public_oa(source, META, tmp_path / 'derived')
    assert result['status'] == 'available'
    assert result['verified_identity']['pmcid'] is None
    assert result['publication_key'] == 'pubmed:123'
    assert result['source_work_key'].startswith('source_')
    assert result['scientific_authorization'] is False
    article = json.loads(Path(result['article_path']).read_bytes())
    original, mapping = verify_projection(article)
    assert len(original['sections']) == len(article['sections'])
    assert 'PMC999' in original['sections'][0]['text']
    assert 'PMC999' not in article['sections'][0]['text']
    assert '10.1234/identity' not in article['sections'][0]['text']
    assert any(row['redactions'] for row in mapping['regions'])
    envelope = json.loads(Path(result['construction_envelope']['path']).read_bytes())
    assert envelope['schema_version'] == 'PublicOAConstructionInputV1'
    assert envelope['scientific_authorization'] is False
    token = envelope['controller_private_provenance']['opaque_source_token']
    validate_construction_document(envelope['construction_document'], token)
    assert envelope['construction_scope']['complete_source_requires_windows']
    assert materialize_public_oa(source, META, tmp_path / 'derived') == result


def test_public_source_without_pmid_keeps_doi_publication_key(tmp_path):
    metadata = {'doi': DOI}
    transport = Transport(mapping=lambda _: [{'doi': DOI}], source=xml(pmid=''))
    source = package(tmp_path, metadata=metadata, transport=transport)
    result = materialize_public_oa(source, metadata, tmp_path / 'derived')
    assert result['verified_identity'] == {'pmid': None, 'pmcid': None, 'doi': DOI}
    assert result['publication_key'] == 'doi:' + DOI


def test_masked_spans_cannot_become_verbatim_evidence(tmp_path):
    source = package(tmp_path, raw=xml().replace(b'A measured', b'PMC999 A measured'))
    result = materialize_public_oa(source, META, tmp_path / 'derived')
    article = json.loads(Path(result['article_path']).read_bytes())
    section = article['sections'][0]
    mask = section['text'].index('\u2588')
    with pytest.raises(ValueError, match='masked_identity_span'):
        resolve_original_span(article, section['source_region_id'], mask, mask + 6,
            expected_projected_sha256=hashlib.sha256(section['text'][mask:mask+6].encode()).hexdigest())
    start = section['text'].index('A measured')
    resolved = resolve_original_span(article, section['source_region_id'], start, start+10,
        expected_projected_sha256=hashlib.sha256(section['text'][start:start+10].encode()).hexdigest())
    assert resolved['text'] == 'A measured'
    assert resolved['scientific_authorization'] is False


def test_complete_large_article_does_not_truncate_to_construction_limit(tmp_path):
    raw = xml().replace(b'A measured treatment response with evidence. ' * 8,
        b'A measured treatment response with evidence. ' * 2000)
    source = package(tmp_path, raw=raw)
    result = materialize_public_oa(source, META, tmp_path / 'derived')
    article = json.loads(Path(result['article_path']).read_bytes())
    assert sum(len(region['text']) for region in article['sections']) > 60000
    envelope = json.loads(Path(result['construction_envelope']['path']).read_bytes())
    assert len(envelope['construction_document']['body_text']) <= 16000
    assert not envelope['construction_scope']['source_processing_complete']
    plan = grouped_plan_windows(article, result['source_sha256'], routing_domain='general_biomedical')
    assert len(plan['windows']) > 1
    assert verify_plan_accounting(article, plan)['accounting_percent'] == 100


def test_package_and_metadata_tampering_fail_before_materialization(tmp_path):
    source = package(tmp_path)
    with pytest.raises(ValueError, match='package_metadata_identity_mismatch'):
        materialize_public_oa(source, {**META, 'pmid': '999'}, tmp_path / 'derived')
    (Path(source).parent / 'source.xml').write_bytes(xml(doi='10.1234/wrong'))
    with pytest.raises(ValueError, match='source_integrity_mismatch'):
        materialize_public_oa(source, META, tmp_path / 'derived')


def test_token_and_projection_drift_not_silently_reissued(tmp_path):
    source = package(tmp_path)
    result = materialize_public_oa(source, META, tmp_path / 'derived')
    token_path = Path(result['article_path']).parent / 'opaque_source_token.json'
    value = json.loads(token_path.read_bytes())
    value['binding']['publication_key'] = 'pubmed:999'
    token_path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match='token_binding_drift'):
        materialize_public_oa(source, META, tmp_path / 'derived')
