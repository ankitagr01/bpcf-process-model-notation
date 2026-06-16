"""Post-freeze held-out run on PET descriptions outside PMo.

Reference-free: generation uses the FROZEN prompts and parser (no changes
after the main study). We report strict-parse validity and visible token
counts, which need no ground truth, directly answering whether BPCF's
validity and compactness hold on unseen, differently-sourced text.

Run: uv run --group experiments python experiments/run_heldout.py
     uv run --group experiments python experiments/run_heldout.py --score
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments"))

import run_generation as rg  # reuse frozen prompts, registry, generate_one
import tiktoken
from bpcf import parse

DESCR = ROOT / "data/heldout_pet"
OUT = ROOT / "results/generations/heldout"
FORMATS = ["bpcf_strict", "bpcf_core", "json_branches", "pme"]
MODELS = ["gpt-4o", "gemini-2.5-pro"]


async def generate() -> None:
    rg.load_env()
    registry = rg.model_registry()
    sem = asyncio.Semaphore(rg.CONCURRENCY)
    stems = sorted(p.stem for p in DESCR.glob("*.txt"))
    tasks = []
    for model in MODELS:
        if model not in registry:
            print(f"skip {model}: not configured")
            continue
        for fmt in FORMATS:
            system = rg.build_system_prompt(fmt, "basic")  # frozen basic-arm prompt
            for stem in stems:
                desc = (DESCR / f"{stem}.txt").read_text()
                out_path = OUT / model / fmt / f"{stem}_r1.json"
                if out_path.exists():
                    continue
                meta = {"arm": "heldout", "model": model, "format": fmt, "stem": stem, "run": 1}
                tasks.append(rg.generate_one(sem, registry[model], system, desc, out_path, meta))
    print(f"{len(tasks)} held-out calls")
    await asyncio.gather(*tasks)


def score() -> None:
    enc = tiktoken.get_encoding("o200k_base")
    from statistics import mean
    rows = []
    for path in sorted(OUT.rglob("*_r*.json")):
        if path.name.endswith(".error.json"):
            continue
        rec = json.loads(path.read_text())
        out = rec["output"] or ""
        strict = 0
        if rec["format"].startswith("bpcf"):
            try:
                strict = int(parse(out).strict_ok)
            except Exception:
                strict = 0
        rows.append({"model": rec["model"], "format": rec["format"],
                     "strict": strict, "tokens": len(enc.encode(out)),
                     "is_bpcf": rec["format"].startswith("bpcf")})
    print(f"\n=== held-out PET (n={len({r['model']+r['format'] for r in rows})//len(MODELS) if rows else 0} descr/cell), reference-free ===")
    print(f"{'model':16}{'format':14}{'n':>4}{'strict-valid':>14}{'tokens':>9}")
    keys = sorted({(r["model"], r["format"]) for r in rows})
    for model, fmt in keys:
        sub = [r for r in rows if r["model"] == model and r["format"] == fmt]
        sv = f"{mean(r['strict'] for r in sub):.0%}" if sub[0]["is_bpcf"] else "n/a"
        print(f"{model:16}{fmt:14}{len(sub):>4}{sv:>14}{mean(r['tokens'] for r in sub):>9.0f}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", action="store_true")
    args = ap.parse_args()
    if args.score:
        score()
    else:
        asyncio.run(generate())


if __name__ == "__main__":
    main()
