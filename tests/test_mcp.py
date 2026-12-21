"""Tests for the MCP tool functions (plain functions, no transport)."""
import json

import pytest

from pyscope_rtl.mcp_server import (
    tool_cdc,
    tool_cone,
    tool_diagram,
    tool_diagnostics,
    tool_lint,
    tool_modules,
    tool_pipeline,
    tool_state_machines,
)

FSM_SV = """
module fsm_top (
    input  logic clk,
    input  logic rst_n,
    input  logic go,
    output logic done
);
    typedef enum logic [1:0] {IDLE, RUN, FIN} state_t;
    state_t state, next_state;
    logic unused_sig;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            state <= IDLE;
        else
            state <= next_state;
    end

    always_comb begin
        next_state = state;
        done = 1'b0;
        case (state)
            IDLE: if (go) next_state = RUN;
            RUN:  next_state = FIN;
            FIN:  begin
                done = 1'b1;
                next_state = IDLE;
            end
            default: next_state = IDLE;
        endcase
    end

    assign unused_sig = go;
endmodule
"""


@pytest.fixture()
def files(tmp_path):
    path = tmp_path / "fsm_top.sv"
    path.write_text(FSM_SV)
    return [str(path)]


def _assert_jsonable(obj):
    json.dumps(obj)  # raises if not JSON-serializable


def test_modules(files):
    result = tool_modules(files)
    _assert_jsonable(result)
    assert "fsm_top" in result["definitions"]
    assert result["tops"], "expected a top instance"
    top = result["instances"][0]
    assert top["module"] == "fsm_top"
    port_names = {p["name"] for p in top["ports"]}
    assert {"clk", "rst_n", "go", "done"} <= port_names


def test_state_machines(files):
    result = tool_state_machines(files)
    _assert_jsonable(result)
    fsms = result["state_machines"]
    assert len(fsms) == 1
    fsm = fsms[0]
    assert fsm["state_signal"] == "state"
    assert set(fsm["states"]) == {"IDLE", "RUN", "FIN"}
    assert fsm["reset_state"] == "IDLE"
    assert fsm["clock"] == "clk"
    transitions = {(t["from"], t["to"]) for t in fsm["transitions"]}
    assert ("IDLE", "RUN") in transitions
    assert ("RUN", "FIN") in transitions
    assert ("FIN", "IDLE") in transitions
    idle_run = [t for t in fsm["transitions"]
                if t["from"] == "IDLE" and t["to"] == "RUN"]
    assert idle_run and "go" in idle_run[0]["cond"]
    assert fsm["unreachable"] == []


def test_cone_and_lint(files):
    top = tool_modules(files)["tops"][0]

    cone_result = tool_cone(files, f"{top}.done", direction="drivers", depth=4)
    _assert_jsonable(cone_result)
    node_signals = {n["signal"] for n in cone_result["nodes"]}
    assert f"{top}.done" in node_signals
    assert f"{top}.state" in node_signals  # done is decoded from state

    loads = tool_cone(files, f"{top}.go", direction="loads", depth=4)
    assert f"{top}.next_state" in {n["signal"] for n in loads["nodes"]}

    lint_result = tool_lint(files)
    _assert_jsonable(lint_result)
    unused = [i for i in lint_result["issues"] if i["kind"] == "unused"]
    assert any(i["signal"].endswith(".unused_sig") for i in unused)


def test_pipeline_cdc_diagnostics_diagram(files):
    top = tool_modules(files)["tops"][0]

    pipe = tool_pipeline(files, src=f"{top}.go", dst=f"{top}.done")
    _assert_jsonable(pipe)
    assert "stages" in pipe
    assert pipe["latency"]["src"] == f"{top}.go"

    cdc_result = tool_cdc(files)
    _assert_jsonable(cdc_result)
    assert cdc_result["crossings"] == []  # single clock domain

    diag = tool_diagnostics(files)
    _assert_jsonable(diag)
    assert isinstance(diag["diagnostics"], list)

    diagram = tool_diagram(files)
    _assert_jsonable(diagram)
    assert diagram["module"] == "fsm_top"
    box_kinds = {b["kind"] for b in diagram["boxes"]}
    assert {"port", "process", "assign"} <= box_kinds
    assert diagram["edges"], "expected diagram edges"
    assert any(p["kind"] == "always_ff" for p in diagram["processes"])


def test_server_registers_tools():
    from pyscope_rtl.mcp_server import build_server

    server = build_server()
    assert server is not None
