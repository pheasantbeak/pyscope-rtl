from pathlib import Path

import pytest

from pyscope_rtl import notes as notes_mod
from pyscope_rtl.docgen import generate_design_doc
from pyscope_rtl.frontend import load_design

SAMPLES = Path(__file__).parent.parent / "samples"


def test_add_list_search_remove(tmp_path):
    f = tmp_path / ".pyscope-notes.json"
    notes_mod.add_note(f, "cpu.u_ctrl.state", "FSMの背骨", "bookmark")
    notes_mod.add_note(f, "cpu.pc", "リセット直後は0前提", "assumption")
    notes = notes_mod.load_notes(f)
    assert [n.kind for n in notes] == ["bookmark", "assumption"]
    assert notes_mod.search_notes(notes, "リセット")[0].target == "cpu.pc"
    assert notes_mod.search_notes(notes, "assumption")[0].target == "cpu.pc"
    assert notes_mod.remove_notes(f, "cpu.pc") == 1
    assert len(notes_mod.load_notes(f)) == 1


def test_bad_kind_rejected(tmp_path):
    with pytest.raises(ValueError):
        notes_mod.add_note(tmp_path / "n.json", "cpu", "x", "todo")


def test_known_and_stale_targets():
    design = load_design([SAMPLES / "cpu"], top="cpu")
    known = notes_mod.known_targets(design)
    assert "cpu.u_ctrl" in known
    assert "cpu.u_ctrl.state" in known
    assert "cpu.u_ctrl.state.FETCH" in known
    notes = [notes_mod.Note("cpu.u_ctrl.state", "ok"),
             notes_mod.Note("cpu.u_gone.signal", "renamed away")]
    stale = notes_mod.stale_notes(design, notes)
    assert [n.target for n in stale] == ["cpu.u_gone.signal"]


def test_doc_includes_notes(tmp_path):
    design = load_design([SAMPLES / "cpu"], top="cpu")
    f = tmp_path / ".pyscope-notes.json"
    notes_mod.add_note(f, "cpu.u_ctrl.state", "状態は4つ＋HALT", "memo")
    notes_mod.add_note(f, "cpu.old_signal", "消えた信号", "question")
    index = generate_design_doc(design, tmp_path / "doc", notes_file=f)
    text = index.read_text(encoding="utf-8")
    assert "理解メモ" in text
    assert "状態は4つ＋HALT" in text
    assert "対象が現在のRTLに無い" in text
