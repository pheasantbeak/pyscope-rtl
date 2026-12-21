"""VCD (Value Change Dump) waveform reader and in-memory model.

Pure-stdlib parser for the VCD files produced by Verilator / Icarus /
cocotb testbenches.  Times are kept as raw integers in timescale units;
:meth:`Waveform.timescale_ns` converts one unit to nanoseconds.

The model is deliberately small: a flat dict of hierarchical signal
names (``top.u_ctrl.state``) to :class:`WaveSignal`, each holding its
list of ``(time, value)`` changes.  Values are bit strings (``"0"`` /
``"1"`` / ``"x"`` / ``"z"``), zero/x/z-extended to the declared width,
except real-valued signals whose values keep their decimal text.
Aliases (several ``$var`` declarations sharing one identifier code)
each get their own signal entry receiving the same changes.
"""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Union

__all__ = ["WaveSignal", "Waveform"]

# nanoseconds per timescale unit
_UNIT_NS = {
    "fs": 1e-6,
    "ps": 1e-3,
    "ns": 1.0,
    "us": 1e3,
    "ms": 1e6,
    "s": 1e9,
}

_TIMESCALE_RE = re.compile(r"^(\d+)\s*(fs|ps|ns|us|ms|s)$")
_TIME_RE = re.compile(r"^#(\d+)$")
_VECTOR_RE = re.compile(r"^[bB]([01xXzZ]+)$")
_VECTOR_JOINED_RE = re.compile(r"^[bB]([01xXzZ]+)(\S+)$")
_REAL_RE = re.compile(r"^[rR]([-+0-9.eE]+)$")
_SCALAR_RE = re.compile(r"^([01xXzZ])(\S+)$")
_RANGE_RE = re.compile(r"\[[^\]]*\]$")


@dataclass
class WaveSignal:
    """One signal in the waveform: hierarchical name, width, changes."""

    name: str
    width: int = 1
    var_type: str = "wire"
    changes: list[tuple[int, str]] = field(default_factory=list)

    def value_at(self, time: int) -> Optional[str]:
        """Value at ``time`` (last change at or before it), or None."""
        idx = bisect.bisect_right(self.changes, time, key=lambda c: c[0]) - 1
        return self.changes[idx][1] if idx >= 0 else None


