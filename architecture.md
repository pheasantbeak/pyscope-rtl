# RTLScope 相当ツールの Python 版 構成案

作成日: 2026-12-19
対象: Rust 製 RTLScope（SystemVerilog を読み、ブロック図・状態遷移図・波形・各種解析を 1 画面で見るツール）の Python ベース再実装

## 1. 結論と方針

- Python ベースで実装可能。ただし純 Python で SystemVerilog パーサを書くのではなく、
  パース／型検査／エラボレーションは pyslang（slang の Python バインディング）に任せ、
  自前 IR・解析・GUI・CLI・MCP を Python で書く。
- 設計の核は元ツールと同じ「1 つの IR、複数のビュー」。ブロック図・FSM・波形・Lint・
  CLI・MCP がすべて同じ IR を参照することで、ビュー間の食い違いを防ぐ。
- 対応範囲はまず元ツールと同じ「合成可能サブセット」に寄せる。interface / class /
  struct / SVA / DPI 等は、pyslang 自体は読めても IR への写像を後回しにし、
  読めなかったものは必ず診断として報告する（黙って落とさない）。

## 2. 全体構成（レイヤ）

```
入口層      GUI (PySide6) / CLI (typer) / MCP サーバ (mcp SDK, stdio)
              ↑ すべて同じ解析 API を呼ぶだけ。ロジックを持たない
解析層      FSM抽出 / Trace(cone) / Pipeline段数 / CDC / Lint / AXI等デコード
描画モデル層 DiagramModel（箱と線）/ FsmModel / WaveModel（信号×時刻）
IR層        Design / Module / Instance / Signal / Process / Assign / Fsm ...
              ↑ ここが唯一の真実。file:line を全要素に持たせる
フロント層  pyslang: 構文木（プロセス・case 等）＋意味モデル（階層・ポート接続・型・enum値）
入力層      .sv/.v ファイル、フォルダ、filelist(.f)、Verylプロジェクト(.veryl→veryl build→.sv+.sv.map)
外部ツール  Verilator / Icarus / cocotb（シミュレーション）、Yosys（回路図・任意）、Graphviz dot（任意）
```

依存は上から下への一方向。下の層は上の層を知らない（元ツールのクレート構成と同じ考え方）。

## 3. 技術選定

| 領域 | 採用 | 理由・備考 |
|---|---|---|
| SV フロントエンド | pyslang | slang のバインディング。字句解析〜エラボレーションまで担う。PyPI から pip install 可能、Windows wheel あり |
| IR / 解析 | 自前（dataclass）＋ networkx | グラフ探索（cone、段数、ループ検出）は networkx で足りる |
| GUI | PySide6 (Qt) | QTreeView / QGraphicsScene / ドッキングタブが揃う。LGPL |
| ブロック図レイアウト | 自前レイヤード配置（第一候補） | 列＝トポロジカル深さ、行＝並び。線は直交ルーティング簡易版。品質が足りなければ Graphviz dot の座標出力を取り込む |
| FSM 図 | Graphviz dot → 座標取得して自前描画、または自前円配置 | 状態数が少ないうちは自前で十分 |
| 波形 VCD | 自前パーサ（ストリーミング） | 形式が単純。巨大ファイル対策に信号ごとの変化点配列（array('q') 等）＋ bisect |
| 波形 FST | pylibfst（任意依存） | GTKWave libfst の cffi ラッパー。Windows/Mac 未検証のため任意依存にし、無ければ VCD のみに落とす |
| CLI | typer | 型ヒントからコマンド生成。出力は text / JSON / SVG |
| MCP | 公式 mcp SDK（stdio） | 解析 API をそのままツール公開 |
| シミュレーション | subprocess で Verilator / Icarus、刺激生成は cocotb | 元ツールと同じ外部プロセス方式 |
| パッケージング | uv（開発）＋ PyInstaller（配布） | Windows 単体 exe 化。pyslang のネイティブ拡張同梱を確認する |

## 4. IR 設計（核）

全要素に `loc: SourceLoc(file, line, col)` を持たせ、どのビューからもソースへ飛べるようにする。

