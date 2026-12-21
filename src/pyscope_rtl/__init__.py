"""pyscope-rtl: SystemVerilog block diagrams, FSMs, waveforms and analyses.

One IR (see ir.py), many views: GUI, CLI and MCP all read the same
elaborated design produced by the pyslang frontend.
"""

__version__ = "0.1.0"

from .frontend import load_design
from .ir import Design, Instance

__all__ = ["load_design", "Design", "Instance", "__version__"]
