"""Round-trip validation: PME ground truth -> BPCF -> parse -> extract -> PME.

For every PMo model, the BPCF serialization must reproduce the original
element lists and flow triples exactly (multiset equality, no embedding
matching). This establishes (a) serializer correctness and (b) BPCF's
expressivity claim over the dataset.

Run from research/bpcf/:  uv run python experiments/roundtrip_validation.py
"""

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from bpcf import BPCFParseError, extract_elements, parse
from bpcf.extractor import to_basic_profile
from bpcf.pme_similarity import flow_strings, swimlane_strings
from bpcf.serializer import SerializationError, serialize

DATA = Path("data/pmo_dataset")


def multiset(items):
    return Counter(items)


def diff_counter(label, ref: Counter, gen: Counter) -> list[str]:
    problems = []
    for key, n in (ref - gen).items():
        problems.append(f"  missing {label}: {key!r} x{n}")
    for key, n in (gen - ref).items():
        problems.append(f"  extra   {label}: {key!r} x{n}")
    return problems


def compare(reference: dict, generated: dict, profile: str) -> list[str]:
    problems = []
    for sublist in ("tasks", "events", "gateways"):
        for attr in ("name", "type"):
            ref = multiset(e.get(attr, "") for e in reference.get(sublist, []))
            gen = multiset(e.get(attr, "") for e in generated.get(sublist, []))
            problems += diff_counter(f"{sublist}.{attr}", ref, gen)
    include_pools = profile == "full"
    ref_flows = multiset(flow_strings(reference, "sequenceFlows", include_pools))
    gen_flows = multiset(flow_strings(generated, "sequenceFlows", include_pools))
    problems += diff_counter("flow", ref_flows, gen_flows)
    if include_pools:
        ref_m = multiset(flow_strings(reference, "messageFlows", True))
        gen_m = multiset(flow_strings(generated, "messageFlows", True))
        problems += diff_counter("msgflow", ref_m, gen_m)
        ref_names, ref_refs = swimlane_strings(reference)
        gen_names, gen_refs = swimlane_strings(generated)
        problems += diff_counter("swimlane", multiset(ref_names), multiset(gen_names))
        problems += diff_counter("swimlane-ref", multiset(ref_refs), multiset(gen_refs))
    return problems


def run(directory: Path, profile: str, out_dir: Path | None) -> tuple[int, int]:
    ok = total = 0
    for path in sorted(directory.glob("*.json")):
        total += 1
        reference = json.loads(path.read_text())
        try:
            text = serialize(reference, process_name=f"Process{path.stem}")
        except SerializationError as err:
            print(f"[{profile} {path.stem}] SERIALIZE FAIL: {err}")
            continue
        try:
            result = parse(text)
        except BPCFParseError as err:
            print(f"[{profile} {path.stem}] PARSE FAIL: {err}")
            continue
        if not result.strict_ok:
            print(f"[{profile} {path.stem}] PARSE FAIL: {result.errors[:2]}{result.repairs[:2]}")
            continue
        generated = extract_elements(result.document)
        if profile == "basic":
            generated = to_basic_profile(generated)
        if generated["errors"]:
            print(f"[{profile} {path.stem}] EXTRACT FAIL: {generated['errors'][:2]}")
            continue
        problems = compare(reference, generated, profile)
        if problems:
            print(f"[{profile} {path.stem}] MISMATCH ({len(problems)}):")
            for p in problems[:6]:
                print(p)
        else:
            ok += 1
            if out_dir:
                (out_dir / f"{path.stem}.bpcf").write_text(text)
    return ok, total


def main() -> None:
    full_out = Path("data/bpcf_ground_truth/full")
    basic_out = Path("data/bpcf_ground_truth/basic")
    full_out.mkdir(parents=True, exist_ok=True)
    basic_out.mkdir(parents=True, exist_ok=True)

    ok_b, total_b = run(DATA / "variations/pme_basic", "basic", basic_out)
    ok_f, total_f = run(DATA / "pme", "full", full_out)
    print(f"\nbasic (BPCF-Core scope): {ok_b}/{total_b} round-trip exact")
    print(f"full  (BPCF-Full scope): {ok_f}/{total_f} round-trip exact")


if __name__ == "__main__":
    main()
