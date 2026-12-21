"""Import commercial waveform databases (FSDB / SHM) via vendor converters.

FSDB (Synopsys Verdi) and SHM/SST2 (Cadence SimVision) are proprietary
formats, so we do not parse them ourselves.  Instead we call the vendor's
own conversion utility to produce VCD, then feed that to wave.Waveform:

- FSDB: ``fsdb2vcd <input.fsdb> -o <output.vcd>``
- SHM:  ``simvisdbutil <input.trn> -vcd -output <output.vcd>``
- FST:  ``fst2vcd -f <input.fst> -o <output.vcd>`` (GTKWave, bonus)

The exact command can be overridden per format with an environment
variable containing a template with ``{input}`` / ``{output}`` /
``{scope}`` / ``{begin}`` / ``{end}`` placeholders:

- ``PYSCOPE_FSDB_CMD``
- ``PYSCOPE_SHM_CMD``
- ``PYSCOPE_FST_CMD``

Example: ``PYSCOPE_FSDB_CMD="fsdb2vcd {input} -o {output} -sv"``
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ENV_TEMPLATES = {
    "fsdb": "PYSCOPE_FSDB_CMD",
    "shm": "PYSCOPE_SHM_CMD",
    "fst": "PYSCOPE_FST_CMD",
}

DEFAULT_TOOLS = {
    "fsdb": "fsdb2vcd",
    "shm": "simvisdbutil",
    "fst": "fst2vcd",
}

_TOOL_HINTS = {
    "fsdb": "fsdb2vcd は Synopsys Verdi に含まれます。Verdi の bin を PATH に入れてください。",
    "shm": "simvisdbutil は Cadence Xcelium/SimVision に含まれます。Cadence の bin を PATH に入れてください。",
    "fst": "fst2vcd は GTKWave に含まれます。",
}


@dataclass
class ConvertResult:
    ok: bool
    format: str  # vcd | fsdb | shm | fst | unknown
    vcd_path: Optional[Path] = None
    log: str = ""
    command: list[str] = None
    cached: bool = False

    def __post_init__(self):
        if self.command is None:
            self.command = []


def detect_format(path: str | Path) -> str:
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".vcd":
        return "vcd"
    if suffix == ".fsdb":
        return "fsdb"
    if suffix in (".shm", ".trn", ".dsn"):
        return "shm"
    if suffix == ".fst":
        return "fst"
    if p.is_dir() and any(p.glob("*.trn")):
        return "shm"
    return "unknown"


def _resolve_shm_input(path: Path) -> Path:
    """SHM is usually a directory (waves.shm/) containing a .trn file."""
    if path.is_dir():
        trns = sorted(path.glob("*.trn"))
        if trns:
            return trns[0]
    if path.suffix.lower() == ".dsn":
        trn = path.with_suffix(".trn")
        if trn.exists():
            return trn
    return path


def _default_command(
    fmt: str,
    tool: str,
    src: Path,
    dst: Path,
    scope: str,
    begin: str,
    end: str,
) -> list[str]:
    if fmt == "fsdb":
        cmd = [tool, str(src), "-o", str(dst)]
        if begin:
            cmd += ["-bt", begin]
        if end:
            cmd += ["-et", end]
        return cmd
    if fmt == "shm":
        cmd = [tool, str(src), "-vcd", "-output", str(dst)]
        if begin or end:
            cmd += ["-range", f"{begin}:{end}"]
        if scope:
            cmd += ["-scope", scope]
        return cmd
    if fmt == "fst":
        return [tool, "-f", str(src), "-o", str(dst)]
    return [tool, str(src), str(dst)]


def convert_waveform(
    path: str | Path,
    output: str | Path | None = None,
    scope: str = "",
    begin: str = "",
    end: str = "",
    command_template: str = "",
    force: bool = False,
    timeout: int = 1800,
) -> ConvertResult:
    """Convert FSDB/SHM/FST to VCD (VCD input passes through unchanged)."""
    src = Path(path)
    fmt = detect_format(src)
    if fmt == "vcd":
        return ConvertResult(ok=True, format=fmt, vcd_path=src, log="already VCD")
    if fmt == "unknown":
        return ConvertResult(
            ok=False,
            format=fmt,
            log=f"対応していない波形形式です: {src}（.vcd / .fsdb / .shm / .trn / .fst）",
        )
    if not src.exists():
        return ConvertResult(ok=False, format=fmt, log=f"ファイルがありません: {src}")

    real_src = _resolve_shm_input(src) if fmt == "shm" else src
    if output:
        dst = Path(output)
    else:
        base = src if src.is_file() else real_src
        dst = base.with_suffix(".converted.vcd")
    # cache: reuse a converted file newer than the source
    if not force and dst.exists() and dst.stat().st_mtime >= real_src.stat().st_mtime:
        return ConvertResult(
            ok=True, format=fmt, vcd_path=dst, log=f"cached: {dst}", cached=True
        )

    template = command_template or os.environ.get(ENV_TEMPLATES[fmt], "")
    if template:
        rendered = template.format(
            input=str(real_src), output=str(dst), scope=scope, begin=begin, end=end
        )
        command = shlex.split(rendered, posix=os.name != "nt")
        if os.name == "nt":
            command = [c.strip('"') for c in command]
    else:
        tool_name = DEFAULT_TOOLS[fmt]
        tool = shutil.which(tool_name)
        if not tool:
            return ConvertResult(
                ok=False,
                format=fmt,
                log=(
                    f"変換ツール {tool_name} が PATH に見つかりません。\n"
                    f"{_TOOL_HINTS[fmt]}\n"
                    f"別のコマンドを使う場合は環境変数 {ENV_TEMPLATES[fmt]} に "
                    "テンプレートを設定してください"
                    "（例: \"fsdb2vcd {input} -o {output} -sv\"）。"
                ),
            )
        command = _default_command(fmt, tool, real_src, dst, scope, begin, end)

    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        log = f"$ {' '.join(command)}\n{proc.stdout or ''}"
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        return ConvertResult(
            ok=False, format=fmt, command=command,
            log=f"変換がタイムアウトしました（{timeout}秒）: {' '.join(command)}",
        )
    except OSError as exc:
        return ConvertResult(
            ok=False, format=fmt, command=command, log=f"変換コマンドを実行できません: {exc}"
        )
    if rc != 0 or not dst.exists():
        return ConvertResult(
            ok=False,
            format=fmt,
            command=command,
            log=log + f"\n変換に失敗しました（exit {rc}）。出力: {dst}",
        )
    return ConvertResult(ok=True, format=fmt, vcd_path=dst, log=log, command=command)


def load_waveform(path: str | Path, **convert_kwargs):
    """Convert if needed, then return (Waveform, ConvertResult)."""
    from .wave import Waveform

    result = convert_waveform(path, **convert_kwargs)
    if not result.ok:
        raise RuntimeError(result.log)
    return Waveform(result.vcd_path), result
