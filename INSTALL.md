# 動作環境と導入手順

## 動作環境の条件

| 項目 | 条件 |
|---|---|
| OS | Linux（x86_64 で動作確認。GUI は X11 / Wayland のデスクトップ環境） |
| Python | 3.11 以上（3.12 で動作確認） |
| ディスク | GUI 込みで約 800 MB（大半は PySide6）。CLI のみなら約 50 MB |
| メモリ | 通常の設計（数十モジュール・数万行）なら数百 MB 程度 |
| ネットワーク | 実行時は不要。インストール時のみ PyPI アクセスが必要（オフライン導入も可） |
| 任意 | シミュレーション用に Verilator または Icarus Verilog。図と解析だけなら不要 |
| GUI 用ライブラリ | Debian/Ubuntu 系: `libegl1 libgl1 libxkbcommon0 libdbus-1-3` |

## Windows について

依存ライブラリ（pyslang / PySide6 / typer / networkx / mcp）は
いずれも Windows 用 wheel があり、コード側の Windows 対応
（filelist のバックスラッシュパス、実行ファイルの `.exe` 拡張子、
`mingw32-make` へのフォールバック）も入れてあります。
GitHub Actions で Windows + Python 3.11/3.12 のテストを回す
設定（`.github/workflows/test.yml`）も同梱しています。
ただし実機での動作確認はまだのため、初回はサンプルで確認してください。

Windows での手順（PowerShell）:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -e ".[all]"
.venv\Scripts\pyscope-rtl fsm samples\cpu --top cpu
.venv\Scripts\pyscope-rtl gui samples\cpu
```

注意: シミュレーション実行（Stim / テストベンチ）は Verilator の
Windows 対応が弱いため、Windows では図と解析、波形表示を中心に
使うのが現実的です。Icarus Verilog は Windows 版があります。

macOS は未検証です。

## 会社 PC への取り込み方

### まず規程確認

ファイルの持ち込み方法（USB、メール、クラウドストレージ、社内 Git 等）は
会社ごとに決まっているはずなので、認められた経路を使ってください。
以下は技術的な手順です。

### 方法 1: PyPI に出られる環境

`pyscope-rtl.tar.gz`（またはメール添付向けの `pyscope-rtl.zip`）を会社 PC にコピーして:

```bash
tar xzf pyscope-rtl.tar.gz   # zip の場合は: unzip pyscope-rtl.zip
cd rtlscope-python
python3 -m venv .venv
.venv/bin/pip install -e ".[all]"
.venv/bin/pyscope-rtl fsm samples/cpu --top cpu   # 動作確認
.venv/bin/pyscope-rtl gui samples/cpu
```

GUI が不要なら `pip install -e .` だけで済み、容量も小さくなります。
MCP だけ追加する場合は `pip install -e ".[mcp]"` です。

### 方法 2: PyPI に出られない環境（オフライン導入）

インターネットに出られる環境で、依存パッケージ一式を先に集めます。
**会社 PC と同じ OS・CPU・Python バージョン**の環境で集めてください
（バイナリ wheel が環境依存のため）。

```bash
# インターネットに出られる環境で
tar xzf pyscope-rtl.tar.gz
cd rtlscope-python
python3 -m venv .venv
.venv/bin/pip download ".[all]" -d wheelhouse
tar czf pyscope-rtl-offline.tar.gz --exclude=.venv .
```

この `pyscope-rtl-offline.tar.gz` を会社 PC に持ち込み:

```bash
tar xzf pyscope-rtl-offline.tar.gz
cd rtlscope-python
python3 -m venv .venv
.venv/bin/pip install --no-index --find-links wheelhouse -e ".[all]"
.venv/bin/pyscope-rtl fsm samples/cpu --top cpu   # 動作確認
```

社内に PyPI ミラー（Artifactory 等）がある場合は、
`pip install -i <社内ミラーURL> -e ".[all]"` が最も簡単です。

### 方法 3: 社内 Git に入れる

チームで使うなら、`rtlscope-python/` 一式を社内 Git リポジトリに
入れて配るのが管理しやすい方法です。各メンバーは clone して
方法 1 のインストール手順を実行します。バージョン固定をしたい場合は
動作確認後に `.venv/bin/pip freeze > requirements-lock.txt` を
リポジトリに入れてください。

## 導入後の確認チェックリスト

1. `.venv/bin/pyscope-rtl fsm samples/cpu --top cpu` で
   FETCH → DECODE → … の遷移が出る
2. `.venv/bin/pyscope-rtl gui samples/cpu` で GUI が開き、
   ブロック図と FSM タブが表示される
3. 自分の設計の filelist で
   `.venv/bin/pyscope-rtl diagnostics <filelist> --top <top>` を実行し、
   エラーが無いか（あっても内容が理解できるか）確認する
4. （任意）`.venv/bin/python -m pytest -q` でテスト 49 件が通る
   （要 `pip install -e ".[all,dev]"`、GUI テストは
   `QT_QPA_PLATFORM=offscreen` を付ける）
