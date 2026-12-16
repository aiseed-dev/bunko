# CLAUDE.md ── bunko（青空文庫: pybunko＋データ資産）の作業規約

## これは何か

青空文庫の正本（注記付きテキスト）を扱う独立リポジトリ。中身は
**pybunko**（正本→Unicode Document→JSON/SQLite/EPUB/公式XHTML/フォント資産）
と、生成した**データ資産**（assets/）、開発スクリプト（tools/）、設計文書
（docs/ が正本）。運用（資産の再生成・ミラー取得・書架データの維持）を担う。
配信一式（server/）と閲覧アプリ「新館」（apps/shinkan/）もここに置く（2026-12-16 集約）。

エディタ（AISeed工房）は 2026-07-18 に pykobo として独立したが、2026-12-16 に
ここへ引き取った（apps/kobo/。そのフォルダーの CLAUDE.md に固有の規則がある）。

## アーキテクチャ（変更時は事前相談）

```
pybunko/
  catalog.py / card.py / db.py   → Library・Work・Author・図書カード・SQLite（メタ＋doc/card JSON列＋共著者表）
  parser.py                      → 注記付きテキスト → Document（唯一の中間表現）
  formats.py / corpus.py / convert.py → 出力形式（HTML/EPUB/TTS/MD/JSON/Parquet）
  official.py / fonts.py         → 公式XHTML再現（凍結維持）／外字フォント資産
  xlsx.py                        → 表計算(xlsx)の最小I/O（stdlibのみ）
  data/                          → CC0対応表（再生成は tools/build_gaiji_table.py）
apps/shinkan/                    → 閲覧アプリ「新館」（Flet。pybunko の利用例・自前ロジックを持たない）
apps/kobo/                       → エディタ「AISeed工房」（Flet。変換・解析は pybunko/pywashi/pyasciidoc へ委譲）
server/                          → 検索API（app/main.py）・systemd・Caddy のサイト設定・SETUP.md（手順の正本。配信機は deb2）
```

## 絶対規則

1. 公式サーバー（aozora.gr.jp）にアクセスしない。取得はGitHubミラー
   `raw.githubusercontent.com/aozorabunko/aozorabunko/master/` のみ・必ずキャッシュ経由。
   （このミラーは2026-08-23の告知以降、参照できない。カタログは `assets/catalog.zip` の写しを使う。
   同じ構成の静的配信へは環境変数 `PYBUNKO_MIRROR` で差し替える。）
2. pybunko本体はゼロ依存（標準ライブラリのみ）。重い依存は extras（epub/washi/asciidoc/parquet/font/audio）。
3. 著作権存続作品はデフォルト除外（public_domain_only=True）。
4. Document が唯一の中間表現。出力形式は formats に関数を足す。
5. **PyPIには登録しない**。利用は `pip install -e '.[epub]'` か
   git 指定（`pybunko @ git+https://github.com/aiseed-dev/bunko.git`）。
6. **GitHubへのpush等の公開操作はユーザー自身が実行**（コマンド提示まで）。

## テスト

```bash
pip install -e '.[epub]' pytest && pytest tests   # 完全オフライン（urlopen遮断）
```

- 回帰の基準作品: 走れメロス（同梱fixture）・吾輩は猫である（外字35）・山月記（外字22）
- 新しい注記対応は、_ref/aozora2html（Ruby, CC0）のテストを意味構造ファーストで
  pytest に翻訳してから実装（詳細: docs/MANUAL.md §5.1）

## 新館のWebビルドと配信

```bash
python tools/build_web.py        # web-dist/（生成物・git管理外）。要 flet==0.86.0 と flet-cli
```

配置と検索APIの手順は server/SETUP.md。生成物や証明書はコミットしない。

## データ資産の再生成

```bash
python tools/build_assets.py     # assets/（aozora.db・外字表・cp932.bin・フォント）
```

## ライセンス

コードは AGPL-3.0-or-later、データは CC BY 4.0 基本（docs/LICENSING.md）。
