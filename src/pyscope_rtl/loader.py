"""Resolve user inputs (files / folders / filelists) to a source file list."""
from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path

SOURCE_SUFFIXES = {".sv", ".v", ".svh", ".vh"}


@dataclass
class LoadSpec:
    files: list[Path] = field(default_factory=list)
    include_dirs: list[Path] = field(default_factory=list)
    defines: dict[str, str] = field(default_factory=dict)
    lib_dirs: list[Path] = field(default_factory=list)  # -y library dirs
    libexts: list[str] = field(default_factory=lambda: [".v", ".sv"])
    top: str = ""


def _expand_env(text: str) -> str:
    return os.path.expandvars(os.path.expanduser(text))


def parse_filelist(path: Path, spec: LoadSpec, seen: set[Path] | None = None) -> None:
    """Parse a .f filelist: sources, +incdir+, +define+, -f nested, -v, comments."""
    seen = seen if seen is not None else set()
    path = path.resolve()
    if path in seen:
        return
    seen.add(path)
    base = path.parent
    text = path.read_text(encoding="utf-8", errors="replace")
    # strip // and /* */ comments (simple, good enough for filelists)
    lines = []
    for line in text.splitlines():
        if "//" in line:
            line = line[: line.index("//")]
        lines.append(line)
    # Windows-style backslash paths in filelists: normalise before tokenising
    # (shlex would otherwise eat the backslashes)
    tokens = shlex.split("\n".join(lines).replace("\\", "/"), comments=False)
    i = 0
    while i < len(tokens):
        tok = _expand_env(tokens[i])
        i += 1
        if tok.startswith("+incdir+"):
            for d in tok[len("+incdir+") :].split("+"):
                if d:
                    spec.include_dirs.append((base / d).resolve())
        elif tok.startswith("+define+"):
            for d in tok[len("+define+") :].split("+"):
                if "=" in d:
                    k, v = d.split("=", 1)
                    spec.defines[k] = v
                elif d:
                    spec.defines[d] = "1"
        elif tok in ("-f", "-F") and i < len(tokens):
            parse_filelist((base / _expand_env(tokens[i])).resolve(), spec, seen)
            i += 1
        elif tok.startswith("-f") and len(tok) > 2:
            parse_filelist((base / tok[2:]).resolve(), spec, seen)
        elif tok.startswith("+libext+"):
            for ext in tok[len("+libext+") :].split("+"):
                if ext:
                    spec.libexts.append(ext if ext.startswith(".") else "." + ext)
        elif tok in ("-v", "-y", "-sv", "-sverilog", "-timescale", "-o", "-top", "-s"):
            if tok in ("-v", "-y", "-timescale", "-o", "-top", "-s") and i < len(tokens):
                value = _expand_env(tokens[i])
                if tok == "-v":
                    spec.files.append((base / value).resolve())
                elif tok == "-y":
                    spec.lib_dirs.append((base / value).resolve())
                i += 1
        elif tok.startswith("-y") and len(tok) > 2:
            spec.lib_dirs.append((base / tok[2:]).resolve())
        elif tok.startswith(("+", "-")):
            # VCS / Xcelium specific options (-timescale=..., +v2k, -licqueue,
            # -full64, ...) are ignored rather than failing the load
            continue
        elif tok:
            spec.files.append((base / tok).resolve())


def resolve_inputs(inputs: list[str | Path]) -> LoadSpec:
    spec = LoadSpec()
    for raw in inputs:
        p = Path(_expand_env(str(raw)))
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.suffix.lower() in SOURCE_SUFFIXES and f.is_file():
                    spec.files.append(f.resolve())
        elif p.suffix.lower() in (".f", ".filelist", ".lst"):
            parse_filelist(p, spec)
        elif p.is_file():
            spec.files.append(p.resolve())
        else:
            raise FileNotFoundError(f"input not found: {raw}")
    # -y library directories: pull in matching source files (commercial
    # simulators pull only instantiated modules; we take all matching
    # files, which is equivalent for analysis purposes)
    for lib_dir in spec.lib_dirs:
        if lib_dir.is_dir():
            for f in sorted(lib_dir.iterdir()):
                if f.is_file() and f.suffix.lower() in spec.libexts:
                    spec.files.append(f.resolve())
    # de-duplicate, keep order; drop headers from compilation units
    seen: set[Path] = set()
    files: list[Path] = []
    for f in spec.files:
        if f not in seen and f.suffix.lower() in (".sv", ".v"):
            seen.add(f)
            files.append(f)
    spec.files = files
    return spec
