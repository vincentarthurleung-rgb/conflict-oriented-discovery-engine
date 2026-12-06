"""Development-only source checking; never imported by A decision services."""
from pathlib import Path
import json
from collections import Counter

from .storage import digest, file_hash


def source_check_packets(records):
    from code_engine.orchestration.pilot_assessment_generation import native_evidence, recovered_facets
    packets = []
    for record in records:
        formal, spans = native_evidence(record)
        packets.append({'observation_id': formal['observation_id'],
            'experiment_id': formal['experiment']['experiment_id'],
            'source_identity': record['source']['identity'],
            'source_pin': {'path': record['source']['article_path'], 'sha256': record['source']['binding']['source_sha256']},
            'candidate_fields_not_reference_labels': recovered_facets(formal, spans),
            'source_evidence': spans, 'expected_cells': [], 'expected_observation_inventory': [],
            'reference_status': 'NOT_ADJUDICATED', 'missed_experiments_cannot_be_measured_from_predictions': True})
    result = {'schema_version': 'question_answer_development_reference_v1', 'packets': packets,
              'exposure': 'PREVIOUSLY_SEEN_DEVELOPMENT_MATERIAL', 'independent_validation': False,
              'system_a_decision_input': False, 'human_gold': False}
    result['identity'] = digest(result)
    return result


def evaluate_reference(reference, answer, *, extracted_records=()):
    """Score only explicitly checked cells; no labels means unknown, not 100%."""
    if reference.get('schema_version') != 'question_answer_development_reference_v1':
        raise ValueError('development_reference_contract_required')
    results, extraction_results, inventory_results, unreviewed = [], [], [], []
    from code_engine.orchestration.pilot_assessment_generation import native_evidence,recovered_facets
    extracted={}
    for record in extracted_records:
        formal,spans=native_evidence(record)
        extracted[formal['observation_id']]={'formal':formal,'facets':recovered_facets(formal,spans)}
    predicted = {r['observation_id']: r for r in answer['evidence_rows']}
    for packet in reference['packets']:
        pin = packet['source_pin']
        if file_hash(pin['path']) != pin['sha256']:
            raise ValueError('reference_source_version_drift')
        if packet['reference_status'] != 'SOURCE_CHECKED':
            unreviewed.append(packet['observation_id']); continue
        spans = {s['evidence_span_id']: s for s in packet['source_evidence']}
        for expected in packet['expected_cells']:
            field, value, refs = expected['field'], expected['value'], expected['evidence_refs']
            if (not refs or not set(refs) <= spans.keys() or not isinstance(value, str)
                    or not any(value in spans[r]['text'] for r in refs)):
                raise ValueError('reference_cell_not_literal_source_bound')
            # Revalidate the quote's source coordinates too, not merely its text.
            article = json.loads(Path(pin['path']).read_text())
            for ref in refs:
                span = spans[ref]
                if span.get('source_xml_pin'):
                    from code_engine.orchestration.pilot_linkage import _xml_node
                    from scripts.search_plan_v24_alpha318a1_source_contracts import node_text
                    xp = span['source_xml_pin']
                    if file_hash(xp['path']) != xp['sha256']:raise ValueError('reference_xml_drift')
                    text = node_text(_xml_node(xp['path'], span['source_xpath']))
                else:text = article['sections'][span['section_index']]['text']
                if text[span['char_start']:span['char_end']] != span['text']:
                    raise ValueError('reference_quote_coordinates_invalid')
            row = predicted.get(packet['observation_id'])
            actual = row['cells'].get(field) if row else None
            state = ('MISSING' if not actual or actual['value'] is None else
                     'WRONG_EXPERIMENT_ARM' if row['experiment_id'] != packet['experiment_id'] else
                     'CORRECT' if actual['value'] == value and set(actual['evidence_refs']) == set(refs) else 'MISMATCH')
            results.append({'observation_id': packet['observation_id'], 'field': field, 'state': state})
            raw=extracted.get(packet['observation_id'])
            facet={'intervention':'factor','experimental_arm':'tested_arm','control':'reference_arm',
                   'method':'assay','system':'system','dose':'dose','time':'time','endpoint':'endpoint'}.get(field)
            if facet and raw:
                actual=raw['facets'][facet]
                state='MISSING_OR_UNBOUND' if actual['value'] is None else 'CORRECT' if actual['value']==value else 'MISMATCH'
                extraction_results.append({'observation_id':packet['observation_id'],'field':field,'state':state})
        # A recall denominator must be a separately enumerated, bounded source
        # inventory. The prediction list is never used as its own gold list.
        if packet.get('bounded_source_inventory_complete') is True:
            for expected in packet.get('expected_observation_inventory',[]):
                refs=expected['evidence_refs']
                if (not refs or not set(refs)<=spans.keys()
                        or not all(any(value in spans[r]['text'] for r in refs) for value in expected['literal_fields'].values())):
                    raise ValueError('reference_inventory_not_source_bound')
                matches=[r for r in extracted.values() if r['formal']['provenance']['fulltext_source_hash']==pin['sha256']
                         and all(r['facets'][key]['value']==value for key,value in expected['literal_fields'].items())]
                inventory_results.append({'source_scope':packet.get('source_scope'),'state':'FOUND' if matches else 'MISSING_OR_UNBOUND'})
    counts = dict(Counter(r['state'] for r in results))
    answered=sum(r['state']!='MISSING' for r in results)
    extracted_cells=sum(r['state']!='MISSING_OR_UNBOUND' for r in extraction_results)
    return {'schema_version': 'question_answer_development_check_v1', 'checked_cells': len(results),
            'counts': counts, 'results': results, 'unadjudicated_observations': unreviewed,
            'cell_accuracy': counts.get('CORRECT', 0) / answered if answered else None,
            'answer_cell_coverage':answered/len(results) if results else None,
            'extraction_cell_results':extraction_results,
            'repair_candidates':[{'observation_id':r['observation_id'],'field':r['field'],'reason':r['state'],
                'action':'source_check_or_bounded_reextract_new_revision_then_A_review',
                'reuse_original_budget_and_remaining_attempts':True,'scientific_authorization':False}
                for r in extraction_results if r['state']!='CORRECT'],
            'extraction_cell_accuracy':sum(r['state']=='CORRECT' for r in extraction_results)/extracted_cells if extracted_cells else None,
            'extraction_cell_coverage':extracted_cells/len(extraction_results) if extraction_results else None,
            'bounded_source_inventory_results':inventory_results,
            'bounded_source_inventory_recall':sum(r['state']=='FOUND' for r in inventory_results)/len(inventory_results) if inventory_results else None,
            'extraction_recall': None, 'recall_status': 'REQUIRES_SEPARATE_SOURCE_EXPERIMENT_ENUMERATION',
            'independent_validation': False, 'system_a_decision_input': False, 'scientific_authorization': False}
