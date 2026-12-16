# CLAUDE.md ── apps/kobo（AISeed工房・日本語エディタ）の作業規約

リポジトリ全体の規約（直下の CLAUDE.md）に加えて、このフォルダーで守ること。

## これは何か

Flet 製の日本語エディタ/ワープロ。青空注記・AsciiDoc で書き、pywashi で
組版し、EPUB/PDF/公式XHTML へ出す。解析・変換ロジックは持たない ──
すべて関連コンポーネント（pybunko / pywashi / pyasciidoc）へ委譲する。

## 絶対規則

1. **変換・解析ロジックをこのフォルダーに書かない。** 青空注記は pybunko、
   組版は pywashi、AsciiDoc は pyasciidoc が正。ここは薄い UI に徹する
   （二重実装は Dart パーサ廃止(2026-07-17)の教訓）。
2. 公式サーバー（aozora.gr.jp）にアクセスしない。取得はGitHubミラーのみ・
   必ずキャッシュ（aozora_cache/）経由。
3. Fletで重い処理は必ず `page.run_thread()`（UIスレッドで回すとWebSocketが
   切れて完走しない）。多重起動は ed_running ガードで弾く。
4. async ハンドラを同期文脈から呼ぶときは `page.run_task()`（素で呼ぶと
   コルーチンを作るだけで実行されない）。
5. プログラムから本文を差し替えたら `_ed_last_snapshot['v']` を必ず同期
   （しないと undo に旧文書が積まれて Ctrl+Z で復活する）。
6. GitHubへのpush等の公開操作はユーザー自身が実行（コマンド提示まで）。

## 起動と確認

```bash
cd apps/kobo
flet run                          # デスクトップ
KOBO_PORT=8789 python main.py     # Web（スモークテスト: curl で HTTP 200）
python -m pyflakes *.py           # 未定義名ゼロを保つ
```

pybunko のテストはリポジトリ直下の tests/ にある（pytest はそちらで）。