```python
@dataclass
class Design:
    tops: list[Instance]            # top 候補（複数あればユーザー選択）
    modules: dict[str, ModuleDef]   # 定義側
    diagnostics: list[Diagnostic]   # 読めなかった構文・警告（コード付き）

@dataclass
class ModuleDef:
    name: str
    ports: list[Port]               # name, direction, width, type名, enum情報
    signals: list[Signal]           # logic/wire、幅、enum/localparam の値表
    instances: list[Instance]       # 子インスタンスとポート接続（式テキスト＋参照信号）
    processes: list[Process]        # always_ff / always_comb / always_latch / initial
    assigns: list[Assign]
    loc: SourceLoc

@dataclass
class Process:
    kind: Literal["ff", "comb", "latch", "initial"]
    clock: str | None               # ff のクロック信号名
    reset: ResetInfo | None         # 信号名、極性、同期/非同期、リセット値
    reads: set[str]                 # 読む信号
    writes: set[str]                # 書く信号
    body: Stmt                      # 簡略化した文木（if/case/for/代入のみ保持）
    loc: SourceLoc
```

ポイント:

- **式は完全な AST にしない**。式ごとに「ソーステキスト」「参照する信号名の集合」
  「定数評価できる場合は値」だけを持つ。ブロック図・Trace・Lint にはこれで足り、
  実装量が劇的に減る。条件式の表示（FSM の遷移条件など）もテキストで十分。
- **文木は制御構造だけ保持**する。if / case / for / 代入の骨格があれば、
  FSM 抽出・ラッチ検出・リセット解析ができる。
- 階層は「定義（ModuleDef）」と「インスタンス木」を分ける。ブロック図は定義単位で描き、
  波形・Trace はインスタンスパス（`u_cpu.u_ctrl.state`）で引く。

## 5. フロント層（pyslang の使い方）

1. 入力ファイル群を `SyntaxTree.fromFile` で読み、`Compilation` に追加する。
2. 意味モデルから階層を取得する: `Compilation.getRoot()` → `topInstances` を辿り、
   `InstanceSymbol.portConnections` で接続、`NamedValueExpression.symbol` で参照先を解決。
   （この API 群が使えることは公開事例で確認済み）
3. プロセス内部（always_ff の中身、case 文）は構文木を歩いて簡略文木へ変換する。
   意味モデルだけでは文レベルの情報が取りにくいため、構文木＋意味モデルの併用が前提。
4. enum / localparam の値は意味モデルから取り、波形の名前表示と FSM 状態名に使う。
5. 診断は `Compilation.getAllDiagnostics()` を自前 Diagnostic へ写像し、
   「対応外構文でスキップした」ものは専用コードで必ず残す。

**最初にやるべきスパイク（半日〜1日）**: サンプル RTL（カウンタ、2プロセスFSM、
階層あり）で「階層・ポート接続・always_ff のクロック/リセット・case のアーム・
enum 値」が pyslang から実際に取れるかを確認する。ここが取れれば残りは通常の
アプリケーション開発になる。

## 6. 解析機能の作り方

- **FSM 抽出**: always_comb / always_ff 内の `case (state)` を探し、アームごとに
  `next_state = X` 代入を遷移として拾う。条件は if の条件テキスト、default は
  「どの状態からでも」の遷移、リセット代入は初期状態。到達不能・出口なし状態は
  グラフ解析で色付け。2プロセス／1プロセス両対応。
- **Trace（cone）**: 信号→ドライバ（assign / process / インスタンス出力ポート）の
  辺を持つグラフを作り、レジスタを越える辺に印を付けて BFS。逆向き（loads）も同様。
- **Pipeline 段数**: レジスタ隣接グラフで最長／最短経路のクロック数を数える。
  経路ごとに段数が違う場合は「3 または 4」のように両方出す（元ツールの肝）。
- **CDC**: always_ff ごとにクロックドメインを割り当て、ドメインを跨ぐ信号を列挙。
  2段フロップ同期化だけ「認識済み」とし、他は「要確認」として出す（誤検出を
  断定しない姿勢を踏襲）。
- **Lint**: 組合せプロセスで全パス代入されない信号＝ラッチ推論、未使用信号、
  組合せループ（グラフの閉路検出）。
- **プロトコルデコード**: 波形の信号名から AXI4 等を推定し、ハンドシェイクを
  トランザクション化。後回しでよい。

## 7. GUI 構成

- PySide6 のメインウィンドウ＋ドッキング可能なタブ:
  Hierarchy / Diagram / Source / Wave / FSM / Trace / Pipeline / CDC / Lint /
  Diagnostics / Stim。
