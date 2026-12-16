#!/usr/bin/env python3
"""
aozora_shinkan.py — 青空文庫リーダー「もうひとつの新館」

実行:  flet run aozora_shinkan.py

これは主張ではなく証明です。このアプリが依存するものは、次の2つだけ:
  1. 青空文庫GitHubミラーの作品リストCSV（テキスト）
  2. 同ミラーの注記付きテキストzip
サーバーサイドのロジックはゼロ。データベースもAPIもありません。
一度カタログを取得すれば、作品ファイルもローカルにキャッシュされ、
以後はオフラインでも検索・閲覧できます。

静的なテキストの正本さえ生きていれば、検索も、ルビ付き表示も、
文字サイズ調整も、すべて読者の手元で実現できる──それだけを示すアプリです。

検索・取得・パースは `pybunko` ライブラリに委譲しています
（このアプリはライブラリの利用例。外字・アクセントも解決されて表示されます）。
"""
from __future__ import annotations

import glob
import os
import random

try:    # web(Pyodide): urllib をブラウザの fetch に橋渡し（wasmはTLS非対応のため）
    import pyodide_http
    pyodide_http.patch_all()
except ImportError:
    pass    # デスクトップでは不要（通常の urllib が使われる）

import flet as ft

from pybunko import Library, Work, parse, corpus

# ================= データ層（pybunko に委譲・自前ロジックを持たない） =================
# 依存はGitHubミラーの静的ファイルのみ。キャッシュはローカルの
# aozora_cache/（同梱デモzip込み）に置き、二度目からオフラインで動く。

Segment = tuple[str, str | None]

_LIB = Library(cache_dir='aozora_cache')

# おすすめの棚（最初の入口）。同題作品があるため（題名, 作家）の組で引く。
# 表記はカタログに合わせる（芥川「竜」之介・全角「Ｄ」坂など）。全28組の実在を確認済み。
_STARTERS = (
    ('走れメロス', '太宰治'), ('山月記', '中島敦'), ('羅生門', '芥川竜之介'),
    ('吾輩は猫である', '夏目漱石'), ('こころ', '夏目漱石'), ('坊っちゃん', '夏目漱石'),
    ('銀河鉄道の夜', '宮沢賢治'), ('注文の多い料理店', '宮沢賢治'),
    ('セロ弾きのゴーシュ', '宮沢賢治'), ('人間失格', '太宰治'),
    ('蜘蛛の糸', '芥川竜之介'), ('地獄変', '芥川竜之介'), ('鼻', '芥川竜之介'),
    ('高瀬舟', '森鴎外'), ('檸檬', '梶井基次郎'), ('桜の樹の下には', '梶井基次郎'),
    ('風の又三郎', '宮沢賢治'), ('よだかの星', '宮沢賢治'),
    ('杜子春', '芥川竜之介'), ('トロッコ', '芥川竜之介'),
    ('草枕', '夏目漱石'), ('夢十夜', '夏目漱石'), ('舞姫', '森鴎外'),
    ('たけくらべ', '樋口一葉'), ('五重塔', '幸田露伴'),
    ('押絵と旅する男', '江戸川乱歩'), ('人間椅子', '江戸川乱歩'),
    ('Ｄ坂の殺人事件', '江戸川乱歩'),
)

_KANA_ROWS = ['あ', 'か', 'さ', 'た', 'な', 'は', 'ま', 'や', 'ら', 'わ', 'その他']


# 外字はUnicodeの実文字として表示する（画像も注記も使わない）。
# pybunko が第3・第4水準の外字をUnicodeに解決済みなので、
# JIS X 0213を持つフォントを1つ指定すれば全部そのまま描ける ── これがこのアプリの肝。
_FONT_CANDIDATES = [
    '/usr/share/fonts/opentype/ipaexfont-mincho/ipaexm.ttf',   # IPAex明朝（JIS X 0213）
    '/usr/share/fonts/opentype/ipafont-mincho/ipam.ttf',
    '/System/Library/Fonts/ヒラギノ明朝 ProN.ttc',
]


def find_cjk_font() -> str | None:
    """JIS X 0213（第3・第4水準）を持つフォントを探す。"""
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    for pat in ['/usr/share/fonts/**/ipaexm.ttf',
                '/usr/share/fonts/**/NotoSerifCJK*jp*.otf',
                '/usr/share/fonts/**/NotoSerifCJK*.ttc']:
        hits = sorted(glob.glob(pat, recursive=True))
        if hits:
            return hits[0]
    return None


