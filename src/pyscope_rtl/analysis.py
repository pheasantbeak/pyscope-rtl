"""Analyses over the IR: FSM extraction, trace/cone, pipeline depth,
CDC crossings and lint.  Everything here is a pure function of the IR so
GUI, CLI and MCP all report identical results.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Optional

from .ir import Design, Instance, SourceLoc, Stmt

# ------------------------------------------------------------------ FSM


@dataclass
class Transition:
    src: str  # state name, or "*" for default arm
    dst: str
    cond: str = ""
    loc: SourceLoc = field(default_factory=SourceLoc)


@dataclass
class Fsm:
    instance_path: str
    state_signal: str
    next_signal: str = ""
    clock: str = ""
    reset: str = ""
    reset_state: str = ""
    states: list[str] = field(default_factory=list)
    transitions: list[Transition] = field(default_factory=list)
    state_outputs: dict[str, list[str]] = field(default_factory=dict)
    unreachable: list[str] = field(default_factory=list)
    dead_end: list[str] = field(default_factory=list)
    loc: SourceLoc = field(default_factory=SourceLoc)

    @property
    def name(self) -> str:
        return f"{self.instance_path}.{self.state_signal}"


def _walk_stmts(stmt: Optional[Stmt]):
    if stmt is None:
        return
    yield stmt
    for sub in stmt.body:
        yield from _walk_stmts(sub)
    yield from _walk_stmts(stmt.then)
    yield from _walk_stmts(stmt.otherwise)
    for _labels, sub in stmt.items:
        yield from _walk_stmts(sub)
    yield from _walk_stmts(stmt.default)


def _collect_assigns(
    stmt: Optional[Stmt], conds: list[str]
) -> list[tuple[str, str, str, SourceLoc]]:
    """(target, value_text, condition_text, loc) for every assignment."""
    out: list[tuple[str, str, str, SourceLoc]] = []
    if stmt is None:
        return out
    if stmt.kind == "assign":
        out.append(
            (
                stmt.target,
                stmt.value.text if stmt.value else "",
                " && ".join(conds),
                stmt.loc,
            )
        )
    elif stmt.kind == "if":
        cond_text = stmt.cond.text if stmt.cond else ""
        out += _collect_assigns(stmt.then, conds + [f"({cond_text})"] if cond_text else conds)
        out += _collect_assigns(
            stmt.otherwise, conds + [f"!({cond_text})"] if cond_text else conds
        )
    else:
        for sub in stmt.body:
            out += _collect_assigns(sub, conds)
        for _labels, sub in stmt.items:
            out += _collect_assigns(sub, conds)
        out += _collect_assigns(stmt.default, conds)
        out += _collect_assigns(stmt.then, conds)
        out += _collect_assigns(stmt.otherwise, conds)
    return out


def _state_name(inst: Instance, signal: str, value_text: str, const) -> str:
    sig = inst.signal(signal)
    if sig and const is not None and const in sig.enum_values:
        return sig.enum_values[const]
    return value_text.strip()


def extract_fsms(design: Design) -> list[Fsm]:
    fsms: list[Fsm] = []
    for inst in design.all_instances():
        for proc in inst.processes:
            if proc.kind not in ("always_comb", "always_ff", "always"):
                continue
            for stmt in _walk_stmts(proc.body):
                if stmt.kind != "case" or stmt.case_expr is None:
                    continue
                refs = stmt.case_expr.refs
                if len(refs) != 1:
                    continue
                state_sig = refs[0]
                # candidate next-state targets: assigned in case arms and
                # either == state_sig (1-process) or feeds the ff that
                # writes state_sig (2-process)
                arm_assigns: list[tuple[str, list]] = []
                targets: dict[str, int] = defaultdict(int)
                for labels, sub in stmt.items:
                    assigns = _collect_assigns(sub, [])
                    label_names = [
                        _state_name(inst, state_sig, lab.text, lab.const) for lab in labels
                    ]
                    for label in label_names:
                        arm_assigns.append((label, assigns))
                    for target, *_ in assigns:
                        targets[target] += 1
                default_assigns = _collect_assigns(stmt.default, [])
                for target, *_ in default_assigns:
                    targets[target] += 1

                next_sig = ""
                if state_sig in targets:
                    next_sig = state_sig
                else:
                    # find ff process writing state_sig from some signal
                    for other in inst.processes:
                        if other.kind == "always_ff" and state_sig in other.writes:
                            for cand in targets:
                                if cand in other.reads:
                                    next_sig = cand
                    if not next_sig:
                        continue
                sig = inst.signal(state_sig)
                states: list[str] = []
                if sig and sig.enum_values:
                    states = [sig.enum_values[k] for k in sorted(sig.enum_values)]
                fsm = Fsm(
                    instance_path=inst.path,
                    state_signal=state_sig,
                    next_signal=next_sig,
                    loc=stmt.loc,
                )
                seen_trans: set[tuple[str, str, str]] = set()
                for label, assigns in arm_assigns:
                    if label not in states:
                        states.append(label)
                    for target, value_text, cond, loc in assigns:
                        if target == next_sig:
                            dst = _state_name(inst, state_sig, value_text, None)
                            key = (label, dst, cond)
                            if key not in seen_trans:
                                seen_trans.add(key)
                                fsm.transitions.append(
                                    Transition(src=label, dst=dst, cond=cond, loc=loc)
                                )
                            if dst not in states:
                                states.append(dst)
                        else:
                            fsm.state_outputs.setdefault(label, []).append(
                                f"{target} = {value_text}"
                            )
                for target, value_text, cond, loc in default_assigns:
                    if target == next_sig:
                        dst = _state_name(inst, state_sig, value_text, None)
                        fsm.transitions.append(
                            Transition(src="*", dst=dst, cond=cond, loc=loc)
                        )
                        if dst not in states:
                            states.append(dst)
                # clock / reset from the ff process
                for other in inst.processes:
                    if other.kind == "always_ff" and state_sig in other.writes:
                        fsm.clock = other.clock
                        fsm.reset = other.reset
                        # reset branch: if (reset cond) state <= X
                        for sub in _walk_stmts(other.body):
                            if sub.kind == "if" and other.reset:
                                cond_refs = sub.cond.refs if sub.cond else []
                                if other.reset in cond_refs:
                                    for target, value_text, _c, _l in _collect_assigns(
                                        sub.then, []
                                    ):
                                        if target == state_sig:
                                            fsm.reset_state = _state_name(
                                                inst, state_sig, value_text, None
                                            )
                fsm.states = states
                # reachability from reset state (or first state)
                start = fsm.reset_state or (states[0] if states else "")
                reachable: set[str] = set()
                queue = deque([start]) if start else deque()
                adj: dict[str, list[str]] = defaultdict(list)
                for tr in fsm.transitions:
                    if tr.src == "*":
                        for s in states:
                            adj[s].append(tr.dst)
                    else:
                        adj[tr.src].append(tr.dst)
                while queue:
                    cur = queue.popleft()
                    if cur in reachable:
                        continue
                    reachable.add(cur)
                    queue.extend(adj.get(cur, []))
                fsm.unreachable = [s for s in states if s not in reachable]
                fsm.dead_end = [
                    s
                    for s in states
                    if s in reachable
                    and all(dst == s for dst in adj.get(s, []))
                    and s != start
                ]
                if fsm.transitions:
                    fsms.append(fsm)
    return fsms


# ------------------------------------------------------- dependency graph


@dataclass
class DepEdge:
    src: str  # signal that is read (dependency)
    dst: str  # signal that is driven
    kind: str  # assign | comb | ff | latch | port_in | port_out | initial
    clock: str = ""
    loc: SourceLoc = field(default_factory=SourceLoc)

    @property
    def across_register(self) -> bool:
        return self.kind == "ff"


def build_dep_graph(design: Design) -> list[DepEdge]:
    """Edges src -> dst meaning 'dst depends on src' (hierarchical names)."""
    edges: list[DepEdge] = []
    for inst in design.all_instances():
        prefix = inst.path + "."
        for assign in inst.assigns:
            for ref in assign.value.refs:
                edges.append(
                    DepEdge(prefix + ref, prefix + assign.target, "assign", loc=assign.loc)
                )
        for proc in inst.processes:
            kind = {
                "always_ff": "ff",
                "always_comb": "comb",
                "always_latch": "latch",
                "always": "comb",
                "initial": "initial",
            }.get(proc.kind, "comb")
            if proc.assignments:
                for assignment in proc.assignments:
                    for read in assignment.value.refs:
                        if read != assignment.target or kind == "ff":
                            edges.append(
                                DepEdge(
                                    prefix + read,
                                    prefix + assignment.target,
                                    kind,
                                    clock=proc.clock,
                                    loc=assignment.loc,
                                )
                            )
            else:  # fallback for hand-built IR
                for write in proc.writes:
                    for read in proc.reads:
                        if read != write or kind == "ff":
                            edges.append(
                                DepEdge(
                                    prefix + read,
                                    prefix + write,
                                    kind,
                                    clock=proc.clock,
                                    loc=proc.loc,
                                )
                            )
        for child in inst.children:
            for conn in child.connections:
                child_sig = f"{child.path}.{conn.port}"
                if conn.direction == "in":
                    for ref in conn.expr.refs:
                        edges.append(DepEdge(prefix + ref, child_sig, "port_in", loc=child.loc))
                elif conn.direction == "out":
                    for ref in conn.expr.refs:
                        edges.append(DepEdge(child_sig, prefix + ref, "port_out", loc=child.loc))
                elif conn.direction == "inout":
                    for ref in conn.expr.refs:
                        edges.append(DepEdge(prefix + ref, child_sig, "port_in", loc=child.loc))
                        edges.append(DepEdge(child_sig, prefix + ref, "port_out", loc=child.loc))
    return edges


@dataclass
class ConeNode:
    signal: str
    level: int
    across_register: bool = False


@dataclass
class Cone:
    root: str
    direction: str  # drivers | loads
    nodes: list[ConeNode] = field(default_factory=list)
    edges: list[DepEdge] = field(default_factory=list)


def cone(design: Design, signal: str, direction: str = "drivers", depth: int = 6) -> Cone:
    edges = build_dep_graph(design)
    if direction == "drivers":
        adj: dict[str, list[DepEdge]] = defaultdict(list)
        for e in edges:
            adj[e.dst].append(e)
        step = lambda e: e.src  # noqa: E731
    else:
        adj = defaultdict(list)
        for e in edges:
            adj[e.src].append(e)
        step = lambda e: e.dst  # noqa: E731
    result = Cone(root=signal, direction=direction)
    seen: dict[str, ConeNode] = {signal: ConeNode(signal, 0)}
    queue = deque([(signal, 0)])
    used: list[DepEdge] = []
    while queue:
        cur, level = queue.popleft()
        if level >= depth:
            continue
        for e in adj.get(cur, []):
            nxt = step(e)
            used.append(e)
            if nxt not in seen:
                seen[nxt] = ConeNode(nxt, level + 1, e.across_register)
                queue.append((nxt, level + 1))
    result.nodes = sorted(seen.values(), key=lambda n: (n.level, n.signal))
    result.edges = used
    return result


def registers(design: Design) -> dict[str, str]:
    """hierarchical register signal -> clock name."""
    regs: dict[str, str] = {}
    for inst in design.all_instances():
        for proc in inst.processes:
            if proc.kind == "always_ff":
                for write in proc.writes:
                    regs[f"{inst.path}.{write}"] = proc.clock
    return regs


def pipeline_latency(
    design: Design, src: str, dst: str, max_paths: int = 64
) -> dict:
    """Clock counts from src to dst along dependency paths.

    Returns {"min": int|None, "max": int|None, "paths": [[signals...]]}
    where the count is the number of register crossings.  Different
    min/max means data and its qualifier travel different depths — the
    classic off-by-one pipeline bug.
    """
    edges = build_dep_graph(design)
    adj: dict[str, list[DepEdge]] = defaultdict(list)
    for e in edges:
        adj[e.src].append(e)
    results: list[tuple[int, list[str]]] = []

    def dfs(cur: str, clocks: int, path: list[str], visited: set[str]) -> None:
        if len(results) >= max_paths:
            return
        if cur == dst and len(path) > 1:
            results.append((clocks, list(path)))
            return
        for e in adj.get(cur, []):
            if e.dst in visited:
                continue
            visited.add(e.dst)
            path.append(e.dst)
            dfs(e.dst, clocks + (1 if e.across_register else 0), path, visited)
            path.pop()
            visited.discard(e.dst)

    dfs(src, 0, [src], {src})
    if not results:
        return {"min": None, "max": None, "paths": []}
    counts = [c for c, _ in results]
    return {
        "min": min(counts),
        "max": max(counts),
        "paths": [p for _c, p in sorted(results)[:8]],
    }


def pipeline_stages(design: Design) -> dict[str, list[list[str]]]:
    """clock -> stages (list of register name lists) by dependency depth."""
    regs = registers(design)
    edges = build_dep_graph(design)
    # register-to-register dependency (through combinational logic)
    comb_adj: dict[str, list[str]] = defaultdict(list)
    ff_inputs: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e.across_register:
            ff_inputs[e.dst].append(e.src)
        else:
            comb_adj[e.src].append(e.dst)

    def reaches_reg(start: str) -> set[str]:
        found: set[str] = set()
        seen: set[str] = set()
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            if cur in seen:
                continue
            seen.add(cur)
            if cur in regs and cur != start:
                found.add(cur)
            for nxt in comb_adj.get(cur, []):
                queue.append(nxt)
        return found

    depth: dict[str, int] = {}

    def reg_depth(reg: str, stack: set[str]) -> int:
        if reg in depth:
            return depth[reg]
        if reg in stack:
            return 0
        stack.add(reg)
        preds: set[str] = set()
        for src in ff_inputs.get(reg, []):
            if src in regs:
                preds.add(src)
            preds |= reaches_reg(src)
        d = 0 if not preds else 1 + max(reg_depth(p, stack) for p in preds)
        stack.discard(reg)
        depth[reg] = d
        return d

    by_clock: dict[str, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
    for reg, clock in regs.items():
        by_clock[clock][reg_depth(reg, set())].append(reg)
    return {
        clock: [sorted(stages[i]) for i in sorted(stages)]
        for clock, stages in by_clock.items()
    }


# ------------------------------------------------------------------ CDC


@dataclass
class Crossing:
    signal: str
    src_clock: str
    dst_clock: str
    dst_register: str
    width: int = 1
    synchronized: bool = False
    note: str = ""
    loc: SourceLoc = field(default_factory=SourceLoc)


def cdc_crossings(design: Design) -> list[Crossing]:
    regs = registers(design)
    edges = build_dep_graph(design)
    # who reads each signal, and how
    readers: dict[str, list[DepEdge]] = defaultdict(list)
    for e in edges:
        readers[e.src].append(e)
    crossings: list[Crossing] = []
    seen: set[tuple[str, str]] = set()
    for inst in design.all_instances():
        for proc in inst.processes:
            if proc.kind != "always_ff" or not proc.clock:
                continue
            pairs: list[tuple[str, str]] = []
            if proc.assignments:
                for assignment in proc.assignments:
                    for read in assignment.value.refs:
                        pairs.append((read, assignment.target))
            else:
                pairs = [(r, w) for r in proc.reads for w in proc.writes]
            for read, write in pairs:
                src = f"{inst.path}.{read}"
                src_clock = regs.get(src, "")
                # signal driven in another instance/clock domain?
                if not src_clock:
                    # maybe driven by a child output / parent: find its driver reg
                    for e in edges:
                        if e.dst == src and e.across_register:
                            src_clock = e.clock
                            break
                if src_clock and src_clock != proc.clock:
                    if True:
                        dst_reg = f"{inst.path}.{write}"
                        key = (src, dst_reg)
                        if key in seen:
                            continue
                        seen.add(key)
                        sig = inst.signal(read)
                        width = sig.width if sig else 1
                        # 2-flop synchronizer recognition: dst_reg feeds
                        # exactly one more flop on dst clock and nothing else
                        sync = False
                        dst_readers = readers.get(dst_reg, [])
                        ff_readers = [e for e in dst_readers if e.across_register]
                        other_readers = [
                            e
                            for e in dst_readers
                            if not e.across_register and e.kind not in ("port_out",)
                        ]
                        if len(ff_readers) == 1 and not other_readers and width == 1:
                            sync = True
                        crossings.append(
                            Crossing(
                                signal=src,
                                src_clock=src_clock,
                                dst_clock=proc.clock,
                                dst_register=dst_reg,
                                width=width,
                                synchronized=sync,
                                note=(
                                    "2-flop synchronizer recognised"
                                    if sync
                                    else "multi-bit crossing, not recognised"
                                    if width > 1
                                    else "not recognised as synchronizer"
                                ),
                                loc=proc.loc,
                            )
                        )
    return crossings


# ------------------------------------------------------------------ Lint


@dataclass
class LintIssue:
    kind: str  # latch | unused | undriven | comb_loop | multi_driver
    signal: str
    message: str
    loc: SourceLoc = field(default_factory=SourceLoc)


def _definitely_assigned(stmt: Optional[Stmt]) -> set[str]:
    if stmt is None:
        return set()
    if stmt.kind == "assign":
        return {stmt.target} if stmt.target else set()
    if stmt.kind in ("block", "list", "timed", "for", "while"):
        out: set[str] = set()
        for sub in stmt.body:
            out |= _definitely_assigned(sub)
        return out
    if stmt.kind == "if":
        if stmt.otherwise is None:
            return set()
        return _definitely_assigned(stmt.then) & _definitely_assigned(stmt.otherwise)
    if stmt.kind == "case":
        if stmt.default is None:
            return set()
        sets = [_definitely_assigned(sub) for _l, sub in stmt.items]
        sets.append(_definitely_assigned(stmt.default))
        if not sets:
            return set()
        out = sets[0]
        for s in sets[1:]:
            out &= s
        return out
    return set()


def lint(design: Design) -> list[LintIssue]:
    issues: list[LintIssue] = []
    edges = build_dep_graph(design)
    driven: dict[str, list[DepEdge]] = defaultdict(list)
    read_signals: set[str] = set()
    for e in edges:
        driven[e.dst].append(e)
        read_signals.add(e.src)

    for inst in design.all_instances():
        prefix = inst.path + "."
        port_dirs = {p.name: p.direction for p in inst.ports}
        # latch inference
        for proc in inst.processes:
            if proc.kind in ("always_comb", "always_latch", "always"):
                definite = _definitely_assigned(proc.body)
                for write in proc.writes:
                    if write not in definite:
                        issues.append(
                            LintIssue(
                                kind="latch",
                                signal=prefix + write,
                                message=(
                                    f"{write} is not assigned on all paths in "
                                    f"{proc.kind} (latch inferred)"
                                ),
                                loc=proc.loc,
                            )
                        )
        clock_reset = {
            name
            for proc in inst.processes
            for name in (proc.clock, proc.reset, *proc.sensitivity)
            if name
        }
        for sig in inst.signals:
            if sig.kind in ("parameter", "localparam", "genvar"):
                continue
            full = prefix + sig.name
            is_input = port_dirs.get(sig.name) == "in"
            is_output = port_dirs.get(sig.name) == "out"
            if full not in read_signals and not is_output and sig.name not in clock_reset:
                issues.append(
                    LintIssue(
                        kind="unused",
                        signal=full,
                        message=f"{sig.name} is never read",
                        loc=sig.loc,
                    )
                )
            if full not in driven and not is_input and full in read_signals:
                issues.append(
                    LintIssue(
                        kind="undriven",
                        signal=full,
                        message=f"{sig.name} is read but never driven",
                        loc=sig.loc,
                    )
                )
        # multiple drivers (distinct processes/assigns driving one signal)
        drivers_by_signal: dict[str, set[tuple[str, int]]] = defaultdict(set)
        for assign in inst.assigns:
            drivers_by_signal[assign.target].add(("assign", assign.loc.line))
        for proc in inst.processes:
            for write in proc.writes:
                drivers_by_signal[write].add((proc.kind, proc.loc.line))
        for name, drivers in drivers_by_signal.items():
            if len(drivers) > 1:
                issues.append(
                    LintIssue(
                        kind="multi_driver",
                        signal=prefix + name,
                        message=f"{name} is driven by {len(drivers)} processes/assigns",
                    )
                )

    # combinational loops: SCCs in the non-register dependency graph
    comb_adj: dict[str, list[str]] = defaultdict(list)
    nodes: set[str] = set()
    for e in edges:
        if not e.across_register and e.kind != "initial":
            comb_adj[e.src].append(e.dst)
            nodes.add(e.src)
            nodes.add(e.dst)
    for component in _strongly_connected(nodes, comb_adj):
        if len(component) > 1:
            issues.append(
                LintIssue(
                    kind="comb_loop",
                    signal=", ".join(sorted(component)),
                    message="combinational loop: " + " -> ".join(sorted(component)),
                )
            )
    return issues


def _strongly_connected(nodes: set[str], adj: dict[str, list[str]]) -> list[set[str]]:
    """Tarjan's algorithm (iterative)."""
    index_counter = [0]
    stack: list[str] = []
    lowlink: dict[str, int] = {}
    index: dict[str, int] = {}
    on_stack: set[str] = set()
    result: list[set[str]] = []

    for root in nodes:
        if root in index:
            continue
        work: list[tuple[str, int]] = [(root, 0)]
        while work:
            node, child_i = work[-1]
            if child_i == 0:
                index[node] = index_counter[0]
                lowlink[node] = index_counter[0]
                index_counter[0] += 1
                stack.append(node)
                on_stack.add(node)
            recurse = False
            neighbours = adj.get(node, [])
            for i in range(child_i, len(neighbours)):
                nxt = neighbours[i]
                if nxt not in index:
                    work[-1] = (node, i + 1)
                    work.append((nxt, 0))
                    recurse = True
                    break
                elif nxt in on_stack:
                    lowlink[node] = min(lowlink[node], index[nxt])
            if recurse:
                continue
            if lowlink[node] == index[node]:
                component: set[str] = set()
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.add(member)
                    if member == node:
                        break
                result.append(component)
            work.pop()
            if work:
                parent = work[-1][0]
                lowlink[parent] = min(lowlink[parent], lowlink[node])
    return result


