# pyscope-rtl

SystemVerilog を読み込んで、ブロック図・状態遷移図・波形・各種解析を
1 つの画面で見る Python 製ツールです。Rust 製
[RTLScope](https://qiita.com/MameMame777/items/2133042e0a3b9c0e5e71)
に着想を得て、Python ベースで再実装したものです。

パース／型検査／エラボレーションは
[pyslang](https://pypi.org/project/pyslang/)（SystemVerilog フロントエンド
slang の Python バインディング）に任せ、自前 IR・解析・GUI・CLI・MCP を
Python で実装しています。設計の核は「1 つの IR、複数のビュー」で、
ブロック図・FSM・波形・Lint・CLI・MCP がすべて同じ IR を参照します。
詳しい構成は [architecture.md](architecture.md) を参照してください。

## できること

- **Hierarchy / Diagram**: モジュール階層とブロック図。箱をダブルクリックで
  中に入り、線や箱をクリックするとソースの該当行へ飛びます。
- **FSM**: `case` 文で書かれた状態遷移を図にします。遷移条件、リセット状態、
  到達不能・出口なし状態、状態ごとの出力代入が分かります。
- **Wave**: VCD 波形表示。enum 型信号は数値ではなく名前で表示され、
  カーソル時刻の FSM 状態が図で光ります。マーカーで時間差を測れます。
- **Trace**: 「この信号は何から決まるか／何に影響するか」をレジスタ境界を
  区別して辿ります。
- **Pipeline**: クロックごとの段数と、2 信号間のクロック数（経路で段数が
  違う場合は「3 または 4」のように両方表示）。
- **CDC**: クロックドメイン交差の一覧。2 段フロップ同期化だけ認識し、
  それ以外は「要確認」として出します。
- **Lint / Diagnostics**: ラッチ推論、未使用・未駆動信号、組合せループ、
  読めなかった構文の報告。
- **Stim**: GUI で刺激を描いて cocotb テストベンチを生成し、
  Verilator / Icarus Verilog で実行して波形を戻します。
  既存テストベンチの実行もできます。
- **CLI / MCP**: 同じ解析をコマンドライン（text / JSON / SVG）と
  MCP サーバ（LLM エージェント向け）から使えます。
- **ブックマークとメモ**: 理解した箇所に印・メモ・疑問・前提条件を付け、
  `.pyscope-notes.json` に残せます（CLI `note add/list/rm`）。
  設計書生成にも反映され、リネームで消えた対象は「対象が無い」と表示されます。

対応範囲は合成可能サブセット＋package / enum / generate が中心です。
interface / class / struct 等は、読めなかったものを診断として報告します。

## インストールと起動（Linux）

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[all]"

# GUI
.venv/bin/pyscope-rtl-gui samples/cpu
.venv/bin/pyscope-rtl gui samples/cpu
pyscope-rtl doc samples/cpu --top cpu -o design-doc   # 設計書生成
pyscope-rtl convert-wave waves.fsdb                   # FSDB/SHM -> VCD

# CLI
.venv/bin/pyscope-rtl fsm samples/cpu --top cpu
.venv/bin/pyscope-rtl diagram samples/cpu --top cpu -o cpu.svg
.venv/bin/pyscope-rtl cdc samples/cdc.sv
.venv/bin/pyscope-rtl pipeline samples/pipeline3.sv \
    --from pipeline3.sample_in --to pipeline3.stamped
.venv/bin/pyscope-rtl cone cpu.pc samples/cpu --top cpu
.venv/bin/pyscope-rtl lint samples/latch.sv --json

# MCP サーバ（stdio）
.venv/bin/pyscope-rtl-mcp
```

入力はファイル・フォルダ・filelist（`.f`、`+incdir+` / `+define+` 対応）の
いずれでも渡せます。シミュレーションには別途 Verilator または
Icarus Verilog が必要です（図と解析だけなら不要）。

自分の設計で試す手順は [TRY_YOUR_RTL.md](TRY_YOUR_RTL.md) にまとめています。

## サンプル

`samples/` に動作確認用 RTL があります。

| サンプル | 見どころ |
|---|---|
| `cpu/` | 8 ビット CPU 風。階層、5 状態 FSM、テストベンチは `cpu_tb.sv` |
| `pipeline3.sv` | 3 段パイプライン。valid フラグだけ 2 段という意図的なバグ入り |
| `cdc.sv` | 2 段フロップ同期化と multi-bit 交差 |
| `latch.sv` | else なし if / default なし case のラッチ推論 |
| `counter.sv` | parameter 付きカウンタ |
| `hier.sv` | 3 階層の接続 |

## 開発

```bash
.venv/bin/pip install -e ".[all,dev]"
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
```

構成:

```
src/pyscope_rtl/
  ir.py          自前 IR（全ビュー共通）
  loader.py      ファイル / フォルダ / filelist の解決
  frontend.py    pyslang → IR
  analysis.py    FSM / Trace / Pipeline / CDC / Lint
  diagram.py     ブロック図・FSM 図モデルと SVG 出力
  wave.py        VCD リーダー
  sim.py         Stim 生成（cocotb）とシミュレーション実行
  gui.py         PySide6 GUI
  cli.py         typer CLI
  mcp_server.py  MCP サーバ
```

## ライセンス

MIT
