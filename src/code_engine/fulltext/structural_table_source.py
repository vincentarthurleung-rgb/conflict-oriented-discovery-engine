"""Opt-in JATS table view with explicit cell and formatting provenance.

Historical complete_source_windows_v1 text is untouched. A new view preserves
table structure without interpreting column adjacency as experimental linkage.
Only exact spans within a source run/cell can retain source quotation lineage;
tabs/newlines introduced here are controller formatting, never source text.
"""
from __future__ import annotations

import copy
import hashlib
import re
from pathlib import Path
import xml.etree.ElementTree as ET

from code_engine.discovery.ai_review_shadow import content_hash
from scripts import search_plan_v24_alpha318a1_source_contracts as policy

VERSION = 'structural_jats_tables_v1'
SOURCE_FORMAT = 'complete_jats_structural_tables_v1'


class TableProjectionReviewRequired(ValueError):
    """Malformed/ambiguous layout remains pending, never silently flattened."""


def _sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _index(root):
    paths = {}
    def walk(node, path):
        paths[path] = node
        counts = {}
        for child in node:
            tag = policy.local(child.tag)
            counts[tag] = counts.get(tag, 0) + 1
            unindexed = ((policy.local(node.tag)=='article' and tag in ('front','body')) or
                         (policy.local(node.tag)=='front' and tag=='article-meta'))
            walk(child, f'{path}/{tag}' if unindexed else f'{path}/{tag}[{counts[tag]}]')
    tag = policy.local(root.tag)
    walk(root, '/'+tag)
    return paths


def _children(node, path):
    counts = {}
    for child in node:
        name = policy.local(child.tag)
        counts[name] = counts.get(name, 0) + 1
        yield child, f'{path}/{name}[{counts[name]}]'


def _tokens(node, path):
    if policy.local(node.tag) == 'table':
        yield ('table', node, path)
        return
    if node.text:
        yield ('raw', node.text, path+'/text()')
    for child, child_path in _children(node, path):
        if not (policy.local(child.tag) == 'xref' and child.get('ref-type', '').casefold() == 'bibr'):
            yield from _tokens(child, child_path)
        if child.tail:
            yield ('raw', child.tail, child_path+'/tail()')


