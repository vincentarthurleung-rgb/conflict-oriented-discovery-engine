"""Public full-text discovery, never scientific admission or a PMC journal.

Only the supplied HTTP transport performs I/O. ``fetch_https`` is the production
transport; fixture transports have the same keyword interface. Raw responses are
content pinned so cache recovery cannot silently substitute different bytes.
"""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import os
import tempfile
import re
import socket
import ssl
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urlencode, urljoin, urlsplit, urlunsplit

CONTRACT = "public_oa_source_v1"
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_METADATA_BYTES = 4 * 1024 * 1024
TIMEOUT = 30
MAX_REDIRECTS = 3
_CC = re.compile(r"^https?://creativecommons\.org/(?:licenses/(?:by|by-sa|by-nd|by-nc|by-nc-sa|by-nc-nd)/[1-4]\.0|publicdomain/zero/1\.0)/?(?:legalcode)?$", re.I)
_XML_MIMES = {"application/xml", "text/xml", "application/jats+xml", "application/vnd.jats+xml"}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _json(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError("cache_integrity_mismatch")
        return
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".oa-")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError("cache_integrity_mismatch")
    finally:
        os.unlink(temporary)


def normalize_doi(value):
    value = str(value or "").strip()
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value, flags=re.I).lower()
    if value and not re.fullmatch(r"10\.\d{4,9}/[^\s]+", value):
        raise ValueError("invalid_doi")
    return value or None


def _identity(metadata):
    if hasattr(metadata, "model_dump"):
        metadata = metadata.model_dump()
    result = {"pmid": str(metadata.get("pmid") or "").strip() or None,
              "pmcid": str(metadata.get("pmcid") or "").strip().upper() or None,
              "doi": normalize_doi(metadata.get("doi"))}
    if result["pmid"] and not re.fullmatch(r"[0-9]+", result["pmid"]):
        raise ValueError("invalid_pmid")
    if result["pmcid"] and not re.fullmatch(r"PMC[0-9]+", result["pmcid"]):
        raise ValueError("invalid_pmcid")
    return result


def _public_url(url):
    parsed = urlsplit(str(url))
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("unsafe_public_url")
    if parsed.port not in (None, 443):
        raise ValueError("unsafe_public_port")
    host = parsed.hostname.lower().rstrip(".")
    if not host or host in {"localhost", "metadata.google.internal"} or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("unsafe_public_host")
    try:
        if not ipaddress.ip_address(host).is_global:
            raise ValueError("non_public_address")
    except ValueError as exc:
        if str(exc) == "non_public_address":
            raise
        # Numeric alternate spellings, IPv6 and malformed hostnames are rejected.
        if ":" in host or re.fullmatch(r"[0-9.]+", host) or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host) or "." not in host:
            raise ValueError("unsafe_public_host") from exc
    return parsed


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address, timeout):
        super().__init__(host, timeout=timeout, context=ssl.create_default_context())
        self._address = address

    def connect(self):
        # Resolve once, validate all answers, then connect to that exact address.
        sock = socket.create_connection((self._address, 443), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def fetch_https(url, *, timeout=TIMEOUT, max_bytes=MAX_SOURCE_BYTES, max_redirects=MAX_REDIRECTS):
    """HTTPS-only bounded fetch; no proxies, cookies, credentials or private IPs."""
    current = url
    redirects = []
    for hop in range(max_redirects + 1):
        parsed = _public_url(current)
        addresses = sorted({x[4][0] for x in socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)})
        if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
            raise ValueError("non_public_dns_address")
        connection = _PinnedHTTPS(parsed.hostname, addresses[0], timeout)
        try:
            target = urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
            connection.request("GET", target, headers={"User-Agent": "code-engine-public-oa/1", "Accept-Encoding": "identity"})
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            if response.status in {301, 302, 303, 307, 308}:
                if hop >= max_redirects or not headers.get("location"):
                    raise ValueError("redirect_limit_or_missing_location")
                current = urljoin(current, headers["location"])
                _public_url(current)
                redirects.append(current)
                continue
            if int(headers.get("content-length", "0")) > max_bytes:
                raise ValueError("response_too_large")
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise ValueError("response_too_large")
            return {"status": response.status, "headers": headers, "body": body, "url": current, "redirects": redirects}
        finally:
            connection.close()
    raise ValueError("redirect_limit")


