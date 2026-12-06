"""Read-only, source-cited answers. A result count never grants permission."""
from __future__ import annotations

from collections import Counter
from itertools import combinations
from pathlib import Path
import json
import re
from decimal import Decimal

from .storage import digest, file_hash

VERSION = 'question_evidence_answer_v1'


def quantity(raw, kind):
    """Single literal quantities only. Lists, ranges and absent units stay raw."""
    if raw is None:return {'status':'UNKNOWN','raw':None}
    match=re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*([^\d\s]+)\s*',raw)
    units=({'nM':('micromolar','0.001'),'μM':('micromolar','1'),'µM':('micromolar','1'),
            'mM':('micromolar','1000'),'μmol/L':('micromolar','1'),'µmol/L':('micromolar','1'),
            'μg/mL':('microgram_per_ml','1'),'µg/mL':('microgram_per_ml','1'),'mg/mL':('microgram_per_ml','1000')}
           if kind=='dose' else {'h':('hours','1'),'hr':('hours','1'),'hours':('hours','1'),
              'min':('minutes','1'),'d':('hours','24'),'days':('hours','24')})
    if not match or match[2] not in units:return {'status':'UNRESOLVED_RAW','raw':raw}
    unit,scale=units[match[2]]
    return {'status':'SINGLE_LITERAL_VALUE','raw':raw,'normalized_value':str(Decimal(match[1])*Decimal(scale)),
            'normalized_unit':unit,'transformation':'deterministic_same_dimension_unit_conversion'}


def frozen_scope(question, pin):
    """Use the frozen typed intake, rather than parsing the question again."""
    if not pin:
        return {}, ['frozen_question_scope_missing']
    if file_hash(pin['path']) != pin['sha256']:
        raise ValueError('answer_intake_hash_drift')
    value = json.loads(Path(pin['path']).read_text())
    raw = value.get('research_intent', {}).get('raw_user_input')
    if raw != question:
        raise ValueError('answer_intake_question_mismatch')
    from .task_scope import build_task_scope
    scope = build_task_scope(value)
    return scope['scientific_scope'], sorted(scope['unresolved_scientific_scope'])


def _same(raw, target, kind, resource, dimension=None):
    if not raw or not target:
        return False
    if raw == target:
        return True
    if kind=='model_system':
        # This is a scoped planning-label match, not canonical identity. The
        # frozen intake already treats "HepG2 cells" as a typed label; mixed
        # systems and biological synonyms still cannot match this rule.
        from .task_scope import _label_key
        if _label_key(raw,'biological_system')==_label_key(target,'biological_system'):
            return True
    if resource is None:
        return False
    matches = [[r for r in resource.entries if r.kind == kind and mention in r.raw_mentions
                and (dimension is None or r.measurement_dimension == dimension)] for mention in (raw, target)]
    return all(len(rows) == 1 for rows in matches) and matches[0][0].canonical_id == matches[1][0].canonical_id


def _reported_effect(formal, core):
    """Keep direction, significance and explicit zero separate."""
    statement = formal['observation'].get('statistical_support_raw') or ''
    states = [str(r.get('significance_status', '')).replace('_', ' ') for r in core['results']]
    nonsignificant = bool(re.search(r'\b(?:not (?:statistically )?significant(?:ly)?|no (?:statistically )?significant|non[- ]significant)\b',
                                   ' '.join([statement, *states]), re.I))
    result = formal['observation']['observed_result']
    explicit_zero = bool(re.search(r'\b(?:zero effect|no effect|zero change)\b', result, re.I))
    return {'direction': formal['candidate_relation']['lexical_direction'],
            'significance': 'not_significant' if nonsignificant else 'as_reported_unclassified',
            'explicit_zero_effect': explicit_zero,
            'equivalence_established': False}