- Diagram・FSM は QGraphicsScene。箱・線・状態は IR 要素への参照を持ち、
  クリックで Source タブの該当行へ、波形が開いていれば信号追加。
- Source は読み取り専用エディタ（行番号、信号名クリック）。外部エディタ連携は
  `code -g {file}:{line}:{col}` 形式のコマンドテンプレート。
- Wave は自前描画ウィジェット。表示範囲の変化点だけ描く（仮想化）ことで
  大きな VCD でも重くならない。カーソル時刻の FSM 状態を FSM 図で輪表示する連動は、
  両ビューが同じ IR＋同じカーソル状態を共有するだけで実現できる。
- レイアウト・開いた設計・波形の信号リストは JSON で永続化。

## 8. CLI / MCP

- CLI は解析 API の薄い皮: `diagram`（SVG出力）/ `fsm` / `lint` / `cdc` /
  `pipeline` / `cone` / `sim`。`--json` で機械可読出力。CI や diff 用。
- MCP は同じ API を stdio サーバとして公開: `modules` / `diagram` /
  `state_machines` / `cone` / `drivers` / `lint` / `pipeline_depth` / `decode`。
  GUI で開いている設計を対象にする場合は、GUI 側が状態ファイル（開いている
  ファイル一覧）を書き、MCP サーバがそれを読む方式が簡単。

## 9. シミュレーション / Stim / Veryl

- Stim: GUI で描いた刺激から cocotb テストベンチを生成し、Verilator（または
  Icarus）を subprocess 起動、結果 VCD/FST を Wave に戻す。期待値との不一致
  サイクルをボタン化する。
- 既存テストベンチ実行: そのまま走らせて波形を開くだけ。ハーネスは被せない。
- Veryl: `Veryl.toml` のあるフォルダなら `veryl build` を実行し、生成 .sv を
  解析、`.sv.map`（Source Map 形式）で .veryl の行へ逆引きする。

## 10. 開発フェーズと受け入れ基準

| フェーズ | 内容 | 受け入れ基準 |
|---|---|---|
| 0. スパイク | pyslang で階層・接続・プロセス・case・enum が取れるか検証 | サンプル3種で必要情報が取得できる |
| 1. コア | IR 構築＋CLI（fsm / diagram SVG / lint） | 8bit CPU サンプル相当で FSM 一覧とブロック図 SVG が出る |
| 2. GUI 最小 | Hierarchy / Diagram / FSM / Source タブ、クリック往復 | 箱・線・状態からソース行へ飛べる |
| 3. 波形 | VCD 読み込み、enum 名表示、FSM 連動カーソル | state が名前で表示され、カーソルで FSM 図に輪が付く |
| 4. 解析 | Trace / Pipeline / CDC / Lint / Diagnostics | 元ツールのサンプル相当の指摘が出る |
| 5. 拡張 | Stim＋シミュレーション、MCP、Veryl、FST、AXI デコード | 必要になったものから追加 |

テストはフィクスチャ RTL（カウンタ、FSM、階層、CDC、ラッチ、パイプライン等）に対する
IR／解析結果のスナップショット比較（pytest）を中心にする。

## 11. リスクと弱点

1. **ブロック図レイアウトの品質**が最大の難所。元ツールのような「パイプラインを
   段ごとに箱分割」「番号違いインスタンスを重ねる」等の工夫は後付けになる。
2. **pyslang API の学習コスト**と、バージョン間での API 変更。バージョンを固定し、
   フロント層に閉じ込めて影響範囲を限定する。
3. **FST の Windows 対応**（pylibfst 未検証）。当面 VCD 前提、FST は任意依存。
4. **性能**: 数十万行級の設計や GB 級波形では Python の描画・グラフ処理が重くなる
   可能性がある。波形の仮想化と、解析の遅延実行で緩和する。
5. **配布サイズ**: PyInstaller 化で数百 MB 級になる。単体 exe の手軽さは Rust 版に劣る。

## 12. 未決事項（作り始める前に決めたいこと）

- 対象 OS は Windows 前提か（元ツールは Windows 開発）。FST 要否に直結する。
- 想定する設計規模（モジュール数・行数）。性能対策の要否が変わる。
- interface / struct を使う設計を対象にするか。IR の拡張範囲が変わる。
- GUI 必須か、CLI＋MCP（LLM に読ませる用途）中心か。フェーズ順序が変わる。