class _Client:
    def __init__(self, root, fetch):
        self.root, self.fetch = Path(root), fetch

    def get(self, url, *, max_bytes=MAX_METADATA_BYTES):
        _public_url(url)
        pointer = self.root / "http" / (_sha(url.encode()) + ".json")
        if pointer.exists():
            result = json.loads(pointer.read_bytes())
            if not re.fullmatch(r"[0-9a-f]{64}", str(result.get("body_sha256", ""))):
                raise ValueError("cache_digest_invalid")
            body = (self.root / "objects" / result["body_sha256"]).read_bytes()
            if _sha(body) != result["body_sha256"] or result["request_url"] != url:
                raise ValueError("cache_integrity_mismatch")
        else:
            response = self.fetch(url, timeout=TIMEOUT, max_bytes=max_bytes, max_redirects=MAX_REDIRECTS)
            body = response["body"]
            if isinstance(body, str):
                body = body.encode()
            if not isinstance(body, bytes):
                raise ValueError("transport_body_not_bytes")
            result = {"request_url": url, "url": response.get("url", url), "status": response["status"],
                      "headers": {k.lower(): v for k, v in response.get("headers", {}).items()},
                      "redirects": response.get("redirects", []), "body_sha256": _sha(body)}
            if response.get('transport'):result['transport']=response['transport']
        _public_url(result["url"])
        if len(result["redirects"]) > MAX_REDIRECTS:
            raise ValueError("redirect_limit")
        for redirect in result["redirects"]:
            _public_url(redirect)
        if len(body) > max_bytes:
            raise ValueError("response_too_large")
        if result["headers"].get("content-encoding", "identity").lower() not in ("identity", ""):
            raise ValueError("unsupported_content_encoding")
        if result["status"] != 200:
            raise ValueError("http_status_" + str(result["status"]))
        if not pointer.exists():
            _write(self.root / "objects" / result["body_sha256"], body)
            _write(pointer, _json(result))
        return result, body

    def json(self, url):
        response, body = self.get(url)
        if response["headers"].get("content-type", "").split(";", 1)[0].lower() not in {"application/json", "text/json"}:
            raise ValueError("metadata_mime_not_json")
        return json.loads(body)


def _mapping(client, identifier, field):
    payload = client.json("https://www.ncbi.nlm.nih.gov/pmc/utils/idconv/v1.0/?" + urlencode({"ids": identifier, "format": "json", "tool": "code_engine"}))
    matches = []
    for row in payload.get("records", []):
        actual = _identity(row)
        requested = normalize_doi(row.get("requested-id")) if field == "doi" and row.get("requested-id") else str(row.get("requested-id") or "").upper()
        if actual[field] == identifier or requested == identifier.upper() or requested == identifier:
            if row.get("status") == "error":
                continue
            if actual[field] != identifier:
                raise ValueError("identifier_mapping_mismatch")
            matches.append(actual)
    unique = {_json(row) for row in matches}
    if len(unique) > 1:
        raise ValueError("identifier_mapping_conflict")
    return matches[0] if matches else None


def _resolve_identity(client, original):
    resolved = dict(original)
    pending = [(key, value) for key, value in original.items() if value]
    checked = set()
    found = False
    while pending:
        field, identifier = pending.pop(0)
        if (field, identifier) in checked:
            continue
        checked.add((field, identifier))
        row = _mapping(client, identifier, field)
        if not row:
            # A newly inferred identity requires an explicit reverse mapping.
            if not original.get(field):
                raise ValueError("identifier_reverse_mapping_missing")
            continue
        found = True
        for key, value in row.items():
            if value:
                if resolved[key] and resolved[key] != value:
                    raise ValueError("identifier_mapping_conflict")
                if not resolved[key]:
                    resolved[key] = value
                    pending.append((key, value))
    return resolved, "official_mapping_verified" if found else "no_official_mapping"


def _text(node):
    return " ".join(" ".join(node.itertext()).split()) if node is not None else ""


