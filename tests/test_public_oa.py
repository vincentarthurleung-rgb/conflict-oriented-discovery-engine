"""HTTP fixtures only: public-source discovery cannot grant scientific authority."""
import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from code_engine.research.public_oa import (
    CONTRACT, fetch_https, resolve_metadata, validate_public_oa_package,
)

DOI = '10.1234/test'
META = {'pmid': '123', 'doi': DOI, 'title': 'fixture'}


def xml(*, doi=DOI, license=True, body=True, pmid='123', correction=False):
    permission = '<permissions><license xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="https://creativecommons.org/licenses/by/4.0/"><license-p>Creative Commons</license-p></license></permissions>' if license else ''
    text = '<body><sec><title>Results</title><p>' + 'A measured treatment response with evidence. ' * 8 + '</p></sec></body>' if body else '<abstract><p>Abstract only.</p></abstract>'
    return (f'<article article-type="research-article"><front><article-meta><article-id pub-id-type="doi">{doi}</article-id><article-id pub-id-type="pmid">{pmid}</article-id>{permission}' + ('<related-article related-article-type="corrected-article"/>' if correction else '') + '</article-meta></front>' + text + '</article>').encode()


class Transport:
    def __init__(self, *, links=None, source=None, mapping=None, up=None, crossref_doi=DOI):
        self.calls = []
        self.links = links if links is not None else [{'URL': 'https://publisher.org/article.xml', 'content-type': 'application/xml'}]
        self.source = source if source is not None else xml()
        self.mapping = mapping
        self.up = up or {'doi': DOI, 'oa_locations': []}
        self.crossref_doi = crossref_doi

    def __call__(self, url, **kwargs):
        self.calls.append(url)
        assert kwargs['timeout'] == 30
        assert kwargs['max_redirects'] == 3
        if 'idconv' in url:
            identifier = parse_qs(urlsplit(url).query)['ids'][0]
            rows = self.mapping(identifier) if self.mapping else [{'pmid': '123', 'doi': DOI}]
            return self.reply(url, {'records': rows})
        if 'api.crossref.org' in url:
            return self.reply(url, {'message': {'DOI': self.crossref_doi, 'link': self.links}})
        if 'api.unpaywall.org' in url:
            return self.reply(url, self.up)
        value = self.source[url] if isinstance(self.source, dict) and 'body' not in self.source else self.source
        if isinstance(value, dict):
            return value
        return {'status': 200, 'headers': {'Content-Type': 'application/xml'}, 'body': value, 'url': url}

    @staticmethod
    def reply(url, body):
        return {'status': 200, 'headers': {'content-type': 'application/json'}, 'body': json.dumps(body).encode(), 'url': url}


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    import socket
    def deny(*args, **kwargs):
        raise AssertionError('fixture only')
    monkeypatch.setattr(socket, 'getaddrinfo', deny)
    monkeypatch.setattr(socket, 'create_connection', deny)


def test_valid_source_identity_license_body_cache_and_no_authority(tmp_path):
    transport = Transport()
    metadata = copy.deepcopy(META)
    result = resolve_metadata(metadata, tmp_path, fetch=transport)
    assert metadata == META
    assert result['identifier_status'] == 'official_mapping_verified'
    assert result['resolved_identifiers']['pmcid'] is None
    assert len(result['sources']) == 1
    package = validate_public_oa_package(result['sources'][0], META)
    assert package['contract'] == CONTRACT
    assert package['publication_key'] == 'pubmed:123'
    assert package['scientific_authority'] == 'none'
    assert package['validated_article']['body_chars'] > 100
    def unavailable(*args, **kwargs):
        raise AssertionError('cache should recover without HTTP')
    recovered = resolve_metadata(metadata, tmp_path, fetch=unavailable)
    assert recovered == result


def test_shuffled_idconv_records_are_selected_by_exact_requested_identity(tmp_path):
    def mapping(identifier):
        return [{'pmid': '999', 'doi': '10.1234/unrelated', 'pmcid': 'PMC999'},
                {'pmid': '123', 'doi': DOI, 'pmcid': 'PMC123'}]
    result = resolve_metadata({'pmid': '123'}, tmp_path, fetch=Transport(mapping=mapping))
    assert result['resolved_identifiers'] == {'pmid': '123', 'doi': DOI, 'pmcid': 'PMC123'}
    assert len(result['sources']) == 1


