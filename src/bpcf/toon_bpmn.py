"""BPMN-in-TOON (flat variant): serializer and parser.

No published mapping of BPMN to TOON exists; we define one to give
TOON its best shot as a baseline (RQ3). The flat variant uses TOON's
strength — uniform tabular arrays — exclusively: an `elements` table
and a `flows` edge table, following the TOON spec's
`key[N]{fields}:` header syntax (github.com/toon-format/toon).

Element ids are required for unambiguous flow endpoints (several
gateways in one model are typically unnamed), mirroring how graph
formats with id variants handle this in the PMo dataset.
"""

from __future__ import annotations

ELEMENT_TYPE = {
    # tasks
    "Task": "task", "User": "user", "Service": "service", "Manual": "manual",
    "Send": "send", "Receive": "receive",
    # events
    "StartNoneEvent": "start", "StartEvent": "start", "StartMessageEvent": "start_msg",
    "StartConditionalEvent": "start_cond",
    "EndNoneEvent": "end", "EndEvent": "end",
    "IntermediateMessageEventCatching": "catch_msg",
    "IntermediateTimerEvent": "catch_timer",
    "IntermediateConditionalEvent": "catch_cond",
    # gateways
    "ExclusiveGateway": "xor", "ParallelGateway": "and", "InclusiveGateway": "or",
    "EventBasedGateway": "event_gw", "ComplexGateway": "complex",
}
TYPE_TO_PME = {
    "task": ("task", "Task"), "user": ("task", "User"), "service": ("task", "Service"),
    "manual": ("task", "Manual"), "send": ("task", "Send"), "receive": ("task", "Receive"),
    "start": ("event", "StartNoneEvent"), "start_msg": ("event", "StartMessageEvent"),
    "start_cond": ("event", "StartConditionalEvent"), "end": ("event", "EndNoneEvent"),
    "catch_msg": ("event", "IntermediateMessageEventCatching"),
    "catch_timer": ("event", "IntermediateTimerEvent"),
    "catch_cond": ("event", "IntermediateConditionalEvent"),
    "xor": ("gateway", "ExclusiveGateway"), "and": ("gateway", "ParallelGateway"),
    "or": ("gateway", "InclusiveGateway"), "event_gw": ("gateway", "EventBasedGateway"),
    "complex": ("gateway", "ComplexGateway"),
}


def _cell(value: str) -> str:
    value = value or ""
    if any(c in value for c in ",\n\""):
        return '"' + value.replace('"', '""') + '"'
    return value


def _split_row(line: str) -> list[str]:
    cells, current, quoted = [], [], False
    i = 0
    while i < len(line):
        c = line[i]
        if quoted:
            if c == '"' and i + 1 < len(line) and line[i + 1] == '"':
                current.append('"')
                i += 1
            elif c == '"':
                quoted = False
            else:
                current.append(c)
        elif c == '"':
            quoted = True
        elif c == ",":
            cells.append("".join(current))
            current = []
        else:
            current.append(c)
        i += 1
    cells.append("".join(current))
    return [c.strip() for c in cells]


def serialize_flat(pme: dict, process_name: str = "Process") -> str:
    """PME instance -> TOON-flat text."""
    short_id: dict[str, str] = {}
    rows = []
    lanes_used = any(p.get("lanes") for p in pme.get("pools", []))
    pools_used = bool(pme.get("pools"))

    lane_of: dict[str, str] = {}
    for pool in pme.get("pools", []):
        for ref in pool.get("elemRefs", []):
            lane_of[ref] = pool.get("name", "")
        for lane in pool.get("lanes", []):
            for ref in lane.get("elemRefs", []):
                lane_of[ref] = f"{pool.get('name', '')}/{lane.get('name', '')}"

    counter = 0
    for sublist in ("tasks", "events", "gateways"):
        for el in pme.get(sublist, []):
            counter += 1
            short_id[el["id"]] = f"n{counter}"
            row = [f"n{counter}", ELEMENT_TYPE.get(el.get("type", ""), "task"), _cell(el.get("name", ""))]
            if pools_used:
                row.append(_cell(lane_of.get(el["id"], "")))
            rows.append(",".join(row))

    fields = "id,type,name" + (",lane" if pools_used else "")
    lines = [f"process: {_cell(process_name)}", f"elements[{len(rows)}]{{{fields}}}:"]
    lines += [f"  {r}" for r in rows]

    flow_rows = []
    for flow in pme.get("sequenceFlows", []):
        src, dst = short_id.get(flow["sourceRef"]), short_id.get(flow["targetRef"])
        if src and dst:
            flow_rows.append(f"{src},{dst},{_cell(flow.get('condition', '') or '')}")
    lines.append(f"flows[{len(flow_rows)}]{{from,to,condition}}:")
    lines += [f"  {r}" for r in flow_rows]

    msg_rows = []
    pool_ids = {p["id"]: p.get("name", "") for p in pme.get("pools", [])}
    for mf in pme.get("messageFlows", []):
        ends = [short_id.get(r) or _cell(pool_ids.get(r, r)) for r in (mf["sourceRef"], mf["targetRef"])]
        msg_rows.append(f"{ends[0]},{ends[1]},{_cell(mf.get('message', '') or '')}")
    if msg_rows:
        lines.append(f"messages[{len(msg_rows)}]{{from,to,label}}:")
        lines += [f"  {r}" for r in msg_rows]
    return "\n".join(lines) + "\n"


