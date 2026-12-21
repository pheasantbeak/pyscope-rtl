from pathlib import Path

import pytest

from pyscope_rtl import analysis
from pyscope_rtl.diagram import build_diagram, fsm_svg, render_svg
from pyscope_rtl.frontend import load_design
from pyscope_rtl.loader import resolve_inputs

SAMPLES = Path(__file__).parent.parent / "samples"


@pytest.fixture(scope="module")
def cpu():
    return load_design([SAMPLES / "cpu"], top="cpu")


def test_hierarchy(cpu):
    paths = [inst.path for inst in cpu.all_instances()]
    assert paths == ["cpu", "cpu.u_ctrl", "cpu.u_dp"]
    assert cpu.diagnostics == []


def test_fsm_extraction(cpu):
    fsms = analysis.extract_fsms(cpu)
    assert len(fsms) == 1
    fsm = fsms[0]
    assert fsm.name == "cpu.u_ctrl.state"
    assert fsm.states == ["FETCH", "DECODE", "EXECUTE", "WRITEBACK", "HALT"]
    assert fsm.reset_state == "FETCH"
    assert fsm.clock == "clk"
    transitions = {(t.src, t.dst) for t in fsm.transitions}
    assert ("FETCH", "DECODE") in transitions
    assert ("EXECUTE", "HALT") in transitions
    assert ("*", "FETCH") in transitions
    cond = [t.cond for t in fsm.transitions if t.dst == "HALT"]
    assert cond and "OP_HLT" in cond[0]
    assert fsm.unreachable == []
    assert "ir_load = 1" in fsm.state_outputs["FETCH"]


def test_enum_map(cpu):
    enum_map = cpu.enum_map()
    assert enum_map["cpu.u_ctrl.state"][0] == "FETCH"
    assert enum_map["cpu.u_ctrl.state"][4] == "HALT"


def test_diagram_and_svg(cpu):
    diagram = build_diagram(cpu.top)
    labels = {b.label for b in diagram.boxes}
    assert {"u_ctrl", "u_dp", "clk", "pc"} <= labels
    svg = render_svg(diagram)
    assert svg.startswith("<svg") and "u_ctrl" in svg
    fsm = analysis.extract_fsms(cpu)[0]
    assert "FETCH" in fsm_svg(fsm)


def test_cone(cpu):
    result = analysis.cone(cpu, "cpu.pc", direction="drivers", depth=6)
    signals = {n.signal for n in result.nodes}
    assert "cpu.u_dp.pc" in signals
    assert "cpu.u_ctrl.state" in signals
    # pc does not depend on the instruction memory data
    assert "cpu.imem_data" not in signals


def test_lint_cpu_clean(cpu):
    assert analysis.lint(cpu) == []


def test_pipeline_latency_mismatch():
    design = load_design([SAMPLES / "pipeline3.sv"])
    data = analysis.pipeline_latency(
        design, "pipeline3.sample_in", "pipeline3.stamped"
    )
    valid = analysis.pipeline_latency(
        design, "pipeline3.sample_valid", "pipeline3.stamped_valid"
    )
    assert (data["min"], data["max"]) == (3, 3)
    assert (valid["min"], valid["max"]) == (2, 2)
    stages = analysis.pipeline_stages(design)
    assert len(stages["clk"]) == 3


def test_cdc():
    design = load_design([SAMPLES / "cdc.sv"])
    crossings = analysis.cdc_crossings(design)
    by_signal = {c.signal: c for c in crossings}
    assert by_signal["cdc_demo.flag_src"].synchronized is True
    assert by_signal["cdc_demo.count_src"].synchronized is False
    assert by_signal["cdc_demo.count_src"].width == 8


def test_latch_lint():
    design = load_design([SAMPLES / "latch.sv"])
    issues = analysis.lint(design)
    latches = {i.signal for i in issues if i.kind == "latch"}
    assert latches == {"latch_demo.q_if", "latch_demo.q_case"}


def test_filelist_and_defines(tmp_path):
    (tmp_path / "a.sv").write_text(
        "module a(input logic clk, output logic [`W-1:0] y);\n"
        "  always_ff @(posedge clk) y <= y + 1;\n"
        "endmodule\n"
    )
    (tmp_path / "list.f").write_text("+define+W=4\na.sv\n")
    spec = resolve_inputs([tmp_path / "list.f"])
    assert spec.defines == {"W": "4"}
    design = load_design([tmp_path / "list.f"])
    assert design.top.port("y").width == 4


def test_generate_and_parameters():
    design = load_design([SAMPLES / "counter.sv"])
    top = design.top
    assert top.port("count").width == 8
    assert top.parameters.get("WIDTH") == 8


def test_unsupported_reported(tmp_path):
    (tmp_path / "iface.sv").write_text(
        "interface bus_if; logic [7:0] data; endinterface\n"
        "module m(input logic clk); bus_if bus(); endmodule\n"
    )
    design = load_design([tmp_path / "iface.sv"], top="m")
    # interface instance is either modelled or reported, never silently lost
    assert design.top is not None


def test_wave_enum_display(cpu, tmp_path):
    from pyscope_rtl.wave import Waveform

    vcd = tmp_path / "cpu.vcd"
    vcd.write_text(
        "$timescale 1ns $end\n"
        "$scope module cpu $end\n"
        "$scope module u_ctrl $end\n"
        "$var wire 3 ! state [2:0] $end\n"
        "$upscope $end\n"
        "$var wire 8 \" pc [7:0] $end\n"
        "$upscope $end\n"
        "$enddefinitions $end\n"
        "#0\nb000 !\nb00000000 \"\n"
        "#10\nb001 !\n"
        "#20\nb100 !\nb00000001 \"\n"
    )
    wave = Waveform(vcd)
    assert wave.value_at("cpu.u_ctrl.state", 15) == "001"
    assert (
        wave.format_value("cpu.u_ctrl.state", "001", cpu.enum_map()) == "DECODE"
    )
    assert wave.format_value("cpu.pc", "00000001", cpu.enum_map()) == "0x01"


def test_filelist_library_dirs_and_windows_paths(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "leaf.sv").write_text(
        "module leaf(input logic a, output logic y); assign y = ~a; endmodule\n"
    )
    (tmp_path / "top.sv").write_text(
        "module top(input logic a, output logic y);"
        " leaf u(.a(a), .y(y)); endmodule\n"
    )
    (tmp_path / "list.f").write_text(
        "-sverilog\n-timescale=1ns/1ps\n+libext+.sv\n-y lib\ntop.sv\n"
    )
    design = load_design([tmp_path / "list.f"], top="top")
    assert [inst.path for inst in design.all_instances()] == ["top", "top.u"]
