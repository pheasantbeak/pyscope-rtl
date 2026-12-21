"""pyslang frontend: SystemVerilog sources -> IR (see ir.py).

Uses the semantic model for hierarchy / ports / connections / types and
the elaborated statement tree for process bodies.  Anything we cannot map
is reported as a diagnostic instead of being silently dropped.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable, Optional

from .ir import (
    Assign,
    Design,
    Diagnostic,
    Expr,
    Instance,
    Port,
    PortConn,
    Process,
    Signal,
    SourceLoc,
    Stmt,
)
from .loader import LoadSpec, resolve_inputs

# ---------------------------------------------------------------- helpers


def const_to_int(value: Any) -> Optional[int]:
    """Best-effort conversion of a pyslang ConstantValue / SVInt to int."""
    if value is None:
        return None
    v = getattr(value, "value", value)
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    text = str(v).strip().replace("_", "")
    m = re.fullmatch(r"(?:\d+)?'([bBoOdDhH])([0-9a-fA-FxXzZ?]+)", text)
    if m:
        digits = m.group(2)
        if re.search(r"[xXzZ?]", digits):
            return None
        base = {"b": 2, "o": 8, "d": 10, "h": 16}[m.group(1).lower()]
        try:
            return int(digits, base)
        except ValueError:
            return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return None


class Frontend:
    def __init__(self, spec: LoadSpec):
        self.spec = spec
        self.comp = None
        self.sm = None  # source manager
        self.diagnostics: list[Diagnostic] = []

    # -- locations ------------------------------------------------------
    def loc(self, obj: Any) -> SourceLoc:
        location = getattr(obj, "location", None)
        if location is None:
            rng = getattr(obj, "sourceRange", None)
            location = getattr(rng, "start", None) if rng is not None else None
        if location is None or self.sm is None:
            return SourceLoc()
        try:
            return SourceLoc(
                file=self.sm.getFileName(location) or "",
                line=int(self.sm.getLineNumber(location)),
                col=int(self.sm.getColumnNumber(location)),
            )
        except Exception:
            return SourceLoc()

    # -- expressions ----------------------------------------------------
    def expr(self, e: Any) -> Expr:
        if e is None:
            return Expr()
        text = ""
        syntax = getattr(e, "syntax", None)
        if syntax is not None:
            try:
                text = " ".join(str(syntax).split())
            except Exception:
                text = ""
        refs: list[str] = []

        def visit(node: Any) -> bool:
            if type(node).__name__ == "NamedValueExpression":
                sym = getattr(node, "symbol", None)
                kind = str(getattr(sym, "kind", ""))
                # only real signals count as references (not enum/param)
                if sym is not None and any(
                    k in kind for k in ("Variable", "Net", "Port")
                ):
                    name = getattr(sym, "name", "")
                    if name and name not in refs:
                        refs.append(name)
            return True

        try:
            e.visit(visit)
        except Exception:
            pass
        const = const_to_int(getattr(e, "constant", None))
        if not text:
            if len(refs) == 1:
                text = refs[0]
            elif const is not None:
                text = str(const)
        return Expr(text=text, refs=refs, const=const, loc=self.loc(e))

    def target_name(self, e: Any) -> str:
        """Left-hand side signal name of an assignment expression."""
        if e is None:
            return ""
        # unwrap element/member selects to the base symbol
        node = e
        for _ in range(8):
            sym = getattr(node, "symbol", None)
            if sym is not None and getattr(sym, "name", ""):
                return sym.name
            nxt = getattr(node, "value", None) or getattr(node, "operand", None)
            if nxt is None:
                break
            node = nxt
        refs = self.expr(e).refs
        return refs[0] if refs else ""

    # -- statements -----------------------------------------------------
    def stmt(self, s: Any) -> Stmt:
        if s is None:
            return Stmt(kind="other")
        tname = type(s).__name__
        loc = self.loc(s)
        if tname in ("BlockStatement",):
            return Stmt(kind="block", loc=loc, body=[self.stmt(s.body)])
        if tname == "StatementList":
            return Stmt(kind="list", loc=loc, body=[self.stmt(x) for x in s.list])
        if tname == "TimedStatement":
            return Stmt(kind="timed", loc=loc, body=[self.stmt(s.stmt)])
        if tname == "ConditionalStatement":
            conds = getattr(s, "conditions", []) or []
            cond = self.expr(conds[0].expr) if conds else Expr()
            return Stmt(
                kind="if",
                loc=loc,
                cond=cond,
                then=self.stmt(s.ifTrue),
                otherwise=self.stmt(s.ifFalse) if getattr(s, "ifFalse", None) else None,
            )
        if tname == "CaseStatement":
            items = []
            for group in getattr(s, "items", []) or []:
                labels = [self.expr(x) for x in getattr(group, "expressions", [])]
                items.append((labels, self.stmt(group.stmt)))
            return Stmt(
                kind="case",
                loc=loc,
                case_expr=self.expr(s.expr),
                items=items,
                default=self.stmt(s.defaultCase)
                if getattr(s, "defaultCase", None) is not None
                else None,
            )
        if tname in ("ForLoopStatement", "ForeachLoopStatement"):
            body = getattr(s, "body", None) or getattr(s, "stmt", None)
            stop = getattr(s, "stopExpr", None)
            return Stmt(
                kind="for",
                loc=loc,
                cond=self.expr(stop) if stop is not None else None,
                body=[self.stmt(body)] if body is not None else [],
            )
        if tname in ("WhileLoopStatement", "DoWhileLoopStatement", "RepeatLoopStatement"):
            body = getattr(s, "body", None) or getattr(s, "stmt", None)
            cond = getattr(s, "cond", None) or getattr(s, "condition", None)
            return Stmt(
                kind="while",
                loc=loc,
                cond=self.expr(cond) if cond is not None else None,
                body=[self.stmt(body)] if body is not None else [],
            )
        if tname == "ExpressionStatement":
            e = s.expr
            if type(e).__name__ == "AssignmentExpression":
                return Stmt(
                    kind="assign",
                    loc=loc,
                    target=self.target_name(e.left),
                    value=self.expr(e.right),
                    nonblocking=bool(getattr(e, "isNonBlocking", False)),
                )
            return Stmt(kind="expr", loc=loc, expr=self.expr(e))
        if tname in ("ReturnStatement", "BreakStatement", "ContinueStatement"):
            return Stmt(kind=tname.replace("Statement", "").lower(), loc=loc)
        if tname == "EmptyStatement":
            return Stmt(kind="other", loc=loc, text=";")
        # variable declarations inside processes etc.: keep as opaque
        syntax = getattr(s, "syntax", None)
        text = ""
        if syntax is not None:
            try:
                text = " ".join(str(syntax).split())[:120]
            except Exception:
                pass
        return Stmt(kind="other", loc=loc, text=text)

    # -- types ----------------------------------------------------------
    def enum_values(self, type_obj: Any) -> dict[int, str]:
        if type_obj is None or not getattr(type_obj, "isEnum", False):
            return {}
        canonical = getattr(type_obj, "canonicalType", type_obj)
        values: dict[int, str] = {}

        def visit(node: Any) -> bool:
            if type(node).__name__ == "EnumValueSymbol":
                v = const_to_int(getattr(node, "value", None))
                if v is not None:
                    values[v] = node.name
            return True

        try:
            canonical.visit(visit)
        except Exception:
            pass
        return values

    def type_info(self, sym: Any) -> tuple[int, str, dict[int, str]]:
        t = getattr(sym, "type", None)
        if t is None:
            return 1, "", {}
        width = int(getattr(t, "bitWidth", 1) or 1)
        return width, str(t), self.enum_values(t)

    # -- processes ------------------------------------------------------
    def process(self, sym: Any) -> Process:
        kind_map = {
            "AlwaysFF": "always_ff",
            "AlwaysComb": "always_comb",
            "AlwaysLatch": "always_latch",
            "Always": "always",
            "Initial": "initial",
            "Final": "final",
        }
        raw_kind = str(getattr(sym, "procedureKind", "")).split(".")[-1]
        proc = Process(kind=kind_map.get(raw_kind, raw_kind.lower()), loc=self.loc(sym))
        body = getattr(sym, "body", None)
        # sensitivity / clock / reset from timing control
        events: list[tuple[str, str]] = []

        def visit(node: Any) -> bool:
            if type(node).__name__ == "SignalEventControl":
                edge = str(getattr(node, "edge", "")).split(".")[-1].lower()
                refs = self.expr(getattr(node, "expr", None)).refs
                if refs:
                    events.append((refs[0], edge))
            return True

        if body is not None:
            try:
                body.visit(visit)
            except Exception:
                pass
        proc.sensitivity = [name for name, _ in events]
        if proc.kind == "always_ff" and events:
            proc.clock, proc.clock_edge = events[0]
            if len(events) > 1:
                proc.reset, proc.reset_edge = events[1]
        proc.body = self.stmt(body) if body is not None else None
        reads: list[str] = []
        writes: list[str] = []
        _collect_reads_writes(proc.body, reads, writes)
        # clock/reset are not data reads
        proc.reads = [r for r in reads if r not in (proc.clock, proc.reset)]
        proc.writes = writes
        proc.assignments = _collect_assignments(proc.body, proc.clock, proc.reset)
        return proc

    # -- instances ------------------------------------------------------
    def instance(self, sym: Any, connections: list[PortConn]) -> Instance:
        body = sym.body
        inst = Instance(
            name=sym.name,
            module=getattr(getattr(sym, "definition", None), "name", sym.name),
            path=getattr(sym, "hierarchicalPath", sym.name),
            connections=connections,
            loc=self.loc(sym),
            def_loc=self.loc(getattr(sym, "definition", None)),
        )
        for p in getattr(body, "portList", []) or []:
            width, type_name, enums = self.type_info(p)
            direction = str(getattr(p, "direction", "")).split(".")[-1].lower()
            inst.ports.append(
                Port(
                    name=p.name,
                    direction=direction,
                    width=width,
                    type_name=type_name,
                    enum_values=enums,
                    loc=self.loc(p),
                )
            )
        for param in getattr(body, "parameters", []) or []:
            inst.parameters[param.name] = const_to_int(getattr(param, "value", None))
        self._fill_scope(body, inst, prefix="")
        return inst

    def _fill_scope(self, scope: Any, inst: Instance, prefix: str) -> None:
        try:
            members = list(scope)
        except Exception:
            members = []
        for member in members:
            tname = type(member).__name__
            if tname == "PortSymbol":
                continue  # already in portList; internal net/var handled below
            if tname in ("VariableSymbol", "NetSymbol"):
                name = prefix + member.name
                if inst.signal(name) is None:
                    width, type_name, enums = self.type_info(member)
                    inst.signals.append(
                        Signal(
                            name=name,
                            width=width,
                            type_name=type_name,
                            kind="net" if tname == "NetSymbol" else "variable",
                            enum_values=enums,
                            loc=self.loc(member),
                        )
                    )
            elif tname == "ParameterSymbol":
                name = prefix + member.name
                if inst.signal(name) is None:
                    width, type_name, enums = self.type_info(member)
                    inst.signals.append(
                        Signal(
                            name=name,
                            width=width,
                            type_name=type_name,
                            kind="localparam"
                            if getattr(member, "isLocalParam", False)
                            else "parameter",
                            const_value=const_to_int(getattr(member, "value", None)),
                            enum_values=enums,
                            loc=self.loc(member),
                        )
                    )
            elif tname == "InstanceSymbol":
                conns: list[PortConn] = []
                for pc in getattr(member, "portConnections", []) or []:
                    port = getattr(pc, "port", None)
                    if port is None:
                        continue
                    direction = str(getattr(port, "direction", "")).split(".")[-1].lower()
                    expr = self.expr(getattr(pc, "expression", None))
                    # output connections elaborate to an assignment; keep RHS text
                    conns.append(PortConn(port=port.name, direction=direction, expr=expr))
                inst.children.append(self.instance(member, conns))
            elif tname == "ProceduralBlockSymbol":
                inst.processes.append(self.process(member))
            elif tname == "ContinuousAssignSymbol":
                assignment = getattr(member, "assignment", None)
                if assignment is not None:
                    inst.assigns.append(
                        Assign(
                            target=self.target_name(assignment.left),
                            value=self.expr(assignment.right),
                            loc=self.loc(member),
                        )
                    )
            elif tname in ("GenerateBlockSymbol", "GenerateBlockArraySymbol"):
                # flatten generate scopes into the parent instance
                entries = getattr(member, "entries", None)
                if entries:
                    for entry in entries:
                        self._fill_scope(entry, inst, prefix)
                else:
                    self._fill_scope(member, inst, prefix)
            elif tname in (
                "WildcardImportSymbol",
                "ExplicitImportSymbol",
                "GenvarSymbol",
                "SubroutineSymbol",
                "TypeAliasType",
                "EnumType",
                "TransparentMemberSymbol",
            ):
                continue
            else:
                # interface instances, assertions, covergroups, ...: report once
                self.diagnostics.append(
                    Diagnostic(
                        severity="note",
                        code="PS0101",
                        message=f"unsupported construct skipped: {tname} "
                        f"({getattr(member, 'name', '')}) in {inst.path}",
                        loc=self.loc(member),
                    )
                )

    # -- top level ------------------------------------------------------
    def build(self) -> Design:
        from pyslang import Bag, SourceManager
        from pyslang.ast import Compilation, CompilationOptions
        from pyslang.parsing import PreprocessorOptions
        from pyslang.syntax import SyntaxTree

        sm = SourceManager()
        self.sm = sm
        pre = PreprocessorOptions()
        if self.spec.include_dirs:
            pre.additionalIncludePaths = [str(d) for d in self.spec.include_dirs]
        if self.spec.defines:
            pre.predefines = [f"{k}={v}" for k, v in self.spec.defines.items()]
        bag = Bag()
        try:
            bag.preprocessorOptions = pre
        except Exception:
            pass
        comp_options = CompilationOptions()
        if self.spec.top:
            try:
                comp_options.topModules = [self.spec.top]
            except Exception:
                pass
        try:
            bag.compilationOptions = comp_options
        except Exception:
            pass

        comp = Compilation(bag)
        self.comp = comp
        for f in self.spec.files:
            try:
                tree = SyntaxTree.fromFile(str(f), sm, bag)
            except TypeError:
                tree = SyntaxTree.fromFile(str(f))
            comp.addSyntaxTree(tree)

        design = Design(files=[str(f) for f in self.spec.files])
        # diagnostics
        try:
            from pyslang import DiagnosticEngine

            engine = DiagnosticEngine(sm)
            for diag in comp.getAllDiagnostics():
                code = str(getattr(diag, "code", "")).split("(")[-1].rstrip(")")
                try:
                    message = engine.formatMessage(diag)
                except Exception:
                    message = code
                severity = "error" if getattr(diag, "isError", False) else "warning"
                design.diagnostics.append(
                    Diagnostic(
                        severity=severity,
                        code=code,
                        message=str(message),
                        loc=self.loc(diag),
                    )
                )
        except Exception as exc:  # never let diagnostics kill the load
            design.diagnostics.append(
                Diagnostic(severity="note", code="PS0001", message=f"diagnostics unavailable: {exc}")
            )
        try:
            design.definitions = [d.name for d in comp.getDefinitions()]
        except Exception:
            design.definitions = []
        root = comp.getRoot()
        for top in root.topInstances:
            design.tops.append(self.instance(top, []))
        design.diagnostics.extend(self.diagnostics)
        return design


def _collect_reads_writes(
    stmt: Optional[Stmt], reads: list[str], writes: list[str]
) -> None:
    if stmt is None:
        return
    if stmt.kind == "assign":
        if stmt.target and stmt.target not in writes:
            writes.append(stmt.target)
        if stmt.value:
            for r in stmt.value.refs:
                if r not in reads:
                    reads.append(r)
    for expr in (stmt.cond, stmt.case_expr, stmt.expr):
        if expr:
            for r in expr.refs:
                if r not in reads:
                    reads.append(r)
    for labels, sub in stmt.items:
        for label in labels:
            for r in label.refs:
                if r not in reads:
                    reads.append(r)
        _collect_reads_writes(sub, reads, writes)
    for sub in stmt.body:
        _collect_reads_writes(sub, reads, writes)
    _collect_reads_writes(stmt.then, reads, writes)
    _collect_reads_writes(stmt.otherwise, reads, writes)
    _collect_reads_writes(stmt.default, reads, writes)


def _collect_assignments(
    stmt: Optional[Stmt], clock: str, reset: str, cond_refs: tuple[str, ...] = ()
) -> list[Assign]:
    """Per-assignment dependencies, including enclosing if/case conditions."""
    out: list[Assign] = []
    if stmt is None:
        return out
    if stmt.kind == "assign" and stmt.target:
        refs: list[str] = []
        for ref in list(stmt.value.refs if stmt.value else []) + list(cond_refs):
            if ref not in refs and ref not in (clock, reset):
                refs.append(ref)
        out.append(
            Assign(
                target=stmt.target,
                value=Expr(
                    text=stmt.value.text if stmt.value else "",
                    refs=refs,
                    const=stmt.value.const if stmt.value else None,
                    loc=stmt.loc,
                ),
                loc=stmt.loc,
            )
        )
        return out
    extra = cond_refs
    if stmt.kind == "if" and stmt.cond:
        extra = cond_refs + tuple(stmt.cond.refs)
    if stmt.kind == "case" and stmt.case_expr:
        extra = cond_refs + tuple(stmt.case_expr.refs)
    for sub in stmt.body:
        out += _collect_assignments(sub, clock, reset, extra)
    out += _collect_assignments(stmt.then, clock, reset, extra)
    out += _collect_assignments(stmt.otherwise, clock, reset, extra)
    for _labels, sub in stmt.items:
        out += _collect_assignments(sub, clock, reset, extra)
    out += _collect_assignments(stmt.default, clock, reset, extra)
    return out


def load_design(inputs: Iterable[str | Path], top: str = "") -> Design:
    spec = resolve_inputs(list(inputs))
    if top:
        spec.top = top
    if not spec.files:
        raise ValueError("no SystemVerilog sources found in inputs")
    return Frontend(spec).build()
