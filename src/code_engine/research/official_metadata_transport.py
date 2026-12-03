"""Narrow official-metadata HTTPS transport for trusted configured proxies.

A proxy can own origin DNS resolution. This route therefore explicitly does NOT
claim IP pinning or publisher-wide SSRF protection. Only the exact API routes
below may use it; every other URL retains the public-IP-pinned source transport.
Proxy addresses and credentials never enter returned evidence.
"""
from __future__ import annotations

import os
import re
import time
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

import httpx

from code_engine.research.public_oa import MAX_METADATA_BYTES, MAX_REDIRECTS, TIMEOUT, fetch_https

TRANSPORT_VERSION = 'official_metadata_proxy_transport_v1'
_REDIRECTS = {301, 302, 303, 307, 308}
_DOI = re.compile(r'10\.[0-9]{4,9}/[^\s\\?#]+', re.I)


def is_official_metadata_url(url):
    """Exact host/API-path allowlist, never a suffix match or publisher bypass."""
    try:
        value = urlsplit(str(url))
        if (value.scheme != 'https' or value.username or value.password or value.fragment
                or value.port not in (None, 443)):
            return False
        host = value.hostname
        path = unquote(value.path)
        if '%' in path or '\\' in path or any(part in {'.', '..'} for part in path.split('/')):
            return False
        query = parse_qs(value.query, keep_blank_values=True, strict_parsing=True)
        if host == 'www.ncbi.nlm.nih.gov' and path == '/pmc/utils/idconv/v1.0/':
            return set(query) <= {'ids', 'format', 'tool', 'email', 'versions', 'idtype'}
        if host == 'pmc.ncbi.nlm.nih.gov' and path == '/tools/idconv/api/v1/articles/':
            return set(query) <= {'ids', 'format', 'tool', 'email', 'versions', 'idtype'}
        if host == 'api.crossref.org' and path.startswith('/works/'):
            return bool(_DOI.fullmatch(path[len('/works/'):])) and set(query) <= {'mailto'}
        if host == 'api.unpaywall.org' and path.startswith('/v2/'):
            return bool(_DOI.fullmatch(path[len('/v2/'):])) and set(query) <= {'email'}
        return False
    except (ValueError, TypeError):
        return False


def _configured_proxy():
    # Force this explicit trusted proxy for the narrow API route. NO_PROXY cannot
    # silently turn the declared proxy route into an unpinned direct connection.
    for name in ('HTTPS_PROXY', 'https_proxy', 'ALL_PROXY', 'all_proxy'):
        value = os.environ.get(name)
        if value:
            parsed = urlsplit(value)
            if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.fragment:
                raise ValueError('official_metadata_proxy_configuration_invalid')
            return value
    return None


def official_metadata_fetch(url, *, timeout=TIMEOUT, max_bytes=MAX_METADATA_BYTES, max_redirects=MAX_REDIRECTS):
    """Fetch an allowlisted official API with verified TLS and bounded redirects."""
    if not is_official_metadata_url(url):
        raise ValueError('official_metadata_url_not_allowlisted')
    if not 0 < timeout <= TIMEOUT or not 0 < max_bytes <= MAX_METADATA_BYTES or not 0 <= max_redirects <= MAX_REDIRECTS:
        raise ValueError('official_metadata_transport_bounds_invalid')
    proxy = _configured_proxy()
    if proxy is None:
        # A missing proxy never creates a direct-origin exception to public DNS.
        # Disable automatic redirects here: the pinned legacy fetcher cannot
        # apply this narrower API allowlist before following each hop.
        result = fetch_https(url, timeout=timeout, max_bytes=max_bytes, max_redirects=0)
        if not is_official_metadata_url(result['url']) or any(not is_official_metadata_url(target) for target in result.get('redirects', [])):
            raise ValueError('official_metadata_redirect_not_allowlisted')
        result['transport'] = {'version': TRANSPORT_VERSION, 'route': 'public_https_ip_pinned',
            'configured_proxy_used': False, 'tls_certificate_verified': True, 'ip_pinning': True}
        return result
    redirects = []
    current = url
    deadline = time.monotonic() + timeout
    try:
        with httpx.Client(proxy=proxy, trust_env=True, verify=True, follow_redirects=False,
                          timeout=httpx.Timeout(timeout)) as client:
            for hop in range(max_redirects + 1):
                if not is_official_metadata_url(current):
                    raise ValueError('official_metadata_redirect_not_allowlisted')
                if time.monotonic() >= deadline:
                    raise TimeoutError('official_metadata_total_timeout')
                with client.stream('GET', current, headers={
                    'User-Agent': 'code-engine-official-metadata/1', 'Accept': 'application/json',
                    'Accept-Encoding': 'identity'}) as response:
                    headers = {key.lower(): value for key, value in response.headers.items()}
                    if response.status_code in _REDIRECTS:
                        if hop >= max_redirects or not headers.get('location'):
                            raise ValueError('official_metadata_redirect_limit_or_missing_location')
                        target = urljoin(current, headers['location'])
                        if not is_official_metadata_url(target):
                            raise ValueError('official_metadata_redirect_not_allowlisted')
                        redirects.append(target)
                        current = target
                        continue
                    if headers.get('content-encoding', 'identity').lower() not in ('', 'identity'):
                        raise ValueError('official_metadata_content_encoding_unsupported')
                    if int(headers.get('content-length', '0')) > max_bytes:
                        raise ValueError('official_metadata_response_too_large')
                    parts = []
                    size = 0
                    for chunk in response.iter_raw():
                        size += len(chunk)
                        if size > max_bytes:
                            raise ValueError('official_metadata_response_too_large')
                        if time.monotonic() >= deadline:
                            raise TimeoutError('official_metadata_total_timeout')
                        parts.append(chunk)
                    return {'status': response.status_code, 'headers': headers, 'body': b''.join(parts),
                        'url': current, 'redirects': redirects,
                        'transport': {'version': TRANSPORT_VERSION,
                            'route': 'official_https_via_configured_proxy', 'configured_proxy_used': True,
                            'tls_certificate_verified': True, 'ip_pinning': False,
                            'dns_isolation': 'origin_resolution_controlled_by_configured_proxy',
                            'scope': 'exact_official_metadata_api_hosts_and_paths_only'}}
        raise ValueError('official_metadata_redirect_limit')
    except (httpx.HTTPError, OSError) as error:
        # Do not expose proxy URLs/passwords echoed by lower-level exceptions.
        raise RuntimeError('official_metadata_transport_failed:' + type(error).__name__) from None


def fetch_public_oa(url, *, timeout=TIMEOUT, max_bytes=MAX_METADATA_BYTES, max_redirects=MAX_REDIRECTS):
    """Default dispatcher: only official metadata gets the configured proxy route."""
    if is_official_metadata_url(url):
        return official_metadata_fetch(url, timeout=timeout, max_bytes=max_bytes, max_redirects=max_redirects)
    return fetch_https(url, timeout=timeout, max_bytes=max_bytes, max_redirects=max_redirects)
