"""Offline replay of retained dual-PASS/fact-gate failures; never grants authority."""
from collections import Counter
import json
from pathlib import Path

from code_engine.fulltext.source_windows import extraction_block
from code_engine.research.machine_component_recovery import recover_source_components
from code_engine.research.machine_facts import preflight_experimental_fact
from code_engine.research.storage import atomic, file_hash


def replay_components(papers_root, output_dir):
    papers_root, output_dir = Path(papers_root), Path(output_dir)
    counts, rows = Counter(), []
    for admission in sorted(papers_root.glob('*/science/*/machine_admission.json')):
        for row in json.loads(admission.read_text())['observations']:
            review = row.get('fact_review') or {}
            if review.get('status') != 'APPROVED' or row.get('fact_gate', {}).get('eligible'):
                continue
            auth_pin = review['authorization']
            if file_hash(auth_pin['path']) != auth_pin['sha256']:
                raise ValueError('retained_fact_receipt_hash_drift')
            binding = json.loads(Path(auth_pin['path']).read_text())['binding']
            for pin in binding['pins']:
                if file_hash(pin['path']) != pin['sha256']:
                    raise ValueError('retained_fact_binding_pin_drift')
            core = next(Path(pin['path']) for pin in binding['pins'] if pin['path'].endswith('/core.json'))
            packet = next(Path(pin['path']) for pin in binding['pins'] if pin['path'].endswith('/packet.json'))
            material = json.loads(packet.read_text())
            source = material['source']
            plan = json.loads((admission.parent / (source['pmcid'] + '_source_window_plan.json')).read_text())
            window = next(w for w in plan['windows'] if w['window_id'] == material['evidence_spans'][0]['window_id'])
            block = extraction_block(window, source['pmcid'], source['pmid'])
            record = {'core': core, 'packet': packet, 'record_key': row['observation_id'],
                'source': {'article_path': source['article_path'],
                    'identity': {'pmid': source['pmid'], 'pmcid': source['pmcid']},
                    'binding': {'source_sha256': source['article_sha256']}},
                'v3_lineage': {'window': window, 'source_blocks': {block['block_id']: block['text']}}}
            recovered = recover_source_components(record, output_dir / 'candidate_versions')
            if recovered:
                record.update(recovered)
                counts['reassembled_candidates'] += 1
            preflight = preflight_experimental_fact(record)
            counts['retained_dual_pass_gate_rejections'] += 1
            counts['ready_for_new_review' if preflight['eligible_for_review'] else 'source_or_structure_blocked'] += 1
            counts.update(preflight['blockers'])
            rows.append({'observation_id': row['observation_id'], 'publication': source['pmcid'],
                'retained_review_pin': auth_pin, 'old_gate_reasons': row['fact_gate']['reasons'],
                'new_core': str(record['core']), 'new_core_sha256': file_hash(record['core']),
                'preflight': preflight, 'historical_receipt_applies_to_new_candidate': False})
    result = {'schema_version': 'retained_fact_component_replay_v1', 'counts': dict(counts),
        'records': rows, 'scientific_authorization': False, 'new_model_sends': 0,
        'facts_admitted_by_replay': 0,
        'meaning': 'Readiness for a new authenticated dual review; no old approval is transferred.'}
    atomic(output_dir / 'fact_component_replay.json', result)
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--papers-root', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    report = replay_components(args.papers_root, args.output_dir)
    print(json.dumps(report['counts'], ensure_ascii=False, indent=2))
