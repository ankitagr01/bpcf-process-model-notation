"""Tests for the BPCF parser and element extractor."""

import pytest

from bpcf import BPCFParseError, extract_elements, parse

CORE_EXAMPLE = """\
process VacationRequest

  start Vacation request submitted
  T#review Review vacation request
  ? "Is information complete?"
    "No, missing info":
      T Correct and resubmit request
      -> #review
    "Yes, complete":
      ? "Is request approved?"
        "Approved": E Notify employee: approved
        "Rejected": E Notify employee: rejected
"""

FULL_EXAMPLE = """\
pool VacationProcess
  lanes: Employee, Manager, HR

  start Submit vacation request
  Tu#review[2] Review request
  ? "Decision?"
    "Approved":
      Ts[3] Record approved leave
      E[1] Notify employee: approved
    "Rejected":
      E[1] Notify employee: rejected
    "Needs info":
      T[1] Provide missing information
      -> #review

pool HRSystem
  start(msg) Approval notification received
  T#update Update leave balance
  E Balance updated

msg "Approval notification" :: VacationProcess.#review -> HRSystem
"""


def flows_by_labels(extraction):
    """Map element ids to names and return flow (source, target, condition) triples."""
    names = {}
    for key in ("tasks", "events", "gateways"):
        for el in extraction[key]:
            names[el["id"]] = el["name"] or el["type"]
    return {
        (names[f["sourceRef"]], names[f["targetRef"]], f["condition"])
        for f in extraction["sequenceFlows"]
    }


class TestCoreParsing:
    def test_vacation_example_parses_strict(self):
        result = parse(CORE_EXAMPLE)
        assert result.strict_ok
        pool = result.document.pools[0]
        assert pool.name == "VacationRequest"
        assert pool.body[0].kind == "start"

    def test_element_counts(self):
        ex = extract_elements(parse(CORE_EXAMPLE).document)
        assert len(ex["tasks"]) == 2
        assert len(ex["gateways"]) == 2  # all branches terminate -> no implicit joins
        assert len(ex["events"]) == 3  # start + 2 ends
        assert not ex["errors"]

    def test_loop_edge_resolves_backward(self):
        ex = extract_elements(parse(CORE_EXAMPLE).document)
        flows = flows_by_labels(ex)
        assert ("Correct and resubmit request", "Review vacation request", "") in flows

    def test_branch_conditions_on_flows(self):
        ex = extract_elements(parse(CORE_EXAMPLE).document)
        flows = flows_by_labels(ex)
        assert ("Is information complete?", "Correct and resubmit request", "No, missing info") in flows
        assert ("Is request approved?", "Notify employee: approved", "Approved") in flows

    def test_inline_branch_label_keeps_colons(self):
        ex = extract_elements(parse(CORE_EXAMPLE).document)
        labels = {e["name"] for e in ex["events"]}
        assert "Notify employee: approved" in labels


class TestJoinSemantics:
    def test_implicit_join_materialized(self):
        text = """\
process P
  start go
  ? "Branch?"
    "a": T Do A
    "b": T Do B
  T Continue
  E done
"""
        ex = extract_elements(parse(text).document)
        # split + materialized join
        assert len(ex["gateways"]) == 2
        join = [g for g in ex["gateways"] if g["name"] == ""][0]
        assert join["type"] == "ExclusiveGateway"
        flows = flows_by_labels(ex)
        assert ("Do A", "ExclusiveGateway", "") in flows
        assert ("Do B", "ExclusiveGateway", "") in flows
        assert ("ExclusiveGateway", "Continue", "") in flows

    def test_single_surviving_branch_needs_no_join(self):
        text = """\
process P
  start go
  ? "Branch?"
    "a": T Do A
    "b": E stop
  T Continue
  E done
"""
        ex = extract_elements(parse(text).document)
        assert len(ex["gateways"]) == 1
        flows = flows_by_labels(ex)
        assert ("Do A", "Continue", "") in flows

    def test_empty_branch_passes_through(self):
        text = """\
process P
  start go
  ? "Need extra step?"
    "yes": T Extra step
    "no":
  T Continue
  E done
"""
        ex = extract_elements(parse(text).document)
        flows = flows_by_labels(ex)
        # the empty branch flows from the split directly into the join
        join_flows = [f for f in flows if f[2] == "no"]
        assert len(join_flows) == 1

    def test_parallel_branches_with_dash(self):
        text = """\
process P
  start go
  ||
    - T Left
    - T Right
  T Merge done
  E end
"""
        ex = extract_elements(parse(text).document)
        types = [g["type"] for g in ex["gateways"]]
        assert types == ["ParallelGateway", "ParallelGateway"]
        flows = flows_by_labels(ex)
        assert ("Left", "ParallelGateway", "") in flows
        assert ("Right", "ParallelGateway", "") in flows


