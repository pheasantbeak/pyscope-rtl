"""MCP stdio server exposing pyscope-rtl analyses to LLM agents.

Uses the official ``mcp`` Python SDK v2 (``mcp.server.MCPServer``, the
renamed FastMCP).  Tool logic lives in plain ``tool_*`` functions that take
a list of source files, load the design fresh on every call, and return
JSON-serializable dicts, so they can be unit-tested without any MCP
transport.  The MCP layer is a thin set of typed wrappers around them.

Run with::

    python -m pyscope_rtl.mcp_server

Nothing is ever printed to stdout except the MCP protocol itself; logging
(if any) goes to stderr.
"""
from __future__ import annotations

import sys
from typing import Any, Optional

from . import analysis
from .analysis import (
    cdc_crossings,
    cone,
    extract_fsms,
    lint,
    pipeline_latency,
    pipeline_stages,
)
from .frontend import load_design
from .ir import Design, Instance, SourceLoc

# ------------------------------------------------------------------ helpers


def _loc(loc: Optional[SourceLoc]) -> str:
    return str(loc) if loc else ""


def _port_dict(port) -> dict[str, Any]:
    return {
        "name": port.name,
        "direction": port.direction,
        "width": port.width,
        "type": port.type_name,
        "enum_values": {str(k): v for k, v in sorted(port.enum_values.items())},
        "loc": _loc(port.loc),
    }


def _instance_summary(inst: Instance) -> dict[str, Any]:
    return {
        "path": inst.path,
        "name": inst.name,
        "module": inst.module,
        "ports": [_port_dict(p) for p in inst.ports],
        "children": [c.path for c in inst.children],
        "parameters": {k: v for k, v in inst.parameters.items()},
        "loc": _loc(inst.loc),
    }


def _hierarchy(inst: Instance) -> dict[str, Any]:
    node = _instance_summary(inst)
    node["children"] = [_hierarchy(c) for c in inst.children]
    return node


def _load(files: list[str]) -> Design:
    if not files:
        raise ValueError("files must contain at least one source file/directory/filelist")
    return load_design(list(files))


# ------------------------------------------------------------------ tools


def tool_modules(files: list[str]) -> dict[str, Any]:
    """Module definitions plus the elaborated instance hierarchy."""
    design = _load(files)
    return {
        "files": design.files,
        "definitions": list(design.definitions),
        "tops": [t.path for t in design.tops],
        "instances": [_instance_summary(i) for i in design.all_instances()],
        "hierarchy": [_hierarchy(t) for t in design.tops],
    }


def tool_state_machines(files: list[str]) -> dict[str, Any]:
    """FSMs extracted from case statements, with transitions and reset state."""
    design = _load(files)
    fsms = []
    for fsm in extract_fsms(design):
        fsms.append(
            {
                "name": fsm.name,
                "instance": fsm.instance_path,
                "state_signal": fsm.state_signal,
                "next_signal": fsm.next_signal,
                "clock": fsm.clock,
                "reset": fsm.reset,
                "reset_state": fsm.reset_state,
                "states": list(fsm.states),
                "transitions": [
                    {
                        "from": tr.src,
                        "to": tr.dst,
                        "cond": tr.cond,
                        "loc": _loc(tr.loc),
                    }
                    for tr in fsm.transitions
                ],
                "state_outputs": {k: list(v) for k, v in fsm.state_outputs.items()},
                "unreachable": list(fsm.unreachable),
                "dead_end": list(fsm.dead_end),
                "loc": _loc(fsm.loc),
            }
        )
    return {"state_machines": fsms}


