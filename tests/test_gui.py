"""Offscreen GUI smoke tests (no screenshots)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from pyscope_rtl.gui import MainWindow

SV = """
module ctrl (
  input  logic clk,
  input  logic rst,
  input  logic start,
  output logic done
);
  typedef enum logic [1:0] {IDLE, RUN, FIN} state_t;
  state_t state, next_state;
  always_ff @(posedge clk) begin
    if (rst) state <= IDLE;
    else     state <= next_state;
  end
  always_comb begin
    next_state = state;
    done = 1'b0;
    case (state)
      IDLE: if (start) next_state = RUN;
      RUN:  next_state = FIN;
      FIN:  begin done = 1'b1; next_state = IDLE; end
      default: next_state = IDLE;
    endcase
  end
endmodule

module top (
  input  logic clk,
  input  logic rst,
  input  logic start,
  output logic done
);
  ctrl u_ctrl (.clk(clk), .rst(rst), .start(start), .done(done));
endmodule
"""


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_main_window_opens_design(app, tmp_path):
    sv = tmp_path / "top.sv"
    sv.write_text(SV)
    window = MainWindow()
    try:
        design = window.open_paths([str(sv)])
        app.processEvents()
        assert design.tops, "expected at least one top instance"
        # hierarchy populated (top + u_ctrl)
        assert window.hierarchy.topLevelItemCount() >= 1
        top_item = window.hierarchy.topLevelItem(0)
        assert top_item.childCount() >= 1
        # diagram rendered for the selected (top) instance
        assert len(window.diagram_scene.items()) > 0
        # FSM tab populated
        assert window.fsm_combo.count() >= 1
        assert window.fsm_table.rowCount() >= 1
        assert len(window.fsm_scene.items()) > 0
        # all tabs present
        labels = [window.tabs.tabText(i) for i in range(window.tabs.count())]
        for expected in ("Overview", "Diagram", "FSM", "Source", "Trace",
                         "Pipeline", "CDC", "Lint", "Diagnostics"):
            assert expected in labels
        # drill into the child and render its diagram + source jump
        child = design.tops[0].children[0]
        window.select_instance(child, drill=True)
        app.processEvents()
        assert len(window.diagram_scene.items()) > 0
        assert window.show_source(child.loc)
        assert window.source_view.toPlainText()
        # cut features stay cut
        for gone in ("Wave", "Stim"):
            assert gone not in labels
    finally:
        window.close()
        app.processEvents()
