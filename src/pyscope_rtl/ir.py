"""Intermediate representation shared by every view (GUI / CLI / MCP).

Design rule (borrowed from RTLScope): one IR, many views.  Every element
carries a source location so any view can jump back to the source line.
Expressions are deliberately *not* full ASTs: we keep the source text, the
set of referenced signal names, and a constant value when one exists.
That is enough for diagrams, FSM extraction, tracing and lint.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional


@dataclass
class SourceLoc:
    file: str = ""
    line: int = 0
    col: int = 0

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.col}" if self.file else ""


@dataclass
class Diagnostic:
    severity: str  # error | warning | note
    code: str
    message: str
    loc: SourceLoc = field(default_factory=SourceLoc)


@dataclass
class Expr:
    text: str = ""
    refs: list[str] = field(default_factory=list)  # local signal names read
    const: Optional[Any] = None  # int when constant-foldable
    loc: SourceLoc = field(default_factory=SourceLoc)


@dataclass
class Stmt:
    """Simplified statement tree: only control structure is kept."""

    kind: str  # block|list|if|case|for|while|assign|expr|return|break|continue|timed|other
    loc: SourceLoc = field(default_factory=SourceLoc)
    # assign
    target: str = ""
    value: Optional[Expr] = None
    nonblocking: bool = False
    # if / while / for
    cond: Optional[Expr] = None
    then: Optional["Stmt"] = None
    otherwise: Optional["Stmt"] = None
    # case
    case_expr: Optional[Expr] = None
    items: list[tuple[list[Expr], "Stmt"]] = field(default_factory=list)
    default: Optional["Stmt"] = None
    # block / list
    body: list["Stmt"] = field(default_factory=list)
    # expr / other
    expr: Optional[Expr] = None
    text: str = ""


@dataclass
class Port:
    name: str
    direction: str  # in | out | inout | ref
    width: int = 1
    type_name: str = ""
    enum_values: dict[int, str] = field(default_factory=dict)
    loc: SourceLoc = field(default_factory=SourceLoc)


@dataclass
class Signal:
    name: str
    width: int = 1
    type_name: str = ""
    kind: str = "variable"  # variable | net | parameter | localparam | genvar
    const_value: Optional[Any] = None
    enum_values: dict[int, str] = field(default_factory=dict)
    loc: SourceLoc = field(default_factory=SourceLoc)


@dataclass
class PortConn:
    port: str
    direction: str
    expr: Expr = field(default_factory=Expr)


@dataclass
class Process:
    kind: str  # always_ff | always_comb | always_latch | always | initial | final
    clock: str = ""
    clock_edge: str = ""  # posedge | negedge
    reset: str = ""
    reset_edge: str = ""
    sensitivity: list[str] = field(default_factory=list)
    reads: list[str] = field(default_factory=list)
    writes: list[str] = field(default_factory=list)
    # per-assignment dependencies (target + value.refs incl. enclosing
    # if/case conditions) — finer grained than reads x writes
    assignments: list["Assign"] = field(default_factory=list)
    body: Optional[Stmt] = None
    loc: SourceLoc = field(default_factory=SourceLoc)


@dataclass
class Assign:
    target: str
    value: Expr = field(default_factory=Expr)
    loc: SourceLoc = field(default_factory=SourceLoc)


@dataclass
class Instance:
    """One elaborated instance (a node in the hierarchy tree)."""

    name: str  # instance name, e.g. u_ctrl
    module: str  # definition name, e.g. control
    path: str  # hierarchical path, e.g. cpu.u_ctrl
    ports: list[Port] = field(default_factory=list)
    signals: list[Signal] = field(default_factory=list)
    children: list["Instance"] = field(default_factory=list)
    processes: list[Process] = field(default_factory=list)
    assigns: list[Assign] = field(default_factory=list)
    connections: list[PortConn] = field(default_factory=list)  # how parent wired us
    parameters: dict[str, Any] = field(default_factory=dict)
    loc: SourceLoc = field(default_factory=SourceLoc)  # instantiation site
    def_loc: SourceLoc = field(default_factory=SourceLoc)  # module definition

    def signal(self, name: str) -> Optional[Signal]:
        for s in self.signals:
            if s.name == name:
                return s
        return None

    def port(self, name: str) -> Optional[Port]:
        for p in self.ports:
            if p.name == name:
                return p
        return None

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def find(self, path: str) -> Optional["Instance"]:
        for inst in self.walk():
            if inst.path == path:
                return inst
        return None


@dataclass
class Design:
    tops: list[Instance] = field(default_factory=list)
    definitions: list[str] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    files: list[str] = field(default_factory=list)

    @property
    def top(self) -> Optional[Instance]:
        return self.tops[0] if self.tops else None

    def all_instances(self):
        for t in self.tops:
            yield from t.walk()

    def find_instance(self, path: str) -> Optional[Instance]:
        for t in self.tops:
            found = t.find(path)
            if found is not None:
                return found
        return None

    def enum_map(self) -> dict[str, dict[int, str]]:
        """hierarchical signal path -> {value: enum name} for waveform display."""
        out: dict[str, dict[int, str]] = {}
        for inst in self.all_instances():
            for s in inst.signals:
                if s.enum_values:
                    out[f"{inst.path}.{s.name}"] = dict(s.enum_values)
            for p in inst.ports:
                if p.enum_values:
                    out[f"{inst.path}.{p.name}"] = dict(p.enum_values)
        return out

    def to_dict(self) -> dict:
        return asdict(self)