class _Writer:
    def __init__(self):
        self.parts = []
        self.position = 0
        self.segments = []
        self.tables = []

    def put(self, text, kind, path, **metadata):
        start = self.position
        self.parts.append(text)
        self.position += len(text)
        self.segments.append({'kind':kind, 'source_xpath':path, 'start':start,
                              'end':self.position, 'text_sha256':_sha(text), **metadata})
        return start, self.position

    @property
    def text(self):
        return ''.join(self.parts)

    def separator(self, text, kind, path):
        self.put(text, kind, path, original_source_text=False)

    def render(self, node, path, *, source_kind='source_text_run', cell=None):
        pending = []
        paths = []
        def flush():
            if not pending:
                return
            raw = ''.join(pending)
            normalized = policy.normalize_text(raw)
            if normalized:
                self.put(normalized, source_kind, path, xml_text_paths=list(paths),
                         raw_inline_text_sha256=_sha(raw), normalized_source_text=normalized,
                         original_source_text=True, **({'cell_xpath':cell} if cell else {}))
            pending.clear(); paths.clear()
        previous_table = False
        for kind, value, source_path in _tokens(node, path):
            if kind == 'raw':
                if previous_table and policy.normalize_text(value):
                    self.separator('\n', 'table_boundary_separator', source_path)
                    previous_table = False
                pending.append(value); paths.append(source_path)
            else:
                flush()
                if self.position and not self.text.endswith('\n'):
                    self.separator('\n', 'table_boundary_separator', source_path)
                self.table(value, source_path)
                previous_table = True
        flush()

    def table(self, node, path):
        rows = []
        layout_nodes = []
        def visit(current, current_path, group=None):
            name = policy.local(current.tag)
            if name == 'table' and current is not node:
                return
            if name in ('thead','tbody','tfoot'):
                group = {'kind':name, 'xpath':current_path}
            if name == 'tr':
                rows.append((current,current_path,group)); return
            if (name not in ('table','thead','tbody','tfoot','colgroup','col') or
                    policy.normalize_text(current.text or '') or
                    any(policy.normalize_text(c.tail or '') for c in current)):
                raise TableProjectionReviewRequired('structural_table_noncell_text_or_layout_unsupported:'+current_path)
            layout_nodes.append({'source_xpath':current_path,'tag':name,'attributes':dict(current.attrib)})
            for child, child_path in _children(current,current_path):
                visit(child,child_path,group)
        visit(node,path)
        if not rows:
            raise TableProjectionReviewRequired('structural_table_rows_missing:'+path)
        table = {'source_xpath':path, 'start':self.position, 'rows':[], 'cells':[], 'layout_nodes':layout_nodes,
                 'adjacency_is_not_experimental_linkage':True}
        self.tables.append(table)
        occupied = {}
        for row_index, (row,row_path,group) in enumerate(rows,1):
            if row_index > 1:
                self.separator('\n','table_row_separator',row_path)
            start = self.position
            cells = [(c,p) for c,p in _children(row,row_path) if policy.local(c.tag) in ('td','th')]
            if not cells or policy.normalize_text(row.text or '') or any(
                    policy.local(c.tag) not in ('td','th') or policy.normalize_text(c.tail or '')
                    for c in row):
                raise TableProjectionReviewRequired('structural_table_row_layout_unsupported:'+row_path)
            cursor = 1
            for ordinal, (cell,cell_path) in enumerate(cells,1):
                while (row_index,cursor) in occupied:
                    cursor += 1
                spans = {}
                for key in ('rowspan','colspan'):
                    raw = cell.get(key)
                    if raw is not None and (not re.fullmatch(r'[1-9][0-9]*',raw) or int(raw)>1000):
                        raise TableProjectionReviewRequired('structural_table_span_unsupported:'+cell_path)
                    spans[key] = int(raw) if raw is not None else 1
                if row_index+spans['rowspan']-1 > len(rows):
                    raise TableProjectionReviewRequired('structural_table_rowspan_out_of_bounds:'+cell_path)
                for target_row in range(row_index,row_index+spans['rowspan']):
                    if rows[target_row-1][2] != group:
                        raise TableProjectionReviewRequired('structural_table_rowspan_crosses_row_group:'+cell_path)
                    for col in range(cursor,cursor+spans['colspan']):
                        if (target_row,col) in occupied:
                            raise TableProjectionReviewRequired('structural_table_overlapping_spans:'+cell_path)
                        occupied[target_row,col] = cell_path
                if ordinal > 1:
                    self.separator('\t','table_cell_separator',cell_path)
                cell_start = self.position
                self.render(cell,cell_path,source_kind='table_cell_text',cell=cell_path)
                table['cells'].append({'source_xpath':cell_path, 'tag':policy.local(cell.tag),
                    'attributes':dict(cell.attrib),
                    'row':row_index, 'column':cursor, 'ordinal_in_source_row':ordinal,
                    **spans, 'rowspan_raw':cell.get('rowspan'), 'colspan_raw':cell.get('colspan'),
                    'headers_raw':cell.get('headers'), 'scope_raw':cell.get('scope'),
                    'start':cell_start, 'end':self.position,
                    'text_sha256':_sha(self.text[cell_start:self.position]),
                    'nested_table':any(policy.local(x.tag)=='table' for x in cell.iter() if x is not cell)})
                cursor += spans['colspan']
            table['rows'].append({'source_xpath':row_path,'row':row_index,'group':group,'attributes':dict(row.attrib),
                                  'start':start,'end':self.position})
        table['end'] = self.position
        table['text_sha256'] = _sha(self.text[table['start']:table['end']])


