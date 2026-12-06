"""Deterministic evidence inventory from actual run artifacts; no new inference."""
import hashlib
import json


def evidence_inventory(artifacts):
    observations = []
    coverage = None
    comparisons = None
    applicability = None
    formal_dispatch = None
    extraction_assets = None
    context_assets = None
    joint_extraction = None
    machine_admission = None
    machine_decisions = None
    machine_publication = None
    experimental_fact_publication = None
    for artifact in artifacts:
        path = artifact["path"]
        if not (path.endswith("/core.json") or path.endswith("/scientific_inclusion_coverage.json")
                or path.endswith("/scientific_comparison.json") or path.endswith("/observation_applicability.json")
                or path.endswith("/formal_qualification_dispatch.json") or path.endswith("/extraction_assets_summary.json")
                or path.endswith("/context_assets_summary.json") or path.endswith("/joint_extraction_v2_summary.json")
                or path.endswith('/machine_admission.json') or path.endswith('/machine_decisions.json') or path.endswith('/machine_publication.json') or path.endswith('/experimental_fact_publication.json')):
            continue
        if hashlib.sha256(artifact["utf8"].encode()).hexdigest() != artifact["sha256"]:
            raise ValueError("evidence_report_artifact_hash_drift")
        value = json.loads(artifact["utf8"])
        reference = {"path": path, "sha256": artifact["sha256"]}
        if path.endswith('/experimental_fact_publication.json'):experimental_fact_publication={'artifact':reference,**value}
        elif path.endswith('/machine_admission.json'):machine_admission={'artifact':reference,**value}
        elif path.endswith('/machine_decisions.json'):machine_decisions={'artifact':reference,**value}
        elif path.endswith('/machine_publication.json'):machine_publication={'artifact':reference,**value}
        elif path.endswith("/extraction_assets_summary.json"):
            extraction_assets = {"artifact":reference, **value}
        elif path.endswith("/context_assets_summary.json"):
            context_assets = {"artifact":reference, **value}
        elif path.endswith("/joint_extraction_v2_summary.json"):
            joint_extraction = {"artifact":reference, **value}
        elif path.endswith("/observation_applicability.json"):
            applicability = {"artifact":reference, **value}
        elif path.endswith("/formal_qualification_dispatch.json"):
            formal_dispatch = {"artifact":reference, **value}
        elif path.endswith("/scientific_inclusion_coverage.json"):
            coverage = {"artifact": reference, "recorded_counts_and_limits": value}
        elif path.endswith("/scientific_comparison.json"):
            comparisons = {"artifact": reference, "input_state": value["input_state"],
                           "denominators": value["denominators"],
                           "formal_authority_blockers": value["formal_authority_blockers"],
                           "propositions":value["propositions"], "pairs":value["pairs"]}
        else:
            formal = value["ExperimentalObservationV3"]
            observations.append({"artifact": reference,
                "observation_id": formal["observation_id"],
                "core_revision_identity": value["ExperimentalCore"]["revision"]["identity"],
                "experiment_as_recorded": formal["experiment"],
                "interventions_as_recorded": formal["interventions"],
                "measurement_as_recorded": formal["measurement"],
                "result_as_recorded": formal["observation"],
                "provenance_as_recorded": formal["provenance"],
                "formal_scientific_admission": "NOT_GRANTED_BY_REPORT"})
    return {"schema_version": "development_research_evidence_inventory_v1",
            "basis": "Exact copied fields from actual artifacts; no new scientific inference",
            "scientific_authorization": False, "human_gold": False, "trusted_grounding": False,
            "retained_core_record_count": len(observations),
            "unique_native_observation_count": len({r['observation_id'] for r in observations}),
            "core_count_semantics": "Core artifacts include immutable reviewed revisions; unique Native observations are counted separately",
            "observations": observations,
            "coverage": coverage, "comparison": comparisons,
            "observation_applicability":applicability, "formal_dispatch":formal_dispatch,
            "extraction_assets":extraction_assets, "context_assets":context_assets, "joint_extraction_v2":joint_extraction,
            'machine_admission':machine_admission,'machine_decisions':machine_decisions,'machine_publication':machine_publication,'experimental_fact_publication':experimental_fact_publication,
            "limitations": ["Retained records are not qualified findings or full-publication recall",
                            "Absent fields and unresolved eligibility remain unresolved",
                            "Offline provider fixtures are not real scientific validation"]}


def render_evidence(inventory):
    lines = ["\n## Evidence inventory\n",
             "Retained Core artifacts (including revisions): " + str(inventory["retained_core_record_count"]),
             "Unique Native observations: " + str(inventory['unique_native_observation_count']),
             "Copied source-bound records; admission and publication are reported separately below.\n"]
    for row in inventory["observations"]:
        lines.extend(["### " + row["observation_id"],
            "Artifact: " + row["artifact"]["path"], "SHA256: " + row["artifact"]["sha256"],
            "\n" + json.dumps({k: row[k] for k in ("experiment_as_recorded", "interventions_as_recorded",
                    "measurement_as_recorded", "result_as_recorded", "provenance_as_recorded")},
                    ensure_ascii=False, indent=2) + "\n"])
    if inventory["comparison"]:
        lines.extend(["## Comparison status\n", json.dumps(inventory["comparison"], ensure_ascii=False, indent=2)])
    for key in ("extraction_assets", "context_assets", "joint_extraction_v2",'machine_admission',
                'experimental_fact_publication','machine_decisions','machine_publication'):
        if inventory.get(key):
            lines.extend(["## " + key + "\n", json.dumps(inventory[key], ensure_ascii=False, indent=2)])
    return "\n".join(lines) + "\n"