def _validate_jats(body, expected):
    if re.search(br"<!ENTITY\b|<!DOCTYPE[^>]*\[", body, flags=re.I):
        raise ValueError("xml_entity_declaration_rejected")
    root = ET.fromstring(body)
    for element in root.iter():
        element.tag = element.tag.rsplit("}", 1)[-1]
    if root.tag != "article":
        raise ValueError("not_jats_article")
    meta = root.find("./front/article-meta")
    if meta is None:
        raise ValueError("missing_primary_article_metadata")
    ids = {"doi": set(), "pmid": set(), "pmcid": set()}
    for node in meta.findall("article-id"):
        kind = node.get("pub-id-type", "").lower()
        value = _text(node)
        if kind == "doi":
            ids["doi"].add(normalize_doi(value))
        elif kind == "pmid":
            ids["pmid"].add(value)
        elif kind in {"pmc", "pmcid"}:
            ids["pmcid"].add(value.upper() if value.upper().startswith("PMC") else "PMC" + value)
    if any(len(values) > 1 for values in ids.values()):
        raise ValueError("conflicting_primary_article_identifiers")
    if not expected.get("doi") or ids["doi"] != {expected["doi"]}:
        raise ValueError("primary_doi_missing_or_mismatch")
    for kind in ("pmid", "pmcid"):
        if expected.get(kind) and ids[kind] and ids[kind] != {expected[kind]}:
            raise ValueError("primary_identity_mismatch")
    if root.get("article-type", "").lower() in {"correction", "retraction", "expression-of-concern", "addendum", "erratum"}:
        raise ValueError("correction_relation_unresolved")
    for relation in meta.findall(".//related-article"):
        relation_type = relation.get("related-article-type", "").lower()
        if any(term in relation_type for term in ("correct", "retract", "concern", "errat", "addend")):
            raise ValueError("correction_relation_unresolved")
    licenses = []
    for license_node in meta.findall("./permissions/license"):
        for node in license_node.iter():
            for key, value in node.attrib.items():
                if key.rsplit("}", 1)[-1] == "href" and _CC.fullmatch(value.strip()):
                    licenses.append(value.strip())
            for url in re.findall(r"https?://[^\s<>]+", node.text or ""):
                if _CC.fullmatch(url):
                    licenses.append(url)
    if not licenses:
        raise ValueError("explicit_open_license_missing")
    body_node = root.find("body")
    body_text = _text(body_node)
    if len(body_text) < 100 or not (body_node.findall(".//p") if body_node is not None else []):
        raise ValueError("substantive_body_missing")
    sections = []
    for index, section in enumerate(body_node.findall("sec"), 1):
        sections.append({"section_id": f"sec_{index}", "section_title": _text(section.find("title")), "text": _text(section)})
    if not sections:
        sections = [{"section_id": "body_1", "section_title": "Body", "text": body_text}]
    return {"identity": expected, "license_urls": sorted(set(licenses)), "body_sha256": _sha(body_text.encode()),
            "body_chars": len(body_text), "title": _text(meta.find("./title-group/article-title")), "sections": sections,
            "correction_status": "no_correction_relation_observed_in_source"}


def validate_public_oa_package(path, metadata=None):
    """Revalidate raw bytes, identity, license, correction gate and body, not authority."""
    path = Path(path)
    package = json.loads(path.read_bytes())
    if package.get("contract") != CONTRACT or package.get("scientific_authority") != "none":
        raise ValueError("invalid_public_oa_contract")
    raw = path.parent / "source.xml"
    body = raw.read_bytes()
    if _sha(body) != package["source_sha256"]:
        raise ValueError("source_integrity_mismatch")
    expected = package["resolved_identifiers"]
    if metadata is not None:
        for key, value in _identity(metadata).items():
            if value and expected.get(key) != value:
                raise ValueError("package_metadata_identity_mismatch")
    _public_url(package["acquisition"]["request_url"])
    _public_url(package["acquisition"]["url"])
    for redirect in package["acquisition"].get("redirects", []):
        _public_url(redirect)
    validated = _validate_jats(body, expected)
    if validated != package["validated_article"]:
        raise ValueError("package_article_integrity_mismatch")
    publication_key = "pubmed:" + expected["pmid"] if expected.get("pmid") else "doi:" + expected["doi"]
    if package.get("publication_key") != publication_key:
        raise ValueError("publication_key_mismatch")
    return package


def _email(value):
    if not value or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        return None
    domain = value.rsplit("@", 1)[1].lower()
    if domain in {"example.com", "example.org", "example.net", "localhost"} or domain.endswith((".invalid", ".test", ".example")):
        return None
    return value