def structural_jats_source_view(path, identity):
    """Derive a new view only when a supported source region contains a table."""
    from code_engine.fulltext.source_windows import jats_source_view
    original = jats_source_view(path,identity)
    root = ET.fromstring(Path(path).read_bytes())
    nodes = _index(root)
    changed = copy.deepcopy(original)
    mappings = []
    for before, after in zip(original['sections'],changed['sections']):
        node = nodes.get(before['source_xpath'])
        if node is None:
            raise ValueError('structural_source_xpath_not_found')
        if not any(policy.local(child.tag)=='table' for child in node.iter()):
            continue
        writer = _Writer(); writer.render(node,before['source_xpath'])
        after['text'] = writer.text
        after['text_sha256'] = _sha(writer.text)
        mappings.append({'source_region_id':before['source_region_id'],
            'source_xpath':before['source_xpath'],'legacy_text_sha256':before['text_sha256'],
            'projected_text_sha256':after['text_sha256'],'projected_characters':len(writer.text),
            'segments':writer.segments,'tables':writer.tables})
    if not mappings:
        return original
    changed['source_format'] = SOURCE_FORMAT
    changed['source_view_contract'] = VERSION
    changed['table_source_projection'] = {'schema_version':VERSION,
        'original_view_sha256':content_hash(original),'original_xml_sha256':original['original_xml_sha256'],
        'regions':mappings, 'formatting_is_not_source_evidence':True,
        'cell_normalization':'NFKC and whitespace collapse within source inline runs; explicit tab/newline boundaries',
        'scientific_authorization':False,'experimental_linkage_inferred':False}
    return changed


def verify_structural_source_view(article):
    if article.get('source_view_contract') != VERSION:
        raise ValueError('structural_source_contract_invalid')
    identity = {key:article.get(key) for key in ('pmid','pmcid','doi')}
    expected = structural_jats_source_view(article['original_xml_path'],identity)
    if {k:v for k,v in article.items() if k!='article_path'} != expected:
        raise ValueError('structural_source_projection_drift')
    return expected


def trace_structural_source_span(article, region_id, start, end):
    """Trace a single exact source run/cell; controller formatting cannot quote."""
    verify_structural_source_view(article)
    section = next((x for x in article['sections'] if x['source_region_id']==region_id),None)
    if section is None or type(start) is not int or type(end) is not int or not 0<=start<end<=len(section['text']):
        raise ValueError('structural_source_span_bounds_invalid')
    region = next((x for x in article['table_source_projection']['regions']
                   if x['source_region_id']==region_id),None)
    if region is None:
        return {'text':section['text'][start:end], 'verbatim_evidence_eligible':True,
                'contains_controller_formatting':False,'source_xpath':section['source_xpath'],
                'coordinate_space':'normalized_original_ArticleJSON_section_unicode_chars',
                'scientific_authorization':False}
    hits = [s for s in region['segments'] if start<s['end'] and end>s['start']]
    exact = (len(hits)==1 and hits[0].get('original_source_text') is True and
             hits[0]['start']<=start<end<=hits[0]['end'])
    value = {'text':section['text'][start:end], 'verbatim_evidence_eligible':exact,
             'contains_controller_formatting':not exact,
             'source_xpath':hits[0]['source_xpath'] if exact else section['source_xpath'],
             'coordinate_space':'normalized_XML_cell_or_inline_run_unicode_chars',
             'scientific_authorization':False}
    if exact:
        value.update(source_run_start=start-hits[0]['start'],source_run_end=end-hits[0]['start'],
                     normalized_source_text_sha256=hits[0]['text_sha256'],
                     original_xml_sha256=article['original_xml_sha256'])
    return value


def resolve_structural_source_span(article, region_id, start, end):
    result = trace_structural_source_span(article,region_id,start,end)
    if not result['verbatim_evidence_eligible']:
        raise ValueError('table_formatting_or_cross_cell_span_is_not_verbatim_scientific_evidence')
    return result


