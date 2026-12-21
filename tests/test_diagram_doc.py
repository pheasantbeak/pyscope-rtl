from pathlib import Path

from pyscope_rtl import diagram
from pyscope_rtl.docgen import generate_design_doc
from pyscope_rtl.frontend import load_design

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def test_routing_is_orthogonal_and_avoids_boxes():
    design = load_design([SAMPLES / "cpu"], top="cpu")
    model = diagram.build_diagram(design.top)
    diagram.layout(model)
    assert model.edges
    for edge in model.edges:
        pts = edge.points
        assert len(pts) >= 2
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            assert x1 == x2 or y1 == y2, f"diagonal segment in {edge.signal}"
            # segment must not pass through any box interior
            for box in model.boxes:
                bx1, by1 = box.x + 2, box.y + 2
                bx2, by2 = box.x + diagram.BOX_W - 2, box.y + diagram.BOX_H - 2
                if x1 == x2 and bx1 < x1 < bx2:
                    lo, hi = sorted((y1, y2))
                    assert hi <= by1 or lo >= by2, (
                        f"{edge.signal} crosses {box.label}")
                if y1 == y2 and by1 < y1 < by2:
                    lo, hi = sorted((x1, x2))
                    assert hi <= bx1 or lo >= bx2, (
                        f"{edge.signal} crosses {box.label}")


def test_feedback_edges_route_below():
    design = load_design([SAMPLES / "cpu"], top="cpu")
    model = diagram.build_diagram(design.top)
    diagram.layout(model)
    feedback = [e for e in model.edges if e.feedback]
    assert feedback, "cpu control loop should produce feedback edges"
    bottom = max(b.y + diagram.BOX_H for b in model.boxes)
    for edge in feedback:
        assert max(y for _, y in edge.points) > bottom


def test_design_doc_generation(tmp_path):
    design = load_design([SAMPLES / "cpu"], top="cpu")
    index = generate_design_doc(design, tmp_path / "doc")
    text = index.read_text(encoding="utf-8")
    assert "# 設計書: cpu" in text
    assert "## 階層" in text
    assert "u_ctrl : control" in text
    assert "| 名前 | 方向 | ビット幅 | 型 |" in text
    assert "FETCH" in text and "WRITEBACK" in text
    assert "| 遷移元 | 遷移先 | 条件 |" in text
    # definition location is where the module is declared, not where the
    # representative instance is instantiated (cpu.sv)
    assert "control.sv:1" in text
    assert "datapath.sv:1" in text
    # shared documents must not carry absolute author paths
    assert str(SAMPLES) not in text
    assets = list((tmp_path / "doc" / "assets").glob("*.svg"))
    assert len(assets) >= 4  # diagrams per module + FSM
    for svg in assets:
        assert "<svg" in svg.read_text(encoding="utf-8")


def test_search_and_signal_info():
    from pyscope_rtl import analysis

    design = load_design([SAMPLES / "cpu"], top="cpu")
    hits = analysis.search_design(design, "state")
    names = [h.name for h in hits]
    assert "cpu.u_ctrl.state" in names
    assert analysis.search_design(design, "FETCH")[0].kind == "fsm_state"
    info = analysis.signal_info(design, "cpu.u_ctrl.state")
    assert info.clock == "clk"
    assert info.enum_values  # FETCH/DECODE/... names
    assert any("next_state" in d for d in info.drivers)
    assert info.loads
