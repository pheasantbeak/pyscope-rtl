"""Command line interface: same analyses as GUI/MCP, text/JSON/SVG out."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Optional

import typer

from . import analysis
from .diagram import build_diagram, fsm_svg, render_svg
from .frontend import load_design
from .ir import Design

app = typer.Typer(
    name="pyscope-rtl",
    help="Read SystemVerilog and show block diagrams, FSMs, waveforms and analyses.",
    no_args_is_help=True,
)


def _load(files: list[str], top: str) -> Design:
    try:
        return load_design(files, top=top)
    except (FileNotFoundError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=2)


def _emit(data, as_json: bool, text: str) -> None:
    if as_json:
        typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    else:
        typer.echo(text)


FilesArg = typer.Argument(..., help="SV files, folders, or .f filelists")
TopOpt = typer.Option("", "--top", help="top module name")
JsonOpt = typer.Option(False, "--json", help="machine-readable JSON output")


@app.command()
def modules(files: list[str] = FilesArg, top: str = TopOpt, as_json: bool = JsonOpt):
    """List definitions and the instance hierarchy."""
    design = _load(files, top)
    rows = [
        {
            "path": inst.path,
            "module": inst.module,
            "ports": [
                {"name": p.name, "direction": p.direction, "width": p.width}
                for p in inst.ports
            ],
            "loc": str(inst.loc),
        }
        for inst in design.all_instances()
    ]
    text = "\n".join(
        f"{r['path']}  ({r['module']})  ports: "
        + ", ".join(f"{p['direction']} {p['name']}[{p['width']}]" for p in r["ports"])
        for r in rows
    )
    _emit({"definitions": design.definitions, "instances": rows}, as_json, text)


@app.command()
def diagram(
    files: list[str] = FilesArg,
    top: str = TopOpt,
    instance: str = typer.Option("", "--instance", help="instance path (default: top)"),
    output: Optional[Path] = typer.Option(None, "-o", "--output", help="write SVG here"),
    as_json: bool = JsonOpt,
):
    """Block diagram of one instance as SVG (or JSON model)."""
    design = _load(files, top)
    inst = design.find_instance(instance) if instance else design.top
    if inst is None:
        typer.echo(f"error: instance not found: {instance}", err=True)
        raise typer.Exit(code=2)
    model = build_diagram(inst)
    if as_json:
        _emit(asdict(model), True, "")
        return
    svg = render_svg(model)
    if output:
        output.write_text(svg, encoding="utf-8")
        typer.echo(f"wrote {output}")
    else:
        typer.echo(svg)


@app.command()
def fsm(
    files: list[str] = FilesArg,
    top: str = TopOpt,
    output: Optional[Path] = typer.Option(None, "-o", "--output", help="write FSM SVG here"),
    as_json: bool = JsonOpt,
):
    """List state machines and their transitions."""
    design = _load(files, top)
    fsms = analysis.extract_fsms(design)
    if output:
        if not fsms:
            typer.echo("no FSM found", err=True)
            raise typer.Exit(code=1)
        output.write_text(fsm_svg(fsms[0]), encoding="utf-8")
        typer.echo(f"wrote {output}")
        return
    lines: list[str] = []
    for f in fsms:
        lines.append(
            f"{f.name}  ({len(f.states)} states, {len(f.transitions)} transitions)"
        )
        lines.append(f"  clock {f.clock}  reset {f.reset} -> {f.reset_state}")
        for tr in f.transitions:
            cond = f"  when {tr.cond}" if tr.cond else ""
            lines.append(f"  {tr.src} -> {tr.dst}{cond}")
        if f.unreachable:
            lines.append(f"  unreachable: {', '.join(f.unreachable)}")
        if f.dead_end:
            lines.append(f"  dead-end: {', '.join(f.dead_end)}")
    _emit([asdict(f) for f in fsms], as_json, "\n".join(lines) or "no FSM found")


@app.command()
def lint(files: list[str] = FilesArg, top: str = TopOpt, as_json: bool = JsonOpt):
    """Latch inference, unused/undriven signals, combinational loops."""
    design = _load(files, top)
    issues = analysis.lint(design)
    text = "\n".join(f"{i.kind}: {i.signal} — {i.message} ({i.loc})" for i in issues)
    _emit([asdict(i) for i in issues], as_json, text or "no lint issues")


@app.command()
def cdc(files: list[str] = FilesArg, top: str = TopOpt, as_json: bool = JsonOpt):
    """Clock-domain crossings."""
    design = _load(files, top)
    crossings = analysis.cdc_crossings(design)
    lines = []
    for c in crossings:
        mark = "synchronised" if c.synchronized else "NOT recognised"
        lines.append(
            f"{c.src_clock} -> {c.dst_clock}: {c.signal} [{c.width} bit(s)] "
            f"into {c.dst_register} ({mark}: {c.note})"
        )
    _emit([asdict(c) for c in crossings], as_json, "\n".join(lines) or "no crossings")


@app.command()
def pipeline(
    files: list[str] = FilesArg,
    top: str = TopOpt,
    src: str = typer.Option("", "--from", help="source signal (hierarchical)"),
    dst: str = typer.Option("", "--to", help="destination signal (hierarchical)"),
    as_json: bool = JsonOpt,
):
    """Pipeline stages per clock, or latency between two signals."""
    design = _load(files, top)
    if src and dst:
        result = analysis.pipeline_latency(design, src, dst)
        if result["min"] is None:
            text = f"no path from {src} to {dst}"
        elif result["min"] == result["max"]:
            text = f"{src} -> {dst}: {result['min']} clock(s)"
        else:
            text = (
                f"{src} -> {dst}: {result['min']} or {result['max']} clocks "
                "(paths differ in depth!)"
            )
        _emit(result, as_json, text)
        return
    stages = analysis.pipeline_stages(design)
    lines = []
    for clock, stage_list in stages.items():
        lines.append(f"clock {clock}: {len(stage_list)} stage(s)")
        for i, regs in enumerate(stage_list):
            lines.append(f"  stage {i}: {', '.join(regs)}")
    _emit(stages, as_json, "\n".join(lines) or "no registers")


@app.command()
def cone(
    signal: str = typer.Argument(..., help="hierarchical signal name"),
    files: list[str] = FilesArg,
    top: str = TopOpt,
    direction: str = typer.Option("drivers", "--direction", help="drivers | loads"),
    depth: int = typer.Option(6, "--depth"),
    as_json: bool = JsonOpt,
):
    """What determines a signal (drivers) or what it affects (loads)."""
    design = _load(files, top)
    result = analysis.cone(design, signal, direction=direction, depth=depth)
    lines = [f"{direction} of {signal}:"]
    for node in result.nodes:
        mark = " (across a register)" if node.across_register else ""
        lines.append(f"  level {node.level}: {node.signal}{mark}")
    _emit(asdict(result), as_json, "\n".join(lines))


@app.command()
def diagnostics(files: list[str] = FilesArg, top: str = TopOpt, as_json: bool = JsonOpt):
    """Parse/elaboration diagnostics and unsupported constructs."""
    design = _load(files, top)
    text = "\n".join(
        f"{d.severity} {d.code}: {d.message} ({d.loc})" for d in design.diagnostics
    )
    _emit([asdict(d) for d in design.diagnostics], as_json, text or "no diagnostics")


@app.command()
def sim(
    files: list[str] = FilesArg,
    top: str = TopOpt,
    engine: str = typer.Option("auto", "--engine", help="auto | verilator | icarus"),
    workdir: Path = typer.Option(Path("sim_work"), "--workdir"),
):
    """Run a testbench with Verilator or Icarus Verilog."""
    from .sim import run_testbench
    from .loader import resolve_inputs

    spec = resolve_inputs(files)
    top_name = top
    if not top_name:
        design = _load(files, top)
        top_name = design.top.module if design.top else ""
    result = run_testbench(spec.files, top_name, workdir, engine=engine)
    typer.echo(result.log)
    if result.waveform_path:
        typer.echo(f"waveform: {result.waveform_path}")
    raise typer.Exit(code=0 if result.ok else 1)


@app.command()
def search(
    query: str = typer.Argument(..., help="name fragment to search for"),
    files: list[str] = typer.Argument(..., help="SV files/folders/filelists"),
    top: str = typer.Option("", "--top", help="top module name"),
    as_json: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Search instances/signals/ports/FSM states by name fragment."""
    design = load_design(files, top=top)
    hits = analysis.search_design(design, query)
    lines = [f"{h.kind:9} {h.name}  {h.detail}  ({h.loc})" for h in hits]
    _emit([asdict(h) for h in hits], as_json, "\n".join(lines) or "no hits")


