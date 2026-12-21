# 設計書: cpu

> pyscope-rtl が RTL から自動生成した設計書です。レビューの出発点として使い、仕様の正は RTL と手書き仕様書に置いてください。

## 概要

- トップモジュール: `cpu`
- インスタンス数: 3
- モジュール定義: control, cpu, datapath
- 入力ファイル: 4 件
- FSM: 1 件

## 読み方ガイド

1. 階層ツリーで全体像をつかむ（下記）
2. FSM が設計の背骨です。まず状態遷移を見る: `cpu.u_ctrl.state`（5状態）
3. クロックドメイン: `clk`。交差は CDC 章を確認
- 気になる信号は `pyscope-rtl info <階層名>` でドライバ／ロードを、`search <断片>` で名前検索できます

## 階層

```
cpu : cpu
  u_ctrl : control
  u_dp : datapath
```

## モジュール `cpu`

- 代表インスタンス: `cpu`
- 定義: `samples/cpu/cpu.sv:1`

![cpu ブロック図](assets/diagram_cpu.svg)

### ポート

| 名前 | 方向 | ビット幅 | 型 |
|---|---|---|---|
| `clk` | in | 1 | `logic` |
| `rst_n` | in | 1 | `logic` |
| `imem_data` | in | 8 | `logic[7:0]` |
| `pc` | out | 8 | `logic[7:0]` |

### 内部信号

| 名前 | ビット幅 | 種別 | 型 / enum |
|---|---|---|---|
| `ir_load` | 1 | variable | `logic` |
| `pc_inc` | 1 | variable | `logic` |
| `op` | 8 | variable | `logic[7:0]` |

### 子インスタンス

| インスタンス | モジュール |
|---|---|
| `u_ctrl` | `control` |
| `u_dp` | `datapath` |

## モジュール `control`

- 代表インスタンス: `cpu.u_ctrl`
- 定義: `samples/cpu/control.sv:1`
- インスタンス化: `samples/cpu/cpu.sv:9`

![cpu.u_ctrl ブロック図](assets/diagram_cpu.u_ctrl.svg)

### ポート

| 名前 | 方向 | ビット幅 | 型 |
|---|---|---|---|
| `clk` | in | 1 | `logic` |
| `rst_n` | in | 1 | `logic` |
| `op` | in | 8 | `logic[7:0]` |
| `ir_load` | out | 1 | `logic` |
| `pc_inc` | out | 1 | `logic` |

### 内部信号

| 名前 | ビット幅 | 種別 | 型 / enum |
|---|---|---|---|
| `state` | 3 | variable | `FETCH=0, DECODE=1, EXECUTE=2, WRITEBACK=3, HALT=4` |
| `next_state` | 3 | variable | `FETCH=0, DECODE=1, EXECUTE=2, WRITEBACK=3, HALT=4` |

### プロセス

| 種別 | クロック | リセット | 書き込み信号 |
|---|---|---|---|
| always_ff | `posedge clk` | `negedge rst_n` | `state` |
| always_comb | `` | `` | `next_state`, `ir_load`, `pc_inc` |

### FSM `state`

![FSM state](assets/fsm_cpu.u_ctrl_state.svg)

- 状態: `FETCH`, `DECODE`, `EXECUTE`, `WRITEBACK`, `HALT`
- リセット状態: `FETCH`（rst_n）

| 遷移元 | 遷移先 | 条件 |
|---|---|---|
| `FETCH` | `DECODE` | `無条件` |
| `DECODE` | `EXECUTE` | `無条件` |
| `EXECUTE` | `HALT` | `(op == OP_HLT)` |
| `EXECUTE` | `WRITEBACK` | `!(op == OP_HLT)` |
| `WRITEBACK` | `FETCH` | `無条件` |
| `HALT` | `HALT` | `無条件` |
| `*` | `FETCH` | `無条件` |

## モジュール `datapath`

- 代表インスタンス: `cpu.u_dp`
- 定義: `samples/cpu/datapath.sv:1`
- インスタンス化: `samples/cpu/cpu.sv:11`

![cpu.u_dp ブロック図](assets/diagram_cpu.u_dp.svg)

### ポート

| 名前 | 方向 | ビット幅 | 型 |
|---|---|---|---|
| `clk` | in | 1 | `logic` |
| `rst_n` | in | 1 | `logic` |
| `ir_load` | in | 1 | `logic` |
| `pc_inc` | in | 1 | `logic` |
| `imem_data` | in | 8 | `logic[7:0]` |
| `op` | out | 8 | `logic[7:0]` |
| `pc` | out | 8 | `logic[7:0]` |

### 内部信号

| 名前 | ビット幅 | 種別 | 型 / enum |
|---|---|---|---|
| `ir` | 8 | variable | `logic[7:0]` |

### プロセス

| 種別 | クロック | リセット | 書き込み信号 |
|---|---|---|---|
| always_ff | `posedge clk` | `negedge rst_n` | `ir`, `pc` |

### assign

- `op = ir`

## クロックとパイプライン段

### `clk`

- 段 0: `cpu.u_ctrl.state`, `cpu.u_dp.ir`
- 段 1: `cpu.u_dp.pc`

## CDC（クロックドメイン交差）

交差は検出されませんでした。

## Lint

指摘はありません。

## 入力ファイル

- `samples/cpu/control.sv`
- `samples/cpu/cpu.sv`
- `samples/cpu/cpu_pkg.sv`
- `samples/cpu/datapath.sv`
