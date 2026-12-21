"""Waveform "why?" tracing: explain a signal value at a time.

Given a design, a waveform, a signal and a cursor time, walk the
dependency graph backwards: for each driver, show its value at the
moment that mattered (just before the clock edge for registers, at the
change time for combinational logic), then recurse.  The result is a
tree a designer can read top-down as "this became X because ...".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .analysis import DepEdge, build_dep_graph, registers
from .ir import Design
from .wave import Waveform


@dataclass
class WhyNode:
    signal: str
    value: Optional[str] = None
    changed_at: Optional[int] = None
    prev_value: Optional[str] = None
    kind: str = ""  # register | comb | input | unknown
    clock: str = ""
    edge_kind: str = ""  # how the parent depends on this node
    loc: str = ""
    note: str = ""
    drivers: list["WhyNode"] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "signal": self.signal,
            "value": self.value,
            "changed_at": self.changed_at,
            "prev_value": self.prev_value,
            "kind": self.kind,
            "clock": self.clock,
            "edge_kind": self.edge_kind,
            "loc": self.loc,
            "note": self.note,
            "drivers": [d.to_dict() for d in self.drivers],
        }


def _last_change(wave: Waveform, signal: str, time: int):
    """(changed_at, value, prev_value) for the last change at/before time."""
    sig = wave.get_signal(signal)
    if sig is None:
        return None, None, None
    changed_at = value = prev = None
    for t, v in sig.changes:
        if t > time:
            break
        prev, changed_at, value = value, t, v
    return changed_at, value, prev


def explain(
    design: Design,
    wave: Waveform,
    signal: str,
    time: int,
    depth: int = 4,
    max_drivers: int = 12,
) -> WhyNode:
    """Explain why ``signal`` has its value at ``time`` (waveform units)."""
    edges = build_dep_graph(design)
    by_dst: dict[str, list[DepEdge]] = {}
    for e in edges:
        by_dst.setdefault(e.dst, []).append(e)
    regs = registers(design)

    def build(sig: str, at: int, level: int, seen: frozenset,
              edge_kind: str = "", loc: str = "") -> WhyNode:
        changed_at, value, prev = _last_change(wave, sig, at)
        node = WhyNode(
            signal=sig, value=value, changed_at=changed_at,
            prev_value=prev, edge_kind=edge_kind, loc=loc,
        )
        if sig in regs:
            node.kind = "register"
            node.clock = regs[sig]
        elif by_dst.get(sig):
            node.kind = "comb"
        elif wave.get_signal(sig) is not None:
            node.kind = "input"
        else:
            node.kind = "unknown"
            node.note = "波形に無い信号"
        if level >= depth:
            node.note = node.note or "深さ上限"
            return node
        if (sig, changed_at) in seen:
            node.note = "循環のため停止"
            return node
        seen = seen | {(sig, changed_at)}
        # Moment that decided the current value: just before the change
        # for registers (inputs sampled at the edge), at the change for
        # combinational logic.
        base = changed_at if changed_at is not None else at
        seen_src: set[str] = set()
        for e in by_dst.get(sig, []):
            if e.src in seen_src:
                continue
            seen_src.add(e.src)
            if len(node.drivers) >= max_drivers:
                node.note = f"ドライバが多いため{max_drivers}件で打ち切り"
                break
            at_driver = base - 1 if e.kind == "ff" and base > 0 else base
            node.drivers.append(
                build(e.src, at_driver, level + 1, seen,
                      edge_kind=e.kind,
                      loc=f"{e.loc.file}:{e.loc.line}" if e.loc.file else "")
            )
        return node

    return build(signal, time, 0, frozenset())


def format_text(node: WhyNode, unit: str = "") -> str:
    lines: list[str] = []

    def fmt(n: WhyNode, indent: str, is_last: bool, root: bool = False):
        branch = "" if root else ("└─ " if is_last else "├─ ")
        val = n.value if n.value is not None else "?"
        head = f"{indent}{branch}{n.signal} = {val}"
        if n.prev_value is not None and n.changed_at is not None:
            head += f"  ({n.prev_value} → {val} @ {n.changed_at}{unit})"
        elif n.changed_at is not None:
            head += f"  (@ {n.changed_at}{unit})"
        tags = []
        if n.kind == "register":
            tags.append(f"reg, clk={n.clock}" if n.clock else "reg")
        elif n.kind:
            tags.append(n.kind)
        if n.edge_kind and not root:
            tags.append(f"via {n.edge_kind}")
        if tags:
            head += "  [" + ", ".join(tags) + "]"
        if n.loc:
            head += f"  {n.loc}"
        if n.note:
            head += f"  ※{n.note}"
        lines.append(head)
        child_indent = indent + ("" if root else ("   " if is_last else "│  "))
        for i, d in enumerate(n.drivers):
            fmt(d, child_indent, i == len(n.drivers) - 1)

    fmt(node, "", True, root=True)
    return "\n".join(lines)