def test_forward_identifier_cannot_be_learned_without_reverse_verification(tmp_path):
    def mapping(identifier):
        return [{'pmid': '123', 'doi': DOI, 'pmcid': 'PMC123'}] if identifier == '123' else []
    transport = Transport(mapping=mapping)
    result = resolve_metadata({'pmid': '123'}, tmp_path, fetch=transport)
    assert result['identifier_status'] == 'rejected'
    assert 'reverse_mapping_missing' in result['dispositions'][0]['reason']
    assert not result['sources']
    assert not any('crossref' in url for url in transport.calls)


@pytest.mark.parametrize('mapping', [
    lambda _: [{'pmid': '123', 'doi': '10.1234/wrong'}],
    lambda _: [{'pmid': '123', 'doi': DOI}, {'pmid': '123', 'doi': '10.1234/wrong'}],
    lambda _: [{'requested-id': '123', 'pmid': '456', 'doi': DOI}],
])
def test_official_conflicts_fail_closed_before_oa_discovery(tmp_path, mapping):
    transport = Transport(mapping=mapping)
    result = resolve_metadata(META, tmp_path, fetch=transport)
    assert result['identifier_status'] == 'rejected'
    assert not result['sources']
    assert not any('crossref' in url for url in transport.calls)


@pytest.mark.parametrize('kwargs,reason', [
    ({'doi': '10.1234/wrong'}, 'primary_doi_missing_or_mismatch'),
    ({'pmid': '456'}, 'primary_identity_mismatch'),
    ({'license': False}, 'explicit_open_license_missing'),
    ({'body': False}, 'substantive_body_missing'),
    ({'correction': True}, 'correction_relation_unresolved'),
])
def test_source_rejects_identity_license_body_or_correction_failures(tmp_path, kwargs, reason):
    result = resolve_metadata(META, tmp_path, fetch=Transport(source=xml(**kwargs)))
    assert not result['sources']
    assert reason in result['candidates'][0]['reason']


def test_is_oa_and_provider_license_do_not_replace_source_license(tmp_path):
    up = {'doi': DOI, 'is_oa': True, 'oa_locations': [{'url': 'https://publisher.org/article.xml', 'license': 'cc-by'}]}
    result = resolve_metadata(META, tmp_path, fetch=Transport(up=up, source=xml(license=False)), contact_email='author@university.edu')
    assert not result['sources']
    assert any('explicit_open_license_missing' in row.get('reason', '') for row in result['candidates'])


def test_all_unpaywall_locations_same_doi_distinct_sources_and_url_dedup(tmp_path):
    up = {'doi': DOI, 'oa_locations': [{'url': 'https://publisher.org/a.xml'}, {'url': 'https://archive.org/b.xml'}],
          'best_oa_location': {'url': 'https://publisher.org/a.xml'}}
    transport = Transport(up=up, links=[{'URL': 'https://publisher.org/a.xml'}])
    result = resolve_metadata(META, tmp_path, fetch=transport, contact_email='author@university.edu')
    assert len(result['sources']) == 2
    assert sum(row['status'] == 'duplicate_url' for row in result['candidates']) == 2
    assert len({validate_public_oa_package(path)['publication_key'] for path in result['sources']}) == 1


@pytest.mark.parametrize('email', [None, 'invalid', 'author@example.com', 'me@host.test'])
def test_real_contact_required_and_no_placeholder_requests(tmp_path, email):
    transport = Transport()
    result = resolve_metadata(META, tmp_path, fetch=transport, contact_email=email)
    assert not any('unpaywall.org' in url for url in transport.calls)
    assert {'provider': 'unpaywall', 'status': 'provider_not_configured', 'reason': 'real_contact_email_required'} in result['dispositions']