class TestJumps:
    def test_forward_jump(self):
        text = """\
process P
  start go
  ? "Skip?"
    "yes": -> #finish
    "no": T Work hard
  T#finish Finish up
  E done
"""
        ex = extract_elements(parse(text).document)
        flows = flows_by_labels(ex)
        assert ("Skip?", "Finish up", "yes") in flows
        assert ("Work hard", "Finish up", "") in flows
        assert not ex["errors"]

    def test_jump_to_gateway_anchor(self):
        text = """\
process P
  start go
  ?#recheck "Valid?"
    "yes": E done
    "no":
      T Fix it
      -> #recheck
"""
        ex = extract_elements(parse(text).document)
        flows = flows_by_labels(ex)
        assert ("Fix it", "Valid?", "") in flows

    def test_undefined_anchor_reported(self):
        text = """\
process P
  start go
  T Step
  -> #nowhere
"""
        ex = extract_elements(parse(text).document)
        assert any("undefined anchor" in e for e in ex["errors"])


class TestFullProfile:
    def test_full_example_parses_strict(self):
        result = parse(FULL_EXAMPLE)
        assert result.strict_ok, (result.errors, result.repairs)
        assert len(result.document.pools) == 2
        assert result.document.pools[0].lanes == ["Employee", "Manager", "HR"]

    def test_lane_inheritance(self):
        result = parse(FULL_EXAMPLE)
        ex = extract_elements(result.document)
        by_name = {t["name"]: t for t in ex["tasks"]}
        # start has no tag -> lane 1; review tagged [2]
        start = [e for e in ex["events"] if e["type"] == "StartNoneEvent"][0]
        assert start["lane"] == "Employee"
        assert by_name["Review request"]["lane"] == "Manager"
        # branch body resets to gateway context (Manager), then [3] switches
        assert by_name["Record approved leave"]["lane"] == "HR"
        # "Needs info" branch resets to gateway lane, then [1]
        assert by_name["Provide missing information"]["lane"] == "Employee"

    def test_typed_tasks(self):
        ex = extract_elements(parse(FULL_EXAMPLE).document)
        types = {t["name"]: t["type"] for t in ex["tasks"]}
        assert types["Review request"] == "User"
        assert types["Record approved leave"] == "Service"

    def test_message_flow_endpoints(self):
        ex = extract_elements(parse(FULL_EXAMPLE).document)
        assert len(ex["messageFlows"]) == 1
        mf = ex["messageFlows"][0]
        # source = anchored node in pool 1, target = pool-level reference
        review_id = [t["id"] for t in ex["tasks"] if t["name"] == "Review request"][0]
        hr_pool_id = [p["id"] for p in ex["pools"] if p["name"] == "HRSystem"][0]
        assert mf["sourceRef"] == review_id
        assert mf["targetRef"] == hr_pool_id
        assert not ex["errors"]

    def test_message_start_event_type(self):
        ex = extract_elements(parse(FULL_EXAMPLE).document)
        types = {e["type"] for e in ex["events"]}
        assert "StartMessageEvent" in types

    def test_or_gateway_and_intermediate_event(self):
        text = """\
process P
  start go
  I(timer) Wait two days
  ?* "Which channels?"
    "email": T Send email
    "post": T Send letter
  E done
"""
        ex = extract_elements(parse(text).document)
        assert ex["gateways"][0]["type"] == "InclusiveGateway"
        assert ex["events"][1]["type"] == "IntermediateTimerEvent"