@app.command()
def info(
    signal: str = typer.Argument(..., help="hierarchical signal, e.g. cpu.u_ctrl.state"),
    files: list[str] = typer.Argument(..., help="SV files/folders/filelists"),
    top: str = typer.Option("", "--top", help="top module name"),
    as_json: bool = typer.Option(False, "--json", help="JSON output"),
):
    """One-screen summary of a signal: width, clock, drivers, loads."""
    design = load_design(files, top=top)
    result = analysis.signal_info(design, signal)
    lines = [
        f"signal : {result.signal}",
        f"width  : {result.width}",
        f"kind   : {result.kind or '-'}",
        f"clock  : {result.clock or '-'}",
    ]
    if result.enum_values:
        lines.append("enum   : " + ", ".join(
            f"{v}={k}" for k, v in sorted(result.enum_values.items())))
    lines.append("drivers:")
    lines += [f"  {d}" for d in result.drivers] or ["  (none)"]
    lines.append("loads:")
    lines += [f"  {d}" for d in result.loads] or ["  (none)"]
    _emit(asdict(result), as_json, "\n".join(lines))


@app.command()
def why(
    signal: str = typer.Argument(..., help="hierarchical signal, e.g. cpu.pc"),
    wave_file: str = typer.Argument(..., help="waveform file (VCD/FSDB/SHM/FST)"),
    files: list[str] = typer.Argument(..., help="SV files/folders/filelists"),
    time: int = typer.Option(..., "--time", "-t", help="cursor time (waveform units)"),
    depth: int = typer.Option(4, "--depth", help="how many driver levels to trace"),
    top: str = typer.Option("", "--top", help="top module name"),
    as_json: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Explain why a signal has its value at a waveform time."""
    from .wave import Waveform
    from .wave_import import convert_waveform
    from .why import explain, format_text

    design = load_design(files, top=top)
    result = convert_waveform(wave_file)
    if not result.ok:
        typer.echo(result.log, err=True)
        raise typer.Exit(code=2)
    wave = Waveform(str(result.vcd_path))
    node = explain(design, wave, signal, time, depth=depth)
    _emit(node.to_dict(), as_json,
          format_text(node, unit=wave.timescale_unit))


@app.command()
def doc(
    files: list[str] = typer.Argument(..., help="SV files/folders/filelists"),
    top: str = typer.Option("", "--top", help="top module name"),
    output: Path = typer.Option(Path("design-doc"), "-o", "--output",
                                 help="output directory"),
    notes: Path = typer.Option(Path(".pyscope-notes.json"), "--notes",
                                help="notes file to include if it exists"),
):
    """Generate a design document (Markdown + SVG diagrams)."""
    from .docgen import generate_design_doc

    design = load_design(files, top=top)
    index = generate_design_doc(design, output, notes_file=notes)
    typer.echo(f"design document: {index}")


@app.command("convert-wave")
def convert_wave(
    input_path: Path = typer.Argument(..., help="FSDB / SHM(.shm dir or .trn) / FST file"),
    output: Optional[Path] = typer.Option(None, "-o", "--output", help="output VCD path"),
    scope: str = typer.Option("", "--scope", help="scope to convert (SHM)"),
    begin: str = typer.Option("", "--begin", help="start time, e.g. 2ns"),
    end: str = typer.Option("", "--end", help="end time, e.g. 5ns"),
    cmd: str = typer.Option(
        "", "--cmd", help="command template with {input} {output} {scope} {begin} {end}"
    ),
    force: bool = typer.Option(False, "--force", help="ignore cached conversion"),
):
    """Convert FSDB/SHM/FST waveforms to VCD via the vendor tool."""
    from .wave_import import convert_waveform

    result = convert_waveform(
        input_path,
        output=output,
        scope=scope,
        begin=begin,
        end=end,
        command_template=cmd,
        force=force,
    )
    typer.echo(result.log)
    if result.ok and result.vcd_path:
        typer.echo(f"VCD: {result.vcd_path}")
    raise typer.Exit(code=0 if result.ok else 1)


note_app = typer.Typer(help="Bookmarks/memos attached to hierarchical names.")
app.add_typer(note_app, name="note")

NotesOpt = typer.Option(Path(".pyscope-notes.json"), "--notes",
                        help="notes JSON file")


@note_app.command("add")
def note_add(
    target: str = typer.Argument(..., help="hierarchical name, e.g. cpu.u_ctrl.state"),
    text: str = typer.Argument("", help="memo text"),
    kind: str = typer.Option("memo", "--kind",
                             help="bookmark|memo|question|assumption"),
    notes_file: Path = NotesOpt,
    files: list[str] = typer.Option([], "--check",
                                    help="SV files to validate the target against"),
    top: str = typer.Option("", "--top", help="top module name"),
):
    """Attach a bookmark/memo/question/assumption to a name."""
    from . import notes as notes_mod

    if files:
        design = _load(files, top)
        if target not in notes_mod.known_targets(design):
            typer.echo(f"error: {target} not found in design", err=True)
            raise typer.Exit(code=2)
    try:
        note = notes_mod.add_note(notes_file, target, text, kind)
    except ValueError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=2)
    typer.echo(f"added [{note.kind}] {note.target}: {note.text}")


@note_app.command("list")
def note_list(
    query: str = typer.Argument("", help="filter by target/text/kind"),
    notes_file: Path = NotesOpt,
    files: list[str] = typer.Option([], "--check",
                                    help="SV files to flag stale targets"),
    top: str = typer.Option("", "--top", help="top module name"),
    as_json: bool = JsonOpt,
):
    """List notes; with --check, flag targets that no longer exist."""
    from . import notes as notes_mod

    notes = notes_mod.load_notes(notes_file)
    if query:
        notes = notes_mod.search_notes(notes, query)
    stale = set()
    if files:
        design = _load(files, top)
        stale = {id(n) for n in notes_mod.stale_notes(design, notes)}
    lines = []
    for n in notes:
        mark = "  [stale: target not in design]" if id(n) in stale else ""
        lines.append(f"[{n.kind}] {n.target}  {n.text}  ({n.created}){mark}")
    _emit([asdict(n) for n in notes], as_json, "\n".join(lines) or "no notes")


@note_app.command("rm")
def note_rm(
    target: str = typer.Argument(..., help="hierarchical name to remove notes for"),
    notes_file: Path = NotesOpt,
):
    """Remove all notes for a target."""
    from . import notes as notes_mod

    removed = notes_mod.remove_notes(notes_file, target)
    typer.echo(f"removed {removed} note(s) for {target}")


@app.command()
def gui(files: list[str] = typer.Argument(None, help="SV files/folders to open")):
    """Launch the desktop GUI."""
    from .gui import main as gui_main

    raise typer.Exit(code=gui_main(files or []))


@app.command()
def mcp():
    """Run the MCP server on stdio (for LLM agents)."""
    from .mcp_server import main as mcp_main

    mcp_main()


def main() -> None:
    app()


if __name__ == "__main__":
    main()
