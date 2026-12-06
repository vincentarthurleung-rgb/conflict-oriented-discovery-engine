"""Real boundary checks for the ChemIR adapter; no live provider calls."""
from copy import deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from code_engine.molecular_editing.chemistry import check_structures, mapped_graph_difference
from code_engine.molecular_editing.extract import apply_local_fields, entry_facts, figure_label_facts, table_facts
from code_engine.molecular_editing.model import ModelRunner
from code_engine.molecular_editing.pipeline import build_plan, guard_model_record, reset_authority
from code_engine.molecular_editing.sources import digest, evidence_window, locator_pages


def base_record():
    c = {"kind": "observed", "availability": "post_experiment", "evidence_ids": ["old"]}
    pre = {**c, "availability": "pre_experiment"}
    def species(sid):
        return {"species_id": sid, "name": sid, "structure_status": "unresolved", "smiles": None,
                "mapped_smiles": None, "claim": c}
    return {"schema_version": "3.0.0", "record_type": "reaction_instance", "reaction_id": "r1", "origin": "literature",
        "curation_status": "reviewed", "relationships": {"method_ids": [], "route_id": None, "replicate_of": None, "substrate_group_id": None},
        "species": [species("s"), species("p")],
        "inputs": [{"input_id": "i", "species_id": "s", "roles": ["substrate"], "amounts": [], "claim": pre}],
        "operations": [{"operation_id": "op", "sequence": 1, "kind": "hold", "input_ids": [], "parameters": [
            {"name": "duration", "quantity": {"status": "known", "value": 48, "unit": "h", "relation": "eq", "claim": pre}}], "claim": pre}],
        "outcome": {"experiment_status": "performed", "target_status": "unknown", "target_species_ids": ["p"],
            "observed": [], "findings": [], "measurements": [], "claim": c},
        "mapping": {"status": "unavailable", "reaction_smiles": None, "input_species_ids": [], "product_species_ids": [],
            "missing_reason": "not available", "claim": {"kind": "unknown", "availability": "unknown", "evidence_ids": []}},
        "net_edits": [], "mechanism": {"status": "unannotated", "pathways": []},
        "evidence": [{"evidence_id": "old", "source_type": "publication", "source": "paper.pdf", "locator": "PDF p.1",
            "evidence_type": "other", "verification": "checked_against_source"}], "assets": [],
        "extensions": {"extraction": {"experiment_class": "editing", "task_masks": {"yield": True}, "conflicts": [], "unresolved_fields": []}}}


def window(text):
    return {"source": "Molecular_Editing/papers/test/supporting_information.pdf", "source_sha256": "a"*64,
        "page": 2, "char_start": 0, "char_end": len(text), "text": text, "linkage_status": "exact_whitespace_normalized_quote"}


def test_locator_does_not_confuse_figure_and_page():
    assert locator_pages("PDF p.[6, 7]; product 3a") == [6, 7]
    assert locator_pages("PDF pp.2,4; Figs.1b,4") == [2, 4]
    assert locator_pages("supporting_information.pdf p.11") == [11]
    assert locator_pages("SI PDF page 59, printed S58") == [59]
    assert locator_pages("Figure 19, entry 3a") == []
    with pytest.raises(ValueError):
        locator_pages("PDF pp.1-1000")


def test_exact_quote_keeps_layout_offsets_and_hash():
    text = "header\n3a   afforded\n63%.\nfooter"
    parsed = {"pages": [{"text": text, "page": 1, "width": 100, "height": 200,
        "text_sha256": digest(text), "coordinate_system": "PDF_points_top_left"}]}
    w = evidence_window({"path": "paper.pdf", "sha256": "a"*64}, parsed, 1, quote="3a afforded 63%.")
    assert w["linkage_status"] == "exact_whitespace_normalized_quote"
    assert text[w["char_start"]:w["char_end"]] == w["text"]
    assert w["anchors"]


def test_bounded_entry_does_not_take_neighbor_or_nmr_percent():
    text = "(3a): According to general procedure, afforded 3a (36.3 mg, 63%). Reaction time: 24 h.\n1H NMR 99%\n(3b): afforded 3b (20 mg, 45%)."
    f = entry_facts(text, "3a")
    assert f["yield"]["value"] == 63
    assert f["duration"]["value"] == 24
    assert "3b" not in f["procedure_text"]
    assert entry_facts(text, "3z") is None


def test_zero_unknown_and_upper_bound_are_distinct():
    assert table_facts("  2   No DIPEA                  0\n", 2)["yield"] == {"value": 0, "unit": "%", "relation": "eq"}
    assert table_facts("  2   No DIPEA                  NR\n", 2) is None
    assert figure_label_facts("1u, <5%", "1u")["yield"]["relation"] == "lt"
    assert figure_label_facts("du, <5%", "1u") is None  # Never fuzzy-correct the identity.