def partial_work_inventory(case_root, work_directory, *, case_id):
    """Read interrupted exhaustive jobs without promoting their diagnostic claims.

    A missing aggregate/package is not evidence of zero observations. Partial
    manifests can describe retained records only after checking the queue source,
    stage chain and record pins. Admission/L4 need their own authority checks and
    therefore remain unknown here, even when a manifest self-reports success.
    """
    from pathlib import Path
    import sqlite3
    from .storage import digest, file_hash
    from .record_store import load_records
    from code_engine.orchestration import pilot_delivery

    case = Path(case_root).resolve(); work = Path(work_directory).resolve()
    if not work.is_relative_to(case / 'exhaustive'):
        raise ValueError('partial_progress_work_outside_case')
    result = {'schema_version':'research_partial_progress_v1', 'status':'NO_RETAINED_ARTIFACTS_OBSERVED',
              'work_directory':str(work), 'papers_with_validated_artifacts':0,
              'retained_experimental_records':0, 'artifacts':[], 'unverified_artifacts':[],
              'formal_admitted_records':None, 'L4_decisions':None,
              'scientific_authorization':False, 'paper_completion_inferred':False,
              'authority_status':'NOT_VERIFIED_BY_PROGRESS_INVENTORY'}
    db = sqlite3.connect((work/'queue.sqlite').as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('PRAGMA query_only=ON'); db.row_factory=sqlite3.Row
        columns={row[1] for row in db.execute('PRAGMA table_info(work)')}
        if not {'identity','payload','result'}.issubset(columns):
            return {**result,'status':'QUEUE_HAS_NO_ARTIFACT_BINDINGS'}
        rows=[dict(row) for row in db.execute("SELECT * FROM work WHERE kind='paper' ORDER BY identity")]
    finally:
        db.close()
    for row in rows:
        base=(work/'papers'/row['identity']).resolve(); manifest_path=base/'science'/case_id/'final_manifest.json'
        if not manifest_path.is_file() and not row['result']:
            continue
        try:
            source=json.loads(row['payload'])
            if not base.is_relative_to(work/'papers') or digest(source)!=row['identity']:
                raise ValueError('partial_progress_queue_identity_drift')
            if row['result']:
                pin=json.loads(row['result'])['package']; package_path=Path(pin['path']).resolve()
                if not package_path.is_relative_to(base) or file_hash(package_path)!=pin['sha256']:
                    raise ValueError('partial_progress_package_pin_drift')
                package=json.loads(package_path.read_text()); pilot_delivery.validate_case_package(package)
                manifest=package['run_manifest']; artifact_path=package_path
            else:
                if not manifest_path.resolve().is_relative_to(base):
                    raise ValueError('partial_progress_manifest_outside_job')
                manifest=json.loads(manifest_path.read_text()); artifact_path=manifest_path
            if manifest['case_id']!=case_id:
                raise ValueError('partial_progress_case_drift')
            expected=[{'identity':source['identity'],'source_sha256':source['binding']['source_sha256']}]
            if manifest['sources']!=expected or source['identity']!=source['binding']['verified_identity']:
                raise ValueError('partial_progress_source_binding_drift')
            if file_hash(source['article_path'])!=source['binding']['source_sha256']:
                raise ValueError('partial_progress_source_hash_drift')
            expected_stages=pilot_delivery.expected_case_stages(manifest.get('stage_contract_version'))
            previous=manifest['input_sha256']; names=[]
            for stage in manifest['stages']:
                if (stage['case_id']!=case_id or stage['status'] not in pilot_delivery.STAGE_STATES
                        or stage['previous_sha256']!=previous or not stage['reason']
                        or digest({k:v for k,v in stage.items() if k!='stage_sha256'})!=stage['stage_sha256']):
                    raise ValueError('partial_progress_stage_chain_drift')
                previous=stage['stage_sha256'];names.append(stage['stage'])
            if tuple(names)!=expected_stages or previous!=manifest['stage_chain_tip']:
                raise ValueError('partial_progress_stage_contract_drift')
            pin=manifest['retained_record_manifest']; record_path=Path(pin['path']).resolve()
            if not record_path.is_relative_to(base):
                raise ValueError('partial_progress_records_outside_job')
            records=load_records(pin)
            for record in records:
                if (record['source']['identity']!=source['identity'] or
                        record['source']['binding']['source_sha256']!=source['binding']['source_sha256']):
                    raise ValueError('partial_progress_record_source_drift')
            summary=manifest.get('machine_admission_summary',{})
            statuses={}
            for observation in summary.get('observations',[]):
                status=observation.get('status','UNKNOWN');statuses[status]=statuses.get(status,0)+1
            result['artifacts'].append({'paper_key':row['identity'], 'path':str(artifact_path),
                'sha256':file_hash(artifact_path), 'stage_contract_version':manifest['stage_contract_version'],
                'source_identity':source['identity'], 'source_sha256':source['binding']['source_sha256'],
                'record_manifest':pin, 'retained_experimental_records':len(records),
                'recorded_terminal_state':manifest.get('terminal_state'),
                'recorded_review_statuses_not_authority':statuses,
                'admission_reverified':False, 'runtime_compatibility':'NOT_REVALIDATED_DIAGNOSTIC_ONLY',
                'scientific_authorization':False})
            result['papers_with_validated_artifacts']+=1
            result['retained_experimental_records']+=len(records)
        except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as error:
            result['unverified_artifacts'].append({'paper_key':row['identity'],
                'error':type(error).__name__+':'+str(error)})
    if result['artifacts']:
        result['status']='PARTIAL_DIAGNOSTIC_ARTIFACTS'
    if result['unverified_artifacts']:
        result['status']='PARTIAL_WITH_UNVERIFIED_ARTIFACTS'
    return result
