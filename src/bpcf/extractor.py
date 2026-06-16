"""BPCF AST -> PME-style element lists.

Produces the same structure as the PMo dataset's PME ground truth
(tasks / events / gateways / pools / sequenceFlows / messageFlows)
so generated BPCF can be scored with PME similarity directly.

Flow semantics implemented here (normative in spec/bpcf_core.ebnf):
consecutive connection, branch conditions on outgoing flows,
implicit joins (materialized as unnamed gateways of the same type
when >= 2 branches merge), pass-through empty branches, and jumps
resolved against anchors (forward or backward).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .ast import Branch, Document, Event, Gateway, Jump, Pool, Task

TASK_TYPES = {None: "Task", "u": "User", "s": "Service", "m": "Manual", ">": "Send", "<": "Receive"}
GATEWAY_TYPES = {
    "?": "ExclusiveGateway",
    "||": "ParallelGateway",
    "?*": "InclusiveGateway",
    "?=": "EventBasedGateway",
    "?c": "ComplexGateway",
}
START_TYPES = {None: "StartNoneEvent", "msg": "StartMessageEvent", "cond": "StartConditionalEvent"}
INTERMEDIATE_TYPES = {
    "msg": "IntermediateMessageEventCatching",
    "timer": "IntermediateTimerEvent",
    "cond": "IntermediateConditionalEvent",
}


@dataclass
class _Extraction:
    tasks: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    gateways: list[dict] = field(default_factory=list)
    pools: list[dict] = field(default_factory=list)
    flows: list[dict] = field(default_factory=list)
    message_flows: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    counters: dict = field(default_factory=dict)
    anchors: dict = field(default_factory=dict)  # (pool_name, anchor) -> element id
    pending_jumps: list = field(default_factory=list)  # (entries, pool_name, anchor, lineno)
    pool_record: dict | None = None  # PME pool record currently being filled

    def new_id(self, type_name: str) -> str:
        self.counters[type_name] = self.counters.get(type_name, 0) + 1
        return f"{type_name}_{self.counters[type_name]}"

    def register_in_lane(self, elem_id: str, lane: int | None) -> None:
        """Record the element in its lane's elemRefs (PME pools schema)."""
        if self.pool_record is None:
            return
        lanes = self.pool_record["lanes"]
        if lane is not None and 1 <= lane <= len(lanes):
            lanes[lane - 1]["elemRefs"].append(elem_id)
        else:
            self.pool_record["elemRefs"].append(elem_id)


# `entries` threads the dangling outgoing edges through the walk:
# a list of (source_element_id, flow_condition) pairs waiting for
# their target. A terminated branch contributes no entries.
_Entries = list[tuple[str, str | None]]


def _connect(ex: _Extraction, entries: _Entries, target_id: str) -> None:
    for source_id, condition in entries:
        ex.flows.append(
            {
                "id": ex.new_id("SequenceFlow"),
                "sourceRef": source_id,
                "targetRef": target_id,
                "condition": condition or "",
            }
        )


def _add_node(ex: _Extraction, pool: Pool, node, lane_names: list[str]) -> str:
    """Create the element record for a non-gateway node; return its id."""
    lane = lane_names[node.lane - 1] if (node.lane and node.lane <= len(lane_names)) else ""
    if isinstance(node, Task):
        type_name = TASK_TYPES[node.ttype]
        elem_id = ex.new_id(f"{type_name}Task" if type_name != "Task" else "Task")
        ex.tasks.append({"id": elem_id, "name": node.label, "type": type_name, "lane": lane, "pool": pool.name})
    else:  # Event
        if node.kind == "start":
            type_name = START_TYPES.get(node.subtype, "StartNoneEvent")
        elif node.kind == "end":
            type_name = "EndNoneEvent"
        else:
            type_name = INTERMEDIATE_TYPES.get(node.subtype, "IntermediateMessageEventCatching")
        elem_id = ex.new_id(type_name)
        ex.events.append({"id": elem_id, "name": node.label, "type": type_name, "lane": lane, "pool": pool.name})
    if node.anchor:
        ex.anchors[(pool.name, node.anchor)] = elem_id
    ex.register_in_lane(elem_id, node.lane)
    return elem_id


def _walk_seq(ex: _Extraction, pool: Pool, nodes: list, entries: _Entries, lane_names: list[str]) -> _Entries:
    for node in nodes:
        if isinstance(node, Jump):
            ex.pending_jumps.append((entries, pool.name, node.target, node.lineno))
            entries = []
        elif isinstance(node, Gateway):
            entries = _walk_gateway(ex, pool, node, entries, lane_names)
        else:
            elem_id = _add_node(ex, pool, node, lane_names)
            _connect(ex, entries, elem_id)
            entries = [] if (isinstance(node, Event) and node.kind == "end") else [(elem_id, None)]
    return entries


