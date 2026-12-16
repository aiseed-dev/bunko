"""main.py — AISeed工房の入口（`flet run` はこのファイルを探す）。

デスクトップ:  flet run          （または python main.py）
Web/スマフォ:  KOBO_PORT=8790 python main.py
              → PC: http://localhost:8790 ／ 同一LANのスマフォからも開ける

アプリ本体（単一の執筆エディタ＋メニュー: ファイル・編集・挿入・ツール）は aozora_kobo.py。
"""
import os
import shutil
from pathlib import Path

import flet as ft

from aozora_kobo import main as app

# 外字込みフォント（IPAex明朝）を assets/ に用意する（あれば使う・無くても動く）。
# 探し先: このリポジトリの共有資産（assets/fonts/）→ システムのIPAexフォント。
# シンボリックリンクではなく実コピー（StaticFilesはリンクを辿らない）。
_font = Path(__file__).parent / 'assets' / 'fonts' / 'ipaexm.ttf'
if not _font.exists():
    for src in (Path(__file__).parents[2] / 'assets' / 'fonts' / 'ipaexm.ttf',
                Path('/usr/share/fonts/opentype/ipaexfont-mincho/ipaexm.ttf')):
        if src.exists():
            _font.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src.resolve(), _font)
            break
    else:
        print('注意: ipaexm.ttf が見つかりません（外字はシステムフォント次第）。'
              'リポジトリの assets/fonts/ か IPAexフォントの導入で解決します。')

port = int(os.environ.get('KOBO_PORT', '0'))
if port:  # Webサーバとして起動（スマフォ・別PCから使う）
    ft.run(app, port=port, view=ft.AppView.WEB_BROWSER,
           host=os.environ.get('KOBO_HOST', '0.0.0.0'),
           assets_dir='assets',
           web_renderer=ft.WebRenderer.CANVAS_KIT)
else:     # デスクトップアプリとして起動
    ft.run(app, assets_dir='assets')