def resolve_metadata(metadata, cache_root, *, fetch, contact_email=None):
    """Discover and validate public source packages without mutating input metadata.

    Returns versioned identity resolution, candidates, provider dispositions and
    source-package paths. PDF/HTML never become processing-ready sources. A
    caller must still apply upstream correction metadata and all scientific gates.
    """
    original = _identity(metadata)
    result = {"contract": CONTRACT, "input_identifiers": original, "metadata_sha256": _sha(_json(metadata)),
              "resolved_identifiers": original, "identifier_status": "unresolved", "candidates": [],
              "dispositions": [], "sources": [], "scientific_authority": "none"}
    client = _Client(cache_root, fetch)
    if "publication_types" in metadata or "correction_relationships" in metadata:
        from scripts.search_plan_v24_alpha318a3_correction_reference import classify
        state = classify(metadata.get("publication_types", []), metadata.get("correction_relationships", []))["state"]
        if state != "CORRECTION_REFERENCE_CLEAR":
            result["dispositions"].append({"provider": "upstream_metadata", "status": "correction_relation_unresolved", "reason": state})
            return result
    try:
        resolved, status = _resolve_identity(client, original)
    except Exception as exc:
        result["identifier_status"] = "rejected" if isinstance(exc, ValueError) else "resolution_failed"
        result["dispositions"].append({"provider": "ncbi_idconv", "status": result["identifier_status"], "reason": type(exc).__name__ + ":" + str(exc)[:200]})
        return result
    result.update(resolved_identifiers=resolved, identifier_status=status)
    doi = resolved.get("doi")
    if not doi:
        result["dispositions"].append({"provider": "public_oa", "status": "doi_unavailable"})
        return result
    email = _email(contact_email)
    if not email:
        result["dispositions"].append({"provider": "unpaywall", "status": "provider_not_configured", "reason": "real_contact_email_required"})
    else:
        try:
            payload = client.json("https://api.unpaywall.org/v2/" + quote(doi, safe="") + "?" + urlencode({"email": email}))
            if normalize_doi(payload.get("doi")) != doi:
                raise ValueError("provider_doi_mismatch")
            locations = payload.get("oa_locations", [])
            if payload.get("best_oa_location"):
                locations = [*locations, payload["best_oa_location"]]
            for location in locations:
                for field in ("url_for_pdf", "url_for_landing_page", "url"):
                    if location.get(field):
                        result["candidates"].append({"provider": "unpaywall", "url": location[field], "advertised_format": "application/pdf" if field == "url_for_pdf" else None})
            result["dispositions"].append({"provider": "unpaywall", "status": "discovery_complete"})
        except Exception as exc:
            result["dispositions"].append({"provider": "unpaywall", "status": "provider_failed", "reason": type(exc).__name__ + ":" + str(exc)[:200]})
    try:
        url = "https://api.crossref.org/works/" + quote(doi, safe="")
        if email:
            url += "?" + urlencode({"mailto": email})
        message = client.json(url).get("message", {})
        if normalize_doi(message.get("DOI")) != doi:
            raise ValueError("provider_doi_mismatch")
        relations = message.get("relation", {})
        if message.get("update-to") or any(any(term in key.lower() for term in ("correct", "retract", "update", "concern")) and value for key, value in relations.items()):
            result["dispositions"].append({"provider": "crossref", "status": "correction_relation_unresolved"})
            result["candidates"] = []
            return result
        for link in message.get("link", []):
            if link.get("URL"):
                result["candidates"].append({"provider": "crossref", "url": link["URL"], "advertised_format": link.get("content-type")})
        result["dispositions"].append({"provider": "crossref", "status": "discovery_complete"})
    except Exception as exc:
        result["dispositions"].append({"provider": "crossref", "status": "provider_failed", "reason": type(exc).__name__ + ":" + str(exc)[:200]})
    seen = set()
    for candidate in result["candidates"]:
        if candidate["url"] in seen:
            candidate["status"] = "duplicate_url"
            continue
        seen.add(candidate["url"])
        try:
            response, body = client.get(candidate["url"], max_bytes=MAX_SOURCE_BYTES)
            mime = response["headers"].get("content-type", "").split(";", 1)[0].lower()
            candidate.update(observed_mime=mime, body_bytes=len(body), source_sha256=_sha(body))
            if mime not in _XML_MIMES:
                candidate["status"] = "format_unsupported"
                continue
            article = _validate_jats(body, resolved)
            key = "pubmed:" + resolved["pmid"] if resolved.get("pmid") else "doi:" + doi
            package = {"contract": CONTRACT, "publication_key": key, "metadata_sha256": result["metadata_sha256"],
                       "resolved_identifiers": resolved, "source_sha256": _sha(body), "acquisition": response,
                       "validated_article": article, "scientific_authority": "none"}
            package_id = _sha(_json(package))
            package_dir = Path(cache_root) / "packages" / package_id
            _write(package_dir / "source.xml", body)
            package_path = package_dir / "source_package.json"
            _write(package_path, _json(package))
            validate_public_oa_package(package_path, metadata)
            result["sources"].append(str(package_path))
            candidate.update(status="source_validated", package_path=str(package_path))
        except Exception as exc:
            candidate.update(status="source_rejected", reason=type(exc).__name__ + ":" + str(exc)[:200])
    return result