def test_conflict_retains_both_values_and_original_record():
    base = base_record()
    r, facts, windows, unresolved = apply_local_fields(base, {}, [({"extract": "entry", "compound_label": "3a"},
        window("(3a): According to general procedure, afforded 3a (36.3 mg, 63%). Reaction time: 24 h.\n1H NMR"))], {})
    assert r["operations"][0]["parameters"][0]["quantity"]["value"] == 48
    reports = r["extensions"]["extraction"]["conflicts"][0]["reports"]
    assert [x["value"]["value"] for x in reports] == [48, 24]
    assert base["extensions"]["extraction"]["conflicts"] == []


def test_method_needs_explicit_entry_reference():
    b = base_record()
    m = {"m": {"label": "general", "window": window("After the reaction was complete, extracted with DCM to afford the desired product 3 or 4.")}}
    for text, count in [("(3a): afforded 3a (63%).", 1), ("(3a): According to general procedure, afforded 3a (63%).", 2)]:
        r, *_ = apply_local_fields(b, {"method_key": "m"}, [({"extract": "entry", "compound_label": "3a"}, window(text))], m)
        assert len(r["operations"]) == count


def test_condition_conflict_prevents_silent_method_merge():
    b = base_record()
    m = {"m": {"label": "general", "window": window("After the reaction was complete, extracted with DCM to afford the desired product 3 or 4.")}}
    r, facts, *_ = apply_local_fields(b, {"method_key": "m"}, [({"extract": "entry", "compound_label": "3a"},
        window("(3a): According to general procedure, afforded 3a (63%). Reaction time: 24 h."))], m)
    assert len(r["operations"]) == 1
    assert facts[0]["workup_binding_status"] == "pending_article_SI_condition_conflict_review"


def test_visual_transcription_is_bound_to_exact_crop_and_not_human():
    from code_engine.molecular_editing.sources import bind_visual_transcription
    w = {**window("du, <5%"), "image_sha256": "image_hash"}
    obs = {"image_sha256": "image_hash", "text": "1u, <5%", "observer_kind": "assistant_visual_inspection"}
    result = bind_visual_transcription(w, obs)
    assert result["raw_ocr_text"] == "du, <5%"
    assert "pending_human_review" in result["linkage_status"]
    with pytest.raises(ValueError, match="image hash mismatch"):
        bind_visual_transcription(w, {**obs, "image_sha256": "different"})


def test_new_export_cannot_keep_old_approval():
    b = base_record()
    r = reset_authority(deepcopy(b), b)
    assert r["curation_status"] == "draft"
    assert not any(r["extensions"]["extraction"]["task_masks"].values())
    assert b["curation_status"] == "reviewed"


def test_graph_difference_does_not_establish_mechanism():
    d = mapped_graph_difference("[CH3:1][NH:2][CH3:3]>>[CH3:1][CH3:3]")
    assert d["removed_atom_maps"] == [2]
    assert d["formed_bonds"] == [{"atom_maps": [1, 3], "order": "single"}]
    assert d["status"] == "computed_candidate_pending_review"
    with pytest.raises(ValueError):
        mapped_graph_difference("CC>>CC")
    with pytest.raises(ValueError):
        mapped_graph_difference("[CH3:1]>>[NH2:1]")


def test_parseable_is_not_chemical_approval():
    b = base_record();b["species"][0].update(smiles="CC", structure_status="known")
    report = check_structures(b)
    assert report["structure_reports"][0]["status"] == "parseable_not_chemically_verified"
    assert report["chemical_correctness_verified"] is False


class FakeClient:
    def __init__(self, fail=False):
        self.calls = 0; self.fail = fail
    def extract_json_result(self, *args, **kw):
        self.calls += 1
        if self.fail:
            raise TimeoutError("unknown dispatch status")
        kw["raw_response_sink"](b'{"record":{}}')
        return SimpleNamespace(payload={"record": {}}, usage={"total_tokens": 12}, finish_reason="stop")


def test_exact_cache_and_persistent_model_limit(tmp_path):
    runner = ModelRunner(tmp_path, {"max_calls": 1, "model": "test-model"})
    client = FakeClient()
    task = {"paper_key": "p", "item_key": "e", "source_dependencies": ["sha1"]}
    runner.extract(task, {}, client=client)
    runner.extract(task, {}, client=client)
    assert client.calls == 1
    assert runner.stats()["reported_usage"]["total_tokens"] == 12
    resumed = ModelRunner(tmp_path, {"max_calls": 1, "model": "test-model"})
    with pytest.raises(ValueError, match="persistent_model_call_limit"):
        resumed.extract({**task, "source_dependencies": ["sha2"]}, {}, client=client)


def test_uncertain_dispatch_is_not_retried(tmp_path):
    runner = ModelRunner(tmp_path, {"max_calls": 5, "model": "test-model"})
    client = FakeClient(fail=True)
    task = {"paper_key": "p", "item_key": "e"}
    with pytest.raises(TimeoutError):
        runner.extract(task, {}, client=client)
    with pytest.raises(Exception, match="unreconciled_prior_dispatch"):
        ModelRunner(tmp_path, {"max_calls": 5, "model": "test-model"}).extract(task, {}, client=client)
    assert client.calls == 1


