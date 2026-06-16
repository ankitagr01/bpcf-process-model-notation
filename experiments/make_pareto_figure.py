"""Paper figure: visible output tokens vs PME similarity (basic arm).

Numbered points + a legend box (avoids label overlap in the dense
cluster). Per-format means over the two frontier models; small grey
dots show the individual models. Writes paper/figures/pareto.pdf.

Run: uv run --group experiments python experiments/make_pareto_figure.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
# ACL prohibits Type 3 fonts; embed TrueType (Type 42) instead of matplotlib's default Type 3.
matplotlib.rcParams["pdf.fonttype"] = 42
matplotlib.rcParams["ps.fonttype"] = 42
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
LABEL = {
    "bpcf_core": "BPCF-Core", "bpcf_strict": "BPCF-Strict", "json_branches": "JSON branches",
    "pme": "PME JSON", "mermaid": "Mermaid", "bpmn_text": "BPMN Text",
    "toon_flat": "TOON-flat", "toon_nested": "TOON-nested", "bpmn_xml": "BPMN XML",
}
# fixed numbering by descending accuracy (stable across reruns)
NUM = {
    "json_branches": 1, "bpcf_strict": 2, "mermaid": 3, "pme": 4, "bpcf_core": 5,
    "toon_nested": 6, "toon_flat": 7, "bpmn_text": 8, "bpmn_xml": 9,
}


def main() -> None:
    df = pd.read_csv(ROOT / "results/scores_basic.csv")
    df = df[df["format"].isin(LABEL) & df["model"].isin(["gpt-4o", "gemini-2.5-pro"])]
    agg = df.groupby(["format", "model"]).agg(pme=("overall", "mean"), tok=("visible_tokens", "mean")).reset_index()
    mean = agg.groupby("format").agg(pme=("pme", "mean"), tok=("tok", "mean"))

    fig, ax = plt.subplots(figsize=(3.4, 2.65))
    for fmt, row in mean.iterrows():
        ours = fmt.startswith("bpcf")
        pm = agg[agg["format"] == fmt]
        ax.plot(pm["tok"], pm["pme"], color="#c8c8c8", lw=0.7, zorder=1)
        ax.scatter(pm["tok"], pm["pme"], s=7, color="#b0b0b0", zorder=2)
        ax.scatter(row["tok"], row["pme"], s=170 if ours else 60,
                   marker="*" if ours else "o",
                   color="#d62728" if ours else "#3a6ea5",
                   edgecolors="black", linewidths=0.5, zorder=4)
        # number label, nudged up-right of the marker
        ax.annotate(str(NUM[fmt]), (row["tok"], row["pme"]),
                    textcoords="offset points", xytext=(5, 5),
                    fontsize=7.5, fontweight="bold",
                    color="#d62728" if ours else "#1f3b5c", zorder=5)

    ax.set_xscale("log")
    ax.set_xlim(80, 9000)
    ax.set_ylim(0.46, 0.65)
    ax.set_xlabel("visible output tokens (mean, log scale)", fontsize=8)
    ax.set_ylabel("PME similarity (mean)", fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(alpha=0.25, lw=0.4)
    ax.axvspan(100, 200, color="#d62728", alpha=0.05, zorder=0)

    # legend box: numbered key in the empty upper-right region
    legend = "\n".join(f"{NUM[f]} {LABEL[f]}" for f in sorted(NUM, key=NUM.get))
    ax.text(0.62, 0.975, legend, transform=ax.transAxes, fontsize=6.3,
            family="monospace", va="top", ha="left", multialignment="left",
            bbox=dict(boxstyle="round,pad=0.35", facecolor="white",
                      edgecolor="#bbbbbb", linewidth=0.5))

    fig.tight_layout(pad=0.3)
    out = ROOT / "figures/pareto.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out)
    print(f"written: {out}")


if __name__ == "__main__":
    main()
