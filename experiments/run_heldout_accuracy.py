"""Approximate held-out ACCURACY on PET (descriptions outside PMo).

PET ships human annotations (activities, actors, flow relations) made by
other researchers, not by us. We convert the gold annotations into an
approximate reference of TASKS (activity + its Uses-linked data object)
and FLOWS (gold 'flow' relations between activities), then score each
format's frozen-config generations against it with the same PME
machinery, restricted to tasks and sequence flows.

This is approximate (PET has no gateways/events/conditions in PME form,
so only tasks and flows are scored) and independent (references are not
ours). Run:
  uv run --group experiments python experiments/run_heldout_accuracy.py
"""

import json
import re
import sys
from pathlib import Path
from statistics import mean

from huggingface_hub import hf_hub_download
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments"))

from bpcf import extract_elements, parse
from bpcf.pme_similarity import mpnet_similarity, similarity_sfa
import baseline_adapters as ba

GEN = ROOT / "results/generations/heldout"
MANIFEST = json.loads((ROOT / "data/heldout_pet/manifest.json").read_text())
STEM_TO_DOC = {m["id"]: m["pet_doc"] for m in MANIFEST}


def build_pet_reference(row) -> dict:
    """PET gold annotations -> {tasks:[names], flows:[(src,tgt)]} (approximate)."""
    tokens = list(row["tokens"])
    tags = list(row["ner_tags"])
    sent = list(row["sentence-IDs"])
    widx = list(row["tokens-IDs"])
    # (sentence, word) -> global index
    pos = {(int(sent[i]), int(widx[i])): i for i in range(len(tokens))}

    # activity spans: B-Activity (+ I-Activity); head = B token global index
    activities = {}  # head_global -> name tokens
    i = 0
    while i < len(tokens):
        if tags[i] == "B-Activity":
            name = [tokens[i]]
            j = i + 1
            while j < len(tokens) and tags[j] == "I-Activity":
                name.append(tokens[j]); j += 1
            activities[i] = name
            i = j
        else:
            i += 1

    def data_span(head_global):
        name = [tokens[head_global]]
        j = head_global + 1
        while j < len(tokens) and tags[j] == "I-Activity Data":
            name.append(tokens[j]); j += 1
        return name

    rel = row["relations"]
    n = len(rel["relation-type"])
    # attach Uses-linked activity-data object to each activity head
    for k in range(n):
        if rel["relation-type"][k] == "uses":
            sh = pos.get((int(rel["source-head-sentence-ID"][k]), int(rel["source-head-word-ID"][k])))
            th = pos.get((int(rel["target-head-sentence-ID"][k]), int(rel["target-head-word-ID"][k])))
            if sh in activities and th is not None and tags[th] == "B-Activity Data":
                activities[sh] = activities[sh] + data_span(th)

    names = {h: re.sub(r"\s+", " ", " ".join(t)).strip() for h, t in activities.items()}
    tasks = sorted(set(names.values()))

    flows = []
    for k in range(n):
        if rel["relation-type"][k] != "flow":
            continue
        sh = pos.get((int(rel["source-head-sentence-ID"][k]), int(rel["source-head-word-ID"][k])))
        th = pos.get((int(rel["target-head-sentence-ID"][k]), int(rel["target-head-word-ID"][k])))
        if sh in names and th in names:  # activity -> activity flow only (approx)
            flows.append((names[sh], names[th]))
    return {"tasks": tasks, "flows": sorted(set(flows))}


