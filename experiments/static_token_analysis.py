"""Static token analysis: ground-truth models serialized in every format.

Token counts use o200k_base (the GPT-4o tokenizer); cl100k_base is
reported alongside for comparison with older literature. Three panels
keep subsets honest:

  full-55:   formats that can express all 55 PMo models
  basic-45:  the simplified scope used in generation experiments
  block-18:  the block-structured subset the most compact prior
             formats (JSON branches / BPMN text / POWL) are limited to

Run:  uv run --group experiments python experiments/static_token_analysis.py
"""

import csv
import json
import statistics
import sys
from pathlib import Path

import tiktoken

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from bpcf.toon_bpmn import serialize_flat

DATA = Path("data/pmo_dataset")
GT = Path("data/bpcf_ground_truth")
RESULTS = Path("results")

PANELS = {
    "full-55": {
        "bpmn_xml": (DATA / "bpmn", ".bpmn"),
        "bpmn_process": (DATA / "bpmn_process", None),
        "simplified_xml": (DATA / "simplified_xml", None),
        "pme_json": (DATA / "pme", ".json"),
        "graphviz": (DATA / "graphviz", None),
        "mermaid": (DATA / "mermaid", None),
        "bpcf_full": (GT / "full", ".bpcf"),
        "toon_flat": ("__toon_full__", None),
    },
    "basic-45": {
        "bpmn_process_basic": (DATA / "variations/bpmn_process_basic", None),
        "simplified_xml_basic": (DATA / "variations/simplified_xml_basic", None),
        "pme_basic": (DATA / "variations/pme_basic", ".json"),
        "graphviz_basic": (DATA / "variations/graphviz_basic", None),
        "mermaid_basic": (DATA / "variations/mermaid_basic", None),
        "bpcf_core": (GT / "basic", ".bpcf"),
        "toon_flat_basic": ("__toon_basic__", None),
    },
    # json_branches/bpmn_text/powl can only express the block-structured
    # subset — compared there, on equal footing
    "block-18": {
        "json_branches": (DATA / "json_branches", ".json"),
        "bpmn_text": (DATA / "bpmn_text", ".xml"),
        "powl_code": (DATA / "powl_code", None),
        "bpcf_full": (GT / "full", ".bpcf"),
    },
}


def read_text(spec, stem: str) -> str | None:
    directory, suffix = spec
    if directory == "__toon_full__":
        path = DATA / "pme" / f"{stem}.json"
        return serialize_flat(json.loads(path.read_text()), f"Process {stem}") if path.exists() else None
    if directory == "__toon_basic__":
        path = DATA / "variations/pme_basic" / f"{stem}.json"
        return serialize_flat(json.loads(path.read_text()), f"Process {stem}") if path.exists() else None
    if suffix:
        path = directory / f"{stem}{suffix}"
        return path.read_text() if path.exists() else None
    matches = list(directory.glob(f"{stem}.*"))
    return matches[0].read_text() if matches else None


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    encodings = {"o200k": tiktoken.get_encoding("o200k_base"), "cl100k": tiktoken.get_encoding("cl100k_base")}
    stems = [f"{i:02d}" for i in range(1, 56)]
    rows = []
    for panel, formats in PANELS.items():
        # a model counts for a panel only if EVERY format in the panel has it
        for stem in stems:
            texts = {fmt: read_text(spec, stem) for fmt, spec in formats.items()}
            if any(t is None for t in texts.values()):
                continue
            for fmt, text in texts.items():
                rows.append({
                    "panel": panel, "model": stem, "format": fmt,
                    "tokens_o200k": len(encodings["o200k"].encode(text)),
                    "tokens_cl100k": len(encodings["cl100k"].encode(text)),
                    "chars": len(text),
                })

    out = RESULTS / "static_tokens.csv"
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    for panel in PANELS:
        panel_rows = [r for r in rows if r["panel"] == panel]
        n_models = len({r["model"] for r in panel_rows})
        print(f"\n=== {panel} (n={n_models}) — mean tokens (o200k_base) ===")
        baseline = None
        stats = []
        for fmt in PANELS[panel]:
            tokens = [r["tokens_o200k"] for r in panel_rows if r["format"] == fmt]
            mean = statistics.mean(tokens)
            stats.append((fmt, mean, statistics.median(tokens)))
            if baseline is None:
                baseline = mean if fmt == "bpmn_xml" else None
        ref = next((m for f, m, _ in stats if f == "bpmn_xml"), None)
        for fmt, mean, median in sorted(stats, key=lambda s: s[1]):
            vs = f"  ({(mean / ref - 1) * +100:+.1f}% vs XML)" if ref else ""
            print(f"  {fmt:22} mean={mean:7.1f}  median={median:7.1f}{vs}")
    print(f"\nwritten: {out}")


if __name__ == "__main__":
    main()
