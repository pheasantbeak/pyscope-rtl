from pathlib import Path

import pytest

from pyscope_rtl import notes as notes_mod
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
