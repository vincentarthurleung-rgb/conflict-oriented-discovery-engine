"""Unpaid scientific reference survey. Never seeds the autonomous search plan.

Network acquisition is explicit; this module has no model transport or budget.
Verified physical sources are reusable only after autonomous identity selection.
"""
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
import json
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .storage import atomic, digest, file_hash
from .adapters import DevelopmentSources
from code_engine.acquisition.pilot_ncbi import PartitionedNCBIClient
from code_engine.acquisition.pilot_corpus import PilotCorpus
from code_engine.acquisition.pilot_source_adapter import ProspectiveSourceAcquirer

QUESTION = '槲皮素对 HepG2 细胞活力有什么影响？不同剂量和处理时间下，研究结果是否一致？'
REFERENCE_QUERY = '(quercetin[Title/Abstract] OR quercetin[MeSH Terms]) AND (HepG2[Title/Abstract] OR "Hep G2"[Title/Abstract] OR "Hep G2 Cells"[MeSH Terms])'


class SurveyClient(PartitionedNCBIClient):
    """Cache official EFetch XML in bounded batches; retain per-record originals."""
    def warm_metadata(self, ids):
        cache = self.root / 'metadata'; cache.mkdir(exist_ok=True)
        missing = [i for i in ids if not (cache / (i + '.xml')).exists()]
        for offset in range(0, len(missing), 100):
            batch = missing[offset:offset + 100]
            self.sleep(max(0, .34 - (time.monotonic() - self.last))); self.last = time.monotonic()
            params = urllib.parse.urlencode({'db':'pubmed','id':','.join(batch),'retmode':'xml'})
            with urllib.request.urlopen(self.base_url + '/efetch.fcgi?' + params, timeout=90) as response:
                raw = response.read()
            root = ET.fromstring(raw)
            for article in root.findall('PubmedArticle'):
                pmid = article.findtext('./MedlineCitation/PMID')
                if pmid not in batch: raise ValueError('unexpected_official_metadata_identity')
                wrapped = ET.Element('PubmedArticleSet'); wrapped.append(article)
                (cache / (pmid + '.xml')).write_bytes(ET.tostring(wrapped, encoding='utf-8'))

    def search_page(self, query, *, cursor, page_size):
        if hasattr(self,"frozen_ids"):
            ids=self.frozen_ids[cursor:cursor+page_size]; end=cursor+len(ids)
            return {"records":[{"pmid":i,"paper_id":i,"source":"pubmed"} for i in ids],
                "total":len(self.frozen_ids),"next_cursor":end if end<len(self.frozen_ids) else None}
        return super().search_page(query,cursor=cursor,page_size=page_size)

    def fetch(self, record, source):
        path = self.root / 'metadata' / (str(record.get('pmid')) + '.xml')
        if source == 'pubmed' and path.exists(): return path.read_text()
        return super().fetch(record, source)


def survey(root, *, continue_work=lambda: True):
    root = Path(root).resolve(); root.mkdir(parents=True, exist_ok=True)
    from .storage import lock
    with lock(root / '.survey.lock', blocking=False):
        return _survey(root, continue_work=continue_work)


