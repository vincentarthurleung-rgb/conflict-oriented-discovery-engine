"""Poppler page/word coordinates, immutable source cache and bounded indexes."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import csv
import io
import json
import os
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from code_engine.corpus.io import atomic_write_json
from code_engine.corpus.paper_artifact_cache import artifact_content_hash
from code_engine.fulltext.evidence_anchors import generate_evidence_anchors, resolve_anchor

PARSER_VERSION = "poppler_layout_bbox_v1"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def normalize(text):
    return re.sub(r"\s+", " ", text).strip()


def poppler_version():
    p = subprocess.run(["pdftotext", "-v"], capture_output=True, text=True, check=True)
    return (p.stderr or p.stdout).splitlines()[0]


def parse_pdf(path, cache_root):
    """Cache both layout text (table rows) and word boxes (source navigation).

    Layout and bbox streams have separate offsets. Never pretend their offsets
    are interchangeable. Evidence offsets address layout text; boxes are page-level.
    """
    path = Path(path).resolve()
    dependencies = {"source_sha256": artifact_content_hash(path), "parser": PARSER_VERSION,
                    "poppler": poppler_version()}
    key = digest(dependencies)
    target = Path(cache_root) / "pdf" / (key + ".json")
    if target.exists():
        value = json.loads(target.read_text())
        if value["dependencies"] != dependencies or value["payload_sha256"] != digest(value["pages"]):
            raise ValueError("PDF cache integrity failure")
        return value, True
    layout = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"],
                            capture_output=True, check=True).stdout.decode("utf-8")
    bbox = subprocess.run(["pdftotext", "-bbox-layout", "-enc", "UTF-8", str(path), "-"],
                          capture_output=True, check=True).stdout
    root = ET.fromstring(bbox)
    page_nodes = [n for n in root.iter() if n.tag.rsplit("}", 1)[-1] == "page"]
    texts = layout.split("\f")
    pages = []
    for number, node in enumerate(page_nodes, 1):
        words = [{"text": "".join(w.itertext()), "bbox": [float(w.get(k)) for k in ("xMin", "yMin", "xMax", "yMax")]}
                 for w in node.iter() if w.tag.rsplit("}", 1)[-1] == "word"]
        text = texts[number - 1]
        pages.append({"page": number, "text": text, "text_sha256": digest(text), "words": words,
                      "width": float(node.get("width")), "height": float(node.get("height")),
                      "coordinate_system": "PDF_points_top_left", "text_status": "available" if len(text.strip()) > 20 else "ocr_required",
                      "ocr_performed": False})
    value = {"dependencies": dependencies, "pages": pages, "payload_sha256": digest(pages)}
    atomic_write_json(target, value)
    return value, False


def locator_pages(locator):
    # Restrict parsing to explicit PDF p./pp.; numbers in figure IDs are not pages.
    found = re.search(r"(?:PDF\s+|\.pdf\s+)(?:pages?|pp?)\.?\s*(\[[\d, –-]+\]|\d+(?:\s*[-–,]\s*\d+)*)", locator, re.I)
    if not found:
        return []
    raw = found.group(1).strip("[]")
    result = []
    for part in raw.split(","):
        ends = re.split("[-–]", part)
        a = int(ends[0].strip())
        b = int(ends[-1].strip())
        if b < a or b - a > 20:
            raise ValueError("unbounded locator range")
        result.extend(range(a, b + 1))
    return sorted(set(result))


def source_index(asset, parsed):
    """Candidate discovery is deliberately distinct from reaction extraction."""
    result = []
    patterns = {
        "method": r"general\s+(?:procedure|method)|通法",
        "optimization": r"optimization|screening|control experiment|Table\s+\d",
        "scope": r"scope|analytical data|characterization|afforded|obtained in",
        "limitation": r"unsuccessful|not tolerated|not detected|no reaction|<\s*5\s*%|failed|decomposition",
        "application": r"ibuprofen|estrone|natural product|drug|bioactiv|IC50|EC50",
    }
    for page in parsed["pages"]:
        text = page["text"]
        tags = [k for k, pattern in patterns.items() if re.search(pattern, text, re.I)]
        figures = sorted(set(re.findall(r"(?:Supplementary\s+)?(?:Fig(?:ure)?\.?|Table)\s*\d+[a-z]?", text, re.I)))
        labels = sorted(set(re.findall(r"(?<![\w.])(?:[1-9]\d{0,2}[a-z]{1,2})(?:['′])?(?!\w)", text)))
        if tags or figures or page["text_status"] == "ocr_required":
            result.append({"source": asset["path"], "source_sha256": asset["sha256"], "page": page["page"],
                           "tags": tags, "figures_tables": figures, "candidate_compound_labels": labels,
                           "status": "source_page_candidate_not_reaction_count", "text_status": page["text_status"]})
    return result


def evidence_window(asset, parsed, page_number, *, quote=None):
    if page_number < 1 or page_number > len(parsed["pages"]):
        raise ValueError("page outside source")
    page = parsed["pages"][page_number - 1]
    text = page["text"]
    start, end, match_status = 0, len(text), "page_only_entry_linkage_pending"
    if quote:
        # Exact whitespace-normalized matching; preserve original layout offsets.
        wanted = normalize(quote)
        chars, offsets = [], []
        previous_space = False
        for i, ch in enumerate(text):
            if ch.isspace():
                if not previous_space:
                    chars.append(" "); offsets.append(i)
                previous_space = True
            else:
                chars.append(ch); offsets.append(i); previous_space = False
        compact = "".join(chars)
        pos = compact.find(wanted)
        if pos >= 0 and compact.find(wanted, pos + 1) < 0:
            start, end = offsets[pos], offsets[pos + len(wanted) - 1] + 1
            match_status = "exact_whitespace_normalized_quote"
    block = f"pdf:{asset['sha256'][:16]}:p{page_number}"
    anchors = generate_evidence_anchors(block_id=block, source_document_id=asset["sha256"], block_text=text)
    chosen = [a for a in anchors if a.char_end > start and a.char_start < end]
    for anchor in chosen:
        resolve_anchor(anchor.anchor_id, anchors, expected_block_id=block, source_text=text,
                       expected_source_document_id=asset["sha256"])
    return {"source": asset["path"], "source_sha256": asset["sha256"], "page": page_number,
            "page_text_sha256": page["text_sha256"], "char_start": start, "char_end": end,
            "text": text[start:end], "linkage_status": match_status,
            "coordinate_system": page["coordinate_system"], "bbox": [0, 0, page["width"], page["height"]],
            "image_check_status": "not_human_verified", "anchors": [a.as_dict() for a in chosen]}


def ocr_window(asset, parsed, pdf_path, spec, config, cache_root):
    """Local OCR of an explicitly selected image crop; never identifies structures."""
    page = parsed["pages"][spec["page"] - 1]
    box = spec["ocr_bbox_fraction"]
    if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
        raise ValueError("OCR bbox must be normalized x0,y0,x1,y1")
    binary = Path(config["binary"]).resolve()
    tessdata = Path(config["tessdata"]).resolve()
    deps = {"source_sha256": asset["sha256"], "page": spec["page"], "box": box,
            "binary_sha256": artifact_content_hash(binary), "language_sha256": artifact_content_hash(tessdata / "eng.traineddata"),
            "task": "unverified_figure_label_ocr_v1", "scale_to": 3000, "psm": 6}
    key = digest(deps)
    root = Path(cache_root) / "ocr"
    root.mkdir(parents=True, exist_ok=True)
    target = root / (key + ".json")
    if target.exists():
        saved = json.loads(target.read_text())
        if saved["dependencies"] != deps or digest(saved["window"]) != saved["payload_sha256"]:
            raise ValueError("OCR cache integrity failure")
        return saved["window"]
    scale = 3000 / max(page["width"], page["height"])
    x, y, x1, y1 = [box[i] * (page["width"] if i % 2 == 0 else page["height"]) for i in range(4)]
    png_prefix = root / key
    subprocess.run(["pdftoppm", "-f", str(spec["page"]), "-singlefile", "-scale-to", "3000", "-png",
                    "-x", str(int(x * scale)), "-y", str(int(y * scale)),
                    "-W", str(int((x1-x) * scale)), "-H", str(int((y1-y) * scale)), str(pdf_path), str(png_prefix)],
                   capture_output=True, check=True)
    image_path = png_prefix.with_suffix(".png")
    env = dict(os.environ)
    if config.get("library_path"):
        env["LD_LIBRARY_PATH"] = config["library_path"]
    raw = subprocess.run([str(binary), str(image_path), "stdout", "--tessdata-dir", str(tessdata),
                          "-l", "eng", "--psm", "6", "tsv"], env=env, capture_output=True, check=True).stdout.decode()
    lines = defaultdict(list)
    words = []
    for row in csv.DictReader(io.StringIO(raw), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("text", "").strip() and float(row.get("conf", -1)) >= 0:
            line = (row["block_num"], row["par_num"], row["line_num"])
            lines[line].append(row["text"])
            words.append({"text": row["text"], "confidence": float(row["conf"]),
                "bbox_pixels_in_crop": [int(row[k]) for k in ("left", "top", "width", "height")]})
    text = "\n".join(" ".join(v) for v in lines.values())
    block = f"ocr:{asset['sha256'][:16]}:p{spec['page']}:{key[:8]}"
    anchors = generate_evidence_anchors(block_id=block, source_document_id=asset["sha256"], block_text=text)
    window = {"source": asset["path"], "source_sha256": asset["sha256"], "page": spec["page"],
        "page_text_sha256": page["text_sha256"], "char_start": 0, "char_end": len(text), "text": text,
        "offset_basis": "OCR_text_not_PDF_layout", "linkage_status": "unverified_OCR_image_crop",
        "coordinate_system": page["coordinate_system"], "bbox": [x, y, x1, y1],
        "image_path": str(image_path), "image_sha256": artifact_content_hash(image_path),
        "image_check_status": "not_human_verified", "ocr_words": words, "ocr_dependencies": deps,
        "anchors": [a.as_dict() for a in anchors]}
    atomic_write_json(target, {"dependencies": deps, "window": window, "payload_sha256": digest(window)})
    return window


def bind_visual_transcription(window, observation):
    """An explicit, image-bound assisted transcription is still unverified.

    Preserve the OCR verbatim. This input cannot grant human verification or
    supply molecular graphs. Used for a bounded label after visual inspection.
    """
    if observation["image_sha256"] != window["image_sha256"]:
        raise ValueError("visual transcription image hash mismatch")
    if observation.get("observer_kind") != "assistant_visual_inspection":
        raise ValueError("visual transcription must state its assisted origin")
    result = dict(window)
    result["raw_ocr_text"] = window["text"]
    result["text"] = observation["text"]
    result["char_start"], result["char_end"] = 0, len(result["text"])
    result["offset_basis"] = "assisted_visual_transcription_not_PDF_layout"
    result["linkage_status"] = "assistant_visual_transcription_pending_human_review"
    result["visual_transcription"] = observation
    block = "visual:" + digest(observation)[:20]
    result["anchors"] = [a.as_dict() for a in generate_evidence_anchors(
        block_id=block, source_document_id=result["source_sha256"], block_text=result["text"])]
    return result