def test_model_cannot_invent_evidence_or_confirm_smiles():
    b = base_record();b["reaction_id"] = "new"
    b["species"][0].update(smiles="CC", structure_status="known")
    # All observed claims in this fixture reference an invented ID, and must fail.
    with pytest.raises(ValueError, match="invented evidence"):
        guard_model_record(b, None, {"new_reaction_id": "new"}, [({}, window("source"))])


def test_upstream_sample_schema_and_existing_reference_defect_are_classified():
    path = os.getenv("CHEMIR_UPSTREAM_DIR")
    sample = os.getenv("CHEMIR_FULL_SAMPLE")
    if not path or not sample:
        pytest.skip("set CHEMIR_UPSTREAM_DIR and CHEMIR_FULL_SAMPLE for supplied original records")
    from code_engine.molecular_editing.upstream import ChemIR
    upstream = ChemIR(path)
    lines = Path(sample).read_text().splitlines()
    assert len(lines) == 40
    errors = {r["reaction_id"]: upstream.validate(r) for r in map(json.loads, lines)}
    # Report supplied-record defects separately; never alter originals to force PASS.
    invalid = {rid: value for rid, value in errors.items() if value}
    assert invalid == {"NAT2023-CN-nitro-scope-2": ["unknown evidence paper_fig3d_1"]}


def test_safe_snapshot_integration_preserves_source_and_versions(tmp_path):
    directory = os.getenv("CHEMIR_UPSTREAM_DIR")
    if not directory:
        pytest.skip("supplied upstream database tools required")
    from code_engine.corpus.io import atomic_write_jsonl
    from code_engine.corpus.paper_artifact_cache import artifact_content_hash
    from code_engine.molecular_editing.pipeline import integrate_snapshot
    from code_engine.molecular_editing.upstream import ChemIR, readonly
    u = ChemIR(directory)
    source = tmp_path / "original.sqlite3"
    con = u.manage.connect(source, tmp_path)
    b = base_record()
    b["extensions"]["extraction"]["task_masks"] = {}
    paper = "Molecular_Editing/papers/test"
    with con:
        u.manage.save_record(con, paper, b, paper + "/reaction_records/all_records.jsonl", "fixture")
    con.close()
    before = artifact_content_hash(source)
    exported = reset_authority(deepcopy(b), b)
    exported["operations"][0]["parameters"][0]["quantity"]["value"] = 24
    assert u.validate(exported) == []
    out = tmp_path / "out"
    atomic_write_jsonl(out / "chemir_candidates.jsonl", [exported])
    patch = {"paper_key": paper, "reaction_id": "r1", "base_record_hash": u.manage.record_hash(b),
        "proposed_hash": u.manage.record_hash(exported), "new_reaction": False}
    atomic_write_jsonl(out / "patch_manifest.jsonl", [patch])
    cfg = {"input_db": str(source), "upstream_database": directory, "output_dir": str(out)}
    target = tmp_path / "integrated.sqlite3"
    report = integrate_snapshot(cfg, target=target)
    assert report["changed"] == 1
    assert artifact_content_hash(source) == before
    with readonly(target) as con:
        r = json.loads(u.manage.get_record(con, "r1")["record_json"])
        assert r["curation_status"] == "draft"
        assert con.execute("select count(*) from reaction_versions").fetchone()[0] == 2
    with readonly(source) as con:
        assert json.loads(u.manage.get_record(con, "r1")["record_json"])["curation_status"] == "reviewed"
    with pytest.raises(ValueError, match="new, separate"):
        integrate_snapshot(cfg, target=target)
    patch["base_record_hash"] = "wrong"
    atomic_write_jsonl(out / "patch_manifest.jsonl", [patch])
    with pytest.raises(ValueError, match="source changed"):
        integrate_snapshot(cfg, target=tmp_path / "stale.sqlite3")
    assert not (tmp_path / "stale.sqlite3").exists()


def test_new_record_uses_original_staging_import(tmp_path):
    directory = os.getenv("CHEMIR_UPSTREAM_DIR")
    if not directory:
        pytest.skip("supplied upstream database tools required")
    from code_engine.corpus.io import atomic_write_jsonl
    from code_engine.molecular_editing.pipeline import integrate_snapshot
    from code_engine.molecular_editing.upstream import ChemIR, readonly
    u = ChemIR(directory)
    source = tmp_path / "source.sqlite3"
    con = u.manage.connect(source, tmp_path);con.close()
    r = reset_authority(base_record(), None)
    out = tmp_path / "out"
    atomic_write_jsonl(out / "chemir_candidates.jsonl", [r])
    atomic_write_jsonl(out / "patch_manifest.jsonl", [{"paper_key": "Molecular_Editing/papers/new", "reaction_id": r["reaction_id"],
        "base_record_hash": None, "proposed_hash": u.manage.record_hash(r), "new_reaction": True}])
    cfg = {"input_db": str(source), "upstream_database": directory, "output_dir": str(out)}
    target = tmp_path / "target.sqlite3"
    assert integrate_snapshot(cfg, target=target)["changed"] == 1
    with readonly(target) as con:
        assert json.loads(u.manage.get_record(con, "r1")["record_json"])["curation_status"] == "draft"
    with readonly(source) as con:
        assert con.execute("select count(*) from reactions").fetchone()[0] == 0