def _row(fact, scope, resource):
    formal, core = fact['ExperimentalObservationV3'], fact['ExperimentalCore']
    fields = fact['source_fields']; spans = {s['evidence_span_id']: s for s in fact['source_evidence']}
    cells = {}
    for name, source in (('intervention', 'factor'), ('experimental_arm', 'tested_arm'),
                         ('control', 'reference_arm'), ('dose', 'dose'), ('time', 'time'),
                         ('system', 'system'), ('endpoint', 'endpoint'), ('method', 'assay')):
        field = fields[source]
        refs = field.get('evidence_refs', [])
        raw = field.get('value')
        if raw is not None and (not refs or not set(refs) <= spans.keys()
                or not any(isinstance(raw, str) and raw in spans[ref]['text'] for ref in refs)):
            raise ValueError('answer_cell_citation_not_literal:' + name)
        cells[name] = {'value': raw, 'evidence_refs': refs if raw is not None else []}
    refs = formal['observation']['evidence_span_ids']
    if not refs or not set(refs) <= spans.keys():
        raise ValueError('answer_result_citation_missing')
    cells['result'] = {'value': formal['observation']['observed_result'], 'evidence_refs': refs,
                       'value_type': 'A_reviewed_assertion_quotes_preserved_separately'}
    dimension = formal['measurement']['measurement_dimension']
    requirements = [('intervention', 'intervention', 'entity', None),
                    ('system', 'biological_system', 'model_system', None)]
    pending = [role for field, role, kind, dim in requirements
               if not _same(cells[field]['value'], scope.get(role), kind, resource, dim)]
    primary = [i for i in formal['interventions'] if i['role'] == 'primary']
    combination = len(formal['interventions']) != 1 or len(primary) != 1 or formal['combination_mode'] != 'unknown'
    if combination:
        pending.append('combination_effect_cannot_be_attributed_to_single_agent')
    endpoint_match = _same(cells['endpoint']['value'], scope.get('endpoint'), 'endpoint', resource, dimension)
    source = fact['source_bindings'][0]
    return {'row_id': 'answer_row:' + digest([fact['identity'], cells]),
            'fact_identity': fact['identity'], 'observation_id': formal['observation_id'],
            'experiment_id': formal['experiment']['experiment_id'],
            'paper': fact['record_refs']['source']['identity'], 'publication_identity': source['publication_identity'],
            'source_binding': fact['source_binding'], 'cells': cells, 'quotes': list(spans.values()),
            'measurement_dimension': dimension, 'scope_pending': pending,
            'dose_quantity':quantity(cells['dose']['value'],'dose'),
            'time_quantity':quantity(cells['time']['value'],'time'),
            'endpoint_matches_question': endpoint_match, 'combination_effect': combination,
            'effect': _reported_effect(formal, core),
            'limitations': fact['limitations'], 'admission_layer': 'reviewed_experimental_fact',
            'causal_permission_granted_by_answer': False, 'conflict_permission_granted_by_answer': False}