def load_catalog() -> list[Work]:
    """パブリックドメイン全作品（カタログはミラーのCSV一枚・以後キャッシュ）。"""
    return _LIB.works


def search(works: list[Work], q: str, limit: int = 30) -> list[Work]:
    return _LIB.search(q, limit=limit)


def load_work_text(work: Work) -> str:
    return work.text()


def parse_paragraphs(text: str) -> list[list[Segment]]:
    """注記付きテキスト → 段落ごとのセグメント列（ライブラリのパーサに委譲）。"""
    return [p.segments for p in parse(text).paragraphs]


# ================= 表示層（小さな自己完結型コンポーネント） =================

def ruby_unit(base: str, ruby: str, size: float) -> ft.Column:
    return ft.Column(
        [ft.Text(ruby, size=size * 0.45, color=ft.Colors.GREY_700),
         ft.Text(base, size=size)],
        spacing=0, tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER)


def paragraph_view(segs: list[Segment], size: float) -> ft.Control:
    if all(r is None for _, r in segs):
        return ft.Text(''.join(t for t, _ in segs), size=size, selectable=True)
    units: list[ft.Control] = []
    for text, ruby in segs:
        if ruby:
            units.append(ruby_unit(text, ruby, size))
        else:
            units.extend(ft.Text(ch, size=size) for ch in text)
    return ft.Row(units, wrap=True, spacing=0, run_spacing=6,
                  vertical_alignment=ft.CrossAxisAlignment.END)


def result_tile(work: Work, on_open) -> ft.Control:
    return ft.Container(
        content=ft.Column([
            ft.Text(work.title, size=16, weight=ft.FontWeight.BOLD),
            ft.Text(work.author, size=12, color=ft.Colors.GREY_700),
        ], spacing=2, tight=True),
        padding=10, border_radius=6, ink=True,
        on_click=lambda e: on_open(work))


# ================= アプリ本体 =================

