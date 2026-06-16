"""BPMN-in-TOON (nested variant): parser.

The nested variant gives TOON's YAML-style block syntax its best shot
on hierarchical process structure (see experiments/prompts/toon_nested.md
for the definition). Parsed with a YAML loader plus a tolerant repair
pass (unquoted labels containing ": " are a structural weakness of
YAML-style notations — repairs are recorded, mirroring the BPCF
tolerant parser so validity is measured symmetrically)."""

from __future__ import annotations

import re

import yaml

STEP_TYPES = {
    "task": ("task", "Task"), "user": ("task", "User"), "service": ("task", "Service"),
    "manual": ("task", "Manual"), "send": ("task", "Send"), "receive": ("task", "Receive"),
    "start": ("event", "StartNoneEvent"), "start_msg": ("event", "StartMessageEvent"),
    "end": ("event", "EndNoneEvent"),
    "catch_msg": ("event", "IntermediateMessageEventCatching"),
    "catch_timer": ("event", "IntermediateTimerEvent"),
    "catch_cond": ("event", "IntermediateConditionalEvent"),
}
GATEWAY_TYPES = {"xor": "ExclusiveGateway", "and": "ParallelGateway", "or": "InclusiveGateway"}

_UNQUOTED_COLON = re.compile(r'^(\s*(?:- )?[a-z_]+:)\s+([^"\'\n#]*: .*)$')


def _quote_colon_values(text: str) -> tuple[str, int]:
    """Quote mapping values that themselves contain ': ' (YAML-fatal)."""
    repaired = 0
    lines = []
    for line in text.splitlines():
        match = _UNQUOTED_COLON.match(line)
        if match:
            value = match.group(2).replace('"', '\\"')
            lines.append(f'{match.group(1)} "{value}"')
            repaired += 1
        else:
            lines.append(line)
    return "\n".join(lines), repaired


class _Walker:
    def __init__(self):
        self.pme = {"tasks": [], "events": [], "gateways": [], "pools": [],
                    "sequenceFlows": [], "messageFlows": []}
        self.counters: dict[str, int] = {}
        self.anchors: dict[str, str] = {}
        self.pending_gotos: list[tuple[list, str]] = []
        self.problems: list[str] = []

    def new_id(self, type_name: str) -> str:
        self.counters[type_name] = self.counters.get(type_name, 0) + 1
        return f"{type_name}_{self.counters[type_name]}"

    def connect(self, entries: list, target: str) -> None:
        for source, condition in entries:
            self.pme["sequenceFlows"].append({
                "id": self.new_id("SequenceFlow"), "sourceRef": source,
                "targetRef": target, "condition": condition or "",
            })

    def walk_steps(self, steps, entries: list) -> list:
        if not isinstance(steps, list):
            self.problems.append(f"steps is not a list: {type(steps).__name__}")
            return entries
        for step in steps:
            if not isinstance(step, dict):
                self.problems.append(f"step is not a mapping: {step!r}")
                continue
            type_key = next((k for k in step if k in STEP_TYPES or k in GATEWAY_TYPES or k == "goto"), None)
            if type_key is None:
                self.problems.append(f"step has no recognized type: {list(step)}")
                continue
            label = step.get(type_key)
            label = "" if label is None else str(label)
            if type_key == "goto":
                self.pending_gotos.append((entries, label))
                entries = []
            elif type_key in GATEWAY_TYPES:
                entries = self.walk_gateway(type_key, label, step, entries)
            else:
                kind, pme_type = STEP_TYPES[type_key]
                elem_id = self.new_id(pme_type if kind == "event" else "Task")
                record = {"id": elem_id, "name": label, "type": pme_type}
                self.pme[kind + "s"].append(record)
                self.connect(entries, elem_id)
                if step.get("id"):
                    self.anchors[str(step["id"])] = elem_id
                entries = [] if pme_type == "EndNoneEvent" else [(elem_id, None)]
        return entries

    def walk_gateway(self, type_key: str, label: str, step: dict, entries: list) -> list:
        gw_type = GATEWAY_TYPES[type_key]
        gw_id = self.new_id(gw_type)
        self.pme["gateways"].append({"id": gw_id, "name": label, "type": gw_type})
        self.connect(entries, gw_id)
        if step.get("id"):
            self.anchors[str(step["id"])] = gw_id
        branches = step.get("branches")
        if not isinstance(branches, list) or not branches:
            self.problems.append(f"gateway {label!r} has no branches")
            return [(gw_id, None)]
        exits: list = []
        for branch in branches:
            if not isinstance(branch, dict):
                self.problems.append(f"branch is not a mapping: {branch!r}")
                continue
            condition = branch.get("when")
            condition = "" if condition is None else str(condition)
            branch_entries = [(gw_id, condition)]
            exits.extend(self.walk_steps(branch.get("steps", []), branch_entries))
        if len(exits) >= 2:
            join_id = self.new_id(gw_type)
            self.pme["gateways"].append({"id": join_id, "name": "", "type": gw_type})
            self.connect(exits, join_id)
            return [(join_id, None)]
        return exits

    def resolve_gotos(self) -> None:
        for entries, target in self.pending_gotos:
            elem_id = self.anchors.get(target)
            if elem_id is None:
                self.problems.append(f"goto references unknown id {target!r}")
                continue
            self.connect(entries, elem_id)


def parse_nested(text: str) -> tuple[dict, list[str], list[str]]:
    """TOON-nested text -> (PME dict, problems, repairs)."""
    repairs: list[str] = []
    cleaned = "\n".join(ln for ln in (text or "").splitlines() if not ln.strip().startswith("```"))
    try:
        doc = yaml.safe_load(cleaned)
    except yaml.YAMLError:
        quoted, n = _quote_colon_values(cleaned)
        repairs.append(f"quoted {n} unquoted-colon values")
        doc = yaml.safe_load(quoted)  # a second failure propagates to the caller
    if not isinstance(doc, dict):
        raise ValueError(f"document is not a mapping: {type(doc).__name__}")
    walker = _Walker()
    walker.walk_steps(doc.get("steps", []), entries=[])
    walker.resolve_gotos()
    return walker.pme, walker.problems, repairs