def _survey(root, *, continue_work):
    started = time.monotonic()
    frozen = {'case_id':'REFERENCE_QUERCETIN_HEPG2', 'question':QUESTION,
        'queries':[{'query_id':'reference_broad','source':'pubmed','query_string':REFERENCE_QUERY}],
        'scope':{'purpose':'REFERENCE_INVENTORY_NOT_AUTONOMOUS_TASK'}, 'paper_count_limit':None,
        'inclusion_criteria':['Retain all broad reference candidates; full-text applicability not assessed'],
        'exclusion_criteria':['Existing identity, OA/license, correction and body gates remain mandatory']}
    freeze = root / 'reference_request.json'
    if freeze.exists() and json.loads(freeze.read_text()) != frozen: raise ValueError('reference_request_drift')
    atomic(freeze, frozen)
    client = SurveyClient(root / 'search', execute_authorized=True)
    # Freeze all IDs before warming metadata; neither endpoint nor year limits.
    ids_path = root / 'reference_ids.json'
    if ids_path.exists(): ids = json.loads(ids_path.read_text())
    else:
        ids = []; cursor = 0
        while True:
            page = client.search_page(frozen['queries'][0], cursor=cursor, page_size=100)
            ids.extend(r['pmid'] for r in page['records'])
            if page['next_cursor'] is None: break
            cursor = page['next_cursor']
        atomic(ids_path, ids)
    client.warm_metadata(ids)
    client.frozen_ids=ids
    atomic(root/'sources/cache_namespace.json',{'mode':'AUTHORIZED_LIVE','purpose':'REFERENCE_INVENTORY_PHYSICAL_SOURCE_CACHE','reference_request_sha256':file_hash(freeze)})
    acquisition = ProspectiveSourceAcquirer(root / 'sources', repository=Path(__file__).resolve().parents[3], execute_authorized=True)
    def acquire(meta):
        if not meta.get("pmcid") or not meta.get("doi"):
            return {"status":"unavailable","reason":"Current verified OA/JATS adapter requires PMID, PMCID and DOI; publisher-only access not implemented"}
        return acquisition(meta)
    corpus = PilotCorpus(root / 'reference.sqlite', seen=DevelopmentSources(), client=client,
        relevance=lambda *_:{'eligible':None,'reason':'Reference candidate; relevance requires source evidence'},
        acquire=acquire, include_uncertain=True)
    corpus.discover(frozen, continue_work=continue_work)
    atomic(root / 'metadata_coverage.json', corpus.coverage(frozen['case_id']))
    # Per-paper progress is durable even if a download is interrupted.
    corpus.download(frozen['case_id'], continue_work=continue_work)
    coverage = corpus.coverage(frozen['case_id'])
    from code_engine.fulltext.source_windows import grouped_plan_windows
    counts = Counter(); bodies = []; issues = []
    from code_engine.query.intake import parse_research_intake
    reference_domain=parse_research_intake(QUESTION,execute=False,use_api=False).research_intent.domain_id
    for paper in coverage['papers']:
        counts[paper['status']] += 1
        meta = json.loads(paper['metadata']); artifact = json.loads(paper['artifact']) if paper['artifact'] else {}
        if paper['status'] == 'available':
            article = json.loads(Path(artifact['article_path']).read_text())
            plan = grouped_plan_windows(article, artifact['source_sha256'],routing_domain=reference_domain)
            bodies.append({'pmid':meta['pmid'],'pmcid':meta['pmcid'],
                'source_sha256':artifact['source_sha256'],'article_path':artifact['article_path'],
                'article_bytes':Path(artifact['article_path']).stat().st_size,
                'body_chars':sum(len(s['text']) for s in article['sections']), 'windows':len(plan['windows']),
                'v3_dispatch_eligible_windows':sum(w['v3_dispatch_eligible'] for w in plan['windows']),
                'v3_preflight_blocked_windows':len(plan['blocked_window_ids']),'routing_domain':reference_domain})
        else:
            reason = paper['error'] or artifact.get('reason') or 'unresolved'
            issues.append({'pmid':meta.get('pmid'),'pmcid':meta.get('pmcid'),'status':paper['status'],'reason':reason})
    atomic(root / 'source_sizes.json', bodies); atomic(root / 'access_issues.json', issues)
    metadata = [json.loads(p['metadata']) for p in coverage['papers']]
    summary = {'schema_version':'reference_literature_inventory_v1','purpose':'REFERENCE_ONLY_NOT_AUTONOMOUS_SEARCH',
        'question':QUESTION,'reference_query':REFERENCE_QUERY,'reference_ids_sha256':file_hash(ids_path),
        'retrieved_candidates':len(ids),'unique_candidates':coverage['unique_case_papers'],
        'search_exhausted':coverage['search_exhausted'],'metadata_unresolved':coverage['unresolved_metadata_rows'],
        'pmc_linked':sum(bool(m.get('pmcid')) for m in metadata),'statuses':dict(counts),
        'download_success':len(bodies),'body_chars':sum(b['body_chars'] for b in bodies),
        'verified_source_windows':sum(b['windows'] for b in bodies),
        'v3_dispatch_eligible_windows':sum(b['v3_dispatch_eligible_windows'] for b in bodies),
        'v3_preflight_blocked_windows':sum(b['v3_preflight_blocked_windows'] for b in bodies),
        'reference_window_routing_domain':reference_domain,
        'actual_autonomous_routing_may_differ':True,
        'fulltext_scientific_inclusion':'NOT_ASSESSED','model_sends':0,'model_cost_usd':'0',
        'elapsed_seconds_this_invocation':round(time.monotonic()-started,3),
        'updated_at':datetime.now(timezone.utc).isoformat(),
        'acquisition_complete':not coverage['partial'],
        'autonomous_search_and_reference_overlap':'NOT_EXECUTED_PENDING_NEW_TASK_BUDGET',
        'scientific_admission':'NOT_EXECUTED','formal_publication':'NOT_EXECUTED'}
    atomic(root / 'summary.json', summary)
    return summary


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args(); print(json.dumps(survey(args.output),ensure_ascii=False))

if __name__ == '__main__': main()
