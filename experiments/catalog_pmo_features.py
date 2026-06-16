"""Catalog BPMN element usage across the PMo dataset ground-truth models.

Counts BPMN element types per model to determine which features a
representation must support to cover the dataset. Run from research/bpcf/:

    python experiments/catalog_pmo_features.py [data/pmo_dataset/bpmn]
"""

import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

BPMN_NS = "http://www.omg.org/spec/BPMN/20100524/MODEL"

# Elements that only carry structure/diagram info; not cataloged.
IGNORED = {
    "definitions", "process", "collaboration", "extensionElements",
    "incoming", "outgoing", "laneSet", "flowNodeRef", "BPMNDiagram",
    "BPMNPlane", "BPMNShape", "BPMNEdge", "Bounds", "BPMNLabel",
    "waypoint", "conditionExpression", "documentation", "text",
    "messageEventDefinition", "timerEventDefinition",
    "signalEventDefinition", "errorEventDefinition",
    "terminateEventDefinition", "conditionalEventDefinition",
    "linkEventDefinition", "escalationEventDefinition",
}


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def event_subtype(el: ET.Element) -> str:
    for child in el:
        name = local(child.tag)
        if name.endswith("EventDefinition"):
            return name.removesuffix("EventDefinition")
    return "none"


def catalog_file(path: Path) -> Counter:
    counts: Counter = Counter()
    root = ET.parse(path).getroot()
    for el in root.iter():
        name = local(el.tag)
        if name in IGNORED or name.startswith("BPMN"):
            continue
        if name.endswith(("Event",)) and not name.startswith("boundary"):
            counts[f"{name}:{event_subtype(el)}"] += 1
        elif name == "boundaryEvent":
            counts[f"boundaryEvent:{event_subtype(el)}"] += 1
        else:
            counts[name] += 1
    # Structural counts
    pools = root.findall(f".//{{{BPMN_NS}}}participant")
    lanes = root.findall(f".//{{{BPMN_NS}}}lane")
    counts["(pools)"] = len(pools)
    counts["(lanes)"] = len(lanes)
    return counts


def main() -> None:
    bpmn_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "data/pmo_dataset/bpmn")
    files = sorted(list(bpmn_dir.glob("*.xml")) + list(bpmn_dir.glob("*.bpmn")))
    total: Counter = Counter()
    per_model_presence: Counter = Counter()
    rows = []
    for f in files:
        c = catalog_file(f)
        rows.append((f.stem, c))
        total.update(c)
        for key in c:
            if c[key] > 0:
                per_model_presence[key] += 1

    print(f"Models: {len(files)}\n")
    print(f"{'element':40} {'total':>6} {'in #models':>10}")
    for key, n in sorted(total.items(), key=lambda kv: -kv[1]):
        print(f"{key:40} {n:6d} {per_model_presence[key]:10d}")

    print("\nPer-model summary (id: lanes pools tasks gateways):")
    for stem, c in rows:
        tasks = sum(v for k, v in c.items() if k in ("task", "userTask", "serviceTask", "manualTask", "sendTask", "receiveTask", "scriptTask", "businessRuleTask"))
        gws = sum(v for k, v in c.items() if k.endswith("Gateway"))
        print(f"  {stem}: lanes={c['(lanes)']} pools={c['(pools)']} tasks={tasks} gw={gws} msgflows={c.get('messageFlow', 0)}")


if __name__ == "__main__":
    main()
