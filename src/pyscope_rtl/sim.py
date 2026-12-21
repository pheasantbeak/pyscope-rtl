"""Simulation runner and stimulus generation.

Two ways to run a design:

* :func:`run_testbench` runs an existing SystemVerilog testbench with
  Verilator (preferred) or Icarus Verilog, whichever is installed.
* :func:`run_stim` turns per-cycle stimulus / expected-output tables
  (as drawn in the GUI Stim tab) into a cocotb test plus Makefile and
  runs it with ``make``.

Missing external tools are never an exception: the functions return
``SimResult(ok=False, ...)`` with an explanation in the log (and, for
:func:`run_stim`, the generated files are still written so the user can
run them elsewhere).  Pure stdlib; simulators are external processes.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

__all__ = [
    "SimResult",
    "StimSignal",
    "find_tool",
    "run_testbench",
    "generate_cocotb_test",
    "generate_stim_makefile",
    "run_stim",
]

_NOT_FOUND_MSG = (
    "シミュレータが見つかりません: verilator / iverilog のどちらも PATH にありません。\n"
    "Simulator not found: neither verilator nor iverilog is on PATH. "
    "Install Verilator (preferred) or Icarus Verilog and retry."
)


@dataclass
class SimResult:
    """Outcome of a simulation run (never raised, always returned)."""

    ok: bool
    log: str = ""
    waveform_path: Optional[Path] = None
    command: list[str] = field(default_factory=list)


@dataclass
class StimSignal:
    """Per-cycle stimulus (input) or expected values (output).

    ``values[i]`` is the value for cycle ``i``.  ``None`` means
    don't-care: for inputs the previous value is left driven, for
    outputs the cycle is not checked.
    """

    name: str
    width: int = 1
    values: list[Optional[int]] = field(default_factory=list)


def find_tool(name: str) -> Optional[str]:
    """Return the path of external tool ``name`` on PATH, or None."""
    return shutil.which(name)


# ---------------------------------------------------------------- helpers


def _run(cmd: list[str], cwd: Path, timeout: float) -> tuple[int, str]:
    """Run ``cmd`` capturing combined stdout/stderr; -1 on timeout."""
    header = "$ " + " ".join(cmd) + "\n"
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        return proc.returncode, header + (proc.stdout or "")
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        return -1, header + out + f"\n[timeout after {timeout}s / タイムアウト]\n"
    except OSError as exc:  # e.g. binary vanished between which() and exec
        return -1, header + f"[failed to execute / 実行失敗: {exc}]\n"


def _newest_waveform(workdir: Path) -> Optional[Path]:
    """Newest .vcd/.fst under ``workdir`` (recursive), or None."""
    candidates = [
        p
        for p in workdir.rglob("*")
        if p.is_file() and p.suffix.lower() in (".vcd", ".fst")
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _pick_engine(engine: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve ``engine`` to (engine_name, tool_path); (None, None) if absent."""
    if engine == "auto":
        for name in ("verilator", "iverilog"):
            path = find_tool(name)
            if path:
                return name, path
        return None, None
    if engine in ("verilator", "iverilog"):
        path = find_tool(engine)
        return (engine, path) if path else (None, None)
    return None, None


# ------------------------------------------------------------- testbench