class TestStrictVsTolerant:
    def test_strict_raises_on_unknown_line(self):
        with pytest.raises(BPCFParseError):
            parse("process P\n  start go\n  banana banana\n  E done\n")

    def test_single_branch_gateway_is_if_then(self):
        text = """\
process P
  start go
  ? "Needs review?"
    "yes": T Review it
  T Publish
  E done
"""
        result = parse(text)
        assert result.strict_ok
        ex = extract_elements(result.document)
        flows = flows_by_labels(ex)
        # then-branch and implied-else merge at a materialized join,
        # which continues to the next node — proper BPMN if-then shape
        assert ("Review it", "ExclusiveGateway", "") in flows
        assert ("Needs review?", "ExclusiveGateway", "") in flows
        assert ("ExclusiveGateway", "Publish", "") in flows

    def test_unquoted_gateway_label(self):
        text = """\
process P
  start go
  || Prepare order
    - T Cook food
    - T Pour drinks
  E done
"""
        result = parse(text)
        assert result.strict_ok
        ex = extract_elements(result.document)
        assert ex["gateways"][0]["name"] == "Prepare order"

    def test_code_fences_are_transport_noise(self):
        # fences are stripped silently in both modes (parity with how
        # baseline adapters strip fences before conversion)
        fenced = "```bpcf\n" + CORE_EXAMPLE + "```\n"
        result = parse(fenced)
        assert result.strict_ok

    def test_inline_gateway_after_branch_condition(self):
        text = """\
process P
  start go
  ? "First?"
    "yes": ? "Second?"
      "a": T Do A
      "b": T Do B
    "no": E stop
  E done
"""
        result = parse(text)
        assert result.strict_ok, (result.errors, result.repairs)
        ex = extract_elements(result.document)
        flows = flows_by_labels(ex)
        assert ("First?", "Second?", "yes") in flows
        assert ("Second?", "Do A", "a") in flows

    def test_camelcase_anchor(self):
        text = "process P\n  start go\n  T#checkProduct Check product\n  -> #checkProduct\n"
        result = parse(text)
        assert result.strict_ok

    def test_tolerant_missing_header(self):
        headless = "\n".join(CORE_EXAMPLE.splitlines()[1:]).replace("  start", "start", 1)
        # de-indent everything by one level to be a level-0 fragment
        headless = "\n".join(
            line[2:] if line.startswith("  ") else line for line in headless.splitlines()
        )
        result = parse(headless, tolerant=True)
        assert result.ok
        assert result.document.pools[0].name == "Process"

    def test_tolerant_tabs_and_odd_indent(self):
        text = "process P\n\tstart go\n   T Step one\n  E done\n"
        result = parse(text, tolerant=True)
        assert result.ok
        assert any("tab" in r for r in result.repairs)
        assert any("odd indent" in r for r in result.repairs)

    def test_tolerant_records_unknown_lines_as_errors(self):
        result = parse("process P\n  start go\n  banana\n  E done\n", tolerant=True)
        assert not result.ok
        assert any("unparseable" in e for e in result.errors)


class TestToonFlat:
    def test_roundtrip_all_pmo_models(self):
        import json
        from pathlib import Path
        from collections import Counter

        from bpcf.toon_bpmn import parse_flat, serialize_flat
        from bpcf.pme_similarity import flow_strings

        paths = sorted(Path("data/pmo_dataset/pme").glob("*.json"))
        if not paths:
            pytest.skip("PMo dataset not present; run data/fetch_data.py to enable this test")
        checked = 0
        for path in paths:
            ref = json.loads(path.read_text())
            parsed, problems = parse_flat(serialize_flat(ref, path.stem))
            assert not problems, (path.stem, problems[:3])
            for key in ("tasks", "events", "gateways"):
                ref_set = Counter((e.get("name", ""), e.get("type", "")) for e in ref[key])
                gen_set = Counter((e.get("name", ""), e.get("type", "")) for e in parsed[key])
                assert ref_set == gen_set, (path.stem, key)
            assert Counter(flow_strings(ref, "sequenceFlows", False)) == Counter(
                flow_strings(parsed, "sequenceFlows", False)
            ), (path.stem, "flows")
            checked += 1
        assert checked == 55
