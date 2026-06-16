"""Fetch the third-party data needed to reproduce the experiments.

Downloads, into ./data/:
  - the PMo benchmark (Brissard et al., 2025) from Zenodo  -> data/pmo_dataset/
  - the baseline output->PME converters
    (Lama-West/Process_Model_Representations)              -> data/lama_west/

The PET documents for the held-out check are not redistributed here; see
data/README.md for how to obtain them and where to place them.

Run from the repository root:  python data/fetch_data.py
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

DATA = Path(__file__).resolve().parent
ZENODO_RECORD = "15857589"
CONVERTERS_REPO = "https://github.com/Lama-West/Process_Model_Representations.git"


def fetch_pmo() -> None:
    dest = DATA / "pmo_dataset"
    if dest.exists():
        print(f"PMo dataset already present at {dest}")
        return
    api = f"https://zenodo.org/api/records/{ZENODO_RECORD}"
    print(f"querying {api}")
    meta = json.loads(urllib.request.urlopen(api).read())
    zips = [f for f in meta.get("files", []) if f["key"].lower().endswith(".zip")]
    if not zips:
        sys.exit(f"no .zip in Zenodo record {ZENODO_RECORD}; download manually and extract to {dest}")
    url = zips[0]["links"]["self"]
    print(f"downloading {zips[0]['key']} ...")
    blob = urllib.request.urlopen(url).read()

    tmp = DATA / "_pmo_tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        archive.extractall(tmp)
    # if the archive wraps everything in a single top-level folder, unwrap it
    entries = [p for p in tmp.iterdir() if p.name != "__MACOSX"]
    if len(entries) == 1 and entries[0].is_dir():
        entries[0].rename(dest)
        shutil.rmtree(tmp)
    else:
        tmp.rename(dest)
    print(f"PMo dataset ready at {dest}")


def fetch_converters() -> None:
    dest = DATA / "lama_west"
    if dest.exists():
        print(f"baseline converters already present at {dest}")
        return
    print(f"cloning {CONVERTERS_REPO} ...")
    subprocess.run(["git", "clone", "--depth", "1", CONVERTERS_REPO, str(dest)], check=True)
    print(f"baseline converters ready at {dest}")


if __name__ == "__main__":
    fetch_pmo()
    fetch_converters()
    print("\nDone. For the held-out check, place the PET documents listed in "
          "data/heldout_pet/manifest.json as data/heldout_pet/NN.txt (see data/README.md).")