# ------------------------------------------------------- comprehension aids


@dataclass
class SearchHit:
    kind: str  # instance | module | signal | port | fsm_state
    name: str  # hierarchical path where applicable
    detail: str = ""
    loc: SourceLoc = field(default_factory=SourceLoc)


def search_design(design: Design, query: str, limit: int = 100) -> list[SearchHit]:
    """Substring search over instances, modules, signals, ports, FSM states.

    Exact-name hits first, then prefix, then substring; deterministic.
    """
    q = query.strip().lower()
    if not q:
        return []
    hits: list[SearchHit] = []
    for inst in design.all_instances():
        if q in inst.path.lower() or q in inst.module.lower():
            hits.append(SearchHit("instance", inst.path, inst.module, inst.loc))
        for port in inst.ports:
            path = f"{inst.path}.{port.name}"
            if q in port.name.lower():
                hits.append(SearchHit(
                    "port", path,
                    f"{port.direction} [{port.width}] in {inst.module}",
                    port.loc))
        port_names = {p.name for p in inst.ports}
        for sig in inst.signals:
            if sig.name in port_names:
                continue
            if q in sig.name.lower():
                hits.append(SearchHit(
                    "signal", f"{inst.path}.{sig.name}",
                    f"{sig.kind} [{sig.width}] in {inst.module}", sig.loc))
    for fsm in extract_fsms(design):
        for state in fsm.states:
            if q in state.lower():
                hits.append(SearchHit(
                    "fsm_state", f"{fsm.instance_path}.{fsm.state_signal}",
                    f"state {state}", fsm.loc))

    def rank(hit: SearchHit) -> tuple[int, str]:
        leaf = hit.name.rsplit(".", 1)[-1].lower()
        detail_leaf = hit.detail.lower()
        if leaf == q or detail_leaf == q:
            return (0, hit.name)
        if leaf.startswith(q):
            return (1, hit.name)
        return (2, hit.name)

    hits.sort(key=rank)
    # de-duplicate identical (kind, name, detail)
    seen: set[tuple[str, str, str]] = set()
    out: list[SearchHit] = []
    for hit in hits:
        key = (hit.kind, hit.name, hit.detail)
        if key not in seen:
            seen.add(key)
            out.append(hit)
    return out[:limit]


