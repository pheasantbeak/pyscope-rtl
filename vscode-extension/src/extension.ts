import * as vscode from "vscode";
import { execFile } from "child_process";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";

// Thin shell: all analysis lives in the Python CLI (pyscope-rtl).
// The extension only runs it with --json / SVG output and renders results.

function config() {
  const c = vscode.workspace.getConfiguration("pyscope");
  return {
    command: c.get<string>("command", "pyscope-rtl"),
    top: c.get<string>("top", ""),
    sources: c.get<string[]>("sources", []),
  };
}

function sourceArgs(): string[] {
  const { sources } = config();
  if (sources.length) return sources;
  const folders = vscode.workspace.workspaceFolders;
  return folders?.length ? [folders[0].uri.fsPath] : ["."];
}

function run(args: string[]): Promise<string> {
  const { command, top } = config();
  const full = top ? [...args, "--top", top] : args;
  return new Promise((resolve, reject) => {
    execFile(command, full, { maxBuffer: 32 * 1024 * 1024 },
      (err, stdout, stderr) => {
        if (err) reject(new Error(stderr || err.message));
        else resolve(stdout);
      });
  });
}

async function runJson(args: string[]): Promise<any> {
  return JSON.parse(await run([...args, "--json"]));
}

function showSvg(title: string, svg: string) {
  const panel = vscode.window.createWebviewPanel(
    "pyscopeSvg", title, vscode.ViewColumn.Beside, {});
  panel.webview.html =
    `<!DOCTYPE html><html><body style="background:#fff">${svg}</body></html>`;
}

async function showDiagram(instance = "") {
  const tmp = path.join(os.tmpdir(), `pyscope-diagram-${Date.now()}.svg`);
  const args = ["diagram", ...sourceArgs(), "-o", tmp];
  if (instance) args.push("--instance", instance);
  await run(args);
  showSvg(instance ? `Diagram: ${instance}` : "Block Diagram",
          fs.readFileSync(tmp, "utf-8"));
}

async function showFsm() {
  const tmp = path.join(os.tmpdir(), `pyscope-fsm-${Date.now()}.svg`);
  await run(["fsm", ...sourceArgs(), "-o", tmp]);
  showSvg("FSM", fs.readFileSync(tmp, "utf-8"));
}

// ------------------------------------------------------------- hierarchy

interface InstNode {
  path: string;
  module: string;
  children?: InstNode[];
}

class HierarchyProvider implements vscode.TreeDataProvider<InstNode> {
  private _onDidChange = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this._onDidChange.event;
  private roots: InstNode[] = [];

  async refresh() {
    try {
      const data = await runJson(["modules", ...sourceArgs()]);
      // CLI returns a flat instance list; rebuild the tree from paths.
      const byPath = new Map<string, InstNode>();
      for (const inst of data.instances ?? []) {
        byPath.set(inst.path, { path: inst.path, module: inst.module,
                                children: [] });
      }
      this.roots = [];
      for (const node of byPath.values()) {
        const parent = node.path.includes(".")
          ? byPath.get(node.path.slice(0, node.path.lastIndexOf(".")))
          : undefined;
        if (parent) parent.children!.push(node);
        else this.roots.push(node);
      }
    } catch (e: any) {
      vscode.window.showErrorMessage(`pyscope: ${e.message}`);
      this.roots = [];
    }
    this._onDidChange.fire();
  }

  getTreeItem(node: InstNode): vscode.TreeItem {
    const item = new vscode.TreeItem(
      node.path,
      node.children?.length
        ? vscode.TreeItemCollapsibleState.Collapsed
        : vscode.TreeItemCollapsibleState.None);
    item.description = node.module;
    item.command = {
      command: "pyscope.showDiagram",
      title: "Show Block Diagram",
      arguments: [node.path],
    };
    return item;
  }

  getChildren(node?: InstNode): InstNode[] {
    return node ? node.children ?? [] : this.roots;
  }
}

// ----------------------------------------------------------------- hover

const hoverProvider: vscode.HoverProvider = {
  async provideHover(document, position) {
    const range = document.getWordRangeAtPosition(position, /[\w.]+/);
    if (!range) return undefined;
    const word = document.getText(range);
    try {
      const info = await runJson(["info", word, ...sourceArgs()]);
      if (!info.width && !info.drivers?.length) return undefined;
      const md = new vscode.MarkdownString(
        `**${info.signal}** — ${info.width} bit` +
        (info.clock ? `, clk \`${info.clock}\`` : "") +
        `\n\n- drivers: ${info.drivers.join(", ") || "-"}` +
        `\n- loads: ${info.loads.join(", ") || "-"}`);
      return new vscode.Hover(md, range);
    } catch {
      return undefined;
    }
  },
};

// -------------------------------------------------------------- CodeLens

const fsmLensProvider: vscode.CodeLensProvider = {
  async provideCodeLenses(document) {
    try {
      const data = await runJson(["fsm", ...sourceArgs()]);
      const fsms = Array.isArray(data) ? data : data.fsms ?? [];
      return fsms.map((f: any) => new vscode.CodeLens(
        new vscode.Range(0, 0, 0, 0),
        {
          title: `FSM ${f.instance_path}.${f.state_signal}: ` +
                 `${f.states?.length ?? "?"} states`,
          command: "pyscope.showFsm",
        }));
    } catch {
      return [];
    }
  },
};

// ------------------------------------------------------------------- why

async function whyCommand() {
  const signal = await vscode.window.showInputBox({
    prompt: "Hierarchical signal (e.g. cpu.pc)" });
  if (!signal) return;
  const wave = await vscode.window.showOpenDialog({
    canSelectMany: false,
    filters: { Waveforms: ["vcd", "fsdb", "shm", "trn", "fst"] } });
  if (!wave?.length) return;
  const time = await vscode.window.showInputBox({
    prompt: "Cursor time (waveform units)", value: "0" });
  if (time === undefined) return;
  try {
    const out = await run(
      ["why", signal, wave[0].fsPath, ...sourceArgs(), "-t", time]);
    const doc = await vscode.workspace.openTextDocument({
      content: out, language: "plaintext" });
    await vscode.window.showTextDocument(doc, vscode.ViewColumn.Beside);
  } catch (e: any) {
    vscode.window.showErrorMessage(`pyscope why: ${e.message}`);
  }
}

export function activate(context: vscode.ExtensionContext) {
  const hierarchy = new HierarchyProvider();
  context.subscriptions.push(
    vscode.window.registerTreeDataProvider("pyscopeHierarchy", hierarchy),
    vscode.commands.registerCommand("pyscope.refreshHierarchy",
      () => hierarchy.refresh()),
    vscode.commands.registerCommand("pyscope.showDiagram",
      (instance?: string) =>
        showDiagram(instance).catch((e) =>
          vscode.window.showErrorMessage(`pyscope: ${e.message}`))),
    vscode.commands.registerCommand("pyscope.showFsm",
      () => showFsm().catch((e) =>
        vscode.window.showErrorMessage(`pyscope: ${e.message}`))),
    vscode.commands.registerCommand("pyscope.why", whyCommand),
    vscode.languages.registerHoverProvider(
      [{ language: "systemverilog" }, { language: "verilog" }],
      hoverProvider),
    vscode.languages.registerCodeLensProvider(
      [{ language: "systemverilog" }, { language: "verilog" }],
      fsmLensProvider),
  );
  void hierarchy.refresh();
}

export function deactivate() {}