def run_testbench(
    sources: list[Path],
    top: str,
    workdir: Path,
    engine: str = "auto",
    timeout: float = 300,
) -> SimResult:
    """Compile and run an existing testbench ``top`` from ``sources``.

    ``engine`` is ``"auto"`` (Verilator if present, else Icarus),
    ``"verilator"`` or ``"iverilog"``.  Build products and any waveform
    the testbench dumps land in ``workdir``; the newest ``.vcd``/``.fst``
    found there afterwards is reported as ``waveform_path``.

    Returns ``ok=False`` (never raises) when no simulator is installed,
    the engine name is unknown, compilation fails, or the run times out.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    srcs = [str(Path(s).resolve()) for s in sources]

    if engine not in ("auto", "verilator", "iverilog"):
        return SimResult(
            ok=False,
            log=f"不明な engine です: {engine!r} (auto / verilator / iverilog)\n"
            f"Unknown engine: {engine!r} (expected auto, verilator or iverilog).",
        )

    picked, tool = _pick_engine(engine)
    if picked is None or tool is None:
        return SimResult(ok=False, log=_NOT_FOUND_MSG)

    deadline = time.monotonic() + timeout
    log_parts: list[str] = []
    command: list[str] = []

    def remaining() -> float:
        return max(1.0, deadline - time.monotonic())

    if picked == "verilator":
        obj_dir = workdir / "obj_dir"
        command = [
            tool,
            "--binary",
            "--timing",
            "-j",
            "0",
            "--top-module",
            top,
            "--Mdir",
            str(obj_dir),
            "-o",
            "sim",
            *srcs,
        ]
        rc, out = _run(command, workdir, remaining())
        log_parts.append(out)
        if rc != 0:
            log_parts.append(f"[verilator build failed: exit {rc} / ビルド失敗]\n")
            return SimResult(False, "".join(log_parts), _newest_waveform(workdir), command)
        exe = obj_dir / "sim"
        for cand in ("sim.exe", "sim.bat"):
            if not exe.exists() and (obj_dir / cand).exists():
                exe = obj_dir / cand  # Windows
        if not exe.exists():
            log_parts.append(f"[built binary not found: {exe} / 実行ファイルがありません]\n")
            return SimResult(False, "".join(log_parts), _newest_waveform(workdir), command)
        rc, out = _run([str(exe)], workdir, remaining())
        log_parts.append(out)
    else:  # iverilog
        vvp_out = workdir / "sim.vvp"
        command = [tool, "-g2012", "-o", str(vvp_out), "-s", top, *srcs]
        rc, out = _run(command, workdir, remaining())
        log_parts.append(out)
        if rc != 0:
            log_parts.append(f"[iverilog compile failed: exit {rc} / コンパイル失敗]\n")
            return SimResult(False, "".join(log_parts), _newest_waveform(workdir), command)
        vvp = find_tool("vvp")
        if not vvp:
            log_parts.append(
                "vvp が見つかりません (iverilog の実行系)。\n"
                "vvp not found (the Icarus Verilog runtime).\n"
            )
            return SimResult(False, "".join(log_parts), _newest_waveform(workdir), command)
        rc, out = _run([vvp, str(vvp_out)], workdir, remaining())
        log_parts.append(out)

    ok = rc == 0
    if not ok:
        log_parts.append(f"[simulation exited with {rc} / シミュレーション異常終了]\n")
    return SimResult(ok, "".join(log_parts), _newest_waveform(workdir), command)


# -------------------------------------------------------------- stimulus


def _ident(name: str) -> str:
    """Sanitize ``name`` into a valid Python identifier fragment."""
    cleaned = re.sub(r"\W", "_", name)
    return cleaned if cleaned and not cleaned[0].isdigit() else f"_{cleaned}"


def generate_cocotb_test(
    top: str,
    inputs: list[StimSignal],
    outputs: list[StimSignal],
    clock: str = "clk",
    clock_period_ns: int = 10,
    reset: str = "",
    reset_active_low: bool = True,
) -> str:
    """Return cocotb test source driving/checking per-cycle tables.

    Timing model: inputs for cycle ``i`` are driven, the clock rises,
    then outputs are checked 1 ns after that rising edge.  ``None``
    input values leave the previous value driven; ``None`` output
    values skip the check.  If ``reset`` is given it is asserted for
    two cycles before cycle 0.  All mismatches are collected and
    reported together in a final assert listing the failing cycles.
    """
    n_cycles = max([len(s.values) for s in inputs + outputs] or [0])
    in_data = {s.name: list(s.values) for s in inputs}
    out_data = {s.name: list(s.values) for s in outputs}
    widths = {s.name: s.width for s in inputs + outputs}
    assert_level = 0 if reset_active_low else 1
    deassert_level = 1 - assert_level

    reset_block = ""
    if reset:
        reset_block = f'''
    # reset: assert for 2 cycles, then release
    dut.{reset}.value = {assert_level}
    for _ in range(2):
        await RisingEdge(dut.{clock})
    dut.{reset}.value = {deassert_level}
'''

    return f'''"""Auto-generated cocotb stimulus test for {top}.