def tool_cone(
    files: list[str],
    signal: str,
    direction: str = "drivers",
    depth: int = 6,
) -> dict[str, Any]:
    """Dependency cone of a hierarchical signal (drivers or loads)."""
    if direction not in ("drivers", "loads"):
        raise ValueError("direction must be 'drivers' or 'loads'")
    design = _load(files)
    result = cone(design, signal, direction=direction, depth=depth)
    return {
        "root": result.root,
        "direction": result.direction,
        "nodes": [
            {
                "signal": n.signal,
                "level": n.level,
                "across_register": n.across_register,
            }
            for n in result.nodes
        ],
        "edges": [
            {
                "from": e.src,
                "to": e.dst,
                "kind": e.kind,
                "clock": e.clock,
                "across_register": e.across_register,
                "loc": _loc(e.loc),
            }
            for e in result.edges
        ],
    }


def tool_pipeline(files: list[str], src: str = "", dst: str = "") -> dict[str, Any]:
    """Pipeline stages per clock, plus src->dst latency when both are given."""
    design = _load(files)
    out: dict[str, Any] = {"stages": pipeline_stages(design)}
    if src and dst:
        out["latency"] = {"src": src, "dst": dst, **pipeline_latency(design, src, dst)}
    return out


def tool_cdc(files: list[str]) -> dict[str, Any]:
    """Clock-domain crossings (2-flop synchronizers recognised)."""
    design = _load(files)
    return {
        "crossings": [
            {
                "signal": c.signal,
                "src_clock": c.src_clock,
                "dst_clock": c.dst_clock,
                "dst_register": c.dst_register,
                "width": c.width,
                "synchronized": c.synchronized,
                "note": c.note,
                "loc": _loc(c.loc),
            }
            for c in cdc_crossings(design)
        ]
    }


def tool_lint(files: list[str]) -> dict[str, Any]:
    """Lint issues: latch inference, unused/undriven, comb loops, multi-driver."""
    design = _load(files)
    return {
        "issues": [
            {
                "kind": i.kind,
                "signal": i.signal,
                "message": i.message,
                "loc": _loc(i.loc),
            }
            for i in lint(design)
        ]
    }


def tool_diagnostics(files: list[str]) -> dict[str, Any]:
    """Parse/elaboration diagnostics, including skipped unsupported constructs."""
    design = _load(files)
    return {
        "diagnostics": [
            {
                "severity": d.severity,
                "code": d.code,
                "message": d.message,
                "loc": _loc(d.loc),
            }
            for d in design.diagnostics
        ]
    }


def tool_search(files: list[str], query: str) -> dict[str, Any]:
    """Search instances/signals/ports/FSM states by name fragment."""
    design = _load(files)
    return {"hits": [
        {"kind": h.kind, "name": h.name, "detail": h.detail, "loc": _loc(h.loc)}
        for h in analysis.search_design(design, query)
    ]}


def tool_signal_info(files: list[str], signal: str) -> dict[str, Any]:
    """One-screen summary of a hierarchical signal."""
    design = _load(files)
    info = analysis.signal_info(design, signal)
    return {
        "signal": info.signal, "width": info.width, "kind": info.kind,
        "clock": info.clock, "drivers": info.drivers, "loads": info.loads,
        "enum_values": {str(k): v for k, v in info.enum_values.items()},
        "loc": _loc(info.loc),
    }


def tool_why(files: list[str], signal: str, wave_file: str,
             time: int, depth: int = 4) -> dict[str, Any]:
    """Explain why a signal has its value at a waveform time."""
    from .wave import Waveform
    from .wave_import import convert_waveform
    from .why import explain, format_text

    design = _load(files)
    result = convert_waveform(wave_file)
    if not result.ok:
        raise ValueError(result.log)
    wave = Waveform(str(result.vcd_path))
    node = explain(design, wave, signal, time, depth=depth)
    return {"tree": node.to_dict(),
            "text": format_text(node, unit=wave.timescale_unit)}