def gen_to_task_flow(record: dict) -> tuple[list, list]:
    """Generated output -> (task names, flow (src,tgt) name pairs)."""
    fmt, out = record["format"], record["output"] or ""
    if fmt.startswith("bpcf"):
        ex = extract_elements(parse(out, tolerant=True).document)
    elif fmt == "pme":
        ex = ba.convert_pme_json(out)
    else:
        ex = ba.convert(fmt, out)
    names = {}
    for key in ("tasks", "events", "gateways"):
        for el in ex.get(key, []):
            names[el["id"]] = el.get("name", "") or el.get("type", "")
    tasks = [t.get("name", "") for t in ex.get("tasks", []) if t.get("name")]
    flows = []
    for f in ex.get("sequenceFlows", []):
        s, t = names.get(f["sourceRef"], ""), names.get(f["targetRef"], "")
        if s and t:
            flows.append((s, t))
    return tasks, flows


def main() -> None:
    p = hf_hub_download("patriziobellan/PET", "data/test-00000-of-00001-4cd746ae057084a3.parquet", repo_type="dataset")
    pet = pd.read_parquet(p).set_index("document name")
    refs = {stem: build_pet_reference(pet.loc[doc]) for stem, doc in STEM_TO_DOC.items()}

    # spot-check: print one reference for manual sanity
    s0 = sorted(refs)[0]
    print(f"[spot-check {s0} = {STEM_TO_DOC[s0]}] tasks={len(refs[s0]['tasks'])} flows={len(refs[s0]['flows'])}")
    print("  tasks:", refs[s0]["tasks"][:5])
    print("  flows:", refs[s0]["flows"][:4])

    import csv
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    rows = []
    for path in sorted(GEN.rglob("*_r1.json")):
        if path.name.endswith(".error.json"):
            continue
        rec = json.loads(path.read_text())
        stem = rec["stem"]
        if stem not in refs:
            continue
        ref = refs[stem]
        try:
            tasks, flows = gen_to_task_flow(rec)
        except Exception:  # noqa: BLE001
            continue
        t_sim, _ = similarity_sfa(ref["tasks"], tasks, mpnet_similarity)
        ref_fl = [f"{s} {t}" for s, t in ref["flows"]]
        gen_fl = [f"{s} {t}" for s, t in flows]
        f_sim, _ = similarity_sfa(ref_fl, gen_fl, mpnet_similarity)
        strict = ""
        if rec["format"].startswith("bpcf"):
            try:
                strict = int(parse(rec["output"] or "").strict_ok)
            except Exception:  # noqa: BLE001
                strict = 0
        rows.append({"model": rec["model"], "format": rec["format"],
                     "strict": strict, "tokens": len(enc.encode(rec["output"] or "")),
                     "task_sim": t_sim, "flow_sim": f_sim})

    # write per-cell summary CSV for the appendix table generator
    out = ROOT / "results/heldout_summary.csv"
    keys = sorted({(r["model"], r["format"]) for r in rows})
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["model", "format", "n", "strict_valid", "tokens", "task_sim", "flow_sim"])
        for model, fmt in keys:
            sub = [r for r in rows if r["model"] == model and r["format"] == fmt]
            sv = mean(r["strict"] for r in sub if r["strict"] != "") if any(r["strict"] != "" for r in sub) else ""
            w.writerow([model, fmt, len(sub), (round(sv, 3) if sv != "" else ""),
                        round(mean(r["tokens"] for r in sub), 1),
                        round(mean(r["task_sim"] for r in sub), 3),
                        round(mean(r["flow_sim"] for r in sub), 3)])
    print(f"\nwritten: {out}")
    print(f"{'model':16}{'format':14}{'valid':>7}{'tokens':>8}{'task':>7}{'flow':>7}")
    for model, fmt in keys:
        sub = [r for r in rows if r["model"] == model and r["format"] == fmt]
        sv = mean(r["strict"] for r in sub if r["strict"] != "") if any(r["strict"] != "" for r in sub) else None
        print(f"{model:16}{fmt:14}{(f'{sv:.0%}' if sv is not None else 'n/a'):>7}"
              f"{mean(r['tokens'] for r in sub):>8.0f}{mean(r['task_sim'] for r in sub):>7.3f}{mean(r['flow_sim'] for r in sub):>7.3f}")


if __name__ == "__main__":
    main()
