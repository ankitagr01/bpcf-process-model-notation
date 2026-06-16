"""PME instance -> BPCF text.

Reconstructs block structure from the flat PME flow graph:
- split gateways open indented branch blocks; the block ends at the
  split's immediate post-dominator (computed on the reverse graph),
- pure join gateways (out-degree <= 1) are absorbed into BPCF's
  implicit joins — except joins that are jump targets (loop heads),
  which are emitted as explicit zero-branch join markers,
- edges that cannot be expressed by nesting (back-edges/loops and
  cross-branch merges) become `#anchor` + `-> #anchor` jumps,
- lane tags `[n]` are emitted only on lane changes (lane inheritance).

Used to build the BPCF ground-truth corpus from PMo and for the
static token analysis. Correctness is established by round-trip:
serialize -> parse -> extract must reproduce the PME element lists
(see experiments/roundtrip_validation.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field

TASK_SUFFIX = {"Task": "", "User": "u", "Service": "s", "Manual": "m", "Send": ">", "Receive": "<"}
GATEWAY_SYMBOL = {
    "ExclusiveGateway": "?",
    "ParallelGateway": "||",
    "InclusiveGateway": "?*",
    "EventBasedGateway": "?=",
    "ComplexGateway": "?c",
}
INTERMEDIATE_TAG = {
    "IntermediateMessageEventCatching": "(msg)",
    "IntermediateTimerEvent": "(timer)",
    "IntermediateConditionalEvent": "(cond)",
}
START_TAG = {"StartNoneEvent": "", "StartMessageEvent": "(msg)", "StartConditionalEvent": "(cond)"}


class SerializationError(ValueError):
    pass


@dataclass
class _Node:
    id: str
    kind: str  # "task" | "event" | "gateway"
    name: str
    type: str
    out: list[tuple[str, str]] = field(default_factory=list)  # (target_id, condition)
    inn: list[str] = field(default_factory=list)
    lane: int | None = None  # 1-based lane index within its pool


def _build_graph(pme: dict, members: set[str] | None = None) -> dict[str, _Node]:
    nodes: dict[str, _Node] = {}
    for task in pme.get("tasks", []):
        nodes[task["id"]] = _Node(task["id"], "task", task.get("name", ""), task.get("type", "Task"))
    for event in pme.get("events", []):
        nodes[event["id"]] = _Node(event["id"], "event", event.get("name", ""), event.get("type", ""))
    for gw in pme.get("gateways", []):
        nodes[gw["id"]] = _Node(gw["id"], "gateway", gw.get("name", ""), gw.get("type", ""))
    if members is not None:
        nodes = {i: n for i, n in nodes.items() if i in members}
    for flow in pme.get("sequenceFlows", []):
        src, dst = flow["sourceRef"], flow["targetRef"]
        if src in nodes and dst in nodes:
            nodes[src].out.append((dst, flow.get("condition", "") or ""))
            nodes[dst].inn.append(src)
    return nodes


def _postdominators(nodes: dict[str, _Node]) -> dict[str, str | None]:
    """Immediate post-dominator per node, with a virtual EXIT joining all
    sinks. Iterative set-intersection algorithm (graphs are tiny)."""
    exit_id = "__EXIT__"
    ids = list(nodes) + [exit_id]
    successors = {n.id: ([t for t, _ in n.out] or [exit_id]) for n in nodes.values()}
    successors[exit_id] = []

    full = set(ids)
    postdom: dict[str, set] = {i: ({i} if i == exit_id else set(full)) for i in ids}
    changed = True
    while changed:
        changed = False
        for i in ids:
            if i == exit_id:
                continue
            new = {i} | set.intersection(*(postdom[s] for s in successors[i]))
            if new != postdom[i]:
                postdom[i] = new
                changed = True

    ipostdom: dict[str, str | None] = {}
    for i in nodes:
        candidates = postdom[i] - {i}
        best = None
        for c in candidates:
            if all(other == c or c in postdom[other] for other in candidates):
                best = c
                break
        ipostdom[i] = None if best == exit_id else best
    return ipostdom


class _PoolWriter:
    """Two-phase writer: emit() walks the graph into line records with
    placeholders; render() assigns anchor names and produces text.
    Because jump targets are discovered during emission, emit() is run
    twice — the second pass knows all anchor targets (loop heads must
    be emitted as explicit join markers, which changes line layout)."""

    def __init__(self, nodes: dict[str, _Node], lane_count: int, anchor_targets: set[str]):
        self.nodes = nodes
        self.lane_count = lane_count
        self.ipostdom = _postdominators(nodes)
        self.anchor_targets = set(anchor_targets)
        self.lines: list[tuple[int, str, str | None]] = []  # (indent, text-with-placeholders, node_id)
        self.emitted: set[str] = set()
        self.lane_ctx: int | None = 1 if lane_count else None
        # A pure join can only be absorbed (made implicit) if extraction
        # will re-materialize it identically: same type as its split.
        # Joins of a different type than their split stay explicit.
        self.explicit_joins: set[str] = set()
        for node in nodes.values():
            if node.kind == "gateway" and len(node.out) > 1:
                join = self.ipostdom[node.id]
                if join is not None:
                    join_node = nodes[join]
                    if self._is_pure_join(join_node) and join_node.type != node.type:
                        self.explicit_joins.add(join)

    def _lane_tag(self, node: _Node) -> str:
        if not self.lane_count or node.lane is None or node.lane == self.lane_ctx:
            return ""
        self.lane_ctx = node.lane
        return f"[{node.lane}]"

    def _is_pure_join(self, node: _Node) -> bool:
        return node.kind == "gateway" and len(node.out) <= 1

    def emit_starts(self) -> None:
        starts = [n for n in self.nodes.values() if n.type.startswith("Start")]
        if not starts:
            starts = [n for n in self.nodes.values() if not n.inn and n.out]
        if not starts:
            raise SerializationError("no start node found")
        for i, start in enumerate(starts):
            if i > 0 and start.id in self.emitted:
                continue
            self.emit_seq(start.id, 1, stop=None)

    def emit_seq(self, node_id: str | None, indent: int, stop: str | None) -> None:
        while node_id is not None and node_id != stop:
            node = self.nodes[node_id]
            if node_id in self.emitted:
                self.anchor_targets.add(node_id)
                self.lines.append((indent, f"-> @ref:{node_id}@", None))
                return
            self.emitted.add(node_id)
            if node.kind == "gateway":
                if self._is_pure_join(node):
                    if node_id in self.anchor_targets or node_id in self.explicit_joins:
                        # loop head or type-mismatched join: explicit marker
                        symbol = GATEWAY_SYMBOL.get(node.type, "?")
                        lane = self._lane_tag(node)
                        name = f' "{node.name}"' if node.name else ""
                        self.lines.append((indent, f"{symbol}@anchor@{lane}{name}", node_id))
                    # otherwise absorbed: implicit join
                    node_id = node.out[0][0] if node.out else None
                    continue
                node_id = self.emit_gateway(node, indent)
            else:
                self.emit_simple(node, indent)
                if node.kind == "event" and node.type.startswith("End"):
                    return
                node_id = node.out[0][0] if node.out else None

    def emit_simple(self, node: _Node, indent: int) -> None:
        lane = self._lane_tag(node)
        if node.kind == "task":
            suffix = TASK_SUFFIX.get(node.type, "")
            self.lines.append((indent, f"T{suffix}@anchor@{lane} {node.name}", node.id))
        elif node.type.startswith("Start"):
            tag = START_TAG.get(node.type, "")
            self.lines.append((indent, f"start{tag}@anchor@{lane} {node.name}".rstrip(), node.id))
        elif node.type.startswith("End"):
            self.lines.append((indent, f"E@anchor@{lane} {node.name}".rstrip(), node.id))
        else:
            tag = INTERMEDIATE_TAG.get(node.type, "(msg)")
            self.lines.append((indent, f"I{tag}@anchor@{lane} {node.name}".rstrip(), node.id))

    def emit_gateway(self, node: _Node, indent: int) -> str | None:
        symbol = GATEWAY_SYMBOL.get(node.type)
        if symbol is None:
            raise SerializationError(f"unsupported gateway type {node.type!r}")
        lane = self._lane_tag(node)
        name = f' "{node.name}"' if node.name else ""
        self.lines.append((indent, f"{symbol}@anchor@{lane}{name}", node.id))
        join = self.ipostdom[node.id]
        gateway_lane = self.lane_ctx
        for target, condition in node.out:
            marker = "-" if symbol == "||" else f'"{condition}":'
            self.lines.append((indent + 1, marker, None))
            self.lane_ctx = gateway_lane
            self.emit_seq(target, indent + 2, stop=join)
        self.lane_ctx = gateway_lane
        return join

    def render(self, head_lines: list[str], anchor_names: dict[str, str]) -> list[str]:
        out = list(head_lines)
        for indent, text, node_id in self.lines:
            anchor = f"#{anchor_names[node_id]}" if node_id in anchor_names else ""
            text = text.replace("@anchor@", anchor)
            while "@ref:" in text:
                start = text.index("@ref:")
                end = text.index("@", start + 5)
                ref_id = text[start + 5 : end]
                text = text[:start] + f"#{anchor_names[ref_id]}" + text[end + 1 :]
            out.append("  " * indent + text)
        return out


def _anchor_names(nodes: dict[str, _Node], targets: set[str], taken: set[str]) -> dict[str, str]:
    names: dict[str, str] = {}
    for node_id in sorted(targets):
        node = nodes[node_id]
        base = "".join(c for c in (node.name or node.type).lower() if c.isalnum() or c == " ")
        base = "_".join(base.split()[:2]) or "n"
        candidate, n = base, 1
        while candidate in taken:
            n += 1
            candidate = f"{base}{n}"
        taken.add(candidate)
        names[node_id] = candidate
    return names


def _emit_pool(nodes: dict[str, _Node], lane_count: int, forced_anchors: set[str]) -> tuple["_PoolWriter", dict[str, str]]:
    """Run the two-phase emission and return the final writer + anchors."""
    first = _PoolWriter(nodes, lane_count, forced_anchors)
    first.emit_starts()
    unreached = set(nodes) - first.emitted
    if unreached:
        raise SerializationError(f"unreached nodes: {sorted(unreached)}")
    second = _PoolWriter(nodes, lane_count, first.anchor_targets)
    second.emit_starts()
    anchor_names = _anchor_names(nodes, second.anchor_targets, taken=set())
    return second, anchor_names


def serialize(pme: dict, process_name: str = "Process") -> str:
    """Serialize a PME instance to BPCF text (Core or Full as needed)."""
    pools = pme.get("pools", [])
    multi_pool = len(pools) > 1 or any(p.get("lanes") or p.get("elemRefs") for p in pools)

    if not multi_pool:
        nodes = _build_graph(pme)
        writer, anchor_names = _emit_pool(nodes, lane_count=0, forced_anchors=set())
        name = (pools[0].get("name") if pools else "") or process_name
        return "\n".join(writer.render([f"process {name}"], anchor_names)) + "\n"

    sections: list[str] = []
    endpoint_anchor: dict[str, tuple[str, str]] = {}  # elem id -> (pool name, anchor name)
    msg_endpoint_ids = {
        ref
        for mf in pme.get("messageFlows", [])
        for ref in (mf.get("sourceRef"), mf.get("targetRef"))
    }
    for pool in pools:
        lane_names = [lane.get("name", f"Lane {i}") for i, lane in enumerate(pool.get("lanes", []), 1)]
        lane_of = {
            ref: i
            for i, lane in enumerate(pool.get("lanes", []), start=1)
            for ref in lane.get("elemRefs", [])
        }
        members = set(pool.get("elemRefs", [])) | set(lane_of)
        if not members:
            # black-box pool: a bare section so it exists as a message endpoint
            sections.append(f"pool {pool.get('name') or 'Pool'}")
            continue
        nodes = _build_graph(pme, members)
        for node in nodes.values():
            node.lane = lane_of.get(node.id)
        forced = msg_endpoint_ids & members
        writer, anchor_names = _emit_pool(nodes, len(lane_names), forced)
        pool_name = pool.get("name") or "Pool"
        declared = ", ".join(name or "-" for name in lane_names)  # "-" = unnamed lane
        head = [f"pool {pool_name}"] + ([f"  lanes: {declared}"] if lane_names else [])
        sections.append("\n".join(writer.render(head, anchor_names)))
        for elem_id, anchor in anchor_names.items():
            if elem_id in msg_endpoint_ids:
                endpoint_anchor[elem_id] = (pool_name, anchor)

    pool_names = {p["id"]: p.get("name", "Pool") for p in pools}
    msg_lines = []
    for mf in pme.get("messageFlows", []):
        ends = []
        for ref in (mf["sourceRef"], mf["targetRef"]):
            if ref in pool_names:
                ends.append(pool_names[ref])
            elif ref in endpoint_anchor:
                pool_name, anchor = endpoint_anchor[ref]
                ends.append(f"{pool_name}.#{anchor}")
            else:
                raise SerializationError(f"message-flow endpoint {ref!r} not found")
        label = f' "{mf.get("message", "")}"' if mf.get("message") else ""
        msg_lines.append(f"msg{label} :: {ends[0]} -> {ends[1]}")
    return "\n\n".join(sections + (["\n".join(msg_lines)] if msg_lines else [])) + "\n"