def _walk_gateway(ex: _Extraction, pool: Pool, gw: Gateway, entries: _Entries, lane_names: list[str]) -> _Entries:
    type_name = GATEWAY_TYPES[gw.gsym]
    lane = lane_names[gw.lane - 1] if (gw.lane and gw.lane <= len(lane_names)) else ""
    gw_id = ex.new_id(type_name)
    ex.gateways.append({"id": gw_id, "name": gw.name, "type": type_name, "lane": lane, "pool": pool.name})
    if gw.anchor:
        ex.anchors[(pool.name, gw.anchor)] = gw_id
    ex.register_in_lane(gw_id, gw.lane)
    _connect(ex, entries, gw_id)

    if not gw.branches:
        # explicit join/merge marker: pass-through gateway element
        return [(gw_id, None)]

    exits: _Entries = []
    for branch in gw.branches:
        branch_entries: _Entries = [(gw_id, branch.condition)]
        exits.extend(_walk_seq(ex, pool, branch.body, branch_entries, lane_names))
    if len(gw.branches) == 1:
        # if-then gateway: the implied else flows straight to the continuation
        exits.append((gw_id, ""))

    if len(exits) >= 2:
        # Two or more branches fall through: materialize the implicit join.
        join_id = ex.new_id(type_name)
        ex.gateways.append({"id": join_id, "name": "", "type": type_name, "lane": lane, "pool": pool.name})
        ex.register_in_lane(join_id, gw.lane)
        _connect(ex, exits, join_id)
        return [(join_id, None)]
    return exits


def _resolve_jumps(ex: _Extraction) -> None:
    for entries, pool_name, anchor, lineno in ex.pending_jumps:
        target_id = ex.anchors.get((pool_name, anchor))
        if target_id is None:
            ex.errors.append(f"line {lineno}: jump to undefined anchor #{anchor}")
            continue
        _connect(ex, entries, target_id)


def _resolve_message_flows(ex: _Extraction, doc: Document) -> None:
    pool_ids = {p["name"]: p["id"] for p in ex.pools}
    for mf in doc.message_flows:
        refs = []
        for pool_name, anchor in ((mf.source_pool, mf.source_anchor), (mf.target_pool, mf.target_anchor)):
            if anchor is not None:
                ref = ex.anchors.get((pool_name, anchor))
                if ref is None:
                    ex.errors.append(f"line {mf.lineno}: message flow references undefined {pool_name}.#{anchor}")
                    ref = f"{pool_name}.#{anchor}"
            else:
                ref = pool_ids.get(pool_name)
                if ref is None:
                    ex.errors.append(f"line {mf.lineno}: message flow references undefined pool {pool_name!r}")
                    ref = pool_name
            refs.append(ref)
        ex.message_flows.append(
            {"id": ex.new_id("MessageFlow"), "sourceRef": refs[0], "targetRef": refs[1], "name": mf.label}
        )


def to_basic_profile(pme: dict) -> dict:
    """Normalize an extraction to the PMo *basic* type vocabulary
    (pme_basic uses StartEvent/EndEvent instead of the None-event names)."""
    basic_names = {"StartNoneEvent": "StartEvent", "EndNoneEvent": "EndEvent"}
    out = dict(pme)
    out["events"] = [{**e, "type": basic_names.get(e["type"], e["type"])} for e in pme["events"]]
    return out


def extract_elements(doc: Document) -> dict:
    """Extract PME-style element lists from a parsed BPCF document.

    Returns a dict with keys: tasks, events, gateways, pools,
    sequenceFlows, messageFlows, errors. Element ids are synthetic
    and only meaningful within this extraction.
    """
    ex = _Extraction()
    for pool in doc.pools:
        if pool.kind == "pool":
            record = {
                "id": ex.new_id("Pool"),
                "name": pool.name,
                "lanes": [{"name": lane, "elemRefs": []} for lane in pool.lanes],
                "elemRefs": [],
            }
            ex.pools.append(record)
            ex.pool_record = record
        else:
            ex.pool_record = None  # plain process: no pool semantics
        _walk_seq(ex, pool, pool.body, entries=[], lane_names=pool.lanes)
    ex.pool_record = None
    _resolve_jumps(ex)
    _resolve_message_flows(ex, doc)
    return {
        "tasks": ex.tasks,
        "events": ex.events,
        "gateways": ex.gateways,
        "pools": ex.pools,
        "sequenceFlows": ex.flows,
        "messageFlows": ex.message_flows,
        "errors": ex.errors,
    }
