"""Versioned, exact-source child plans; never a new model/retry permission.

The serialized plan is the durable queue input. Parents are retained in lineage,
not dispatched as well as their children. Clauses that cannot be split without
inventing an experimental relationship remain explicit source constraints.
"""
from __future__ import annotations

import copy
import re

from code_engine.discovery.ai_review_shadow import content_hash
from code_engine.fulltext.source_windows import extraction_block, text_hash, verify_plan_accounting

VERSION = 'source_window_replanning_v1'
STAGES = ('builder_v4', 'quality_v2', 'experimental_v3_core')


def _window(fragments, parent, source_sha, depth):
    text = '\n\n'.join(f['text'] for f in fragments)
    identity = [VERSION, source_sha, parent['window_id'], depth,
                [(f['region_id'], f['source_char_start'], f['source_char_end'], f['text_sha256']) for f in fragments]]
    return {'window_id':'window_'+content_hash(identity)[:24],
            'section_title':parent['section_title'], 'text':text, 'text_sha256':text_hash(text),
            'fragments':fragments, 'replan_parent_window_id':parent['window_id'],
            'replan_depth':depth, 'grouping_basis':'exact_child_partition_not_experiment_equivalence',
            'dispatch_permission':'original_case_budget_attempt_and_quarantine_checks_required'}


