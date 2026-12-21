"""Block-diagram model + SVG rendering for one instance.

Boxes: input ports (left), child instances / processes / assigns (middle,
layered by dependency depth), output ports (right).  Edges are signals.
The same model backs the CLI SVG export; the GUI draws its own scene from
the IR but follows the same layout idea.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field

from .ir import Instance, SourceLoc


@dataclass
class Box:
    id: str
    label: str
    sublabel: str = ""
    kind: str = "instance"  # port_in | port_out | instance | ff | comb | latch | assign
    column: int = 0
    row: int = 0
    loc: SourceLoc = field(default_factory=SourceLoc)
    path: str = ""  # child instance path for drill-down
    x: float = 0.0  # filled by layout()
    y: float = 0.0


@dataclass
class Edge:
    src: str  # box id
    dst: str
    signal: str
    control: bool = False  # clock/reset/enable-like: draw dashed
    points: list[tuple[float, float]] = field(default_factory=list)  # routed
    label_pos: tuple[float, float] = (0.0, 0.0)
    feedback: bool = False


@dataclass
class Diagram:
    title: str
    boxes: list[Box] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)

    def box(self, box_id: str) -> Box | None:
        for b in self.boxes:
            if b.id == box_id:
                return b
        return None


_CONTROL_HINTS = ("clk", "clock", "rst", "reset", "en", "enable", "valid", "ready", "sel")


def _is_control(signal: str) -> bool:
    low = signal.lower()
    return any(h in low for h in _CONTROL_HINTS)


def build_diagram(inst: Instance) -> Diagram:
    diagram = Diagram(title=f"{inst.path} ({inst.module})")
    # producers: signal -> box id ; consumers recorded as edges later
    producer: dict[str, str] = {}
    consumers: list[tuple[str, str]] = []  # (signal, box id)

    for port in inst.ports:
        if port.direction == "in":
            box_id = f"in:{port.name}"
            diagram.boxes.append(
                Box(box_id, port.name, f"in [{port.width}]", "port_in", 0, loc=port.loc)
            )
            producer[port.name] = box_id
    middle: list[Box] = []
    for child in inst.children:
        box_id = f"inst:{child.name}"
        middle.append(
            Box(
                box_id,
                child.name,
                child.module,
                "instance",
                1,
                loc=child.loc,
                path=child.path,
            )
        )
        for conn in child.connections:
            if conn.direction == "out":
                for ref in conn.expr.refs:
                    producer[ref] = box_id
            elif conn.direction == "in":
                for ref in conn.expr.refs:
                    consumers.append((ref, box_id))
    for i, proc in enumerate(inst.processes):
        if proc.kind in ("initial", "final"):
            continue
        kind = {"always_ff": "ff", "always_comb": "comb", "always_latch": "latch"}.get(
            proc.kind, "comb"
        )
        label = proc.kind + (f" @({proc.clock})" if proc.clock else "")
        sub = ", ".join(proc.writes[:4])
        box_id = f"proc:{i}"
        middle.append(Box(box_id, label, sub, kind, 1, loc=proc.loc))
        for write in proc.writes:
            producer.setdefault(write, box_id)
        for read in proc.reads:
            consumers.append((read, box_id))
        if proc.clock:
            consumers.append((proc.clock, box_id))
        if proc.reset:
            consumers.append((proc.reset, box_id))
    for i, assign in enumerate(inst.assigns):
        box_id = f"assign:{i}"
        middle.append(
            Box(box_id, "assign", assign.target, "assign", 1, loc=assign.loc)
        )
        producer.setdefault(assign.target, box_id)
        for ref in assign.value.refs:
            consumers.append((ref, box_id))
    for port in inst.ports:
        if port.direction == "out":
            box_id = f"out:{port.name}"
            diagram.boxes.append(
                Box(box_id, port.name, f"out [{port.width}]", "port_out", 99, loc=port.loc)
            )
            consumers.append((port.name, box_id))

    # layered columns for middle boxes by dependency depth
    box_deps: dict[str, set[str]] = {b.id: set() for b in middle}
    for signal, consumer in consumers:
        src = producer.get(signal)
        if src and consumer in box_deps and src in box_deps and src != consumer:
            box_deps[consumer].add(src)
    # depth on the SCC-condensed graph: feedback loops (control <->
    # datapath) must not inflate columns and leave empty gaps
    scc = _scc(box_deps)
    comp_depth: dict[int, int] = {}

    def depth_of(comp: int, stack: set[int]) -> int:
        if comp in comp_depth:
            return comp_depth[comp]
        if comp in stack:
            return 0
        stack.add(comp)
        deps = {scc[d] for b in box_deps if scc[b] == comp
                for d in box_deps[b] if scc[d] != comp}
        value = 0 if not deps else 1 + max(depth_of(d, stack) for d in deps)
        stack.discard(comp)
        comp_depth[comp] = value
        return value

    for box in middle:
        box.column = 1 + depth_of(scc[box.id], set())
    diagram.boxes.extend(middle)
    max_col = max((b.column for b in middle), default=1)
    for box in diagram.boxes:
        if box.kind == "port_out":
            box.column = max_col + 1
    seen: set[tuple[str, str, str]] = set()
    for signal, consumer in consumers:
        src = producer.get(signal)
        if src is None or src == consumer:
            continue
        key = (src, consumer, signal)
        if key in seen:
            continue
        seen.add(key)
        diagram.edges.append(Edge(src, consumer, signal, control=_is_control(signal)))
    _order_rows(diagram)
    return diagram


def _scc(deps: dict[str, set[str]]) -> dict[str, int]:
    """Tarjan SCC; returns node -> component id."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    comp: dict[str, int] = {}
    counter = [0]

    def visit(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in deps.get(v, ()):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            cid = len(set(comp.values()))
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp[w] = cid
                if w == v:
                    break

    for v in deps:
        if v not in index:
            visit(v)
    return comp


def _order_rows(diagram: Diagram) -> None:
    """Order rows within columns to reduce edge crossings (barycenter).

    A few forward/backward sweeps: each box moves toward the average row
    of its neighbours in the adjacent column.  Deterministic tie-break
    by label keeps the layout stable between runs.
    """
    columns: dict[int, list[Box]] = {}
    for box in diagram.boxes:
        columns.setdefault(box.column, []).append(box)
    for boxes in columns.values():
        boxes.sort(key=lambda b: b.label)
        for i, box in enumerate(boxes):
            box.row = i
    neighbours: dict[str, list[str]] = {b.id: [] for b in diagram.boxes}
    for edge in diagram.edges:
        neighbours[edge.src].append(edge.dst)
        neighbours[edge.dst].append(edge.src)
    by_id = {b.id: b for b in diagram.boxes}
    cols = sorted(columns)
    for _ in range(4):
        for col in cols[1:]:  # forward sweep
            _sort_column(columns[col], neighbours, by_id, col - 1)
        for col in reversed(cols[:-1]):  # backward sweep
            _sort_column(columns[col], neighbours, by_id, col + 1)
    for boxes in columns.values():
        for i, box in enumerate(boxes):
            box.row = i


def _sort_column(boxes, neighbours, by_id, ref_col) -> None:
    def key(box: Box):
        refs = [by_id[n].row for n in neighbours[box.id]
                if by_id[n].column == ref_col]
        bary = sum(refs) / len(refs) if refs else box.row
        return (bary, box.label)

    boxes.sort(key=key)
    for i, box in enumerate(boxes):
        box.row = i


_KIND_FILL = {
    "port_in": "#e8f4e8",
    "port_out": "#f4e8e8",
    "instance": "#e8eef8",
    "ff": "#fff3d6",
    "comb": "#f3e8f8",
    "latch": "#ffe0e0",
    "assign": "#eeeeee",
}

BOX_W, BOX_H, COL_GAP, ROW_GAP, MARGIN = 180, 46, 90, 26, 30


def layout(diagram: Diagram) -> tuple[float, float]:
    """Assign box positions and route edges orthogonally.

    Forward edges (left column -> right column) run through the channel
    between columns, each on its own track so parallel wires do not
    overlap.  Feedback edges (right -> left, e.g. control loops) route
    around the bottom.  Pins are spread along each box side so several
    wires do not share one point.  Returns (width, height).
    """
    cols = max((b.column for b in diagram.boxes), default=0) + 1
    rows = max((b.row for b in diagram.boxes), default=0) + 1
    for box in diagram.boxes:
        box.x = MARGIN + box.column * (BOX_W + COL_GAP)
        box.y = MARGIN + 24 + box.row * (BOX_H + ROW_GAP)
    by_id = {b.id: b for b in diagram.boxes}
    content_bottom = MARGIN + 24 + rows * BOX_H + (rows - 1) * ROW_GAP

    # pin spreading: order edges touching a box side by the other end
    out_edges: dict[str, list[Edge]] = {}
    in_edges: dict[str, list[Edge]] = {}
    for edge in diagram.edges:
        if edge.src in by_id and edge.dst in by_id:
            out_edges.setdefault(edge.src, []).append(edge)
            in_edges.setdefault(edge.dst, []).append(edge)

    def pin_y(box: Box, edges: list[Edge], edge: Edge, other: str) -> float:
        ordered = sorted(edges, key=lambda e: (by_id[getattr(e, other)].row,
                                                e.signal))
        idx = ordered.index(edge)
        n = len(ordered)
        return box.y + BOX_H * (idx + 1) / (n + 1)

    # channel tracks: one x offset per edge crossing each channel
    channel_edges: dict[int, list[Edge]] = {}
    feedback: list[Edge] = []
    for edge in diagram.edges:
        src, dst = by_id.get(edge.src), by_id.get(edge.dst)
        if src is None or dst is None:
            continue
        edge.feedback = dst.column <= src.column
        if edge.feedback:
            feedback.append(edge)
        else:
            channel_edges.setdefault(src.column, []).append(edge)
    track_x: dict[int, float] = {}
    for col, edges in channel_edges.items():
        ordered = sorted(edges, key=lambda e: (by_id[e.src].row, by_id[e.dst].row,
                                                e.signal))
        channel_left = MARGIN + col * (BOX_W + COL_GAP) + BOX_W
        usable = COL_GAP - 24
        for i, edge in enumerate(ordered):
            frac = (i + 1) / (len(ordered) + 1)
            track_x[id(edge)] = channel_left + 12 + usable * frac
    feedback.sort(key=lambda e: (by_id[e.src].column, by_id[e.dst].column, e.signal))

    for edge in diagram.edges:
        src, dst = by_id.get(edge.src), by_id.get(edge.dst)
        if src is None or dst is None:
            continue
        y1 = pin_y(src, out_edges[edge.src], edge, "dst")
        y2 = pin_y(dst, in_edges[edge.dst], edge, "src")
        x1, x2 = src.x + BOX_W, dst.x
        if edge.feedback:
            lane = content_bottom + 18 + feedback.index(edge) * 14
            edge.points = [(x1, y1), (x1 + 14, y1), (x1 + 14, lane),
                           (x2 - 14, lane), (x2 - 14, y2), (x2, y2)]
            edge.label_pos = ((x1 + x2) / 2, lane - 3)
        elif dst.column == src.column + 1 and abs(y1 - y2) < 1:
            edge.points = [(x1, y1), (x2, y2)]
            edge.label_pos = ((x1 + x2) / 2, y1 - 3)
        elif dst.column > src.column + 1:
            # span several columns: travel in a row-gap lane so the long
            # horizontal run does not cross intermediate boxes
            tx = track_x[id(edge)]
            lane_index = sum(
                1 for e in diagram.edges[: diagram.edges.index(edge)]
                if not e.feedback and e.dst == edge.dst)
            offset = (lane_index % 3 - 1) * 5
            if dst.row > 0:
                lane = dst.y - ROW_GAP / 2 + offset
            else:
                lane = dst.y + BOX_H + ROW_GAP / 2 + offset
            edge.points = [(x1, y1), (tx, y1), (tx, lane),
                           (x2 - 14, lane), (x2 - 14, y2), (x2, y2)]
            edge.label_pos = ((tx + x2) / 2, lane - 3)
        else:
            tx = track_x[id(edge)]
            edge.points = [(x1, y1), (tx, y1), (tx, y2), (x2, y2)]
            edge.label_pos = (tx, (y1 + y2) / 2 - 3)
    width = MARGIN * 2 + cols * BOX_W + (cols - 1) * COL_GAP
    height = content_bottom + MARGIN + (18 + len(feedback) * 14 if feedback else 0)
    return width, height


def render_svg(diagram: Diagram) -> str:
    width, height = layout(diagram)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" '
        f'height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}" '
        'font-family="sans-serif" font-size="12">',
        f'<rect width="{width:.0f}" height="{height:.0f}" fill="white"/>',
        f'<text x="{MARGIN}" y="{MARGIN}" font-size="15" font-weight="bold">'
        f"{html.escape(diagram.title)}</text>",
        "<defs><marker id=\"arrow\" viewBox=\"0 0 10 10\" refX=\"9\" refY=\"5\" "
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M0,0 L10,5 L0,10 z" fill="#555"/></marker></defs>',
    ]
    # fan-out junction dots: same source pin feeding several destinations
    fanout: dict[tuple[float, float], int] = {}
    for edge in diagram.edges:
        if edge.points:
            fanout[edge.points[0]] = fanout.get(edge.points[0], 0) + 1
    for edge in diagram.edges:
        if not edge.points:
            continue
        dash = ' stroke-dasharray="4 3"' if edge.control else ""
        color = "#b06030" if edge.feedback else "#555"
        points = " ".join(f"{x:.1f},{y:.1f}" for x, y in edge.points)
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="{color}" '
            f'stroke-width="1.2"{dash} marker-end="url(#arrow)"/>'
        )
    for (x, y), count in fanout.items():
        if count > 1:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="#555"/>')
    for edge in diagram.edges:
        if not edge.points:
            continue
        lx, ly = edge.label_pos
        label = html.escape(edge.signal)
        w = 6.2 * len(edge.signal) + 4
        parts.append(
            f'<rect x="{lx - w / 2:.1f}" y="{ly - 10:.1f}" width="{w:.1f}" '
            'height="13" fill="white" fill-opacity="0.85"/>'
        )
        parts.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" '
            f'font-size="10.5" fill="#333">{label}</text>'
        )
    for box in diagram.boxes:
        fill = _KIND_FILL.get(box.kind, "#ffffff")
        rx = 20 if box.kind.startswith("port") else 4
        parts.append(
            f'<rect x="{box.x:.1f}" y="{box.y:.1f}" width="{BOX_W}" '
            f'height="{BOX_H}" rx="{rx}" fill="{fill}" stroke="#446" '
            'stroke-width="1.2"/>'
        )
        parts.append(
            f'<text x="{box.x + BOX_W / 2:.1f}" y="{box.y + 19:.1f}" '
            f'text-anchor="middle" font-weight="bold">'
            f"{html.escape(box.label)}</text>"
        )
        if box.sublabel:
            parts.append(
                f'<text x="{box.x + BOX_W / 2:.1f}" y="{box.y + 36:.1f}" '
                f'text-anchor="middle" fill="#555">'
                f"{html.escape(box.sublabel)}</text>"
            )
    parts.append("</svg>")
    return "\n".join(parts)