def build_answer(question, *, authority, facts=(), decisions=(), intake_pin=None, coverage=None):
    """Revalidate actual pinned artifacts, not a supplied snapshot's flags.

    Only scoped facts enter the answer. Other reviewed endpoints remain in a
    separate appendix. Unverified/old results are diagnostics, never evidence.
    """
    from .machine_publication import PublicationStore
    from .scientific_identity import validate_identity_resources
    scope, unresolved = frozen_scope(question, intake_pin)
    publisher = PublicationStore.__new__(PublicationStore); publisher.authority = authority
    resource = validate_identity_resources(authority.identity_resources) if authority else None
    rows, related, pending, rejected, seen = [], [], [], [], set()
    for fact in sorted(facts,key=lambda f:str(f.get('identity',''))):
        if not authority or authority.policy['version'] != 2 or not publisher.valid_fact(fact):
            rejected.append({'fact_identity': fact.get('identity'), 'reason': 'not_current_authenticated_fact'})
            continue
        # Observation/revision is the unit, not the number of windows/copies.
        try:
            row = _row(fact, scope, resource)
        except (ValueError, KeyError, TypeError) as error:
            rejected.append({'fact_identity': fact.get('identity'), 'reason': str(error)})
            continue
        refs=row['cells']['result']['evidence_refs']
        key=digest({'source':row['source_binding']['source_sha256'],'paper':row['publication_identity'],
            'cells':{k:v['value'] for k,v in row['cells'].items()},
            'result_positions':sorted((str(q.get('block_id') or q.get('source_xpath') or q.get('section_index')),
                q['char_start'],q['char_end'],q['text_hash']) for q in row['quotes'] if q['evidence_span_id'] in refs)})
        if key in seen:continue
        seen.add(key)
        if unresolved or row['scope_pending']:
            pending.append(row)
        elif row['endpoint_matches_question']:
            rows.append(row)
        else:
            related.append(row)
    accepted = {r['observation_id']: r for r in rows}
    comparisons = []
    for decision in decisions:
        if not authority or not publisher.valid(decision):
            continue
        ids = [s['observation_id'] for s in decision['source_bindings']]
        review = decision.get('pair_review', {}).get('reviews', [])
        if len(ids) != 2 or not set(ids) <= accepted.keys() or len(review) != 2:
            continue
        left, right = [accepted[oid] for oid in ids]
        from code_engine.orchestration.pilot_comparison import publication_identity_distinct
        if publication_identity_distinct(left['paper'], right['paper']) is not True:
            continue
        if any(any(r[field+'_quantity']['status']!='SINGLE_LITERAL_VALUE' for field in ('dose','time')) for r in (left,right)):
            continue
        # A final conflict or same-direction flag alone cannot replace whole-pair
        # comparability, factor coverage, and explicit scientific review.
        if not decision.get('context_applicability', {}).get('ready_for_effect_review'):
            continue
        names = ('direct_comparability', 'joint_factor_interactions')
        if not all(all(any(c['name'] == name and c['status'] == 'PASS' for c in lane['criteria']) for name in names)
                   and all(f['status'] == 'assessed' and f['severity'] in ('none', 'minor') for f in lane['factors'])
                   for lane in review):
            continue
        comparisons.append({'observations': ids, 'row_ids': [left['row_id'], right['row_id']],
                            'decision_status': decision['status'], 'authorization': decision['authorization'],
                            'caveats': decision.get('caveats', [])})
    papers = {r['publication_identity'] for r in rows}
    from code_engine.orchestration.pilot_comparison import publication_identity_distinct
    independent=[]
    for row in rows:
        if all(publication_identity_distinct(row['paper'],p) is True for p in independent):
            independent.append(row['paper'])
    status = 'INSUFFICIENT_EVIDENCE' if not rows else 'PARTIAL_EVIDENCE'
    if len(independent) >= 2 and comparisons:
        status = 'SUPPORTED_WITHIN_REVIEWED_COMPARISONS'
    counts = dict(Counter(r['effect']['direction'] for r in rows))
    claims = []
    for row in rows:
        refs = row['cells']['result']['evidence_refs']
        claims.append({'text': f"论文 {row['publication_identity']} 的实验 {row['experiment_id']} 报告：{row['cells']['result']['value']}",
                       'row_ids': [row['row_id']], 'evidence_refs': refs})
    if not rows:
        summary = '当前没有同时通过 A 事实审核、来源核验及课题范围检查的证据，尚不能回答本课题。'
    else:
        summary = f'当前可引用 {len(papers)} 篇论文的 {len(rows)} 条已审核实验事实，结果须按下表的剂量、时间、对照和测量方法分别解读。'
        labels={'negative':'下降','positive':'上升','neutral':'中性方向','unknown':'方向未知'}
        summary += '这些记录分别报告：'+'、'.join(f'{labels.get(k,k)} {n} 条' for k,n in sorted(counts.items()))+'。'
        ns=sum(r['effect']['significance']=='not_significant' for r in rows)
        if ns:summary+=f'其中 {ns} 条明确报告无显著差异，单独保留统计含义。'
    if not comparisons:
        summary += '跨论文、不同剂量及处理时间下的一致性尚未建立；相同方向或未达显著性不能据此证明等效。'
    else:
        summary += f'仅 {len(comparisons)} 个有签名比较结果支持条件限定下的比较，限定条件随结果列出。'
        if any(c['decision_status']=='FORMAL_CONFLICT_CONFIRMED' for c in comparisons):
            summary += '这些已审核比较中存在相反方向的报告结果，不能概括为所有研究一致。'
    result = {'schema_version': VERSION, 'question': question, 'scope': scope,
              'producer':{'module_sha256':file_hash(__file__),
                          'authority_runtime_sha256':authority.runtime_sha256 if authority else None},
              'intake_pin': intake_pin, 'answer_status': status, 'summary_zh': summary,
              'coverage': coverage or {'status': 'UNKNOWN_NOT_ZERO'},
              'evidence_rows': rows, 'related_endpoint_rows': related, 'scope_pending_rows': pending,
              'unverifiable_inputs': rejected, 'claims': claims, 'comparisons': comparisons,
              'reported_direction_counts': counts, 'source_publications': len(papers),
              'independent_papers': len(independent),
              'summary_evidence_row_ids':[r['row_id'] for r in rows],
              'scientific_permissions': {'fact_display': bool(rows or related or pending),
                                        'question_qualified_facts':len(rows),'causal_granted_by_answer': False,
                                        'conflict_granted_by_answer': False, 'human_gold': False},
              'system_b_decision_inputs': False, 'new_model_calls': 0}
    result['identity'] = digest(result)
    return result


