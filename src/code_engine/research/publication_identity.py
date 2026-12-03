"""Private routing keys never masquerade as official publication identifiers."""
import hashlib


def publication_key(identity):
    if identity.get('pmcid'):return str(identity['pmcid']).upper()
    if identity.get('pmid'):return 'pubmed:'+str(identity['pmid'])
    if identity.get('doi'):return 'doi:'+str(identity['doi']).lower()
    raise ValueError('stable_publication_identity_required')


def source_work_key(identity):
    key=publication_key(identity)
    return key if identity.get('pmcid') else 'source_'+hashlib.sha256(key.encode()).hexdigest()[:24]
