"""Tests for pyscope_rtl.wave (VCD reader)."""
from __future__ import annotations

import pytest

from pyscope_rtl.wave import Waveform

VCD = """\
$date Sat Dec 19 2026 $end
$version test $end
$timescale 10ps $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 1 " rst_n $end
$var reg 8 # count [7:0] $end
$var reg 8 # count_alias [7:0] $end
$scope module u_ctrl $end
$var reg 2 $ state [1:0] $end
$var real 64 % voltage $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
0"
bxxxxxxxx #
b00 $
r0.0 %
$end
#5
1!
1"
b00000000 #
#10
0!
b00000001 #
b01 $
#15
1!
b00011111 #
#20
0!
b10x1z000 #
b10 $
r3.3 %
#30
b11 $
"""


@pytest.fixture()
def wave(tmp_path):
    path = tmp_path / "sim.vcd"
    path.write_text(VCD, encoding="utf-8")
    return Waveform(path)


def test_timescale(wave):
    assert wave.timescale_value == 10
    assert wave.timescale_unit == "ps"
    assert wave.timescale_ns == pytest.approx(0.01)
    assert wave.time_to_ns(100) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "timescale,expected_ns",
    [
        ("1fs", 1e-6),
        ("100ps", 0.1),
        ("1 ns", 1.0),
        ("10us", 10_000.0),
        ("1ms", 1e6),
        ("1s", 1e9),
    ],
)
def test_timescale_units(timescale, expected_ns):
    text = f"$timescale {timescale} $end\n$enddefinitions $end\n"
    assert Waveform.from_text(text).timescale_ns == pytest.approx(expected_ns)


def test_signals_hierarchical(wave):
    assert wave.signals() == [
        "top.clk",
        "top.rst_n",
        "top.count",
        "top.count_alias",
        "top.u_ctrl.state",
        "top.u_ctrl.voltage",
    ]
    assert wave.width("top.count") == 8
    assert wave.width("top.u_ctrl.state") == 2
    assert "top.clk" in wave
    assert len(wave) == 6


def test_dumpvars_and_scalar_changes(wave):
    assert wave.changes("top.clk") == [
        (0, "0"),
        (5, "1"),
        (10, "0"),
        (15, "1"),
        (20, "0"),
    ]
    assert wave.value_at("top.rst_n", 4) == "0"
    assert wave.value_at("top.rst_n", 5) == "1"


def test_vector_changes_and_x_value(wave):
    assert wave.value_at("top.count", 0) == "xxxxxxxx"
    assert wave.value_at("top.count", 4) == "xxxxxxxx"
    assert wave.value_at("top.count", 5) == "00000000"
    assert wave.value_at("top.count", 9) == "00000000"
    assert wave.value_at("top.count", 14) == "00000001"
    assert wave.value_at("top.count", 15) == "00011111"
    assert wave.value_at("top.count", 100) == "10x1z000"


def test_alias_shares_changes(wave):
    assert wave.changes("top.count_alias") == wave.changes("top.count")
    assert wave.value_at("top.count_alias", 15) == "00011111"


def test_value_at_before_first_change(wave):
    # state first changes at t=0 via $dumpvars; nothing exists before that
    text = (
        "$timescale 1ns $end\n"
        "$scope module top $end\n"
        "$var wire 1 ! a $end\n"
        "$upscope $end\n"
        "$enddefinitions $end\n"
        "#10\n1!\n"
    )
    late = Waveform.from_text(text)
    assert late.value_at("top.a", 0) is None
    assert late.value_at("top.a", 9) is None
    assert late.value_at("top.a", 10) == "1"


def test_changes_in_range(wave):
    assert wave.changes_in_range("top.count", 5, 15) == [
        (5, "00000000"),
        (10, "00000001"),
        (15, "00011111"),
    ]
    assert wave.changes_in_range("top.count", 11, 14) == []
    assert wave.changes_in_range("top.clk", 0, 100) == wave.changes("top.clk")


def test_end_time(wave):
    assert wave.end_time == 30


def test_real_values(wave):
    assert wave.value_at("top.u_ctrl.voltage", 0) == "0.0"
    assert wave.value_at("top.u_ctrl.voltage", 25) == "3.3"
    assert wave.format_value("top.u_ctrl.voltage", "3.3") == "3.3"


def test_format_value_hex_and_scalar(wave):
    assert wave.format_value("top.count", "00011111") == "0x1F"
    assert wave.format_value("top.count", "00000001") == "0x01"
    assert wave.format_value("top.clk", "1") == "1"
    assert wave.format_value("top.clk", None) == "-"


def test_format_value_xz_preserved(wave):
    assert wave.format_value("top.count", "10x1z000") == "10x1z000"
    assert wave.format_value("top.count", "xxxxxxxx") == "xxxxxxxx"


def test_format_value_enum(wave):
    enum_map = {"top.u_ctrl.state": {0: "S_IDLE", 1: "S_RUN", 2: "S_DONE"}}
    assert wave.format_value("top.u_ctrl.state", "00", enum_map) == "S_IDLE"
    assert wave.format_value("top.u_ctrl.state", "01", enum_map) == "S_RUN"
    assert wave.format_value("top.u_ctrl.state", "10", enum_map) == "S_DONE"
    # value not in the enum map falls back to hex
    assert wave.format_value("top.u_ctrl.state", "11", enum_map) == "0x3"
    # x values never resolve through the enum map
    assert wave.format_value("top.u_ctrl.state", "0x", enum_map) == "0x"
    # without an enum map, plain hex
    assert wave.format_value("top.u_ctrl.state", "01") == "0x1"


def test_enum_state_timeline(wave):
    enum_map = {"top.u_ctrl.state": {0: "S_IDLE", 1: "S_RUN", 2: "S_DONE"}}
    timeline = [
        (t, wave.format_value("top.u_ctrl.state", v, enum_map))
        for t, v in wave.changes("top.u_ctrl.state")
    ]
    assert timeline == [
        (0, "S_IDLE"),
        (10, "S_RUN"),
        (20, "S_DONE"),
        (30, "0x3"),
    ]


def test_unknown_signal_raises(wave):
    with pytest.raises(KeyError):
        wave.value_at("top.nope", 0)
    with pytest.raises(KeyError):
        wave.changes_in_range("top.nope", 0, 1)
    assert wave.get_signal("top.nope") is None


def test_short_vector_is_extended():
    text = (
        "$timescale 1ns $end\n"
        "$scope module top $end\n"
        "$var reg 8 ! data [7:0] $end\n"
        "$var reg 4 \" nibble [3:0] $end\n"
        "$upscope $end\n"
        "$enddefinitions $end\n"
        "#0\nb1 !\nbx \"\n#5\nbz \"\n"
    )
    wave = Waveform.from_text(text)
    assert wave.value_at("top.data", 0) == "00000001"
    assert wave.value_at("top.nibble", 0) == "xxxx"
    assert wave.value_at("top.nibble", 5) == "zzzz"
