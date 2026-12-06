"""Versioned local reassembly of source-scoped automatic V3 components.

No extraction, model transport, scientific permission or financial operation is
available here. Old reviewed objects remain untouched and cannot lend their
receipts to the newly assembled candidate.
"""
from copy import deepcopy
import json
from pathlib import Path

from .storage import digest


def recover_source_components(record, directory, *, source_field_semantics=None):
    """Return replacement candidate paths, or None for current/explicit cores.

    The caller must replace core/packet/prepared before registering a new review
    binding, and discard any authorization/context pin attached to the parent.
    Only the known automatic assembler lineage can be replayed: an explicit or
    already reviewed core is never overwritten with a weaker scalar projection.
    """
    from code_engine.extraction_assets.experimental_core.assembly import assemble_v3, MACHINE_VERSION, SEMANTIC_MACHINE_VERSION
    from code_engine.fulltext.experimental_projection_handoff import prepare_experimental_handoff
    from code_engine.orchestration.pilot_assessment_generation import native_evidence
    from code_engine.orchestration.pilot_extraction_assets import write_asset
    from .machine_facts import _verify_xml_evidence

    envelope = json.loads(Path(record['core']).read_text())
    parent = envelope['ExperimentalCore']['revision']
    producer = parent['provenance']['producer']
    from code_engine.extraction_assets.experimental_core.source_field_semantics import VERSION as SEMANTIC_CONTRACT
    if source_field_semantics not in (None,SEMANTIC_CONTRACT):
        raise ValueError('unsupported_source_field_semantics_recovery')
    target_version=SEMANTIC_MACHINE_VERSION if source_field_semantics else MACHINE_VERSION
    if (producer == target_version or producer == SEMANTIC_MACHINE_VERSION
            or not producer.startswith('v3_explicit_component_assembly_')):
        return None
    formal, spans = native_evidence(record)
    _verify_xml_evidence(record, spans)
    lineage = record.get('v3_lineage') or record.get('v3_lineage_material') or {}
    blocks = deepcopy(lineage.get('source_blocks') or {})
    article = json.loads(Path(record['source']['article_path']).read_text())
    mapped = {span['evidence_span_id']: span for span in spans}
    for span in formal['provenance']['evidence_spans']:
        if span['block_id'] in blocks:
            continue
        native = mapped[span['evidence_span_id']]
        if native.get('source_xml_pin') or native.get('parent_block_span'):
            raise ValueError('component_recovery_original_source_block_required')
        blocks[span['block_id']] = article['sections'][native['section_index']]['text']
    assembled = assemble_v3(formal, source_artifact=record['core'], source_blocks=blocks,
        separate_raw_values=True,source_field_semantics=source_field_semantics)
    repaired = assembled['envelope']
    revision = repaired['ExperimentalCore']['revision']
    revision['supersedes_revision_id'] = parent['identity']
    repaired['component_recovery'] = {'schema_version': 'source_scoped_component_recovery_v1',
        'parent_core_revision': parent['identity'], 'parent_core_sha256': digest(envelope['ExperimentalCore']),
        'formal_unchanged': repaired['ExperimentalObservationV3'] == envelope['ExperimentalObservationV3'],
        'scientific_authorization': False, 'inherited_review_authorizations': False}
    target = Path(directory) / digest(repaired)[:24]
    if source_field_semantics:
        from .storage import file_hash
        repaired['source_field_semantics']['parent_core_pin']={'path':str(Path(record['core']).resolve()),'sha256':file_hash(record['core'])}
        repaired['source_field_semantics']['parent_formal_pin']=write_asset(target/'parent_formal.json',formal)
    core_pin = write_asset(target / 'core.json', repaired)
    packet = json.loads(Path(record['packet']).read_text())
    packet['Core_revision_id'] = revision['identity']
    packet_pin = write_asset(target / 'packet.json', packet)
    prepared = prepare_experimental_handoff(repaired, Path(core_pin['path']))
    return {'core': Path(core_pin['path']), 'packet': Path(packet_pin['path']), 'prepared': prepared,
        'parent_core': str(record['core']), 'recovery': repaired['component_recovery']}