Generated by pyscope_rtl.sim.generate_cocotb_test.  Inputs are driven
per cycle; outputs are checked 1 ns after the rising clock edge of
the same cycle.  None = don't care (input: keep previous value,
output: skip check).
"""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

CLOCK_PERIOD_NS = {clock_period_ns}
N_CYCLES = {n_cycles}
INPUTS = {in_data!r}
OUTPUTS = {out_data!r}
WIDTHS = {widths!r}


def _value_at(table, name, cycle):
    values = table[name]
    return values[cycle] if cycle < len(values) else None


@cocotb.test()
async def test_{_ident(top)}_stim(dut):
    cocotb.start_soon(Clock(dut.{clock}, CLOCK_PERIOD_NS, units="ns").start())
    for name in INPUTS:
        getattr(dut, name).value = 0
{reset_block}
    mismatches = []  # (cycle, signal, expected, actual)
    for cycle in range(N_CYCLES):
        for name in INPUTS:
            value = _value_at(INPUTS, name, cycle)
            if value is not None:
                getattr(dut, name).value = value
        await RisingEdge(dut.{clock})
        await Timer(1, units="ns")
        for name in OUTPUTS:
            expected = _value_at(OUTPUTS, name, cycle)
            if expected is None:
                continue
            expected &= (1 << WIDTHS[name]) - 1
            try:
                actual = int(getattr(dut, name).value)
            except (ValueError, TypeError):
                actual = str(getattr(dut, name).value)
            if actual != expected:
                mismatches.append((cycle, name, expected, actual))
                dut._log.error(
                    "cycle %d: %s expected %r, got %r",
                    cycle, name, expected, actual,
                )

    assert not mismatches, (
        f"{{len(mismatches)}} output mismatch(es) at cycles "
        f"{{sorted({{m[0] for m in mismatches}})}}: {{mismatches}}"
    )
'''


def generate_stim_makefile(
    top: str,
    sources: list[Path],
    test_module: str = "test_stim",
) -> str:
    """Return a cocotb Makefile for running the generated stimulus test."""
    src_lines = "\n".join(f"VERILOG_SOURCES += {Path(s).resolve()}" for s in sources)
    return f"""# Auto-generated by pyscope_rtl.sim.generate_stim_makefile
SIM ?= verilator
TOPLEVEL_LANG ?= verilog
{src_lines}
TOPLEVEL = {top}
MODULE = {test_module}

ifeq ($(SIM),verilator)
EXTRA_ARGS += --trace --timing
endif

include $(shell cocotb-config --makefiles)/Makefile.sim
"""


def run_stim(
    sources: list[Path],
    top: str,
    inputs: list[StimSignal],
    outputs: list[StimSignal],
    workdir: Path,
    clock: str = "clk",
    reset: str = "",
    clock_period_ns: int = 10,
    reset_active_low: bool = True,
    timeout: float = 300,
) -> SimResult:
    """Write cocotb stimulus files into ``workdir`` and run them via make.

    The generated ``test_stim.py`` and ``Makefile`` are always written.
    If ``make``, ``cocotb-config`` or a simulator (verilator/iverilog)
    is missing, returns ``ok=False`` explaining what is missing and
    where the generated files are, instead of raising.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    test_path = workdir / "test_stim.py"
    makefile_path = workdir / "Makefile"
    test_path.write_text(
        generate_cocotb_test(
            top,
            inputs,
            outputs,
            clock=clock,
            clock_period_ns=clock_period_ns,
            reset=reset,
            reset_active_low=reset_active_low,
        ),
        encoding="utf-8",
    )
    makefile_path.write_text(
        generate_stim_makefile(top, sources, test_module="test_stim"),
        encoding="utf-8",
    )

    make = find_tool("make") or find_tool("mingw32-make") or find_tool("gmake")
    cocotb_config = find_tool("cocotb-config")
    sim_name = "verilator" if find_tool("verilator") else (
        "icarus" if find_tool("iverilog") else None
    )
    command = [make or "make", "-C", str(workdir)]
    if sim_name:
        command.append(f"SIM={sim_name}")

    missing = []
    if not make:
        missing.append("make")
    if not cocotb_config:
        missing.append("cocotb-config (cocotb)")
    if not sim_name:
        missing.append("verilator / iverilog")
    if missing:
        log = (
            "必要なツールが見つからないため実行できませんでした: "
            + ", ".join(missing)
            + "。\n"
            + "Cannot run stimulus: missing tool(s): "
            + ", ".join(missing)
            + ".\n"
            + f"生成したファイル / generated files:\n  {test_path}\n  {makefile_path}\n"
            + "ツールをインストール後、このフォルダで `make` を実行してください。\n"
            + "Install the missing tool(s), then run `make` in that folder.\n"
        )
        return SimResult(ok=False, log=log, waveform_path=None, command=command)

    rc, out = _run(command, workdir, timeout)
    ok = rc == 0
    if not ok:
        out += f"[make exited with {rc} / 刺激シミュレーション失敗]\n"
    return SimResult(ok, out, _newest_waveform(workdir), command)