class Waveform:
    """A parsed VCD file.

    Construct from a path or from raw text::

        wave = Waveform("sim.vcd")
        wave = Waveform.from_text(vcd_text)

    A plain string is treated as VCD text when it contains newlines or
    starts with ``$``; otherwise it is treated as a file path.
    """

    def __init__(
        self,
        source: Union[str, Path, None] = None,
        *,
        text: Optional[str] = None,
    ) -> None:
        self.timescale_value: int = 1
        self.timescale_unit: str = "ns"
        self._signals: dict[str, WaveSignal] = {}
        self._end_time: int = 0
        if text is not None:
            self._parse(text)
        elif isinstance(source, Path):
            self._parse(source.read_text(encoding="utf-8", errors="replace"))
        elif isinstance(source, str):
            if "\n" in source or source.lstrip().startswith("$"):
                self._parse(source)
            else:
                self._parse(Path(source).read_text(encoding="utf-8", errors="replace"))
        elif source is not None:
            raise TypeError(f"unsupported source type: {type(source).__name__}")

    # ---------------------------------------------------------- constructors

    @classmethod
    def from_path(cls, path: Union[str, Path]) -> "Waveform":
        """Parse the VCD file at ``path``."""
        return cls(Path(path))

    @classmethod
    def from_text(cls, text: str) -> "Waveform":
        """Parse VCD content held in a string."""
        return cls(text=text)

    # ---------------------------------------------------------- properties

    @property
    def timescale_ns(self) -> float:
        """Duration of one timescale unit in nanoseconds."""
        return self.timescale_value * _UNIT_NS[self.timescale_unit]

    @property
    def end_time(self) -> int:
        """Last timestamp in the file, in timescale units."""
        return self._end_time

    def time_to_ns(self, time: int) -> float:
        """Convert a raw timestamp to nanoseconds."""
        return time * self.timescale_ns

    # ---------------------------------------------------------- accessors

    def signals(self) -> list[str]:
        """Hierarchical names of all signals, in declaration order."""
        return list(self._signals)

    def get_signal(self, name: str) -> Optional[WaveSignal]:
        """The :class:`WaveSignal` for ``name``, or None if unknown."""
        return self._signals.get(name)

    def width(self, name: str) -> int:
        """Declared bit width of ``name`` (KeyError if unknown)."""
        return self._require(name).width

    def changes(self, name: str) -> list[tuple[int, str]]:
        """All ``(time, value)`` changes of ``name`` (KeyError if unknown)."""
        return self._require(name).changes

    def value_at(self, name: str, time: int) -> Optional[str]:
        """Value of ``name`` at ``time``; None before its first change.

        Raises KeyError for an unknown signal name.
        """
        return self._require(name).value_at(time)

    def changes_in_range(
        self, name: str, t0: int, t1: int
    ) -> list[tuple[int, str]]:
        """Changes of ``name`` with ``t0 <= time <= t1`` (inclusive)."""
        changes = self._require(name).changes
        lo = bisect.bisect_left(changes, t0, key=lambda c: c[0])
        hi = bisect.bisect_right(changes, t1, key=lambda c: c[0])
        return changes[lo:hi]

    def __contains__(self, name: str) -> bool:
        return name in self._signals

    def __len__(self) -> int:
        return len(self._signals)

    def __repr__(self) -> str:
        return (
            f"Waveform(signals={len(self._signals)}, "
            f"timescale={self.timescale_value}{self.timescale_unit}, "
            f"end_time={self._end_time})"
        )

    def _require(self, name: str) -> WaveSignal:
        try:
            return self._signals[name]
        except KeyError:
            raise KeyError(f"unknown signal: {name}") from None

    # ---------------------------------------------------------- formatting

    def format_value(
        self,
        name: str,
        value_str: Optional[str],
        enum_map: Optional[dict[str, dict[int, str]]] = None,
    ) -> str:
        """Human-readable rendering of a raw value of signal ``name``.

        ``enum_map`` is the mapping produced by ``Design.enum_map()``:
        hierarchical signal name -> {integer value: enum name}.  When
        the value is a plain integer present in the map, the enum name
        is returned.  Otherwise multi-bit values render as hex
        (``0x1F``), single bits as ``0``/``1``, values containing
        ``x``/``z`` are returned as-is, and real values keep their
        decimal text.  ``None`` renders as ``"-"``.
        """
        if value_str is None:
            return "-"
        value = value_str.strip().lower()
        if not value:
            return "-"
        # real values (decimal point / exponent) pass through untouched
        if not re.fullmatch(r"[01xz]+", value):
            return value_str.strip()
        if "x" in value or "z" in value:
            return value
        int_value = int(value, 2)
        if enum_map:
            names = enum_map.get(name)
            if names is not None and int_value in names:
                return names[int_value]
        signal = self._signals.get(name)
        width = signal.width if signal is not None else len(value)
        if width <= 1:
            return value[-1]
        hex_digits = (width + 3) // 4
        return f"0x{int_value:0{hex_digits}X}"

    # ---------------------------------------------------------- parsing

    def _parse(self, text: str) -> None:
        tokens = iter(text.split())
        scope: list[str] = []
        code_to_names: dict[str, list[str]] = {}
        current_time = 0
        in_definitions = True

        def record(code: str, raw_value: str, is_real: bool = False) -> None:
            for name in code_to_names.get(code, ()):  # aliases all update
                signal = self._signals[name]
                value = raw_value if is_real else _fit_width(raw_value, signal.width)
                changes = signal.changes
                if changes and changes[-1] == (current_time, value):
                    continue  # exact duplicate (e.g. $dumpvars repeat)
                changes.append((current_time, value))

        for token in tokens:
            if in_definitions:
                if token == "$enddefinitions":
                    _skip_to_end(tokens)
                    in_definitions = False
                elif token == "$timescale":
                    self._parse_timescale("".join(_collect_to_end(tokens)))
                elif token == "$scope":
                    parts = _collect_to_end(tokens)
                    if len(parts) >= 2:
                        scope.append(parts[1])
                    elif parts:
                        scope.append(parts[0])
                elif token == "$upscope":
                    _skip_to_end(tokens)
                    if scope:
                        scope.pop()
                elif token == "$var":
                    self._parse_var(_collect_to_end(tokens), scope, code_to_names)
                elif token.startswith("$"):
                    _skip_to_end(tokens)  # $date / $version / $comment / ...
                # stray tokens in the header are ignored
                continue

            # ---- value change section ----
            time_match = _TIME_RE.match(token)
            if time_match:
                current_time = int(time_match.group(1))
                if current_time > self._end_time:
                    self._end_time = current_time
                continue
            if token.startswith("$"):
                # $dumpvars / $dumpon / $dumpoff / $dumpall wrap ordinary
                # value changes; $comment wraps free text.  Only the
                # comment needs skipping; the dump commands' contents are
                # parsed by the normal path and their $end is a no-op.
                if token == "$comment":
                    _skip_to_end(tokens)
                continue
            vector = _VECTOR_RE.match(token)
            if vector:
                code = next(tokens, None)
                if code is not None:
                    record(code, vector.group(1).lower())
                continue
            real = _REAL_RE.match(token)
            if real:
                code = next(tokens, None)
                if code is not None:
                    record(code, real.group(1), is_real=True)
                continue
            if token[0] in "bB":
                joined = _VECTOR_JOINED_RE.match(token)
                if joined:
                    record(joined.group(2), joined.group(1).lower())
                    continue
            if token[0] in "sS" and len(token) > 1:
                # string value: s<text> <code>
                code = next(tokens, None)
                if code is not None:
                    record(code, token[1:], is_real=True)
                continue
            scalar = _SCALAR_RE.match(token)
            if scalar:
                record(scalar.group(2), scalar.group(1).lower())
                continue
            if token in "01xXzZ":
                # scalar value separated from its code by whitespace
                code = next(tokens, None)
                if code is not None:
                    record(code, token.lower())
                continue
            # unknown token: ignore rather than abort the whole parse

        # VCD timestamps are non-decreasing in practice; sort defensively
        # (stable, so same-time order is preserved) for bisect correctness.
        for signal in self._signals.values():
            if any(
                signal.changes[i][0] > signal.changes[i + 1][0]
                for i in range(len(signal.changes) - 1)
            ):
                signal.changes.sort(key=lambda c: c[0])

    def _parse_timescale(self, text: str) -> None:
        match = _TIMESCALE_RE.match(text.strip())
        if match:
            self.timescale_value = int(match.group(1))
            self.timescale_unit = match.group(2)

    def _parse_var(
        self,
        parts: list[str],
        scope: list[str],
        code_to_names: dict[str, list[str]],
    ) -> None:
        """Handle ``$var <type> <width> <code> <name> [range] $end``."""
        if len(parts) < 4:
            return
        var_type, width_text, code, name = parts[0], parts[1], parts[2], parts[3]
        try:
            width = int(width_text)
        except ValueError:
            width = 1
        if var_type in ("real", "realtime"):
            width = max(width, 64)
        # strip a trailing bit-select, attached ("count[7:0]") or separate
        name = _RANGE_RE.sub("", name)
        full_name = ".".join([*scope, name]) if scope else name
        if full_name not in self._signals:
            self._signals[full_name] = WaveSignal(
                name=full_name, width=width, var_type=var_type
            )
        names = code_to_names.setdefault(code, [])
        if full_name not in names:
            names.append(full_name)


def _collect_to_end(tokens: Iterable[str]) -> list[str]:
    """Collect tokens up to (and consuming) the next ``$end``."""
    parts: list[str] = []
    for token in tokens:
        if token == "$end":
            break
        parts.append(token)
    return parts


def _skip_to_end(tokens: Iterable[str]) -> None:
    for token in tokens:
        if token == "$end":
            break


def _fit_width(value: str, width: int) -> str:
    """Extend/truncate a bit string to ``width`` (x/z extend as x/z)."""
    if width <= 0:
        return value
    if len(value) > width:
        return value[-width:]
    if len(value) < width:
        pad = value[0] if value and value[0] in "xz" else "0"
        return pad * (width - len(value)) + value
    return value