def render_answer(answer):
    def cell(value):
        return ('未知' if value is None else str(value)).replace('|', '\\|').replace('\n', ' ')
    lines = ['# 课题证据答案', '', answer['question'], '', answer['summary_zh'], '',
             f"答案支持状态：{answer['answer_status']}；覆盖状态：{answer['coverage'].get('status', 'UNKNOWN_NOT_ZERO')}", '',
             '| 记录 | 论文 | 实验臂 | 对照 | 剂量 | 时间 | 终点 | 方法 | 报告结果 |',
             '| --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for row in answer['evidence_rows']:
        lines.append('| ' + ' | '.join([cell(row['row_id']), cell(row['publication_identity']),
            *[cell(row['cells'][f]['value']) for f in ('experimental_arm','control','dose','time','endpoint','method','result')]]) + ' |')
    for row in answer['evidence_rows']:
        lines.extend(['', '## 原文与位置：' + row['row_id']])
        for quote in row['quotes']:
            position = {k: quote[k] for k in ('evidence_span_id','block_id','section_index','source_xpath','char_start','char_end','source_xml_pin') if k in quote}
            lines.extend(['', json.dumps(position, ensure_ascii=False), '', '> ' + quote['text'].replace('\n', '\n> ')])
    if answer['comparisons']:
        lines.extend(['','## 已核验比较与限定'])
        for comparison in answer['comparisons']:
            lines.extend(['',json.dumps(comparison,ensure_ascii=False)])
    lines.extend(['', '其他终点、范围待核及失效输入分别保存在 JSON 中；缺失字段不推断为零。',
                  '本回答不签发因果、冲突或人工 Gold 权限。'])
    return '\n'.join(lines) + '\n'


def answer_for_run(case, run, request, package):
    """Read current A artifacts and frozen scope without creating an issuer."""
    from .machine_operator import operator_authority
    import sqlite3
    run, case = Path(run), Path(case)
    pin = None
    if (run/'scientific_intake.json').is_file():
        from .storage import RunStore
        from code_engine.query.intake import research_intake_from_semantic
        if not RunStore.checkpoint(run,'planning'):
            raise ValueError('answer_requires_frozen_planning_checkpoint')
        bindings = json.loads((run/'plan_bindings.json').read_text())
        semantic = run/'plan'/request['case_id']/'semantic_intake.json'
        if file_hash(semantic) != bindings.get('semantic_intake.json'):
            raise ValueError('answer_semantic_input_drift')
        adapted = research_intake_from_semantic(json.loads(semantic.read_text())).model_dump(mode='json')
        target = run/'scientific_intake.json'
        if json.loads(target.read_text()) != adapted:
            raise ValueError('answer_converted_intake_drift')
        pin = {'path':str(target.resolve()),'sha256':file_hash(target)}
    authority, facts, decisions, verification = None, [], [], []
    try:
        authority = operator_authority(case, fixture=request['controls']['offline'], run_id=request['run_id'])
        root = case / ('machine_results_offline' if authority.fixture else 'machine_results')
        database = root / 'results.sqlite'
        if database.is_file():
            with sqlite3.connect(database.resolve().as_uri()+'?mode=ro', uri=True) as db:
                db.execute('PRAGMA query_only=ON')
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'experimental_facts' in tables:
                    facts = [json.loads(r[0]) for r in db.execute('SELECT payload FROM experimental_facts WHERE active=1')]
                if 'results' in tables:
                    decisions = [json.loads(r[0]) for r in db.execute('SELECT payload FROM results WHERE active=1')]
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        verification.append(type(error).__name__+':'+str(error))
        authority, facts, decisions = None, [], []
    manifest = package.get('run_manifest', {})
    coverage = {'status': 'UNKNOWN_NOT_ZERO', 'search_exhausted': manifest.get('search_exhausted'),
                'counts': manifest.get('counts'), 'execution_terminal': package.get('terminal_state'),
                'partial_scope': True}
    if manifest.get('stage_contract_version', '').startswith('exhaustive_'):
        counts = manifest.get('counts', {})
        complete = (manifest.get('search_exhausted') is True and counts.get('processing_pending') == 0
                    and counts.get('processing_failed') == 0 and counts.get('deduplicated') is not None
                    and counts.get('download_success')==counts.get('deduplicated')
                    and manifest.get('source_support_inventory',{}).get('unsupported_or_unconfigured_papers',0)==0)
        coverage.update(status='DECLARED_PAPER_PROCESSING_COMPLETE' if complete else 'PARTIAL_OR_BLOCKED', partial_scope=not complete,
            pair_enumeration_complete=manifest.get('candidate_enumeration_complete'),
            meaning='Search/fulltext/record coverage only; scientific comparability, L4 and publication are separate')
    answer = build_answer(request['query'], authority=authority, facts=facts, decisions=decisions,
                          intake_pin=pin, coverage=coverage)
    answer['verification_diagnostics'] = verification
    answer['identity'] = digest({k:v for k,v in answer.items() if k!='identity'})
    return answer
