# BPCF: Business Process Compact Format

BPCF is a compact, indentation-based notation for writing BPMN process models as
plain text. It is meant for large language models to read and write: a typical
process takes a few hundred tokens instead of the thousands that BPMN XML or
JSON intermediate representations use, while still covering tasks, events,
gateways, pools, lanes, and message flows.

This repository accompanies the paper *BPCF: A Token-Efficient Process Model Notation for
LLM-Based BPMN Generation* (under review; author
details removed for anonymity). It contains the reference parser and serializer,
the grammar, and the scripts that run the experiments and regenerate the paper's
figure and tables.

## The notation

```
process OrderHandling
  start Order received
  T#check Check order details
  ? "Order complete?"
    "no":
      T Request missing information
      -> #check
    "yes":
      ||
        - T Reserve items
        - T Prepare invoice
      T Confirm order
  E Order confirmed
```

Indentation is nesting. `?` opens an exclusive gateway and `||` a parallel
block; the join is implicit where a block ends. `#check` names an anchor and
`-> #check` jumps to it. The grammar and a construct-by-construct walkthrough
are in `spec/`.

## Install

The library has no runtime dependencies (Python >= 3.10):

```
pip install -e .
```

The experiments need extra packages; with [uv](https://docs.astral.sh/uv/):

```
uv sync --group experiments
```

## Using BPCF

```python
from bpcf import parse, extract_elements
from bpcf.serializer import serialize

text = open("spec/examples/vacation_request_core.bpcf").read()
result = parse(text)                            # strict: raises BPCFParseError on any deviation
elements = extract_elements(result.document)    # dict of tasks / events / gateways / ...
bpcf_text = serialize(elements)                 # and back to BPCF text
```

`parse(text, tolerant=True)` repairs noisy model output and records each fix in
`result.repairs`, so strict and repaired validity can be reported separately.

## Reproducing the paper

The scores from our runs are in `results/`. From those, the summary tables,
significance tests, and the figure regenerate with no data download and no API key:

```
uv run --group experiments python experiments/analyze_results.py --arm basic
uv run --group experiments python experiments/make_pareto_figure.py      # -> figures/pareto.pdf
```

To re-run the experiments from scratch you need the datasets and your own model
credentials:

```
python data/fetch_data.py                       # downloads PMo + the baseline converters
cp experiments/.env.example experiments/.env    # then add your keys
uv run --group experiments python experiments/run_generation.py --models gpt-4o,gemini-2.5-pro --runs 3
uv run --group experiments python experiments/run_evaluation.py --arm basic
uv run --group experiments python experiments/analyze_results.py --arm basic
```

`run_generation.py` is resumable and accepts any subset of models, formats, and
descriptions (`--help`). See `experiments/README.md` for the held-out and
static-size scripts.

## Layout

```
src/bpcf/      parser, serializer, element extractor, PME similarity, TOON variants
spec/          EBNF grammar (Core and Full) and examples
tests/         unit and round-trip tests  (uv run pytest)
experiments/   runners, scorer, analysis, figure/table generators, prompts
results/       scores and summaries from the paper runs
data/          BPCF corpus, the held-out split manifest, and dataset download instructions
```

## Data

`data/bpcf_ground_truth/` holds the 55 benchmark models re-encoded in BPCF (our
output). The PMo benchmark and the PET dataset themselves are not redistributed
here; `data/README.md` explains how to download them and where to place them,
and `data/fetch_data.py` automates the PMo download and the baseline converters.
The PME similarity metric in `src/bpcf/pme_similarity.py` is reimplemented from
its published definition; no third-party scoring code is reused.

## Citation

```bibtex
@inproceedings{bpcf2026,
  title     = {BPCF: A Token-Efficient Process Model Notation for LLM-Based BPMN Generation},
  author    = {Anonymous},
  booktitle = {Under review},
  year      = {2026}
}
```

## License

MIT.
