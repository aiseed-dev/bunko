# AISeed工房（日本語エディタ/ワープロ・Flet）

テキストで書き、組版で確かめ、紙とデータに出す ── 昔の日本語ワープロの
現代版。青空注記形式と AsciiDoc で執筆でき、縦書き組版プレビュー・印刷・
EPUB/PDF/公式XHTML への書き出し、Claude 校正・写真からの書き起こし（VLM）
を備える。サーバは建てない。

bunko（青空文庫）の工作員ツールとして生まれ、2026-07-18 に pykobo として
独立したが、2026-12-16 に bunko へ戻した（`apps/kobo/`。独立していた間の
履歴は [pykobo](https://github.com/aiseed-dev/pykobo) の 6779b9f まで）。

## 関連コンポーネント

| パッケージ | 役割 |
|---|---|
| pybunko（このリポジトリ） | 青空注記の解析・変換（Document・EPUB・公式XHTML）。bunko リポジトリの中核 |
| [pywashi](https://github.com/aiseed-dev/pywashi) | 日本語組版（縦書き・原稿用紙・PDF、Markdown/AsciiDoc入力） |
| [pyasciidoc](https://github.com/aiseed-dev/pyasciidoc) | CJKフレンドリーな AsciiDoc パーサ |
| flet / flet-printing | GUI と印刷 |

## 使い方

```bash
pip install -e '.[epub]'          # リポジトリ直下で（pybunko を editable で）
cd apps/kobo
pip install -r requirements.txt
flet run                          # デスクトップ
KOBO_PORT=8790 python main.py     # Webサーバ（同一LANのスマフォからも）
```

Webサーバ起動は fastapi 0.141.1 で確認（2026-12-16）。fastapi 0.168.1 では
flet-web 0.86.0 が `openapi_prefix` を渡して起動時に落ちる。

- **執筆** … 青空注記／AsciiDoc。選択語にルビ・傍点、字下げ・見出し・挿絵、
  表（xlsxから挿入）。Ctrl+S 保存（.pykobo 構造化データ）
- **外部エディタ** … ファイル→「外部エディタで開く」。`KOBO_EDITOR`→`VISUAL`→
  `EDITOR`→OS既定アプリの順で起動し、保存を検知して取り込める
- **組版** … washi プレビュー（縦書き）・印刷（Ctrl+P、印刷ダイアログ）・印刷用PDF
- **エクスポート** … 青空注記テキスト（UTF-8／提出用Shift_JIS CR+LF）・JSON・EPUB
- **ツール** … 変換点検（未対応注記・外字）・Claude校正（要 ANTHROPIC_API_KEY）・
  写真から書き起こし

付属アプリ: `aozora2epub.py`（EPUB変換CLI）、`aozora_tts.py`（読み上げ）。
閲覧アプリ「新館」（旧 `aozora_shinkan.py`）は隣の `apps/shinkan/` にある。

## ライセンス

AGPL-3.0-or-later（Copyright (C) 2026 aiseed.dev）。