def tool_diagram(files: list[str], instance: str = "") -> dict[str, Any]:
    """Block-diagram summary (boxes/edges) for one instance, built from the IR.

    ``instance`` is a hierarchical path; empty means the (first) top.
    Boxes are ports, child instances, processes and assigns; edges connect
    signals to the boxes that read/drive them and wire child ports.
    """
    design = _load(files)
    inst = design.find_instance(instance) if instance else design.top
    if inst is None:
        raise ValueError(
            f"instance not found: {instance!r}"
            if instance
            else "no top instance found in design"
        )

    boxes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    for port in inst.ports:
        boxes.append(
            {
                "id": f"port:{port.name}",
                "kind": "port",
                "label": port.name,
                "direction": port.direction,
                "width": port.width,
                "loc": _loc(port.loc),
            }
        )

    children = []
    for child in inst.children:
        box_id = f"inst:{child.name}"
        boxes.append(
            {
                "id": box_id,
                "kind": "instance",
                "label": child.name,
                "module": child.module,
                "path": child.path,
                "loc": _loc(child.loc),
            }
        )
        conns = []
        for conn in child.connections:
            conns.append(
                {
                    "port": conn.port,
                    "direction": conn.direction,
                    "expr": conn.expr.text,
                    "refs": list(conn.expr.refs),
                }
            )
            for ref in conn.expr.refs:
                if conn.direction == "in":
                    edges.append(
                        {"from": f"sig:{ref}", "to": box_id, "label": conn.port,
                         "kind": "port_in"}
                    )
                elif conn.direction == "out":
                    edges.append(
                        {"from": box_id, "to": f"sig:{ref}", "label": conn.port,
                         "kind": "port_out"}
                    )
                else:  # inout
                    edges.append(
                        {"from": f"sig:{ref}", "to": box_id, "label": conn.port,
                         "kind": "port_inout"}
                    )
        children.append(
            {
                "name": child.name,
                "module": child.module,
                "path": child.path,
                "connections": conns,
                "loc": _loc(child.loc),
            }
        )

    processes = []
    for idx, proc in enumerate(inst.processes):
        box_id = f"proc:{idx}"
        label = proc.kind
        if proc.kind == "always_ff" and proc.clock:
            label += f" @({proc.clock_edge} {proc.clock})"
        boxes.append(
            {
                "id": box_id,
                "kind": "process",
                "label": label,
                "process_kind": proc.kind,
                "clock": proc.clock,
                "reset": proc.reset,
                "reads": list(proc.reads),
                "writes": list(proc.writes),
                "loc": _loc(proc.loc),
            }
        )
        for read in proc.reads:
            edges.append({"from": f"sig:{read}", "to": box_id, "label": read,
                          "kind": "read"})
        for write in proc.writes:
            edges.append({"from": box_id, "to": f"sig:{write}", "label": write,
                          "kind": "write"})
        processes.append(
            {
                "kind": proc.kind,
                "clock": proc.clock,
                "clock_edge": proc.clock_edge,
                "reset": proc.reset,
                "reset_edge": proc.reset_edge,
                "reads": list(proc.reads),
                "writes": list(proc.writes),
                "loc": _loc(proc.loc),
            }
        )

    assigns = []
    for idx, assign in enumerate(inst.assigns):
        box_id = f"assign:{idx}"
        boxes.append(
            {
                "id": box_id,
                "kind": "assign",
                "label": f"{assign.target} = {assign.value.text}",
                "target": assign.target,
                "expr": assign.value.text,
                "refs": list(assign.value.refs),
                "loc": _loc(assign.loc),
            }
        )
        for ref in assign.value.refs:
            edges.append({"from": f"sig:{ref}", "to": box_id, "label": ref,
                          "kind": "read"})
        edges.append({"from": box_id, "to": f"sig:{assign.target}",
                      "label": assign.target, "kind": "write"})
        assigns.append(
            {
                "target": assign.target,
                "expr": assign.value.text,
                "refs": list(assign.value.refs),
                "loc": _loc(assign.loc),
            }
        )

    return {
        "instance": inst.path,
        "module": inst.module,
        "loc": _loc(inst.loc),
        "ports": [_port_dict(p) for p in inst.ports],
        "signals": [
            {
                "name": s.name,
                "width": s.width,
                "type": s.type_name,
                "kind": s.kind,
                "enum_values": {str(k): v for k, v in sorted(s.enum_values.items())},
                "loc": _loc(s.loc),
            }
            for s in inst.signals
        ],
        "boxes": boxes,
        "edges": edges,
        "children": children,
        "processes": processes,
        "assigns": assigns,
    }


