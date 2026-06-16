"""Output->PME adapters for baseline formats, wrapping the original
authors' public conversion code (Lama-West/Process_Model_Representations,
cloned to data/lama_west) for maximum comparability with their published
evaluation. The repo has no license, so it is used locally only and never
redistributed; the paper cites it as the conversion implementation.

Each adapter: raw LLM output text -> PME-style element dict. Raises on
unparseable input (the caller records validity)."""

import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAMA = ROOT / "data/lama_west/src"
if str(LAMA) not in sys.path:
    sys.path.insert(0, str(LAMA))

from conversion.bpmn.bpmn_to_pme_basic import bpmn_to_pme_basic  # noqa: E402
from conversion.bpmn_text.bpmn_text_to_pme_basic import bpmn_text_to_pme_basic  # noqa: E402
from conversion.json_branches.json_branches_to_pme_basic import json_branches_to_pme_basic  # noqa: E402
from conversion.mermaid.mermaid_to_pme_basic import mermaid_basic_to_pme_basic  # noqa: E402

SUFFIX = {"json_branches": ".json", "bpmn_text": ".xml", "mermaid": ".txt", "bpmn_xml": ".bpmn"}
CONVERTERS = {
    "json_branches": json_branches_to_pme_basic,
    "bpmn_text": bpmn_text_to_pme_basic,
    "mermaid": mermaid_basic_to_pme_basic,
    "bpmn_xml": bpmn_to_pme_basic,
}


def strip_noise(text: str, fmt: str) -> str:
    """Remove code fences and, for structured formats, leading/trailing prose."""
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("```")]
    text = "\n".join(lines).strip()
    if fmt == "json_branches":
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
    elif fmt in ("bpmn_text", "bpmn_xml"):
        start = text.find("<")
        end = text.rfind(">")
        if start >= 0 and end > start:
            text = text[start : end + 1]
    elif fmt == "mermaid":
        match = re.search(r"^\s*(graph|flowchart)\s", text, re.M)
        if match:
            text = text[match.start():]
    return text


def convert(fmt: str, output_text: str) -> dict:
    """Convert raw generated text in `fmt` to a PME element dict."""
    text = strip_noise(output_text or "", fmt)
    if not text:
        raise ValueError("empty output")
    converter = CONVERTERS[fmt]
    with tempfile.NamedTemporaryFile("w", suffix=SUFFIX[fmt], delete=False) as f:
        f.write(text)
        path = f.name
    try:
        pme = converter(path)
    finally:
        Path(path).unlink(missing_ok=True)
    if not isinstance(pme, dict):
        raise ValueError(f"converter returned {type(pme).__name__}")
    for key in ("tasks", "events", "gateways", "pools", "sequenceFlows", "messageFlows"):
        pme.setdefault(key, [])
    if not (pme["tasks"] or pme["events"]):
        raise ValueError("conversion produced an empty model")
    return pme


def convert_pme_json(output_text: str) -> dict:
    text = strip_noise(output_text or "", "json_branches")  # same JSON envelope handling
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    for key in ("tasks", "events", "gateways", "pools", "sequenceFlows", "messageFlows"):
        data.setdefault(key, [])
    return data
