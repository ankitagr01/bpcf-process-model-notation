"""AST node types for BPCF documents.

`lane` on every node is the RESOLVED 1-based lane index (lane
inheritance is applied at parse time); None when the pool has no
lanes. `anchor` is set only on nodes that declare `#name`.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Task:
    label: str
    ttype: str | None = None  # None | "u" | "s" | "m" | ">" | "<"
    anchor: str | None = None
    lane: int | None = None
    lineno: int = 0


@dataclass
class Event:
    kind: str  # "start" | "end" | "intermediate"
    subtype: str | None = None  # None | "msg" | "timer" | "cond"
    label: str = ""
    anchor: str | None = None
    lane: int | None = None
    lineno: int = 0


@dataclass
class Jump:
    target: str  # anchor name without '#'
    lineno: int = 0


@dataclass
class Branch:
    condition: str | None  # None for parallel "-" branches
    body: list = field(default_factory=list)
    lineno: int = 0


@dataclass
class Gateway:
    gsym: str  # "?" | "||" | "?*" | "?="
    name: str = ""
    anchor: str | None = None
    lane: int | None = None
    branches: list[Branch] = field(default_factory=list)
    lineno: int = 0


@dataclass
class Pool:
    name: str
    kind: str = "process"  # "process" (no pool semantics) | "pool"
    lanes: list[str] = field(default_factory=list)
    body: list = field(default_factory=list)  # first element is the start Event (if present)
    lineno: int = 0


@dataclass
class MessageFlow:
    label: str
    source_pool: str
    source_anchor: str | None
    target_pool: str
    target_anchor: str | None
    lineno: int = 0


@dataclass
class Document:
    pools: list[Pool] = field(default_factory=list)
    message_flows: list[MessageFlow] = field(default_factory=list)