@pytest.mark.parametrize('target', ['http://publisher.org/x', 'https://127.0.0.1/x', 'https://169.254.169.254/latest', 'https://localhost/x', 'https://[::1]/x', 'https://publisher.org:8443/x', 'https://user:secret@publisher.org/x', 'https://2130706433/x'])
def test_ssrf_candidates_rejected_before_transport(tmp_path, target):
    transport = Transport(links=[{'URL': target}])
    result = resolve_metadata(META, tmp_path, fetch=transport)
    assert not result['sources']
    assert target not in transport.calls
    assert result['candidates'][0]['status'] == 'source_rejected'


def test_private_redirect_rejected_and_not_cached_as_usable_source(tmp_path):
    response = {'status': 200, 'headers': {'content-type': 'application/xml'}, 'body': xml(),
                'url': 'https://127.0.0.1/x', 'redirects': ['https://127.0.0.1/x']}
    result = resolve_metadata(META, tmp_path, fetch=Transport(source=response))
    assert not result['sources']
    assert result['candidates'][0]['status'] == 'source_rejected'


@pytest.mark.parametrize('mime', ['application/pdf', 'text/html', 'application/octet-stream'])
def test_pdf_html_and_unknown_mime_count_only_availability(tmp_path, mime):
    response = {'status': 200, 'headers': {'content-type': mime}, 'body': xml()}
    result = resolve_metadata(META, tmp_path, fetch=Transport(source=response))
    assert not result['sources']
    assert result['candidates'][0]['status'] == 'format_unsupported'
    assert result['candidates'][0]['body_bytes'] > 0


def test_crossref_exact_doi_required(tmp_path):
    result = resolve_metadata(META, tmp_path, fetch=Transport(crossref_doi='10.1234/wrong'))
    assert not result['candidates']
    assert any(row.get('reason', '').endswith('provider_doi_mismatch') for row in result['dispositions'])


def test_tampered_raw_package_cannot_be_reused(tmp_path):
    result = resolve_metadata(META, tmp_path, fetch=Transport())
    package = Path(result['sources'][0])
    (package.parent / 'source.xml').write_bytes(xml(doi='10.1234/wrong'))
    with pytest.raises(ValueError, match='source_integrity_mismatch'):
        validate_public_oa_package(package, META)


def test_metadata_identity_drift_rejects_valid_package(tmp_path):
    result = resolve_metadata(META, tmp_path, fetch=Transport())
    with pytest.raises(ValueError, match='package_metadata_identity_mismatch'):
        validate_public_oa_package(result['sources'][0], {**META, 'pmid': '456'})


def test_dns_private_address_is_rejected_by_production_transport(monkeypatch):
    import socket
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))])
    with pytest.raises(ValueError, match='non_public_dns_address'):
        fetch_https('https://publisher.org/x')


def test_xml_entity_declarations_are_rejected(tmp_path):
    raw = b'<!DOCTYPE article [<!ENTITY x SYSTEM "file:///etc/passwd">]>' + xml()
    result = resolve_metadata(META, tmp_path, fetch=Transport(source=raw))
    assert not result['sources']
    assert 'xml_entity_declaration_rejected' in result['candidates'][0]['reason']


def test_upstream_correction_metadata_blocks_discovery_before_http(tmp_path):
    transport = Transport()
    result = resolve_metadata({**META, 'publication_types': ['Journal Article'],
        'correction_relationships': [{'ref_type': 'ErratumIn', 'pmid': '999'}]}, tmp_path, fetch=transport)
    assert not result['sources']
    assert not transport.calls
    assert result['dispositions'][0]['status'] == 'correction_relation_unresolved'


def test_crossref_correction_blocks_other_provider_candidates(tmp_path):
    transport = Transport(up={'doi': DOI, 'oa_locations': [{'url': 'https://publisher.org/article.xml'}]})
    original = transport.__call__
    def fetch(url, **kwargs):
        if 'api.crossref.org' in url:
            return Transport.reply(url, {'message': {'DOI': DOI, 'link': transport.links,
                'relation': {'is-corrected-by': [{'id': '10.1234/correction'}]}}})
        return original(url, **kwargs)
    result = resolve_metadata(META, tmp_path, fetch=fetch, contact_email='author@university.edu')
    assert not result['sources']
    assert not result['candidates']
    assert any(row['status'] == 'correction_relation_unresolved' for row in result['dispositions'])
