import os
import stat
import sys
from pathlib import Path

from pyscope_rtl.wave_import import convert_waveform, detect_format

VCD = "$timescale 1ns $end\n$scope module top $end\n$var wire 1 ! clk $end\n$upscope $end\n$enddefinitions $end\n#0\n0!\n#10\n1!\n"


def _fake_converter(tmp_path: Path) -> Path:
    script = tmp_path / "fake_convert.py"
    script.write_text(
        "import sys\n"
        "args = sys.argv[1:]\n"
        "out = args[args.index('-o') + 1] if '-o' in args else args[args.index('-output') + 1]\n"
        f"open(out, 'w').write({VCD!r})\n"
        "print('converted', args)\n"
    )
    return script


def test_detect_format(tmp_path):
    assert detect_format("a.vcd") == "vcd"
    assert detect_format("a.fsdb") == "fsdb"
    assert detect_format("waves.shm") == "shm"
    assert detect_format("waves.trn") == "shm"
    assert detect_format("a.fst") == "fst"
    shm_dir = tmp_path / "waves.shm"
    shm_dir.mkdir()
    (shm_dir / "waves.trn").write_bytes(b"x")
    assert detect_format(shm_dir) == "shm"


def test_fsdb_convert_with_template(tmp_path):
    src = tmp_path / "waves.fsdb"
    src.write_bytes(b"fake fsdb")
    script = _fake_converter(tmp_path)
    result = convert_waveform(
        src, command_template=f"{sys.executable} {script} {{input}} -o {{output}}"
    )
    assert result.ok, result.log
    assert result.vcd_path.exists()
    assert "clk" in result.vcd_path.read_text()
    # second run hits the cache
    again = convert_waveform(
        src, command_template=f"{sys.executable} {script} {{input}} -o {{output}}"
    )
    assert again.ok and again.cached


def test_shm_directory_convert(tmp_path, monkeypatch):
    shm_dir = tmp_path / "waves.shm"
    shm_dir.mkdir()
    (shm_dir / "waves.trn").write_bytes(b"fake trn")
    script = _fake_converter(tmp_path)
    monkeypatch.setenv(
        "PYSCOPE_SHM_CMD", f"{sys.executable} {script} {{input}} -output {{output}}"
    )
    result = convert_waveform(shm_dir, begin="2ns", end="5ns")
    assert result.ok, result.log
    assert result.format == "shm"
    assert result.vcd_path.exists()


def test_missing_tool_message(tmp_path, monkeypatch):
    src = tmp_path / "waves.fsdb"
    src.write_bytes(b"fake")
    monkeypatch.delenv("PYSCOPE_FSDB_CMD", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))  # no fsdb2vcd here
    result = convert_waveform(src)
    assert not result.ok
    assert "fsdb2vcd" in result.log
    assert "PYSCOPE_FSDB_CMD" in result.log


def test_vcd_passthrough(tmp_path):
    src = tmp_path / "a.vcd"
    src.write_text(VCD)
    result = convert_waveform(src)
    assert result.ok and result.vcd_path == src
