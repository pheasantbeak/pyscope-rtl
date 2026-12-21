# 自分の RTL で試す手順

pyscope-rtl を自分の SystemVerilog 設計で使うための手順です。
所要時間は、インストール済みなら数分です。

## 0. 前提

- Linux、Python 3.11 以上（`python3 --version` で確認）
- GUI を使う場合、デスクトップ環境（X11 / Wayland）
- シミュレーション（Stim / テストベンチ実行）を使う場合のみ
  Verilator または Icarus Verilog。図と解析だけなら不要です

## 1. インストール

```bash
tar xzf pyscope-rtl.tar.gz
cd rtlscope-python
python3 -m venv .venv
.venv/bin/pip install -e ".[all]"
```

まずサンプルで動作確認します。

```bash
.venv/bin/pyscope-rtl fsm samples/cpu --top cpu
.venv/bin/pyscope-rtl gui samples/cpu
```

GUI が `libEGL.so.1` 等のエラーで起動しない場合は、Qt 用の
システムライブラリが不足しています（Debian/Ubuntu 系の例）。

```bash
sudo apt install libegl1 libgl1 libxkbcommon0 libdbus-1-3
```

## 2. 自分の RTL を読ませる

入力は 3 通りあります。おすすめは filelist 方式です。

### 方法 A: フォルダごと（手軽）

フォルダ以下の `.sv` / `.v` を再帰的に全部読みます。
テストベンチや旧ファイルまで拾うので、設計フォルダが
きれいに分かれている場合向けです。

```bash
.venv/bin/pyscope-rtl gui ~/work/my_design/rtl
.venv/bin/pyscope-rtl modules ~/work/my_design/rtl --top my_top
```

### 方法 B: filelist（推奨）

既存のシミュレーション用 filelist がそのまま使えます。
対応している記法: ソースファイル、`+incdir+...`、`+define+NAME=VALUE`、
`-f` での入れ子、`-v`、コメント（`//`）。

```
+incdir+../include
+define+SYNTHESIS
../rtl/pkg/my_pkg.sv
../rtl/core.sv
../rtl/top.sv
```

```bash
.venv/bin/pyscope-rtl gui ~/work/my_design/sim/files.f
.venv/bin/pyscope-rtl fsm ~/work/my_design/sim/files.f --top my_top
```

注意: GUI 起動時に `--top` は指定できません。開いた後、
ツールバーの「Top:」セレクタでトップモジュールを切り替えます。
CLI では `--top` で指定してください。指定しない場合は、
インスタンス化されていないモジュールがトップ候補になります
（テストベンチが混ざると候補が増えるので、filelist から
テストベンチを外すか `--top` を付けるのが確実です）。

### 方法 C: ファイルを列挙

```bash
.venv/bin/pyscope-rtl lint rtl/pkg.sv rtl/core.sv rtl/top.sv --top my_top
```

## 3. まず見る順番（おすすめ）

1. **Diagnostics タブ / `diagnostics` コマンド**
   読めなかった構文・未定義識別子などがここに出ます。
   エラーが多い場合は、まず include パスと define を疑ってください。

   ```bash
   .venv/bin/pyscope-rtl diagnostics files.f --top my_top
   ```

2. **Diagram タブ**
   左の階層ツリーでインスタンスを選び、箱をダブルクリックで
   中に入ります。箱や線をクリックすると Source タブの該当行へ飛びます。

3. **FSM タブ**
   `case (state)` 形式の状態遷移が自動で図になります。
   到達不能状態はグレー、出口なし状態は強調表示されます。
   CLI でも確認できます。

   ```bash
   .venv/bin/pyscope-rtl fsm files.f --top my_top
   .venv/bin/pyscope-rtl fsm files.f --top my_top -o fsm.svg
   ```

4. **Lint / CDC タブ**
   ラッチ推論、未使用・未駆動信号、組合せループ、
   クロックドメイン交差の一覧です。行をダブルクリックでソースへ飛びます。

   ```bash
   .venv/bin/pyscope-rtl lint files.f --top my_top
   .venv/bin/pyscope-rtl cdc  files.f --top my_top
   ```

5. **Trace / Pipeline タブ**
   気になる信号について「何から決まるか（drivers）／
   何に影響するか（loads）」を辿れます。信号名は階層名で指定します。

   ```bash
   .venv/bin/pyscope-rtl cone my_top.u_core.result files.f --top my_top
   .venv/bin/pyscope-rtl cone my_top.u_core.result files.f --top my_top --direction loads
   .venv/bin/pyscope-rtl pipeline files.f --top my_top \
       --from my_top.data_in --to my_top.data_out
   ```

   Pipeline は「データは 3 クロック、valid は 2 クロック」のような
   段数のズレを見つけるのに使えます。

## 4. 波形（VCD）を見る