# ------------------------------------------------------------------ server


def build_server():
    """Create the MCPServer with all tools registered (stdio transport)."""
    from mcp.server import MCPServer

    server = MCPServer(
        name="pyscope-rtl",
        instructions=(
            "Read synthesizable SystemVerilog designs: hierarchy, FSMs, "
            "dependency cones, pipeline depth, CDC, lint and block diagrams. "
            "Every tool takes `files` (source files, directories or filelists) "
            "and loads the design fresh. Signal names for cone/pipeline are "
            "hierarchical paths such as 'cpu.u_ctrl.state'."
        ),
    )

    @server.tool()
    def modules(files: list[str]) -> dict[str, Any]:
        """List module definitions and the elaborated instance hierarchy
        (path, module, ports) for the given SystemVerilog files."""
        return tool_modules(files)

    @server.tool()
    def state_machines(files: list[str]) -> dict[str, Any]:
        """Extract FSMs (states, transitions with conditions, reset state,
        unreachable/dead-end states) from the given SystemVerilog files."""
        return tool_state_machines(files)

    @server.tool()
    def cone(
        files: list[str],
        signal: str,
        direction: str = "drivers",
        depth: int = 6,
    ) -> dict[str, Any]:
        """Dependency cone of a hierarchical signal: what drives it
        (direction='drivers') or what it affects (direction='loads')."""
        return tool_cone(files, signal, direction=direction, depth=depth)

    @server.tool()
    def pipeline(files: list[str], src: str = "", dst: str = "") -> dict[str, Any]:
        """Pipeline stages per clock; if src and dst hierarchical signals are
        given, also the clock latency between them (min/max over paths)."""
        return tool_pipeline(files, src=src, dst=dst)

    @server.tool()
    def cdc(files: list[str]) -> dict[str, Any]:
        """List clock-domain crossings; 2-flop synchronizers are marked
        synchronized, everything else needs review."""
        return tool_cdc(files)

    @server.tool()
    def lint(files: list[str]) -> dict[str, Any]:
        """Lint the design: latch inference, unused/undriven signals,
        combinational loops, multiple drivers."""
        return tool_lint(files)

    @server.tool()
    def diagnostics(files: list[str]) -> dict[str, Any]:
        """Parse/elaboration diagnostics, including unsupported constructs
        that were skipped."""
        return tool_diagnostics(files)

    @server.tool()
    def search(files: list[str], query: str) -> dict[str, Any]:
        """Search instances/signals/ports/FSM states by name fragment.
        Start here when exploring an unfamiliar design."""
        return tool_search(files, query)

    @server.tool()
    def signal_info(files: list[str], signal: str) -> dict[str, Any]:
        """Width, kind, clock domain, drivers and loads of one
        hierarchical signal."""
        return tool_signal_info(files, signal)

    @server.tool()
    def why(files: list[str], signal: str, wave_file: str,
            time: int, depth: int = 4) -> dict[str, Any]:
        """Explain why a signal has its value at a waveform time:
        driver tree with values at the deciding moment."""
        return tool_why(files, signal, wave_file, time, depth=depth)

    @server.tool()
    def diagram(files: list[str], instance: str = "") -> dict[str, Any]:
        """Block-diagram summary (boxes/edges: ports, child instances,
        processes, assigns and their connections) for one instance path;
        empty instance means the top."""
        return tool_diagram(files, instance=instance)

    return server


def main() -> None:
    # stdout belongs to the MCP protocol; keep any diagnostics on stderr.
    print("pyscope-rtl MCP server (stdio)", file=sys.stderr)
    build_server().run()  # transport="stdio" is the default


if __name__ == "__main__":
    main()
