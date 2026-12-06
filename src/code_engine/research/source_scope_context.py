"""Read-only, noncitable source scope for already verified experimental evidence.

Context is limited to a containing XML paragraph/cell and one-hop explicit JATS
xref->figure/table captions. It never creates a component anchor, experiment
association, reviewed fact, or scientific permission.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from code_engine.fulltext.structural_table_source import _index
from scripts import search_plan_v24_alpha318a1_source_contracts as source_policy

VERSION='noncitable_source_scope_context_v1'
MAX_CONTEXT_CHARACTERS=12000
MAX_TOTAL_CONTEXT_CHARACTERS=24000


def _sha(value):
    return hashlib.sha256(value.encode('utf-8') if isinstance(value,str) else value).hexdigest()


def _identity(value):
    return _sha(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')))


def source_scope_context(record, verified_spans):
    """Return separately bounded source contexts, never extra citable evidence.

    Source/coordinate drift is an integrity error. Missing XML/container mapping
    is an explicit unknown; no broad section or neighboring paragraph fallback
    is allowed. ``verified_spans`` must be the caller's native_evidence output;
    each literal source binding is checked again at this boundary.
    """
    import xml.etree.ElementTree as ET
    source=record['source']; article_path=Path(source['article_path'])
    raw=article_path.read_bytes(); expected=source['binding']['source_sha256']
    if _sha(raw)!=expected:raise ValueError('scope_context_article_hash_drift')
    article=json.loads(raw)
    identity=source.get('identity',{})
    if any(str(article.get(key))!=str(value) for key,value in identity.items()
           if key in ('pmid','pmcid','doi') and value is not None):
        raise ValueError('scope_context_source_identity_drift')
    original=article
    if article.get('blinding_character_map'):
        from .blind_source_projection import verify_projection
        original,_=verify_projection(article)
    elif article.get('source_view_contract'):
        from code_engine.fulltext.structural_table_source import verify_structural_source_view
        verify_structural_source_view(article)
    xml_path=original.get('original_xml_path');xml_sha=original.get('original_xml_sha256')
    tree=None;nodes={};ids={};xml_pin=None
    if xml_path and xml_sha:
        xml_raw=Path(xml_path).read_bytes()
        if _sha(xml_raw)!=xml_sha:raise ValueError('scope_context_original_xml_hash_drift')
        tree=ET.fromstring(xml_raw);nodes=_index(tree)
        xml_pin={'path':str(Path(xml_path).resolve()),'sha256':xml_sha}
        for path,node in nodes.items():
            if node.get('id'):ids.setdefault(node.get('id'),[]).append((path,node))
    contexts={};links=[];unknown=[];relationships=[];omitted=[]

    def visible(text):
        if article.get('blinding_character_map'):
            from .blind_source_projection import _masker
            return _masker(article['blinding_projection_version'])(text,identity)[0]
        return text

    def add_context(path,node,kind,focus=None,article_section=None):
        text=source_policy.node_text(node)
        if not text:return None
        # This is the frozen normalization of one original XML node, not a join
        # of prose from nearby regions. The source XML pin binds its contents.
        focus=focus or (0,min(len(text),MAX_CONTEXT_CHARACTERS))
        a,b=focus
        if not 0<=a<b<=len(text):raise ValueError('scope_context_focus_bounds_invalid')
        full_visible=visible(text)
        def material(width):
            start=max(0,min(a-(width-(b-a))//2,len(text)-width))
            end=min(len(text),start+width)
            shown=full_visible[start:end];truncated=start>0 or end<len(text)
            return {'kind':kind,'text':shown,'text_sha256':_sha(shown),
             'source_text_sha256':_sha(text[start:end]),'source_xpath':path,
             'source_xml_pin':xml_pin,'source_coordinates':{'char_start':start,'char_end':end,
                'coordinate_space':'normalized_original_XML_node_unicode_chars','end_semantics':'exclusive'},
             'full_container_characters':len(text),'truncated':truncated,
             'prefix_omitted':start>0,'suffix_omitted':end<len(text),
             'focus_fully_visible':start<=a<b<=end,'scope_unknown':truncated or not start<=a<b<=end,
             'identity_masks_present':shown!=text[start:end],'citable':False}
        row=material(MAX_CONTEXT_CHARACTERS)
        if article_section is not None:row['article_section_index']=article_section
        cid='scope_context:'+_identity(row)
        if cid in contexts:return cid
        remaining=MAX_TOTAL_CONTEXT_CHARACTERS-sum(len(value['text']) for value in contexts.values())
        if len(row['text'])>remaining:
            omitted.append({'source_xpath':path,'kind':kind,'reason':'total_scope_context_budget',
                            'entire_context_omitted':remaining<=0})
            if remaining<=0:return None
            row=material(remaining)
            if article_section is not None:row['article_section_index']=article_section
            cid='scope_context:'+_identity(row)
        contexts[cid]={'scope_context_id':cid,**row}
        return cid

    def unique_locations(needle,haystack):
        cursor=0
        while needle:
            start=haystack.find(needle,cursor)
            if start<0:return
            yield start,start+len(needle);cursor=start+1

    for span in verified_spans:
        eid=span.get('evidence_segment_id') or span.get('evidence_span_id')
        if not eid or not isinstance(span.get('text'),str) or _sha(span['text'])!=span.get('text_hash'):
            raise ValueError('scope_context_span_identity_or_hash_drift')
        if span.get('source_sha256') not in (None,expected):raise ValueError('scope_context_span_source_hash_drift')
        a,b=span['char_start'],span['char_end']
        if type(a) is not int or type(b) is not int or not 0<=a<b:
            raise ValueError('scope_context_span_coordinates_invalid')
        section_index=span.get('section_index');container=None
        if span.get('source_xml_pin'):
            pin=span['source_xml_pin']
            if not xml_pin or Path(pin['path']).resolve()!=Path(xml_pin['path']) or pin['sha256']!=xml_sha:
                raise ValueError('scope_context_span_xml_pin_drift')
            path=span['source_xpath'];node=nodes.get(path)
            if node is None:raise ValueError('scope_context_span_xml_xpath_missing')
            source_text=source_policy.node_text(node)
            if b>len(source_text) or source_text[a:b]!=span['text']:
                raise ValueError('scope_context_xml_span_coordinates_drift')
            if source_policy.local(node.tag) in ('p','td','th'):
                container=(path,node,a,b)
        else:
            if type(section_index) is not int or not 0<=section_index<len(article['sections']):
                raise ValueError('scope_context_span_section_invalid')
            section=article['sections'][section_index];text=section['text']
            if b>len(text) or text[a:b]!=span['text']:
                raise ValueError('scope_context_span_coordinates_drift')
            if span.get('source_section_text_sha256') not in (None,_sha(text)):
                raise ValueError('scope_context_span_section_hash_drift')
            region=section.get('source_region_id')
            if region and span.get('region_id') not in (None,region):raise ValueError('scope_context_span_region_drift')
            root_path=section.get('source_xpath');root_node=nodes.get(root_path)
            if tree is not None and root_node is not None:
                # A structural source segment supplies a verified exact cell path.
                structural=span.get('structural_source_lineage')
                if structural:
                    from code_engine.fulltext.structural_table_source import resolve_structural_source_span
                    traced=resolve_structural_source_span(original,region,a,b)
                    if traced['text']!=span['text'] or traced['source_xpath']!=structural['source_xpath']:
                        raise ValueError('scope_context_structural_lineage_drift')
                    path=traced['source_xpath'];node=nodes.get(path)
                    if node is not None and source_policy.local(node.tag) in ('p','td','th'):
                        hits=list(unique_locations(span['text'],source_policy.node_text(node)))
                        if len(hits)==1:container=(path,node,*hits[0])
                else:
                    original_section=original['sections'][section_index]
                    parent_text=source_policy.node_text(root_node)
                    if parent_text!=original_section['text']:
                        unknown.append({'verified_source_span_id':eid,'reason':'XML_container_source_view_mapping_unknown'})
                    elif source_policy.local(root_node.tag) in ('p','td','th'):
                        container=(root_path,root_node,a,b)
                    else:
                        matches=[]
                        for path,node in nodes.items():
                            if not path.startswith(root_path+'/') or source_policy.local(node.tag) not in ('p','td','th'):continue
                            candidate=source_policy.node_text(node)
                            intervals=list(unique_locations(candidate,parent_text))
                            if len(intervals)!=1:continue
                            start,end=intervals[0]
                            if start<=a<b<=end:matches.append((path,node,a-start,b-start))
                        # Choose the deepest uniquely mapped XML container only.
                        if matches:
                            deepest=max(path.count('/') for path,*_ in matches)
                            matches=[m for m in matches if m[0].count('/')==deepest]
                            if len(matches)==1:container=matches[0]
        if container is None:
            unknown.append({'verified_source_span_id':eid,'reason':'containing_original_paragraph_or_cell_unresolved'})
            continue
        path,node,start,end=container
        cid=add_context(path,node,'containing_source_cell' if source_policy.local(node.tag) in ('td','th') else 'containing_source_paragraph',
                        (start,end),section_index)
        if cid:links.append({'verified_source_span_id':eid,'scope_context_id':cid})
        # Only xrefs physically present in this original paragraph/cell qualify.
        for xp,xref in nodes.items():
            if not xp.startswith(path+'/') or source_policy.local(xref.tag)!='xref' or xref.get('ref-type') not in ('fig','table'):continue
            for rid in xref.get('rid','').split():
                targets=ids.get(rid,[])
                if len(targets)!=1:
                    unknown.append({'verified_source_span_id':eid,'reference_xpath':xp,'target_id':rid,'reason':'explicit_xref_target_missing_or_ambiguous'});continue
                target_path,target=targets[0]
                allowed=('fig',) if xref.get('ref-type')=='fig' else ('table-wrap','table')
                if source_policy.local(target.tag) not in allowed:
                    unknown.append({'verified_source_span_id':eid,'reference_xpath':xp,'target_id':rid,'reason':'explicit_xref_target_not_figure_or_table'});continue
                captions=[(cap_path,cap) for cap_path,cap in nodes.items() if cap_path.rsplit('/',1)[0]==target_path and source_policy.local(cap.tag)=='caption']
                if not captions:
                    unknown.append({'verified_source_span_id':eid,'reference_xpath':xp,'target_id':rid,'reason':'explicit_xref_target_caption_missing'})
                for cap_path,caption in captions:
                    target_cid=add_context(cap_path,caption,'explicit_xref_target_caption')
                    if target_cid:relationships.append({'verified_source_span_id':eid,'from_scope_context_id':cid,
                        'reference_xpath':xp,'reference_text':visible(source_policy.node_text(xref)),
                        'reference_type':xref.get('ref-type'),'target_id':rid,'target_xpath':target_path,
                        'target_scope_context_id':target_cid,'relationship':'explicit_JATS_xref_to_caption'})
    result={'schema_version':VERSION,'source_sha256':expected,'source_xml_pin':xml_pin,
        'contexts':list(contexts.values()),'span_context_links':links,
        'explicit_reference_relationships':relationships,'unknown_scope':unknown,
        'omitted_contexts':omitted,'maximum_context_characters':MAX_CONTEXT_CHARACTERS,
        'maximum_total_context_characters':MAX_TOTAL_CONTEXT_CHARACTERS,
        'total_context_characters':sum(len(row['text']) for row in contexts.values()),
        'truncated':bool(omitted) or any(row['truncated'] for row in contexts.values()),
        'scope_unknown':bool(unknown) or bool(omitted) or any(row['scope_unknown'] for row in contexts.values()),
        'usage':'noncitable_scope_context_only','creates_component_anchors':False,
        'creates_experimental_links':False}
    result['context_binding_sha256']=_identity(result)
    return result
