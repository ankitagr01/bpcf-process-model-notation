"""BPCF reference parser.

Line-based recursive-descent parser for the BPCF-Core and BPCF-Full
grammars (see spec/*.ebnf). One parser handles both profiles; profile
conformance is a property of the document, not the parser.

Two modes:
- strict (default): any deviation is a parse error.
- tolerant: recoverable deviations (code fences, tabs, odd indents,
  unparseable lines) are repaired or skipped; every intervention is
  recorded in ParseResult.repairs. Used to score LLM output under
  "repaired validity" separately from "strict validity".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .ast import Branch, Document, Event, Gateway, Jump, MessageFlow, Pool, Task

INDENT_WIDTH = 2

_ANCHOR = r"(?:#(?P<anchor>[A-Za-z][A-Za-z0-9_]*))?"
_LANE = r"(?:\[(?P<lane>[1-9][0-9]*)\])?"

RE_PROCESS = re.compile(r"^process\s+(?P<name>.+?)\s*$")
RE_POOL = re.compile(r"^pool\s+(?P<name>.+?)\s*$")
RE_LANES = re.compile(r"^lanes:\s*(?P<names>.+?)\s*$")
RE_START = re.compile(rf"^start(?:\((?P<subtype>msg|timer|cond)\))?{_ANCHOR}{_LANE}(?:\s+(?P<label>.*))?$")
RE_TASK = re.compile(rf"^T(?P<ttype>[usm><])?{_ANCHOR}{_LANE}\s+(?P<label>.+)$")
RE_GATEWAY = re.compile(
    rf"^(?P<gsym>\|\||\?[*=c]?){_ANCHOR}{_LANE}(?:\s+(?:\"(?P<name>[^\"]*)\"|(?P<uname>\S.*?)))?\s*$"
)
RE_IEVENT = re.compile(rf"^I\((?P<subtype>msg|timer|cond)\){_ANCHOR}{_LANE}(?:\s+(?P<label>.*))?$")
RE_END = re.compile(rf"^E{_ANCHOR}{_LANE}(?:\s+(?P<label>.*))?$")
RE_JUMP = re.compile(r"^->\s*#(?P<target>[A-Za-z][A-Za-z0-9_]*)\s*$")
RE_QBRANCH = re.compile(r"^\"(?P<condition>[^\"]*)\"\s*:\s*(?P<inline>.+)?$")
RE_DBRANCH = re.compile(r"^-(?!>)\s*:?\s*(?P<inline>.+)?$")
RE_MSG = re.compile(
    r"^msg(?:\s+\"(?P<label>[^\"]*)\")?\s*::\s*(?P<src>.+?)\s*->\s*(?P<dst>.+?)\s*$"
)
RE_ENDPOINT = re.compile(r"^(?P<pool>[^.]+?)\s*(?:\.\s*#(?P<anchor>[A-Za-z][A-Za-z0-9_]*))?$")
RE_FENCE = re.compile(r"^\s*```")


class BPCFParseError(ValueError):
    """Raised in strict mode on the first unrecoverable deviation."""


@dataclass
class ParseResult:
    document: Document
    errors: list[str] = field(default_factory=list)
    repairs: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def strict_ok(self) -> bool:
        return not self.errors and not self.repairs


@dataclass
class _Line:
    indent: int  # indentation level (units of INDENT_WIDTH)
    text: str
    lineno: int


class _Parser:
    def __init__(self, tolerant: bool):
        self.tolerant = tolerant
        self.errors: list[str] = []
        self.repairs: list[str] = []
        self.lines: list[_Line] = []
        self.pos = 0

    # -- diagnostics ------------------------------------------------

    def _fail(self, lineno: int, message: str) -> None:
        note = f"line {lineno}: {message}"
        if not self.tolerant:
            raise BPCFParseError(note)
        self.errors.append(note)

    def _repair(self, lineno: int, message: str) -> None:
        note = f"line {lineno}: {message}"
        if not self.tolerant:
            raise BPCFParseError(note)
        self.repairs.append(note)

    # -- lexing -----------------------------------------------------

    def lex(self, text: str) -> None:
        for lineno, raw in enumerate(text.splitlines(), start=1):
            if RE_FENCE.match(raw):
                # transport noise, not format syntax — stripped silently in
                # both modes (baseline adapters strip fences equally)
                continue
            if not raw.strip():
                continue
            line = raw
            if "\t" in line:
                self._repair(lineno, "tab replaced by two spaces")
                line = line.replace("\t", "  ")
            spaces = len(line) - len(line.lstrip(" "))
            if spaces % INDENT_WIDTH:
                self._repair(lineno, f"odd indent of {spaces} rounded down")
            self.lines.append(_Line(spaces // INDENT_WIDTH, line.strip(), lineno))

    # -- helpers ----------------------------------------------------

    def _peek(self) -> _Line | None:
        return self.lines[self.pos] if self.pos < len(self.lines) else None

    def _next(self) -> _Line:
        line = self.lines[self.pos]
        self.pos += 1
        return line

    @staticmethod
    def _lane_of(m: re.Match, ctx: int | None) -> int | None:
        return int(m["lane"]) if m["lane"] else ctx

    # -- document ---------------------------------------------------

    def parse(self, text: str) -> Document:
        self.lex(text)
        doc = Document()
        while (line := self._peek()) is not None:
            if line.indent != 0:
                self._fail(line.lineno, f"unexpected indent at top level: {line.text!r}")
                self._next()
                continue
            if m := RE_PROCESS.match(line.text):
                self._next()
                doc.pools.append(self._parse_pool(m["name"], line.lineno, has_lanes=False))
            elif m := RE_POOL.match(line.text):
                self._next()
                doc.pools.append(self._parse_pool(m["name"], line.lineno, has_lanes=True))
            elif m := RE_MSG.match(line.text):
                self._next()
                doc.message_flows.append(self._parse_msg(m, line.lineno))
            elif not doc.pools:
                # LLMs sometimes omit the header line entirely.
                self._repair(line.lineno, "missing 'process' header; implicit process added")
                doc.pools.append(self._parse_pool("Process", line.lineno, has_lanes=False, implicit=True))
            else:
                self._fail(line.lineno, f"unparseable top-level line: {line.text!r}")
                self._next()
        if not doc.pools:
            self._fail(0, "empty document")
        return doc

    def _parse_msg(self, m: re.Match, lineno: int) -> MessageFlow:
        src = RE_ENDPOINT.match(m["src"])
        dst = RE_ENDPOINT.match(m["dst"])
        if not src or not dst:
            self._fail(lineno, f"bad message-flow endpoint: {m.group(0)!r}")
        return MessageFlow(
            label=m["label"] or "",
            source_pool=(src["pool"].strip() if src else m["src"]),
            source_anchor=(src["anchor"] if src else None),
            target_pool=(dst["pool"].strip() if dst else m["dst"]),
            target_anchor=(dst["anchor"] if dst else None),
            lineno=lineno,
        )

    # -- pool / process body ----------------------------------------

    def _parse_pool(self, name: str, lineno: int, has_lanes: bool, implicit: bool = False) -> Pool:
        pool = Pool(name=name, kind="pool" if has_lanes else "process", lineno=lineno)
        body_level = 0 if implicit else 1

        line = self._peek()
        if has_lanes and line and line.indent == body_level and (m := RE_LANES.match(line.text)):
            # "-" declares an unnamed lane (kept for BPMN fidelity)
            pool.lanes = [("" if n.strip() == "-" else n.strip()) for n in m["names"].split(",") if n.strip()]
            self._next()
            line = self._peek()

        lane_ctx: int | None = 1 if pool.lanes else None
        if line and line.indent == body_level and (m := RE_START.match(line.text)):
            self._next()
            lane_ctx = self._lane_of(m, lane_ctx)
            pool.body.append(
                Event("start", m["subtype"], (m["label"] or "").strip(), m["anchor"], lane_ctx, line.lineno)
            )
        elif pool.kind == "process":
            # a plain process must begin with its start event; pools may
            # legitimately start from a message-receiving task instead
            self._repair(line.lineno if line else lineno, f"process {name!r} has no start event")

        nodes, _ = self._parse_seq(body_level, lane_ctx)
        pool.body.extend(nodes)
        # an empty body is legal only for a black-box pool (message endpoint)
        if len(pool.body) <= 1 and not (pool.kind == "pool" and not pool.body):
            self._fail(lineno, f"{pool.kind} {name!r} has an empty body")
        return pool

    def _parse_seq(self, level: int, lane_ctx: int | None) -> tuple[list, int | None]:
        """Parse consecutive nodes at `level`. Returns (nodes, final lane context)."""
        nodes: list = []
        while (line := self._peek()) is not None:
            if line.indent < level:
                break
            if line.indent > level:
                self._repair(line.lineno, f"over-indented line treated as level {level}: {line.text!r}")
                line = _Line(level, line.text, line.lineno)
                self.lines[self.pos] = line
            node, lane_ctx, stop = self._parse_node(line, level, lane_ctx)
            if stop:
                break
            if node is not None:
                nodes.append(node)
        return nodes, lane_ctx

    def _parse_node(self, line: _Line, level: int, lane_ctx: int | None):
        """Returns (node | None, lane_ctx, stop). Consumes the line unless stopping."""
        text = line.text
        if RE_PROCESS.match(text) or RE_POOL.match(text) or RE_MSG.match(text):
            return None, lane_ctx, True  # next top-level construct

        if m := RE_JUMP.match(text):
            self._next()
            return Jump(m["target"], lineno=line.lineno), lane_ctx, False
        if m := RE_GATEWAY.match(text):
            self._next()
            return self._parse_gateway(m, line, level, lane_ctx)
        if m := RE_TASK.match(text):
            self._next()
            lane_ctx = self._lane_of(m, lane_ctx)
            return Task(m["label"].strip(), m["ttype"], m["anchor"], lane_ctx, line.lineno), lane_ctx, False
        if m := RE_IEVENT.match(text):
            self._next()
            lane_ctx = self._lane_of(m, lane_ctx)
            return (
                Event("intermediate", m["subtype"], (m["label"] or "").strip(), m["anchor"], lane_ctx, line.lineno),
                lane_ctx,
                False,
            )
        if m := RE_END.match(text):
            self._next()
            lane_ctx = self._lane_of(m, lane_ctx)
            return Event("end", None, (m["label"] or "").strip(), m["anchor"], lane_ctx, line.lineno), lane_ctx, False

        self._fail(line.lineno, f"unparseable line: {text!r}")
        self._next()
        return None, lane_ctx, False

    def _parse_gateway(self, m: re.Match, line: _Line, level: int, lane_ctx: int | None):
        lane_ctx = self._lane_of(m, lane_ctx)
        name = m["name"] if m["name"] is not None else (m["uname"] or "")
        gw = Gateway(m["gsym"], name, m["anchor"], lane_ctx, lineno=line.lineno)
        parallel = m["gsym"] == "||"

        while (nxt := self._peek()) is not None and nxt.indent == level + 1:
            bm = RE_DBRANCH.match(nxt.text) if parallel else RE_QBRANCH.match(nxt.text)
            if bm is None:
                # Tolerate the wrong branch marker for the gateway type.
                alt = RE_QBRANCH.match(nxt.text) if parallel else RE_DBRANCH.match(nxt.text)
                if alt is None:
                    break  # not a branch — gateway block ends (strict error caught below)
                self._repair(nxt.lineno, f"branch marker does not match gateway type {gw.gsym!r}")
                bm = alt
            self._next()
            condition = None if parallel else (bm.groupdict().get("condition") or "")
            branch = Branch(condition=condition, lineno=nxt.lineno)
            branch_ctx = lane_ctx  # branches start from the gateway's lane context
            if inline := bm["inline"]:
                node, branch_ctx, _ = self._parse_inline(inline, nxt.lineno, level + 1, branch_ctx)
                if node is not None:
                    branch.body.append(node)
            body, _ = self._parse_seq(level + 2, branch_ctx)
            branch.body.extend(body)
            gw.branches.append(branch)

        # A gateway with NO branch block is an explicit join/merge marker
        # (needed for loop heads). A single branch is an if-then: the
        # implied else falls through to the gateway's continuation.
        return gw, lane_ctx, False

    def _parse_inline(self, text: str, lineno: int, level: int, lane_ctx: int | None):
        line = _Line(level, text.strip(), lineno)
        if m := RE_GATEWAY.match(line.text):
            # inline gateway after a branch condition: its branch block
            # follows on the next lines, indented one past the branch line
            return self._parse_gateway(m, line, level, lane_ctx)
        node, lane_ctx, _ = self._parse_node_inline_dispatch(line, lane_ctx)
        return node, lane_ctx, False

    def _parse_node_inline_dispatch(self, line: _Line, lane_ctx: int | None):
        # Same node grammar as _parse_node but without consuming from the stream.
        text = line.text
        if m := RE_JUMP.match(text):
            return Jump(m["target"], lineno=line.lineno), lane_ctx, False
        if m := RE_TASK.match(text):
            lane_ctx = self._lane_of(m, lane_ctx)
            return Task(m["label"].strip(), m["ttype"], m["anchor"], lane_ctx, line.lineno), lane_ctx, False
        if m := RE_IEVENT.match(text):
            lane_ctx = self._lane_of(m, lane_ctx)
            return (
                Event("intermediate", m["subtype"], (m["label"] or "").strip(), m["anchor"], lane_ctx, line.lineno),
                lane_ctx,
                False,
            )
        if m := RE_END.match(text):
            lane_ctx = self._lane_of(m, lane_ctx)
            return Event("end", None, (m["label"] or "").strip(), m["anchor"], lane_ctx, line.lineno), lane_ctx, False
        self._fail(line.lineno, f"unparseable inline node: {text!r}")
        return None, lane_ctx, False


def parse(text: str, tolerant: bool = False) -> ParseResult:
    """Parse BPCF text. Strict mode raises BPCFParseError on the first
    deviation; tolerant mode repairs/skips and records everything."""
    parser = _Parser(tolerant=tolerant)
    document = parser.parse(text)
    return ParseResult(document=document, errors=parser.errors, repairs=parser.repairs)