def parse_flat(text: str) -> tuple[dict, list[str]]:
    """TOON-flat text -> (PME instance, problems). Tolerant of count
    mismatches and unknown sections; problems are recorded, not fatal."""
    problems: list[str] = []
    pme: dict = {"tasks": [], "events": [], "gateways": [], "pools": [], "sequenceFlows": [], "messageFlows": []}
    section = None
    fields: list[str] = []
    id_map: dict[str, str] = {}
    counters: dict[str, int] = {}
    pending_flows: list[tuple[str, str, str, str]] = []

    def new_id(type_name: str) -> str:
        counters[type_name] = counters.get(type_name, 0) + 1
        return f"{type_name}_{counters[type_name]}"

    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("```"):
            continue
        if line.startswith("process:"):
            continue
        header = line.split("[")[0].strip() if "[" in line and line.endswith(":") else None
        if header in ("elements", "flows", "messages"):
            section = header
            fields = _split_row(line[line.index("{") + 1 : line.index("}")]) if "{" in line else []
            continue
        if section is None:
            problems.append(f"line {lineno}: content outside any section")
            continue
        cells = _split_row(line)
        row = dict(zip(fields, cells))
        if len(cells) != len(fields):
            problems.append(f"line {lineno}: {len(cells)} cells for {len(fields)} fields")
        if section == "elements":
            kind, pme_type = TYPE_TO_PME.get(row.get("type", ""), ("task", "Task"))
            if row.get("type") and row["type"] not in TYPE_TO_PME:
                problems.append(f"line {lineno}: unknown element type {row['type']!r}")
            elem_id = new_id(pme_type if kind != "task" else "Task")
            id_map[row.get("id", elem_id)] = elem_id
            record = {"id": elem_id, "name": row.get("name", ""), "type": pme_type}
            pme[kind + "s"].append(record)
        elif section == "flows":
            pending_flows.append(("sequenceFlows", row.get("from", ""), row.get("to", ""), row.get("condition", "")))
        elif section == "messages":
            pending_flows.append(("messageFlows", row.get("from", ""), row.get("to", ""), row.get("label", "")))

    pools_by_name: dict[str, str] = {}

    def pool_ref(name: str) -> str:
        if name not in pools_by_name:
            pools_by_name[name] = new_id("Pool")
            pme["pools"].append({"id": pools_by_name[name], "name": name, "lanes": [], "elemRefs": []})
        return pools_by_name[name]

    for key, src, dst, extra in pending_flows:
        source, target = id_map.get(src), id_map.get(dst)
        if key == "messageFlows":
            # message endpoints may legitimately be pools, referenced by name
            source = source or pool_ref(src)
            target = target or pool_ref(dst)
        if source is None or target is None:
            problems.append(f"flow references unknown id: {src!r} -> {dst!r}")
            continue
        flow = {"id": new_id("SequenceFlow" if key == "sequenceFlows" else "MessageFlow"),
                "sourceRef": source, "targetRef": target}
        if key == "sequenceFlows":
            flow["condition"] = extra
        else:
            flow["message"] = extra
        pme[key].append(flow)
    return pme, problems
