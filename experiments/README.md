# Experiments

The scripts behind the paper's tables and figures. Run them from the repository
root with the `experiments` dependency group installed (`uv sync --group
experiments`). Each command below assumes that group; prefix with
`uv run --group experiments` if you are not using an activated environment.

## Reproduce from the released results (no API, no downloads)

| Command | Output |
|---|---|
| `python experiments/analyze_results.py --arm basic` | `results/summary_basic.csv`, `results/wilcoxon_basic.csv`, `results/pareto_basic.pdf` |
| `python experiments/make_pareto_figure.py` | `figures/pareto.pdf` (main-paper figure) |

These read the score files in `../results/` and recompute the summary
statistics, paired significance tests, and the paper's figure.

## Full re-run (datasets + credentials)

1. `python data/fetch_data.py` — download the PMo dataset and the baseline
   converters (see `../data/README.md`).
2. `cp experiments/.env.example experiments/.env` and fill in credentials.
3. `python experiments/run_generation.py --models gpt-4o,gemini-2.5-pro --runs 3`
   — generate outputs (resumable; existing cells are skipped).
4. `python experiments/run_evaluation.py --arm basic` — score into
   `results/scores_basic.csv`.
5. `python experiments/analyze_results.py --arm basic` — aggregate, test, plot.

Other entry points: `run_heldout.py` + `run_heldout_accuracy.py` (PET held-out
replication), `static_token_analysis.py` (static format sizes),
`roundtrip_validation.py` (serialize → parse → extract equivalence),
`catalog_pmo_features.py` and `check_strict_conformance.py` (dataset/profile
diagnostics). All accept `--help`.

## Prompts

`prompts/` holds the BPCF and TOON formatting instructions (ours). The baseline
formatting and modeling instructions are read from the reference repository
fetched into `data/lama_west/`, so the baselines are prompted exactly as in the
prior published evaluation.