@dataclass
class SignalInfo:
    signal: str
    width: int = 1
    kind: str = ""
    clock: str = ""  # clock domain if it is a register
    drivers: list[str] = field(default_factory=list)
    loads: list[str] = field(default_factory=list)
    enum_values: dict[int, str] = field(default_factory=dict)
    loc: SourceLoc = field(default_factory=SourceLoc)


def signal_info(design: Design, signal: str) -> SignalInfo:
    """One-screen summary of a signal: width, clock, drivers, loads."""
    info = SignalInfo(signal=signal)
    inst_path, _, leaf = signal.rpartition(".")
    inst = design.find_instance(inst_path) if inst_path else None
    if inst is not None:
        sig = inst.signal(leaf)
        port = inst.port(leaf)
        if sig is not None:
            info.width = sig.width
            info.kind = sig.kind
            info.enum_values = dict(sig.enum_values)
            info.loc = sig.loc
        if port is not None:
            info.width = port.width
            info.kind = f"port {port.direction}"
            info.enum_values = dict(port.enum_values) or info.enum_values
            info.loc = port.loc
    info.clock = registers(design).get(signal, "")
    edges = build_dep_graph(design)
    info.drivers = sorted({e.src for e in edges if e.dst == signal})
    info.loads = sorted({e.dst for e in edges if e.src == signal})
    return info
