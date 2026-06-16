"""Score generated outputs against PMo ground truth.

Each format has an adapter: raw output text -> PME-style element dict.
BPCF uses the reference parser (strict + tolerant validity reported
separately). The element dict is scored with PME similarity against the
dataset's PME ground truth for the same model.

Usage:
  uv run --group experiments python experiments/run_evaluation.py [--arm basic]
"""

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from bpcf import BPCFParseError, extract_elements, parse
from bpcf.extractor import to_basic_profile
from bpcf.pme_similarity import score_pme
from bpcf.toon_bpmn import parse_flat
from bpcf.toon_nested import parse_nested

sys.path.insert(0, str(ROOT / "experiments"))
import baseline_adapters  # noqa: E402

GEN = ROOT / "results/generations"
PME_GT = ROOT / "data/pmo_dataset/pme"
PME_BASIC_GT = ROOT / "data/pmo_dataset/variations/pme_basic"


def adapt_bpcf(output: str) -> tuple[dict, dict]:
    """Returns (element_dict, validity flags). Tolerant parse for scoring."""
    flags = {"strict_valid": False, "repaired_valid": False}
    try:
        strict = parse(output)
        flags["strict_valid"] = strict.strict_ok
    except BPCFParseError:
        pass
    result = parse(output, tolerant=True)
    flags["repaired_valid"] = result.ok
    elements = extract_elements(result.document)
    return elements, flags


def adapt_pme_json(output: str) -> tuple[dict, dict]:
    return baseline_adapters.convert_pme_json(output), {"strict_valid": True, "repaired_valid": True}


def adapt_toon_flat(output: str) -> tuple[dict, dict]:
    pme, problems = parse_flat(output)
    return pme, {"strict_valid": not problems, "repaired_valid": True}


def adapt_toon_nested(output: str) -> tuple[dict, dict]:
    pme, problems, repairs = parse_nested(output)
    return pme, {"strict_valid": not problems and not repairs, "repaired_valid": not problems}


def make_baseline_adapter(fmt: str):
    def adapt(output: str) -> tuple[dict, dict]:
        pme = baseline_adapters.convert(fmt, output)
        return pme, {"strict_valid": True, "repaired_valid": True}
    return adapt


ADAPTERS = {
    "bpcf_core": adapt_bpcf,
    "bpcf_core_fs": adapt_bpcf,
    "bpcf_strict": adapt_bpcf,
    "bpcf_full": adapt_bpcf,
    "toon_flat": adapt_toon_flat,
    "toon_nested": adapt_toon_nested,
    "pme": adapt_pme_json,
    "json_branches": make_baseline_adapter("json_branches"),
    "bpmn_text": make_baseline_adapter("bpmn_text"),
    "mermaid": make_baseline_adapter("mermaid"),
    "bpmn_xml": make_baseline_adapter("bpmn_xml"),
}


def main() -> None:
    import tiktoken

    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=("basic", "full"), default="basic")
    parser.add_argument("--subdir", default=None, help="generations subdir (default: same as --arm)")
    args = parser.parse_args()
    profile = args.arm
    subdir = args.subdir or args.arm
    gt_dir = PME_BASIC_GT if profile == "basic" else PME_GT
    enc = tiktoken.get_encoding("o200k_base")

    rows = []
    skipped_formats = set()
    for path in sorted((GEN / subdir).rglob("*_r*.json")):
        if path.name.endswith(".error.json"):
            continue
        record = json.loads(path.read_text())
        fmt = record["format"]
        adapter = ADAPTERS.get(fmt)
        if adapter is None:
            skipped_formats.add(fmt)
            continue
        gt_path = gt_dir / f"{record['stem']}.json"
        if not gt_path.exists():
            continue
        reference = json.loads(gt_path.read_text())
        try:
            elements, flags = adapter(record["output"] or "")
            generated = to_basic_profile(elements) if profile == "basic" else elements
            scores = score_pme(reference, generated, profile=profile)
            ok = True
        except Exception as err:  # noqa: BLE001
            flags = {"strict_valid": False, "repaired_valid": False}
            scores = {"overall": 0.0}
            ok = False
            print(f"score-fail {fmt}/{record['stem']} r{record['run']}: {type(err).__name__}: {err}")
        rows.append({
            "arm": args.arm, "model": record["model"], "format": fmt,
            "stem": record["stem"], "run": record["run"],
            "overall": round(scores["overall"], 4),
            "tasks": round(scores.get("tasks_overall", 0), 4),
            "gateways": round(scores.get("gateways_overall", 0), 4),
            "flows": round(scores.get("sequence_flows", 0), 4),
            "strict_valid": int(flags["strict_valid"]),
            "repaired_valid": int(flags["repaired_valid"]),
            "scored": int(ok),
            "output_tokens": record.get("output_tokens"),
            "reasoning_tokens": record.get("reasoning_tokens") or 0,
            "visible_tokens": len(enc.encode(record.get("output") or "")),
            "input_tokens": record.get("input_tokens"),
            "latency_s": record.get("latency_s"),
        })

    if not rows:
        print("no scored outputs found")
        return
    out = ROOT / "results" / f"scores_{subdir}.csv"
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    # summary per (model, format)
    from statistics import mean
    print(f"\n=== {args.arm} — mean PME overall / validity / mean output tokens ===")
    keys = sorted({(r["model"], r["format"]) for r in rows})
    for model, fmt in keys:
        sub = [r for r in rows if r["model"] == model and r["format"] == fmt]
        print(f"  {model:16} {fmt:13} n={len(sub):3}  PME={mean(r['overall'] for r in sub):.3f}  "
              f"strict={mean(r['strict_valid'] for r in sub):.0%}  "
              f"scored={mean(r['scored'] for r in sub):.0%}  "
              f"vis_tok={mean(r['visible_tokens'] for r in sub):.0f}  "
              f"lat={mean(r['latency_s'] for r in sub):.1f}s")
    if skipped_formats:
        print(f"\nskipped (no adapter yet): {sorted(skipped_formats)}")
    print(f"written: {out}")


if __name__ == "__main__":
    main()
