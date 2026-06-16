"""Gate-2 analysis: aggregate scores, significance tests, Pareto figure.

Reads results/scores_<arm>.csv (from run_evaluation.py) and produces:
- results/summary_<arm>.csv — per (model, format): PME mean/CI, validity,
  visible/billed tokens, latency, $ cost per request
- results/wilcoxon_<arm>.csv — paired Wilcoxon: BPCF vs each baseline on
  per-description means (the 3 runs averaged first)
- results/pareto_<arm>.pdf — visible output tokens vs PME similarity

Usage: uv run --group experiments python experiments/analyze_results.py [--arm basic]
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

# $ per 1M tokens (input, output) — update before camera-ready
PRICES = {
    "gpt-4o": (2.50, 10.00),
    "gpt-5.1": (1.25, 10.00),
    "gemini-2.5-pro": (1.25, 10.00),
    "llama-3.3-70b": (0.20, 0.60),
}

BPCF_FORMATS = ("bpcf_core", "bpcf_strict", "bpcf_full")


def bootstrap_ci(values: np.ndarray, n: int = 10_000, seed: int = 42) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    means = rng.choice(values, size=(n, len(values)), replace=True).mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=("basic", "full"), default="basic")
    args = parser.parse_args()

    df = pd.read_csv(RESULTS / f"scores_{args.arm}.csv")
    df["cost_usd"] = df.apply(
        lambda r: (r["input_tokens"] * PRICES.get(r["model"], (0, 0))[0]
                   + r["output_tokens"] * PRICES.get(r["model"], (0, 0))[1]) / 1e6,
        axis=1,
    )

    # ---- summary table ----
    rows = []
    for (model, fmt), g in df.groupby(["model", "format"]):
        lo, hi = bootstrap_ci(g["overall"].to_numpy())
        rows.append({
            "model": model, "format": fmt, "n": len(g),
            "pme_mean": g["overall"].mean(), "pme_ci_lo": lo, "pme_ci_hi": hi,
            "tasks": g["tasks"].mean(), "gateways": g["gateways"].mean(),
            "flows": g["flows"].mean(),
            "strict_valid": g["strict_valid"].mean(),
            "repaired_valid": g["repaired_valid"].mean(),
            "scored": g["scored"].mean(),
            "visible_tokens": g["visible_tokens"].mean(),
            "billed_out_tokens": g["output_tokens"].mean(),
            "reasoning_tokens": g["reasoning_tokens"].mean(),
            "input_tokens": g["input_tokens"].mean(),
            "latency_s": g["latency_s"].mean(),
            "cost_usd": g["cost_usd"].mean(),
        })
    summary = pd.DataFrame(rows).sort_values(["model", "pme_mean"], ascending=[True, False])
    summary.to_csv(RESULTS / f"summary_{args.arm}.csv", index=False, float_format="%.4f")

    print(f"=== summary ({args.arm}) ===")
    with pd.option_context("display.width", 200):
        show = summary[["model", "format", "n", "pme_mean", "pme_ci_lo", "pme_ci_hi",
                        "strict_valid", "visible_tokens", "latency_s", "cost_usd"]]
        print(show.to_string(index=False, float_format=lambda v: f"{v:.3f}"))

    # ---- paired Wilcoxon: BPCF vs each baseline (per-description means) ----
    per_desc = df.groupby(["model", "format", "stem"])["overall"].mean().reset_index()
    tests = []
    for model in per_desc["model"].unique():
        sub = per_desc[per_desc["model"] == model]
        for bpcf in BPCF_FORMATS:
            ours = sub[sub["format"] == bpcf].set_index("stem")["overall"]
            if ours.empty:
                continue
            for fmt in sorted(sub["format"].unique()):
                if fmt in BPCF_FORMATS:
                    continue
                theirs = sub[sub["format"] == fmt].set_index("stem")["overall"]
                common = ours.index.intersection(theirs.index)
                if len(common) < 10:
                    continue
                diff = ours[common] - theirs[common]
                if np.allclose(diff, 0):
                    stat, p = np.nan, 1.0
                else:
                    stat, p = stats.wilcoxon(diff)
                tests.append({
                    "model": model, "ours": bpcf, "baseline": fmt, "n": len(common),
                    "mean_diff": diff.mean(), "p_value": p,
                    "significant_5pct": p < 0.05,
                })
    wilcoxon = pd.DataFrame(tests)
    if not wilcoxon.empty:
        wilcoxon.to_csv(RESULTS / f"wilcoxon_{args.arm}.csv", index=False, float_format="%.5f")
        print(f"\n=== paired Wilcoxon: BPCF vs baselines ({args.arm}) ===")
        print(wilcoxon.to_string(index=False, float_format=lambda v: f"{v:.4f}"))

    # ---- Pareto figure: visible tokens vs PME ----
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, df["model"].nunique(), figsize=(6 * df["model"].nunique(), 4.5), squeeze=False)
    for ax, (model, g) in zip(axes[0], summary.groupby("model")):
        for _, row in g.iterrows():
            ours = row["format"] in BPCF_FORMATS
            ax.scatter(row["visible_tokens"], row["pme_mean"],
                       s=90 if ours else 50, marker="*" if ours else "o",
                       color="#d62728" if ours else "#1f77b4", zorder=3 if ours else 2)
            ax.annotate(row["format"], (row["visible_tokens"], row["pme_mean"]),
                        textcoords="offset points", xytext=(6, 4), fontsize=8)
        ax.set_xscale("log")
        ax.set_xlabel("visible output tokens (mean, log scale)")
        ax.set_ylabel("PME similarity (mean)")
        ax.set_title(model)
        ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(RESULTS / f"pareto_{args.arm}.pdf")
    print(f"\nwritten: summary_{args.arm}.csv, wilcoxon_{args.arm}.csv, pareto_{args.arm}.pdf")


if __name__ == "__main__":
    main()