1. 先に設計を開いておきます（enum 名表示のため）。
2. Wave タブで VCD ファイルを開きます。
3. 信号を追加します。Source タブで信号名をダブルクリックしても追加できます。
4. カーソルをドラッグすると、その時刻の FSM 状態が FSM タブで光ります。
   Shift / Alt + クリックでマーカーを 2 本置くと時間差が表示されます。

VCD の信号階層名が設計の階層名と一致していれば、enum 型信号は
数値ではなく名前（例: `DECODE`）で表示されます。一致しない場合は
数値表示になります（テストベンチのトップ名が前に付いている等）。

FSDB（Verdi）/ SHM（SimVision）/ FST も Wave タブでそのまま開けます。
内部で `fsdb2vcd` / `simvisdbutil` / `fst2vcd` を呼んで VCD に変換します
（そのツールが PATH にあることが前提です。変換コマンドを変えたい場合は
環境変数 `PYSCOPE_FSDB_CMD` / `PYSCOPE_SHM_CMD` に
`fsdb2vcd {input} -o {output} -sv` のようなテンプレートを設定してください）。
CLI では `pyscope-rtl convert-wave waves.fsdb` で変換だけもできます。
大きな波形は `--begin` / `--end` / `--scope` で範囲を絞ると軽くなります。

## 5. シミュレーションする

### 既存テストベンチ

```bash
.venv/bin/pyscope-rtl sim rtl/files.f tb/my_tb.sv --top my_tb --engine auto
```

`--engine auto` は Verilator があれば Verilator、無ければ
Icarus Verilog を使います。生成された波形（VCD/FST）のパスが
最後に表示されます。テストベンチ側で `$dumpfile` / `$dumpvars`
を書いておくと波形が残ります。

### Stim（刺激を描いて実行）

1. GUI で設計を開き、Stim タブを開きます。
2. トップの入力ポート × サイクルの表に値を入れます
   （16 進・10 進どちらでも可。空欄は前値保持）。
3. Run を押すと cocotb テストベンチが生成され、
   Verilator / Icarus で実行され、波形が Wave タブに読み込まれます。

シミュレータが無い環境では、生成された `test_stim.py` と
`Makefile` の場所と、不足しているツール名がログに出ます。
生成物だけ持ち帰って別の環境で実行することもできます。

## 6. 設計書を生成する

```bash
.venv/bin/pyscope-rtl doc files.f --top my_top -o design-doc
```

`design-doc/index.md` と `design-doc/assets/`（ブロック図・FSM図の SVG）
が生成されます。階層、モジュールごとのポート表・内部信号・プロセス、
FSM 遷移表、クロックとパイプライン段、CDC、Lint、診断が入ります。
モジュール宣言の直前にある `//` コメントは説明文として取り込まれます。
ファイルパスは相対パスで書かれるので、そのまま共有できます。
ただし動作仕様の説明文までは生成しません。レビューの出発点として使い、
仕様の正は RTL と手書き仕様書に置いてください。

## 7. MCP で LLM から使う

```bash
.venv/bin/pyscope-rtl-mcp   # stdio で待ち受け
```

MCP クライアント側の設定例（コマンドのパスは環境に合わせてください）:

```json
{
  "mcpServers": {
    "pyscope-rtl": {
      "command": "/path/to/rtlscope-python/.venv/bin/pyscope-rtl-mcp"
    }
  }
}
```

ツールは `modules` / `state_machines` / `cone` / `pipeline` /
`cdc` / `lint` / `diagnostics` / `diagram` の 8 個で、
いずれも `files`（ファイル／フォルダ／filelist のリスト）を受け取ります。

## 8. うまくいかないとき

| 症状 | 確認すること |
|---|---|
| トップが違う／複数ある | CLI は `--top`、GUI はツールバーの Top セレクタ。filelist からテストベンチを外す |
| `MissingTimeScale` 等の診断 | 一部ファイルだけ `` `timescale `` があると出ます。解析自体は続行されます |
| 未定義識別子が多い | `+incdir+` と `+define+` が filelist に入っているか。package ファイルが先に読まれているか |
| interface / struct が読めない | 現状は合成可能サブセット＋package/enum/generate が中心です。読めなかった箇所は Diagnostics に出ます |
| GUI が起動しない | `libegl1` 等の Qt システムライブラリ（手順 1） |
| シミュレータが見つからない | `which verilator iverilog` で確認。図と解析はシミュレータ無しで使えます |
| 波形で enum 名が出ない | VCD の階層名と設計の階層名が一致しているか（手順 4） |
| 大きい設計で重い | まず CLI で対象モジュールだけの filelist を作って試す。数十モジュール・数万行が想定範囲です |

## 9. フィードバックの渡し方

自分の RTL でおかしな結果が出たら、次を教えてもらえると直せます。

- 実行したコマンド
- Diagnostics の出力（`--json` 付きだと正確です）
- 期待した図・遷移と、実際に出たもの
- 可能なら、再現する最小の RTL 断片
