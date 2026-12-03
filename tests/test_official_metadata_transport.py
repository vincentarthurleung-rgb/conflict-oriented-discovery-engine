"""Official API proxy exceptions cannot extend to arbitrary source URLs."""
from contextlib import contextmanager

import pytest

import code_engine.research.official_metadata_transport as module

NCBI = 'https://www.ncbi.nlm.nih.gov/pmc/utils/idconv/v1.0/?ids=123&format=json&tool=code_engine'
CROSSREF = 'https://api.crossref.org/works/10.1234%2Ftest'
UNPAYWALL = 'https://api.unpaywall.org/v2/10.1234%2Ftest?email=author%40university.edu'


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import socket
    def deny(*args, **kwargs):
        raise AssertionError('NO_REAL_NETWORK')
    monkeypatch.setattr(socket, 'getaddrinfo', deny)
    monkeypatch.setattr(socket, 'create_connection', deny)
    for name in ('HTTPS_PROXY', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
        monkeypatch.delenv(name, raising=False)


class Response:
    def __init__(self, status=200, headers=None, chunks=None):
        self.status_code = status
        self.headers = headers or {'content-type': 'application/json'}
        self.chunks = [b'{"records":[]}'] if chunks is None else chunks
    def iter_raw(self):
        return iter(self.chunks)


class Client:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
    @contextmanager
    def stream(self, method, url, headers):
        self.calls.append(url)
        assert method == 'GET'
        assert headers['Accept-Encoding'] == 'identity'
        yield self.responses.pop(0)


def proxy_client(monkeypatch, responses):
    monkeypatch.setenv('HTTPS_PROXY', 'http://user:SECRET@trusted-proxy.local:3128')
    monkeypatch.setenv('NO_PROXY', '*')
    client = Client(responses)
    def factory(**kwargs):
        assert kwargs['proxy'] == 'http://user:SECRET@trusted-proxy.local:3128'
        assert kwargs['verify'] is True
        assert kwargs['follow_redirects'] is False
        assert kwargs['trust_env'] is True
        return client
    monkeypatch.setattr(module.httpx, 'Client', factory)
    return client


@pytest.mark.parametrize('url', [NCBI, CROSSREF, UNPAYWALL,
    'https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?ids=123&format=json'])
def test_only_official_api_routes_use_verified_proxy_without_claiming_ip_pinning(monkeypatch, url):
    client = proxy_client(monkeypatch, [Response()])
    result = module.fetch_public_oa(url)
    assert client.calls == [url]
    assert result['body'] == b'{"records":[]}'
    assert result['transport']['route'] == 'official_https_via_configured_proxy'
    assert result['transport']['ip_pinning'] is False
    assert result['transport']['tls_certificate_verified'] is True
    assert 'SECRET' not in repr(result)
    assert 'trusted-proxy.local' not in repr(result)


@pytest.mark.parametrize('url', [
    'https://publisher.org/article.xml', 'https://127.0.0.1/a',
    'https://api.crossref.org.evil.org/works/10.1234/x',
    'https://api.crossref.org/works', 'https://api.crossref.org/members',
    'http://api.crossref.org/works/10.1234/x',
    'https://user:pw@api.crossref.org/works/10.1234/x',
    'https://api.crossref.org:8443/works/10.1234/x',
    'https://api.crossref.org/works/10.1234/../../members',
    'https://api.crossref.org/works/10.1234/x?url=https://127.0.0.1',
    'https://www.ncbi.nlm.nih.gov/pmc/articles/PMC123/',
    'https://api.unpaywall.org/v2/10.1234/x#fragment',
])
def test_nonmetadata_urls_never_receive_proxy_exception(monkeypatch, url):
    assert not module.is_official_metadata_url(url)
    calls = []
    monkeypatch.setattr(module, 'fetch_https', lambda target, **kwargs: calls.append(target) or {'route': 'old pinned transport'})
    monkeypatch.setattr(module, 'official_metadata_fetch', lambda *args, **kwargs: pytest.fail('no proxy exemption'))
    assert module.fetch_public_oa(url)['route'] == 'old pinned transport'
    assert calls == [url]


@pytest.mark.parametrize('target', ['https://publisher.org/a.xml', 'https://127.0.0.1/x',
    'https://api.crossref.org/members', 'http://api.crossref.org/works/10.1234/test'])
def test_redirect_cannot_leave_exact_official_api_allowlist(monkeypatch, target):
    client = proxy_client(monkeypatch, [Response(302, {'location': target})])
    with pytest.raises(ValueError, match='redirect_not_allowlisted'):
        module.fetch_public_oa(NCBI)
    assert client.calls == [NCBI]


def test_official_ncbi_api_redirect_is_allowed_and_recorded(monkeypatch):
    target = 'https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?ids=123&format=json'
    client = proxy_client(monkeypatch, [Response(301, {'location': target}), Response()])
    result = module.fetch_public_oa(NCBI)
    assert client.calls == [NCBI, target]
    assert result['redirects'] == [target]
    assert result['url'] == target


@pytest.mark.parametrize('response', [Response(headers={'content-length': '99999'}),
    Response(chunks=[b'a' * 40, b'b' * 40])])
def test_size_bounds_enforced_on_headers_and_actual_stream(monkeypatch, response):
    proxy_client(monkeypatch, [response])
    with pytest.raises(ValueError, match='response_too_large'):
        module.fetch_public_oa(CROSSREF, max_bytes=64)


def test_no_proxy_retains_original_ip_pinned_transport(monkeypatch):
    calls = []
    def pinned(url, **kwargs):
        assert kwargs['max_redirects'] == 0
        calls.append(url)
        return {'url': url, 'redirects': []}
    monkeypatch.setattr(module, 'fetch_https', pinned)
    result = module.fetch_public_oa(CROSSREF)
    assert calls == [CROSSREF]
    assert result['transport']['ip_pinning'] is True
    assert result['transport']['configured_proxy_used'] is False


def test_proxy_failure_is_sanitized(monkeypatch):
    proxy_client(monkeypatch, [])
    def factory(**kwargs):
        raise module.httpx.ProxyError('SECRET@trusted-proxy.local')
    monkeypatch.setattr(module.httpx, 'Client', factory)
    with pytest.raises(RuntimeError) as caught:
        module.fetch_public_oa(CROSSREF)
    assert str(caught.value) == 'official_metadata_transport_failed:ProxyError'
    assert caught.value.__suppress_context__ is True
