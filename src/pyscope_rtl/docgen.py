"""Generate a design document (Markdown + SVG diagrams) from the IR.

The document is meant as a review starting point, not a replacement for
a hand-written specification: hierarchy, per-module ports/parameters/
signals/processes, block diagrams, FSM tables and diagrams, clocks,
pipeline stages, CDC crossings, lint findings and diagnostics.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import analysis, diagram
from .ir import Design, Instance


def _esc(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _display_path(path: str) -> str:
    """Path as shown in the document: relative to the working directory
    when possible, so a shared document does not carry the author's
    absolute home/project paths."""
    if not path:
        return path
    p = Path(path)
    if not p.is_absolute():
        return path
    try:
        return os.path.relpath(p, Path.cwd())
    except ValueError:  # e.g. different drive on Windows
        return p.name


def _loc_text(loc) -> str:
    if not loc.file:
        return ""
    return f"{_display_path(loc.file)}:{loc.line}"


def _module_comment(inst: Instance) -> str:
    """Leading // comments just above the module declaration, if any."""
    loc = inst.def_loc if inst.def_loc.file else inst.loc
    if not loc.file:
        return ""
    try:
        lines = Path(loc.file).read_text(
            encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    comments: list[str] = []
    idx = loc.line - 2  # line above the declaration (0-based)
    while idx >= 0:
        stripped = lines[idx].strip()
        if stripped.startswith("//"):
            comments.append(stripped[2:].strip())
            idx -= 1
        elif stripped == "" and comments:
            break
        else:
            break
    return " ".join(reversed([c for c in comments if c]))


def _hierarchy_tree(inst: Instance, prefix: str = "", lines=None) -> list[str]:
    lines = lines if lines is not None else []
    lines.append(f"{prefix}{inst.name} : {inst.module}")
    for child in inst.children:
        _hierarchy_tree(child, prefix + "  ", lines)
    return lines


def generate_design_doc(design: Design, outdir: str | Path,
                        notes_file: str | Path | None = None) -> Path:
    """Write index.md plus SVG assets into outdir; return index path."""
    outdir = Path(outdir)
    assets = outdir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    top = design.top
    title = top.module if top else "design"
    fsms = analysis.extract_fsms(design)
    fsm_by_instance: dict[str, list] = {}
    for fsm in fsms:
        fsm_by_instance.setdefault(fsm.instance_path, []).append(fsm)

    md: list[str] = [f"# 設計書: {title}", ""]
    md.append("> pyscope-rtl が RTL から自動生成した設計書です。"
              "レビューの出発点として使い、仕様の正は RTL と手書き仕様書に置いてください。")
    md.append("")
    md.append("## 概要")
    md.append("")
    instances = list(design.all_instances())
    md.append(f"- トップモジュール: `{title}`")
    md.append(f"- インスタンス数: {len(instances)}")
    md.append(f"- モジュール定義: {', '.join(design.definitions)}")
    md.append(f"- 入力ファイル: {len(design.files)} 件")
    md.append(f"- FSM: {len(fsms)} 件")
    md.append("")
    # reading guide: where to start in an unfamiliar design
    md.append("## 読み方ガイド")
    md.append("")
    md.append("1. 階層ツリーで全体像をつかむ（下記）")
    if fsms:
        md.append("2. FSM が設計の背骨です。まず状態遷移を見る: "
                  + ", ".join(f"`{f.instance_path}.{f.state_signal}`"
                              f"（{len(f.states)}状態）" for f in fsms))
    clocks = sorted({c for c in analysis.registers(design).values() if c})
    if clocks:
        md.append(f"{'3' if fsms else '2'}. クロックドメイン: "
                  + ", ".join(f"`{c}`" for c in clocks)
                  + "。交差は CDC 章を確認")
    md.append("- 気になる信号は `pyscope-rtl info <階層名>` で"
              "ドライバ／ロードを、`search <断片>` で名前検索できます")
    md.append("")
    md.append("## 階層")
    md.append("")
    md.append("```")
    for t in design.tops:
        md.extend(_hierarchy_tree(t))
    md.append("```")
    md.append("")

    # one section per module definition (first instance as representative)
    seen_modules: dict[str, Instance] = {}
    for inst in instances:
        seen_modules.setdefault(inst.module, inst)
    for module, inst in seen_modules.items():
        md.append(f"## モジュール `{module}`")
        md.append("")
        comment = _module_comment(inst)
        if comment:
            md.append(comment)
            md.append("")
        md.append(f"- 代表インスタンス: `{inst.path}`")
        if inst.def_loc.file:
            md.append(f"- 定義: `{_loc_text(inst.def_loc)}`")
        if inst.loc.file and _loc_text(inst.loc) != _loc_text(inst.def_loc):
            md.append(f"- インスタンス化: `{_loc_text(inst.loc)}`")
        md.append("")
        # block diagram
        svg_name = f"diagram_{re.sub(r'[^A-Za-z0-9_.-]', '_', inst.path)}.svg"
        (assets / svg_name).write_text(
            diagram.render_svg(diagram.build_diagram(inst)), encoding="utf-8")
        md.append(f"![{inst.path} ブロック図](assets/{svg_name})")
        md.append("")
        if inst.parameters:
            md.append("### パラメータ")
            md.append("")
            md.append("| 名前 | 値 |")
            md.append("|---|---|")
            for name, value in inst.parameters.items():
                md.append(f"| `{_esc(name)}` | `{_esc(value)}` |")
            md.append("")
        if inst.ports:
            md.append("### ポート")
            md.append("")
            md.append("| 名前 | 方向 | ビット幅 | 型 |")
            md.append("|---|---|---|---|")
            for port in inst.ports:
                md.append(f"| `{_esc(port.name)}` | {port.direction} | "
                          f"{port.width} | `{_esc(port.type_name)}` |")
            md.append("")
        port_names = {p.name for p in inst.ports}
        internals = [s for s in inst.signals if s.name not in port_names]
        if internals:
            md.append("### 内部信号")
            md.append("")
            md.append("| 名前 | ビット幅 | 種別 | 型 / enum |")
            md.append("|---|---|---|---|")
            for sig in internals:
                enum = ", ".join(f"{v}={k}" for k, v in
                                 sorted(sig.enum_values.items()))
                md.append(f"| `{_esc(sig.name)}` | {sig.width} | {sig.kind} | "
                          f"`{_esc(enum or sig.type_name)}` |")
            md.append("")
        if inst.children:
            md.append("### 子インスタンス")
            md.append("")
            md.append("| インスタンス | モジュール |")
            md.append("|---|---|")
            for child in inst.children:
                md.append(f"| `{_esc(child.name)}` | `{_esc(child.module)}` |")
            md.append("")
        procs = [p for p in inst.processes if p.kind not in ("initial", "final")]
        if procs:
            md.append("### プロセス")
            md.append("")
            md.append("| 種別 | クロック | リセット | 書き込み信号 |")
            md.append("|---|---|---|---|")
            for proc in procs:
                clock = f"{proc.clock_edge} {proc.clock}".strip()
                reset = f"{proc.reset_edge} {proc.reset}".strip()
                md.append(f"| {proc.kind} | `{_esc(clock)}` | `{_esc(reset)}` | "
                          f"{', '.join('`' + _esc(w) + '`' for w in proc.writes)} |")
            md.append("")
        if inst.assigns:
            md.append("### assign")
            md.append("")
            for assign in inst.assigns:
                md.append(f"- `{_esc(assign.target)} = {_esc(assign.value.text)}`")
            md.append("")
        for fsm in fsm_by_instance.get(inst.path, []):
            md.append(f"### FSM `{fsm.state_signal}`")
            md.append("")
            fsm_svg = f"fsm_{re.sub(r'[^A-Za-z0-9_.-]', '_', fsm.instance_path)}_{fsm.state_signal}.svg"
            (assets / fsm_svg).write_text(diagram.fsm_svg(fsm), encoding="utf-8")
            md.append(f"![FSM {fsm.state_signal}](assets/{fsm_svg})")
            md.append("")
            md.append(f"- 状態: {', '.join(f'`{s}`' for s in fsm.states)}")
            if fsm.reset_state:
                md.append(f"- リセット状態: `{fsm.reset_state}`（{fsm.reset}）")
            if fsm.unreachable:
                md.append(f"- 到達不能状態: {', '.join(fsm.unreachable)}")
            if fsm.dead_end:
                md.append(f"- 行き止まり状態: {', '.join(fsm.dead_end)}")
            md.append("")
            md.append("| 遷移元 | 遷移先 | 条件 |")
            md.append("|---|---|---|")
            for tr in fsm.transitions:
                md.append(f"| `{_esc(tr.src)}` | `{_esc(tr.dst)}` | "
                          f"`{_esc(tr.cond or '無条件')}` |")
            md.append("")

    # clocks / pipeline
    stages = analysis.pipeline_stages(design)
    if stages:
        md.append("## クロックとパイプライン段")
        md.append("")
        for clock, stage_list in stages.items():
            md.append(f"### `{clock}`")
            md.append("")
            for i, regs in enumerate(stage_list):
                md.append(f"- 段 {i}: {', '.join('`' + r + '`' for r in regs)}")
            md.append("")
    # CDC
    crossings = analysis.cdc_crossings(design)
    md.append("## CDC（クロックドメイン交差）")
    md.append("")
    if crossings:
        md.append("| 信号元 | 信号先 | 幅 | 同期化 |")
        md.append("|---|---|---|---|")
        for c in crossings:
            md.append(f"| `{_esc(c.signal)}` ({_esc(c.src_clock)}) | "
                      f"`{_esc(c.dst_register)}` ({_esc(c.dst_clock)}) | {c.width} | "
                      f"{'2段同期化を認識' if c.synchronized else '要確認'} |")
    else:
        md.append("交差は検出されませんでした。")
    md.append("")
    # lint
    issues = analysis.lint(design)
    md.append("## Lint")
    md.append("")
    if issues:
        md.append("| 種別 | 信号 | 内容 |")
        md.append("|---|---|---|")
        for issue in issues:
            md.append(f"| {issue.kind} | `{_esc(issue.signal)}` | "
                      f"{_esc(issue.message)} |")
    else:
        md.append("指摘はありません。")
    md.append("")
    # diagnostics
    if design.diagnostics:
        md.append("## 診断（未対応構文など）")
        md.append("")
        for diag in design.diagnostics:
            where = _loc_text(diag.loc)
            md.append(f"- [{diag.severity}] {diag.message}"
                      + (f" ({where})" if where else ""))
        md.append("")
    # bookmarks / memos / questions / assumptions from the notes file
    if notes_file is not None and Path(notes_file).exists():
        from . import notes as notes_mod

        notes = notes_mod.load_notes(notes_file)
        if notes:
            stale = {id(n) for n in notes_mod.stale_notes(design, notes)}
            labels = {"bookmark": "ブックマーク", "memo": "メモ",
                      "question": "未解決の疑問", "assumption": "前提条件"}
            md.append("## 理解メモ（ブックマーク・疑問・前提条件）")
            md.append("")
            for kind in notes_mod.KINDS:
                group = [n for n in notes if n.kind == kind]
                if not group:
                    continue
                md.append(f"### {labels[kind]}")
                md.append("")
                for n in group:
                    mark = "（対象が現在のRTLに無い）" if id(n) in stale else ""
                    md.append(f"- `{_esc(n.target)}` {n.text} ({n.created}){mark}")
                md.append("")
    md.append("## 入力ファイル")
    md.append("")
    for f in design.files:
        md.append(f"- `{_display_path(f)}`")
    md.append("")
    index = outdir / "index.md"
    index.write_text("\n".join(md), encoding="utf-8")
    return index
