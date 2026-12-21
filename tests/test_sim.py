"""Tests for pyscope_rtl.sim (no real simulator required)."""
from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

from pyscope_rtl import sim
from pyscope_rtl.sim import (
    StimSignal,
    generate_cocotb_test,
    generate_stim_makefile,
    run_stim,
    run_testbench,
)


def _counter_stim():
    inputs = [StimSignal("en", 1, [1, 1, 0, None])]
    outputs = [StimSignal("count", 8, [1, 2, 2, None])]
    return inputs, outputs


# ------------------------------------------------------- cocotb generation


def test_generated_cocotb_compiles_and_checks():
    inputs, outputs = _counter_stim()
    src = generate_cocotb_test(
        "counter", inputs, outputs, clock="clk", reset="rst_n", reset_active_low=True
    )
    compile(src, "test_stim.py", "exec")  # syntax must be valid
    assert "async def test_counter_stim(dut)" in src
    assert "'en': [1, 1, 0, None]" in src
    assert "'count': [1, 2, 2, None]" in src
    assert "dut.rst_n.value = 0" in src  # active-low reset asserted
    assert "dut.rst_n.value = 1" in src  # then released
    assert "RisingEdge(dut.clk)" in src
    assert "mismatches" in src
    assert "assert not mismatches" in src


def test_generated_cocotb_active_high_reset_and_no_reset():
    inputs, outputs = _counter_stim()
    src = generate_cocotb_test("counter", inputs, outputs, reset="rst", reset_active_low=False)
    compile(src, "test_stim.py", "exec")
    assert "dut.rst.value = 1" in src
    assert "dut.rst.value = 0" in src

    src = generate_cocotb_test("counter", inputs, outputs)
    compile(src, "test_stim.py", "exec")
    assert "reset: assert" not in src


def test_generated_cocotb_empty_tables():
    src = generate_cocotb_test("empty_top", [], [])
    compile(src, "test_stim.py", "exec")
    assert "N_CYCLES = 0" in src


def test_makefile_content(tmp_path):
    src_a = tmp_path / "counter.sv"
    src_b = tmp_path / "pkg.sv"
    mk = generate_stim_makefile("counter", [src_a, src_b], test_module="test_stim")
    assert "SIM ?= verilator" in mk
    assert "TOPLEVEL = counter" in mk
    assert "MODULE = test_stim" in mk
    assert f"VERILOG_SOURCES += {src_a.resolve()}" in mk
    assert f"VERILOG_SOURCES += {src_b.resolve()}" in mk
    assert "cocotb-config --makefiles" in mk
    assert "Makefile.sim" in mk


# ---------------------------------------------------------- missing tools


def test_run_testbench_missing_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(sim.shutil, "which", lambda name: None)
    result = run_testbench([tmp_path / "tb.sv"], "tb", tmp_path / "work")
    assert result.ok is False
    assert "verilator" in result.log
    assert "iverilog" in result.log
    assert result.waveform_path is None
    assert result.command == []


def test_run_testbench_unknown_engine(tmp_path):
    result = run_testbench([tmp_path / "tb.sv"], "tb", tmp_path / "work", engine="questa")
    assert result.ok is False
    assert "questa" in result.log


def test_run_stim_missing_tools_still_writes_files(tmp_path, monkeypatch):
    monkeypatch.setattr(sim.shutil, "which", lambda name: None)
    inputs, outputs = _counter_stim()
    workdir = tmp_path / "stim"
    result = run_stim(
        [tmp_path / "counter.sv"], "counter", inputs, outputs, workdir,
        reset="rst_n",
    )
    assert result.ok is False
    assert (workdir / "test_stim.py").exists()
    assert (workdir / "Makefile").exists()
    compile((workdir / "test_stim.py").read_text(), "test_stim.py", "exec")
    assert "test_stim.py" in result.log
    assert "Makefile" in result.log
    assert "cocotb" in result.log


# ------------------------------------------------------- fake simulators


def _fake_tool(path: Path, body: str) -> Path:
    if sys.platform == "win32":
        script = path.with_suffix(".py")
        script.write_text(body)
        bat = path.with_suffix(".bat")
        bat.write_text(f'@"{sys.executable}" "{script}" %*\r\n')
        return bat
    path.write_text("#!/usr/bin/env python3\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def test_run_testbench_iverilog_flow(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    iverilog = _fake_tool(
        bindir / "iverilog",
        "import sys\n"
        "out = sys.argv[sys.argv.index('-o') + 1]\n"
        "open(out, 'w').write('fake vvp')\n"
        "print('iverilog ok', ' '.join(sys.argv[1:]))\n",
    )
    vvp = _fake_tool(
        bindir / "vvp",
        "open('wave.vcd', 'w').write('$timescale 1ns $end')\n"
        "print('vvp ran')\n",
    )
    tools = {"iverilog": str(iverilog), "vvp": str(vvp)}
    monkeypatch.setattr(sim.shutil, "which", lambda name: tools.get(name))

    workdir = tmp_path / "work"
    result = run_testbench([tmp_path / "tb.sv"], "tb", workdir, engine="auto")
    assert result.ok is True
    assert result.command[0] == str(iverilog)
    assert "-g2012" in result.command
    assert "iverilog ok" in result.log
    assert "vvp ran" in result.log
    assert result.waveform_path == workdir / "wave.vcd"


def test_run_testbench_verilator_flow(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    verilator = _fake_tool(
        bindir / "verilator",
        "import os, stat, sys\n"
        "mdir = sys.argv[sys.argv.index('--Mdir') + 1]\n"
        "os.makedirs(mdir, exist_ok=True)\n"
        "exe = os.path.join(mdir, 'sim')\n"
        "import sys as _s\n"
        "if _s.platform == 'win32':\n"
        "    open(exe + '.bat', 'w').write('@echo verilated ran\\r\\n@type nul > dump.fst\\r\\n')\n"
        "else:\n"
        "    open(exe, 'w').write('#!/bin/sh\\necho verilated ran\\ntouch dump.fst\\n')\n"
        "    os.chmod(exe, 0o755)\n"
        "print('verilator build ok')\n",
    )
    monkeypatch.setattr(
        sim.shutil, "which",
        lambda name: str(verilator) if name == "verilator" else None,
    )

    workdir = tmp_path / "work"
    result = run_testbench([tmp_path / "tb.sv"], "tb", workdir, engine="auto")
    assert result.ok is True
    assert "--binary" in result.command
    assert "--top-module" in result.command
    assert "verilated ran" in result.log
    assert result.waveform_path == workdir / "dump.fst"
    assert os.access(workdir / "obj_dir" / "sim", os.X_OK) or sys.platform == "win32"
