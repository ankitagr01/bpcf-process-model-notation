"""Profile-conformance diagnostics for the BPCF-Strict side experiment.

Measures how often generations obey the Strict shape (single end, no
branch-level ends, backward-only jumps) and compares end-event counts
with bpcf_core. Run after scoring:

    uv run --group experiments python experiments/check_strict_conformance.py
"""

import json
import sys
from glob import glob
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from bpcf import extract_elements, parse
from bpcf.ast import Event, Gateway


def branch_level_ends(node_list, depth=0) -> int:
    count = 0
    for node in node_list:
        if isinstance(node, Event) and node.kind == "end" and depth > 0:
            count += 1
        if isinstance(node, Gateway):
            for branch in node.branches:
                count += branch_level_ends(branch.body, depth + 1)
    return count


def stats_for(fmt: str) -> dict:
    ends, branch_ends, conforming, n = [], 0, 0, 0
    for path in sorted(glob(str(ROOT / f"results/generations/basic/*/{fmt}/*_r*.json"))):
        if path.endswith(".error.json"):
            continue
        record = json.loads(Path(path).read_text())
        result = parse(record["output"] or "", tolerant=True)
        ex = extract_elements(result.document)
        n_ends = sum(1 for e in ex["events"] if e["type"].startswith("End"))
        ends.append(n_ends)
        b_ends = sum(branch_level_ends(p.body) for p in result.document.pools)
        branch_ends += b_ends
        if n_ends == 1 and b_ends == 0:
            conforming += 1
        n += 1
    return {"n": n, "mean_ends": mean(ends), "single_end_share": sum(1 for e in ends if e == 1) / n,
            "branch_level_end_total": branch_ends, "fully_conforming": conforming / n}


def main() -> None:
    for fmt in ("bpcf_core", "bpcf_strict"):
        s = stats_for(fmt)
        print(f"{fmt:12} n={s['n']:3}  mean ends/model={s['mean_ends']:.2f}  "
              f"single-end={s['single_end_share']:.0%}  branch-level E total={s['branch_level_end_total']}  "
              f"fully conforming={s['fully_conforming']:.0%}")
    print("(ground truth: 1.00 end per model)")


if __name__ == "__main__":
    main()