def resolve_structural_source_segments(article, region_id, start, end):
    """Return separately quotable XML runs plus explicit table layout context.

    This does not make a cross-cell string a continuous source quotation. Every
    original run has its own offsets/hash; generated separators are reported as
    omitted formatting. Header/row/column context describes layout, not an
    experimental arm or a scientifically verified value-header association.
    """
    verify_structural_source_view(article)
    section = next((s for s in article['sections'] if s['source_region_id']==region_id),None)
    if section is None or type(start) is not int or type(end) is not int or not 0<=start<end<=len(section['text']):
        raise ValueError('structural_source_span_bounds_invalid')
    region = next((r for r in article['table_source_projection']['regions'] if r['source_region_id']==region_id),None)
    if region is None:
        traced = trace_structural_source_span(article,region_id,start,end)
        return {'segments':[{'char_start':start,'char_end':end,**traced}], 'omitted_formatting':[],
                'continuous_quote':True,'scientific_authorization':False}
    segments=[]; formatting=[]
    for run in region['segments']:
        a,b=max(start,run['start']),min(end,run['end'])
        if a>=b:
            continue
        text=section['text'][a:b]
        if run.get('original_source_text') is not True:
            formatting.append({'char_start':a,'char_end':b,'text':text,'kind':run['kind'],
                               'text_sha256':_sha(text)})
            continue
        segment={'char_start':a,'char_end':b,'text':text,'text_sha256':_sha(text),
                 'source_xpath':run['source_xpath'],'source_run_start':a-run['start'],
                 'source_run_end':b-run['start'],'normalized_source_text_sha256':run['text_sha256'],
                 'original_xml_sha256':article['original_xml_sha256'],
                 'coordinate_space':'normalized_XML_cell_or_inline_run_unicode_chars',
                 'verbatim_evidence_eligible':True,'contains_controller_formatting':False,
                 'scientific_authorization':False}
        cell_path=run.get('cell_xpath')
        if cell_path:
            table=next(t for t in region['tables'] if any(c['source_xpath']==cell_path for c in t['cells']))
            cell=next(c for c in table['cells'] if c['source_xpath']==cell_path)
            def descriptor(c):
                return {**copy.deepcopy(c),'text':section['text'][c['start']:c['end']],
                        'region_id':region_id}
            explicit_ids=(cell.get('headers_raw') or '').split()
            explicit_headers=[descriptor(c) for c in table['cells'] if c['attributes'].get('id') in explicit_ids]
            segment['table_context']={'table_xpath':table['source_xpath'],'cell':descriptor(cell),
                'source_headers_attribute':cell.get('headers_raw'),
                'explicit_header_references':explicit_headers,
                'unresolved_header_ids':sorted(set(explicit_ids)-{c['attributes'].get('id') for c in table['cells']}),
                'header_cells':[descriptor(c) for c in table['cells'] if c['tag']=='th'],
                'source_row_cells':[descriptor(c) for c in table['cells'] if c['row']==cell['row']],
                'experimental_arm_linkage_verified':False,'adjacency_is_not_experimental_linkage':True}
        segments.append(segment)
    if not segments:
        raise ValueError('table_formatting_has_no_quotable_source_segments')
    return {'segments':segments,'omitted_formatting':formatting,
            'continuous_quote':len(segments)==1 and not formatting,
            'parent_projected_span':{'char_start':start,'char_end':end,'text_sha256':_sha(section['text'][start:end])},
            'scientific_authorization':False}


def visible_table_lineage(lineage, visible_section_text):
    """Use the already blinded view for contextual cell text shown to a model.

    XML hashes/coordinates remain provenance. A header outside the quoted run
    must not accidentally reveal an own-paper identity hidden by that view.
    """
    result=copy.deepcopy(lineage)
    context=result.get('table_context')
    if not context:
        return result
    descriptors=[context['cell'], *context['explicit_header_references'],
                 *context['header_cells'], *context['source_row_cells']]
    for cell in descriptors:
        start,end=cell['start'],cell['end']
        if type(start) is not int or type(end) is not int or not 0<=start<=end<=len(visible_section_text):
            raise ValueError('structural_table_context_coordinate_drift')
        visible=visible_section_text[start:end]
        cell['source_text_masked']=visible!=cell['text']
        cell['text']=visible
        cell['visible_text_sha256']=_sha(visible)
    return result


def source_table_layout_context(table):
    """Whitelist source layout for model review; no assessments or permissions."""
    def cell(value):
        keys=('text','row','column','rowspan','colspan','rowspan_raw','colspan_raw',
              'scope_raw','headers_raw','source_xpath','tag')
        return {key:copy.deepcopy(value[key]) for key in keys if key in value}
    result={key:copy.deepcopy(table[key]) for key in
            ('table_xpath','source_headers_attribute','unresolved_header_ids') if key in table}
    if table.get('cell') is not None:
        result['cell']=cell(table['cell'])
    for key in ('header_cells','source_row_cells','explicit_header_references'):
        if key in table:
            result[key]=[cell(value) for value in table[key]]
    return result