def _partition(window):
    fragments = window.get('fragments') or [window]
    if len(fragments) > 1:
        middle = len(fragments)//2
        return [fragments[:middle], fragments[middle:]], 'existing_source_fragment_boundary'
    fragment = fragments[0]
    text = fragment['text']
    # No cut at figure tokens, commas or parentheses: a comparison and its
    # comparator often live on opposite sides of such a token.
    cuts = [m.end() for m in re.finditer(r';\s*|\n+|(?<=[.!?])\s+(?=[A-Z0-9])|,\s+(?=(?:while|whereas)\b)', text)]
    def outside_parenthetical(cut):
        # Citation lists such as '(Table 4; Figure S1)' are one source clause.
        # Their punctuation is not an experimental boundary.
        stack=[]
        for char in text[:cut]:
            if char in '([':stack.append(char)
            elif char in ')]':
                if not stack or (stack[-1],char) not in (('(',')'),('[',']')):return False
                stack.pop()
        return not stack
    cuts = [cut for cut in cuts if text[:cut].strip() and text[cut:].strip() and outside_parenthetical(cut)]
    if not cuts:
        return None, 'no_safe_source_clause_boundary'
    cut = min(cuts, key=lambda value:(abs(value-len(text)//2), value))
    result = []
    for start, end in ((0,cut),(cut,len(text))):
        piece = copy.deepcopy(fragment)
        piece.update(source_char_start=fragment['source_char_start']+start,
                     source_char_end=fragment['source_char_start']+end,
                     text=text[start:end], text_sha256=text_hash(text[start:end]))
        piece['window_id'] = 'fragment_'+content_hash([VERSION, fragment['region_id'],
            piece['source_char_start'], piece['source_char_end'], piece['text_sha256']])[:24]
        result.append([piece])
    return result, 'explicit_source_clause_boundary'


def replan_source_windows(article, plan, *, preflight=None, max_children=64, max_depth=6):
    """Produce bounded leaves and immutable lineage, preserving every character.

    Caller persists the returned plan before leasing/sending any child. Unchanged
    windows retain their exact identities and original cache/attempt lineage.
    Source constraints are pending work, never successful or excluded evidence.
    """
    verify_plan_accounting(article, plan)
    if type(max_children) is not int or not 1 <= max_children <= 256 or type(max_depth) is not int or not 0 <= max_depth <= 12:
        raise ValueError('invalid_source_replan_bounds')
    if preflight is None:
        from code_engine.domain.extraction_routing import routed_v3_preflight
        def preflight(window):
            return routed_v3_preflight(article, extraction_block(window, article.get('pmcid',''), article.get('pmid','')),
                                       question_domain=plan.get('routing_domain') or 'general_biomedical')
    roots = []; leaves = []; nodes = []
    def visit(window, root_id, depth, allowance):
        audit = preflight(window)
        current = copy.deepcopy(window)
        current.update(v3_preflight=audit, v3_dispatch_eligible=audit['preflight_decision']=='execute_as_is')
        if current['v3_dispatch_eligible']:
            current['source_planning_status'] = 'READY'
            leaves.append(current); return [current['window_id']]
        if audit['preflight_decision']=='reject_invalid_configuration':
            current['source_planning_status'] = 'CONFIGURATION_REJECTED'
            leaves.append(current); return [current['window_id']]
        split, basis = _partition(current)
        if split is None or depth >= max_depth or allowance < 2:
            current.update(source_planning_status='SOURCE_REPLAN_REQUIRED',
                           source_constraint_reason=basis if split is None else 'bounded_source_replanning_limit')
            leaves.append(current); return [current['window_id']]
        child_windows = [_window(parts,current,plan['source_sha256'],depth+1) for parts in split]
        node = {'parent_window':current, 'root_window_id':root_id,
                'child_window_ids':[w['window_id'] for w in child_windows], 'split_basis':basis,
                'source_planning_status':'REPLACED_BY_CHILDREN', 'scientific_authorization':False}
        nodes.append(node)
        result = []
        for i, child in enumerate(child_windows):
            # Balanced allocation is deterministic; no response can expand it.
            result.extend(visit(child, root_id, depth+1, allowance//2 + (allowance%2 if i==0 else 0)))
        node['leaf_window_ids'] = result
        return result
    for window in plan['windows']:
        root_id = window['window_id']
        ids = visit(window, root_id, 0, max_children)
        roots.append({'parent_window_id':root_id, 'leaf_window_ids':ids})
    result = copy.deepcopy(plan)
    result.pop('plan_sha256',None)
    result.update(version=VERSION, windows=leaves,
        blocked_window_ids=[w['window_id'] for w in leaves if not w['v3_dispatch_eligible']],
        replanning={'schema_version':VERSION, 'parent_plan_sha256':plan['plan_sha256'],
                    'parent_plan':copy.deepcopy(plan), 'max_children_per_parent':max_children,
                    'max_depth':max_depth, 'roots':roots, 'nodes':nodes,
                    'model_retry_permission_granted':False, 'scientific_authorization':False})
    result['plan_sha256'] = content_hash(result)
    verify_plan_accounting(article,result)
    verify_child_partition(result)
    return result


def verify_child_partition(plan):
    """Verify parent->child partitions independently of reported queue states."""
    replan = plan.get('replanning')
    if not replan:
        return True
    if replan.get('schema_version') != VERSION:
        raise ValueError('source_replan_contract_invalid')
    material = {k:v for k,v in plan.items() if k!='plan_sha256'}
    if content_hash(material) != plan['plan_sha256']:
        raise ValueError('source_replan_plan_hash_drift')
    nodes = replan['nodes']
    by_id = {w['window_id']:w for w in plan['windows']}
    for node in nodes:
        parent = node['parent_window']
        if parent['window_id'] in by_id:
            raise ValueError('source_replan_duplicate_window_identity')
        by_id[parent['window_id']] = parent
    for node in nodes:
        parent = node['parent_window']
        children = [by_id[wid] for wid in node['child_window_ids']]
        expected = [(f['region_id'],f['source_char_start'],f['source_char_end'],f['text'])
                    for f in parent.get('fragments') or [parent]]
        actual = [f for child in children for f in child.get('fragments') or [child]]
        index = 0
        for region_id,start,end,text in expected:
            cursor = start; pieces = []
            while index < len(actual) and actual[index]['region_id']==region_id and actual[index]['source_char_start']==cursor:
                fragment = actual[index]
                if not cursor < fragment['source_char_end'] <= end:
                    break
                pieces.append(fragment['text']); cursor=fragment['source_char_end']; index+=1
                if cursor==end:
                    break
            if cursor!=end or ''.join(pieces)!=text:
                raise ValueError('source_replan_parent_child_coverage_drift')
        if index!=len(actual):
            raise ValueError('source_replan_parent_child_extra_interval')
    return True


def replanning_status(plan, states):
    """Accounted failures never make a parent or source successfully complete."""
    verify_child_partition(plan)
    rows = []
    for root in plan.get('replanning',{}).get('roots',[]):
        stages = {}
        for stage in STAGES:
            child_states = [states.get(wid,{}).get(stage,{}).get('status','pending') for wid in root['leaf_window_ids']]
            successful = all(s in ('processed','not_applicable') for s in child_states)
            accounted = all(s in ('processed','not_applicable','failed','failed_validation','source_constraint','scientifically_excluded') for s in child_states)
            stages[stage] = {'status':'processed' if successful else 'accounted_with_unprocessed_children' if accounted else 'pending_children',
                             'all_children_accounted':accounted, 'all_children_processed':successful,
                             'child_states':dict(zip(root['leaf_window_ids'],child_states))}
        rows.append({**root,'stages':stages})
    return {'schema_version':VERSION,'parents':rows,'scientific_authorization':False}


def explicit_source_reference_scope(article, window):
    """Expose XML xref->container bindings without claiming experiment identity.

    The panel labels of one figure can describe different experiments. This
    function reports only the frozen source container and never issues a model,
    scientific, comparison or extraction permission.
    """
    import hashlib
    from pathlib import Path
    import xml.etree.ElementTree as ET
    from code_engine.fulltext.structural_table_source import _index
    from scripts import search_plan_v24_alpha318a1_source_contracts as policy
    raw=Path(article['original_xml_path']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=article['original_xml_sha256']:
        raise ValueError('source_reference_original_xml_hash_drift')
    root=ET.fromstring(raw); nodes=_index(root)
    ids={node.get('id'):path for path,node in nodes.items() if node.get('id')}
    bindings=[];unbound=[]
    for fragment in window.get('fragments') or [window]:
        parent=nodes.get(fragment['source_xpath'])
        if parent is None:
            unbound.append({'reason':'source_reference_region_xpath_missing','source_xpath':fragment['source_xpath']});continue
        hints=list(re.finditer(r'(?i)\b(?:fig(?:ure)?|table)\s*[A-Z]?\d+[A-Za-z]?',fragment['text']))
        available=[]
        for xpath,node in nodes.items():
            if not xpath.startswith(fragment['source_xpath']+'/') or policy.local(node.tag)!='xref' or node.get('ref-type') not in ('fig','table'):
                continue
            text=policy.node_text(node)
            if not text:
                continue
            positions=[match.start() for match in re.finditer(re.escape(text),fragment['text'])]
            # Ambiguous placement is retained as unbound, never guessed.
            if len(positions)!=1:
                continue
            start=positions[0]; end=start+len(text)
            targets=node.get('rid','').split()
            if not targets or any(target not in ids for target in targets):
                continue
            available.append((start,end))
            bindings.append({'reference_xpath':xpath,'reference_text':text,
                'region_id':fragment['region_id'],'source_char_start':fragment['source_char_start']+start,
                'source_char_end':fragment['source_char_start']+end,
                'target_ids':targets,'target_xpaths':[ids[t] for t in targets],
                'reference_type':node.get('ref-type'),'original_xml_sha256':article['original_xml_sha256']})
        for hint in hints:
            if not any(a<=hint.start()<hint.end()<=b for a,b in available):
                unbound.append({'reason':'source_reference_not_uniquely_bound','text':hint.group(),
                                'region_id':fragment['region_id'],'source_char_start':fragment['source_char_start']+hint.start()})
    targets=sorted({target for b in bindings for target in b['target_ids']})
    return {'schema_version':'explicit_source_reference_scope_v1','bindings':bindings,
        'unbound_references':unbound,'source_container_ids':targets,
        'all_observed_references_bound':bool(bindings) and not unbound,
        'single_source_container':len(targets)==1 and bool(bindings) and not unbound,
        'experiment_equivalence_inferred':False,'scientific_authorization':False}