def main(page: ft.Page):
    page.title = '青空文庫リーダー ── サーバー不要の証明'
    page.padding = 16

    # JIS X 0213対応フォントを1つ指定すれば、外字も実Unicode文字としてそのまま表示できる。
    # （用意する場合は `python -m pybunko.fonts assets/aozora-gaiji.woff2` で
    #  全外字4,330字ぶんの軽量サブセット≈2.8MBを作って同梱してもよい）
    # デスクトップはシステムのJIS X 0213フォントを探す。web(Pyodide)は
    # ファイルシステムに無いので、同梱アセット（assets/fonts/ipaexm.ttf）に落とす。
    _font = find_cjk_font() or 'fonts/ipaexm.ttf'
    page.fonts = {'AozoraSerif': _font}
    page.theme = ft.Theme(font_family='AozoraSerif')
    font_size = 18.0
    works: list[Work] = []
    current: list[list[Segment]] = []

    status = ft.Text('カタログを読み込み中…', size=12, color=ft.Colors.GREY)
    query = ft.TextField(label='作品名・作家名・よみ で検索', expand=True,
                         dense=True, on_submit=lambda e: do_search())
    results = ft.ListView(expand=True, spacing=4)
    reader = ft.ListView(expand=True, spacing=10, padding=8)
    header = ft.Text('', size=22, weight=ft.FontWeight.BOLD)

    search_view = ft.Column([ft.Row([query, ft.FilledButton('検索', on_click=lambda e: do_search())]),
                             results], expand=True, visible=False)
    reader_view = ft.Column([
        ft.Row([ft.IconButton(ft.Icons.ARROW_BACK, on_click=lambda e: show_back()),
                header,
                ft.Slider(min=12, max=32, value=font_size, width=180,
                          on_change_end=lambda e: change_size(e))]),
        reader], expand=True, visible=False)

    # ---- おすすめの棚（定番の入口）と 作家の棚（五十音の書架） ----
    recommend = ft.ListView(expand=True, spacing=4)
    recommend_view = ft.Column([recommend], expand=True, visible=True)

    shelf_chips = ft.Row(wrap=True, spacing=0)
    shelf_list = ft.ListView(expand=True, spacing=2)
    shelf_view = ft.Column([shelf_chips, shelf_list], expand=True, visible=False)

    shelf_index: list[dict] = []          # corpus.author_index の出力（作家→作品）
    wmap: dict[str, Work] = {}            # work_id → Work（棚の作品を開くため）
    last_view = 'recommend'               # 読了後に戻る棚

    def show(name: str):
        nonlocal last_view
        if name != 'reader':
            last_view = name
        recommend_view.visible = name == 'recommend'
        shelf_view.visible = name == 'shelf'
        search_view.visible = name == 'search'
        reader_view.visible = name == 'reader'
        page.update()

    def show_back():
        show(last_view)

    nav = ft.Row([
        ft.TextButton('おすすめ', on_click=lambda e: show('recommend')),
        ft.TextButton('作家の棚', on_click=lambda e: show('shelf')),
        ft.TextButton('検索', on_click=lambda e: show('search')),
        ft.TextButton('今日の一冊', icon=ft.Icons.CASINO_OUTLINED,
                      on_click=lambda e: open_random()),
    ], spacing=0, wrap=True)

    def show_row(label: str):
        """五十音の行 → その行の作家一覧（作品数付き・よみ順）。"""
        shelf_list.controls = [
            ft.Container(
                content=ft.Row(
                    [ft.Text(a['author'], size=15),
                     ft.Text(f"{a['count']} 作品", size=12, color=ft.Colors.GREY_600)],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                padding=8, border_radius=6, ink=True,
                on_click=lambda e, a=a: show_author(a))
            for a in shelf_index if a['row'] == label]
        page.update()

    def show_author(a: dict):
        """作家 → その作家の全作品（よみ順）。共著作品もこの棚に載る。"""
        back = ft.TextButton(f"← {a['row']} の棚",
                             on_click=lambda e, r=a['row']: show_row(r))
        shelf_list.controls = [back] + [
            result_tile(wmap[x['work_id']], open_work)
            for x in a['works'] if x['work_id'] in wmap]
        page.update()

    for _label in _KANA_ROWS:
        shelf_chips.controls.append(
            ft.TextButton(_label, on_click=lambda e, l=_label: show_row(l)))

    def open_random():
        """今日の一冊 ── 17,000冊の書架から一期一会。"""
        if works:
            open_work(random.choice(works))

    def do_search():
        results.controls = [result_tile(w, open_work)
                            for w in search(works, query.value)]
        status.value = f'{len(results.controls)} 件'
        page.update()

    def open_work(work: Work):
        status.value = f'「{work.title}」を取得中…'
        page.update()

        # 初回はミラーからzipを取得する重い処理。UIスレッドで回すと
        # WebSocketが切れて完走しないので別スレッドへ（CLAUDE.md規則7）。
        def work_load():
            nonlocal current
            try:
                current = parse_paragraphs(load_work_text(work))
                header.value = f'{work.title} ／ {work.author}'
                render_reader()
                show('reader')
                status.value = (f'{len(current)} 段落 ・ 手元にキャッシュ済み'
                                '（次回からオフラインで開けます）')
            except Exception as ex:
                status.value = f'「{work.title}」の取得に失敗しました: {ex}'
            page.update()
        page.run_thread(work_load)

    def render_reader():
        reader.controls = [paragraph_view(s, font_size) for s in current]
        page.update()

    def change_size(e):
        nonlocal font_size
        font_size = e.control.value
        render_reader()

    page.add(status, nav, recommend_view, shelf_view, search_view, reader_view)

    # カタログCSVの取得も重い＆オフライン初回は失敗しうるので別スレッド＋捕捉。
    def load_catalog_bg():
        nonlocal shelf_index
        try:
            works.extend(load_catalog())
            wmap.update({w.work_id: w for w in works})
            shelf_index = corpus.author_index(works)   # 書架（作家→作品・共著は両棚）
            by_key: dict[tuple[str, str], Work] = {}
            for w in works:
                by_key.setdefault((w.title, w.author), w)
            recommend.controls = [result_tile(by_key[k], open_work)
                                  for k in _STARTERS if k in by_key]
            status.value = (f'パブリックドメイン {len(works):,} 作品 ── '
                            'このアプリはGitHubミラーの静的ファイルだけで動いています')
        except Exception as ex:
            status.value = (f'カタログの取得に失敗しました（オフライン？）: {ex}')
        page.update()
    page.run_thread(load_catalog_bg)


# ガード無しで起動する（Flet標準の作法）。flet build web のランタイムは
# モジュールを import するだけなので、__main__ ガードがあると何も始まらない。
ft.run(main, assets_dir='assets')
