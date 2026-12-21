"""Bookmarks and memos attached to hierarchical names.

Understanding a reused design is cumulative: what you figured out today
should still be there next month. Notes live in a JSON sidecar file
(default ``.pyscope-notes.json``) next to the design, keyed by the
hierarchical name of an instance, signal, port or FSM state.

Kinds:
- ``bookmark``   just a marker ("look here again")
- ``memo``       free-form understanding note
- ``question``   something still unclear
- ``assumption`` an implicit precondition of the original design
                 (clock ratio, reset polarity, protocol timing, ...)
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from . import analysis
from .ir import Design

KINDS = ("bookmark", "memo", "question", "assumption")
DEFAULT_FILE = ".pyscope-notes.json"


@dataclass
class Note:
    target: str
    text: str = ""
    kind: str = "memo"
    created: str = field(default_factory=lambda: date.today().isoformat())


def load_notes(path: str | Path) -> list[Note]:
    path = Path(path)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [Note(**item) for item in data.get("notes", [])]


def save_notes(path: str | Path, notes: list[Note]) -> None:
    path = Path(path)
    payload = {"notes": [asdict(n) for n in notes]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def add_note(path: str | Path, target: str, text: str = "",
             kind: str = "memo") -> Note:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
    notes = load_notes(path)
    note = Note(target=target, text=text, kind=kind)
    notes.append(note)
    save_notes(path, notes)
    return note


def remove_notes(path: str | Path, target: str) -> int:
    notes = load_notes(path)
    kept = [n for n in notes if n.target != target]
    save_notes(path, kept)
    return len(notes) - len(kept)


def search_notes(notes: list[Note], query: str) -> list[Note]:
    q = query.lower()
    return [n for n in notes
            if q in n.target.lower() or q in n.text.lower() or q == n.kind]


def known_targets(design: Design) -> set[str]:
    """Every hierarchical name a note can attach to."""
    targets: set[str] = set()
    for inst in design.all_instances():
        targets.add(inst.path)
        for port in inst.ports:
            targets.add(f"{inst.path}.{port.name}")
        for sig in inst.signals:
            targets.add(f"{inst.path}.{sig.name}")
    for fsm in analysis.extract_fsms(design):
        for state in fsm.states:
            targets.add(f"{fsm.name}.{state}")
    return targets


def stale_notes(design: Design, notes: list[Note]) -> list[Note]:
    """Notes whose target no longer exists (renamed/removed in the RTL)."""
    known = known_targets(design)
    return [n for n in notes if n.target not in known]
