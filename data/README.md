# Data

## Included

- `bpcf_ground_truth/`:  the 55 PMo process models re-encoded in BPCF (our
  output, verified by round-trip). `basic/` is the 45-model basic subset (tasks,
  XOR/AND gateways, start/end events); `full/` is all 55, including pools, lanes,
  message flows, and typed tasks. The process content is derived from the PMo
  dataset (attribution below).
- `heldout_pet/manifest.json`: the held-out split: 20 PET documents (by PET id,
  with activity counts) used in the held-out evaluation. The document texts
  themselves are not redistributed; see below.

## Datasets to download

These are not redistributed here. Run `python data/fetch_data.py` from the
repository root, or fetch them manually:

- **PMo benchmark** (Brissard et al., 2025) — the process descriptions and
  reference models. Zenodo record `15857589`, extracted to `data/pmo_dataset/`.
- **Baseline converters** — the output-to-PME conversion code from the PMo
  authors, `github.com/Lama-West/Process_Model_Representations`, cloned to
  `data/lama_west/`. Used to score the baseline formats exactly as in their
  published evaluation. That repository carries no license, so it is used
  locally only and is never redistributed here.
- **PET dataset** (Bellan et al., 2022) — for the held-out check only. Obtain
  PET from its source and place the 20 documents listed in
  `heldout_pet/manifest.json` as `data/heldout_pet/01.txt` ... `20.txt`
  (one description per file, matching the manifest order).

## Attribution

- **PMo dataset and converters**: Brissard, A., Cuppens, F., & Zouaq, A. (2025). What is the Best Process Model Representation? A Comparative Analysis for Process Modeling with Large Language Models. ArXiv. https://arxiv.org/abs/2507.11356
- **PET dataset**: Bellan, P., Dragoni, M., Ghidini, C., & Ponzetto, S. P. (2022). PET: An Annotated Dataset for Process Extraction from Natural Language Text. ArXiv. https://doi.org/10.1007/978-3-031-25383-6_23
- **PME similarity metric**: Voelter, M., Hadian, R., Kampik, T., Breitmayer, M., & Reichert, M. (2024). Leveraging Generative AI for Extracting Process Models from Multimodal Documents. ArXiv. https://arxiv.org/abs/2406.04959

Each resource is governed by its own license and terms; consult the source
before redistributing.
