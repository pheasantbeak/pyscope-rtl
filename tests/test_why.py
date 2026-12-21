"""Tests for waveform why-tracing."""
from pyscope_rtl.frontend import load_design
from pyscope_rtl.wave import Waveform
from pyscope_rtl.why import explain, format_text

RTL = """
module top(input logic clk, input logic [7:0] din, input logic en,
           output logic [7:0] dout);
  logic [7:0] stage;
  always_ff @(posedge clk) begin
    if (en) stage <= din;
  end
  assign dout = stage + 8'd1;
endmodule
"""

VCD = """$timescale 1ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 8 " din [7:0] $end
$var wire 1 # en $end
$var wire 8 $ stage [7:0] $end
$var wire 8 % dout [7:0] $end
$upscope $end
$enddefinitions $end
#0
0!
b00000000 "
0#
b00000000 $
b00000001 %
#5
1!
#8
b00000101 "
1#
#10
0!
#15
1!
b00000101 $
b00000110 %
#20
0!
"""


def _design(tmp_path):
    src = tmp_path / "top.sv"
    src.write_text(RTL)
    return load_design([str(src)], top="top")


def test_why_register_samples_inputs_before_edge(tmp_path):
    design = _design(tmp_path)
    wave = Waveform.from_text(VCD)
    node = explain(design, wave, "top.stage", 16)
    assert node.value == "00000101"
    assert node.changed_at == 15
    assert node.kind == "register"
    drivers = {d.signal: d for d in node.drivers}
    assert drivers["top.din"].value == "00000101"
    assert drivers["top.en"].value == "1"


def test_why_comb_then_register(tmp_path):
    design = _design(tmp_path)
    wave = Waveform.from_text(VCD)
    node = explain(design, wave, "top.dout", 16)
    assert node.value == "00000110"
    assert node.kind == "comb"
    stage = [d for d in node.drivers if d.signal == "top.stage"]
    assert stage and stage[0].kind == "register"
    assert stage[0].value == "00000101"
    text = format_text(node, unit="ns")
    assert "top.dout" in text and "top.din" in text