def fsm_svg(fsm) -> str:
    """Simple circular-layout SVG for one FSM (analysis.Fsm)."""
    import math

    states = fsm.states
    n = max(len(states), 1)
    radius = max(120, n * 42)
    size = radius * 2 + 160
    cx = cy = size / 2
    pos: dict[str, tuple[float, float]] = {}
    for i, state in enumerate(states):
        angle = -math.pi / 2 + 2 * math.pi * i / n
        pos[state] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 {size} {size}" font-family="sans-serif" font-size="12">',
        f'<rect width="{size}" height="{size}" fill="white"/>',
        f'<text x="16" y="24" font-size="15" font-weight="bold">'
        f"{html.escape(fsm.name)}</text>",
        "<defs><marker id=\"arrow\" viewBox=\"0 0 10 10\" refX=\"9\" refY=\"5\" "
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M0,0 L10,5 L0,10 z" fill="#555"/></marker></defs>',
    ]
    for tr in fsm.transitions:
        srcs = states if tr.src == "*" else [tr.src]
        for src in srcs:
            if src not in pos or tr.dst not in pos:
                continue
            x1, y1 = pos[src]
            x2, y2 = pos[tr.dst]
            if src == tr.dst:
                parts.append(
                    f'<path d="M{x1 - 14},{y1 - 18} C{x1 - 34},{y1 - 52} '
                    f'{x1 + 34},{y1 - 52} {x1 + 14},{y1 - 18}" fill="none" '
                    f'stroke="#555" marker-end="url(#arrow)"/>'
                )
                label_y = y1 - 54
                label_x = x1
            else:
                parts.append(
                    f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#555" '
                    f'marker-end="url(#arrow)"/>'
                )
                label_x, label_y = (x1 + x2) / 2, (y1 + y2) / 2 - 4
            if tr.cond:
                parts.append(
                    f'<text x="{label_x}" y="{label_y}" text-anchor="middle" '
                    f'fill="#333">{html.escape(tr.cond)}</text>'
                )
    for state in states:
        x, y = pos[state]
        fill = "#e8eef8"
        if state in fsm.unreachable:
            fill = "#dddddd"
        elif state in fsm.dead_end:
            fill = "#ffe0e0"
        elif state == fsm.reset_state:
            fill = "#e8f4e8"
        parts.append(
            f'<rect x="{x - 52}" y="{y - 18}" width="104" height="36" rx="18" '
            f'fill="{fill}" stroke="#446" stroke-width="1.2"/>'
        )
        parts.append(
            f'<text x="{x}" y="{y + 4}" text-anchor="middle" font-weight="bold">'
            f"{html.escape(state)}</text>"
        )
    parts.append("</svg>")
    return "\n".join(parts)
