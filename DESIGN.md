---
version: alpha
name: pyscope-rtl
description: "RTL理解支援ツールの操作系UI。既定は明るいテーマで、GitHub Primerのライトトークンを参考に白いキャンバス(#ffffff)と淡いパネル(#f6f8fa)、1pxボーダー(#d1d9e0)で構造を作り、影に頼らない。青(#0969da)は選択・フォーカス・アクティブタブなど操作できるものだけに使う単一アクセント。図の箱は淡いカテゴリ色(子モジュール=淡青、FF=淡紫、組み合わせ=淡緑、ポート=淡黄)で白地でも意味が読める。ダークテーマもViewメニューで切替可能で、クロームとキャンバスは常に同じテーマに統一する。"
colors:
  primary: "#0969da"
  on-primary: "#ffffff"
  canvas: "#ffffff"
  surface: "#ffffff"
  panel: "#f6f8fa"
  hover: "#eef1f4"
  border: "#d1d9e0"
  ink: "#1f2328"
  ink-muted: "#59636e"
  selection: "#ddf4ff"
  warn: "#9a6700"
  error: "#cf222e"
  success: "#1a7f37"
  box-child: "#ddf4ff"
  box-ff: "#f3e8fd"
  box-comb: "#dafbe1"
  box-port: "#fff8c5"
  box-latch: "#ffebe9"
typography:
  ui:
    fontFamily: sans
    fontSize: 13px
    fontWeight: 400
  ui-strong:
    fontFamily: sans
    fontSize: 13px
    fontWeight: 600
  mono:
    fontFamily: monospace
    fontSize: 12px
    fontWeight: 400
  diagram-title:
    fontFamily: sans
    fontSize: 12px
    fontWeight: 700
  diagram-subtitle:
    fontFamily: sans
    fontSize: 11px
    fontWeight: 400
  edge-label:
    fontFamily: sans
    fontSize: 9px
    fontWeight: 400
rounded:
  sm: 4px
  md: 6px
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
components:
  button:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.md}"
    padding: 5px 14px
  button-hover:
    backgroundColor: "{colors.hover}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.md}"
    padding: 5px 14px
  text-input:
    backgroundColor: "{colors.canvas}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.md}"
    padding: 5px 8px
  tab-selected:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.ui-strong}"
    padding: 7px 14px
  tab-default:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink-muted}"
    typography: "{typography.ui}"
    padding: 7px 14px
  table-header:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink-muted}"
    typography: "{typography.ui-strong}"
    padding: 6px 8px
  row-selected:
    backgroundColor: "{colors.selection}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
  diagram-box-child:
    backgroundColor: "{colors.box-child}"
    textColor: "{colors.ink}"
    typography: "{typography.diagram-title}"
    rounded: "{rounded.md}"
  diagram-box-ff:
    backgroundColor: "{colors.box-ff}"
    textColor: "{colors.ink}"
    typography: "{typography.diagram-title}"
    rounded: "{rounded.md}"
  diagram-box-comb:
    backgroundColor: "{colors.box-comb}"
    textColor: "{colors.ink}"
    typography: "{typography.diagram-title}"
    rounded: "{rounded.md}"
  diagram-box-port:
    backgroundColor: "{colors.box-port}"
    textColor: "{colors.ink}"
    typography: "{typography.diagram-title}"
    rounded: "{rounded.md}"
  diagram-box-latch:
    backgroundColor: "{colors.box-latch}"
    textColor: "{colors.ink}"
    typography: "{typography.diagram-title}"
    rounded: "{rounded.md}"
  status-warn:
    textColor: "{colors.warn}"
    typography: "{typography.ui}"
  status-error:
    textColor: "{colors.error}"
    typography: "{typography.ui}"
  status-success:
    textColor: "{colors.success}"
    typography: "{typography.ui}"
  divider:
    backgroundColor: "{colors.border}"
    height: 1px
---

## Overview

操作系（Operate）UI。正確さと抑制が個性で、装飾より読みやすさを優先する。
既定は明るいテーマ。ダークテーマは View メニューで切替でき、値の正は
`src/pyscope_rtl/gui.py` の `THEMES`（このファイルのトークンはライト側）。
クローム（ツールバー・タブ・表）とキャンバス（図・波形・ソース）は常に
同じテーマに統一し、「明るい枠の中の暗い図」という継ぎ目を作らない。

## Colors

- **Primary** ({colors.primary}): 選択・フォーカス・アクティブタブだけ。
  装飾には使わない。
- **Canvas / Surface** ({colors.canvas}): 図・ソース・入力・ウィンドウの地。
- **Panel** ({colors.panel}): ツールバー、表見出し、非選択タブなどの淡い面。
- **Border** ({colors.border}): 1px ボーダーで構造を作る。影は使わない。
- **Ink** ({colors.ink}) / **Ink Muted** ({colors.ink-muted}):
  本文と補助文字。白地で WCAG AA（4.5:1）以上を保つ。
- **Selection** ({colors.selection}): 選択行・現在行ハイライトの淡青。
- **Warn / Error / Success** ({colors.warn} / {colors.error} /
  {colors.success}): 状態色。文字や形と併用し、色だけで伝えない。
- **図のカテゴリ色**: 子モジュール {colors.box-child}、FF {colors.box-ff}、
  組み合わせ {colors.box-comb}、ポート {colors.box-port}、
  ラッチ {colors.box-latch}。クロームには流用しない。

ダークテーマの対応値（gui.py `THEMES["dark"]` が正）: canvas `#1e2126`、
surface `#23262d`、panel `#262a31`、border `#3a4049`、ink `#e6e9ee`、
ink-muted `#9aa3b2`、primary `#4da3ff`、selection `#2f4a6b`。

## Typography

UI は sans 10pt（トークン上は 13px 相当）、コードと数値は monospace 9pt（12px 相当）。Qt 実装は pt 指定で、トークンの px は換算値。階層は太さで作り、
図の箱タイトルだけ太字にする。小さい文字で情報量を稼がず、
優先順位と段階表示で解く。

## Layout

余白は 4/8px スケール。左ペインは検索 → 検索結果（ヒット時のみ表示）→
階層。表は交互行・行高 26px・見出し左揃えで、罫線は最小限。
空状態（検索結果なし等）は場所を取らない。

## Elevation & Depth

影は使わない。面の段差（canvas → panel）と 1px ボーダーで階層を表す。
浮くもの（メニュー、ドロップダウン）もボーダーだけで区切る。

## Shapes

角丸は小 4px（メニュー項目・行）、中 6px（ボタン・入力・タブ・図の箱）。
図の箱は選択時に primary 色の枠になる。配線ラベルには地色の下地を敷き、
線と重なっても読めるようにする。

## Components

ボタン・入力・タブ・表見出し・選択行・図の箱は front matter の
`components` トークンが正。状態（hover / selected / focus）は
色だけでなく枠線・太さでも示す。スクロールバーは細く、つまみだけ見せる。

## Do's and Don'ts

- Do: 新しい色を足す前に既存トークンで足りないか確認する
- Do: 青は操作・選択だけに使う
- Do: テーマ切替時は図・FSM・波形・ソースも一緒に描き直す
- Don't: グラデーション、影の多用、カテゴリ色のクロームへの流用
- Don't: 色だけで状態を伝える
- Don't: トークンにない余白・角丸を場当たりで足す
