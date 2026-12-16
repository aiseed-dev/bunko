"""カタログ読み込み（共著の集約・代表著者・検索）のテスト。完全オフライン。

カタログCSVは「1行=1作品×1人物」。共著・翻訳ものは同じ作品IDが複数行に
割れる（実例: 045183 一本足の兵隊 = アンデルセン＋鈴木三重吉）。
_load() は作品ID単位に畳み、図書カードURLの人物IDと一致する行を代表著者にする。
"""
import csv
import io
import zipfile

import pytest

from pybunko import Library, Work

_COLS = ['作品ID', '作品名', '作品名読み', '分類番号', '作品著作権フラグ',
         '図書カードURL', '人物ID', '姓', '名', '姓読み', '名読み',
         '役割フラグ', '人物著作権フラグ', 'テキストファイルURL']


def _row(**kw) -> dict:
    base = {c: '' for c in _COLS}
    base.update({'役割フラグ': '著者', '作品著作権フラグ': 'なし',
                 '人物著作権フラグ': 'なし',
                 'テキストファイルURL': 'https://example.org/t.zip'})
    base.update(kw)
    return base


@pytest.fixture
def make_library(tmp_path):
    """行リスト → catalog.zip をキャッシュに置いた Library（ネットワーク不要）。"""
    def _make(rows: list[dict]) -> Library:
        buf = io.StringIO()
        wr = csv.DictWriter(buf, fieldnames=_COLS)
        wr.writeheader()
        wr.writerows(rows)
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, 'w') as zf:
            zf.writestr('list_person_all_extended_utf8.csv', buf.getvalue())
        (tmp_path / 'catalog.zip').write_bytes(zbuf.getvalue())
        return Library(cache_dir=tmp_path)
    return _make


# 一本足の兵隊を縮小した2行。代表（カード cards/000019/ の持ち主=アンデルセン）を
# わざとCSVの2行目に置き、行順に依存しないことを検証する。
_CARD = 'https://www.aozora.gr.jp/cards/000019/card45183.html'
_HEITAI = [
    _row(作品ID='045183', 作品名='一本足の兵隊', 作品名読み='いっぽんあしのへいたい',
         図書カードURL=_CARD, 人物ID='000107', 姓='鈴木', 名='三重吉',
         姓読み='すずき', 名読み='みえきち'),
    _row(作品ID='045183', 作品名='一本足の兵隊', 作品名読み='いっぽんあしのへいたい',
         図書カードURL=_CARD, 人物ID='000019', 姓='アンデルセン', 名='ハンス・クリスチャン',
         姓読み='あんでるせん', 名読み='はんす・くりすちゃん'),
]
_MEROSU = [
    _row(作品ID='001567', 作品名='走れメロス', 作品名読み='はしれめろす',
         図書カードURL='https://www.aozora.gr.jp/cards/000035/card1567.html',
         人物ID='000035', 姓='太宰', 名='治', 姓読み='だざい', 名読み='おさむ'),
]


def test_load_dedups_work_id(make_library):
    lib = make_library(_HEITAI + _MEROSU)
    assert len(lib.works) == 2
    assert len({w.work_id for w in lib.works}) == 2


def test_load_collects_coauthors(make_library):
    lib = make_library(_HEITAI)
    w = lib.works[0]
    assert len(w.authors) == 2
    assert w.authors[0].name == w.author and w.authors[0].yomi == w.author_yomi


def test_primary_author_is_card_owner(make_library):
    """代表著者は行順でなく図書カードURLの人物IDで決まる（2行目でも代表になる）。"""
    lib = make_library(_HEITAI)
    w = lib.works[0]
    assert w.author == 'アンデルセンハンス・クリスチャン'
    assert w.authors[0].person_id == '000019'
    assert [a.name for a in w.authors[1:]] == ['鈴木三重吉']


def test_load_filters_role_and_copyright(make_library):
    rows = _MEROSU + [
        _row(作品ID='9001', 作品名='訳書', 作品名読み='やくしょ',
             人物ID='1', 姓='翻', 名='訳', 役割フラグ='翻訳者'),
        _row(作品ID='9002', 作品名='新作', 作品名読み='しんさく',
             人物ID='2', 姓='存', 名='命', 人物著作権フラグ='あり'),
    ]
    lib = make_library(rows)
    assert [w.work_id for w in lib.works] == ['001567']


def test_by_author_finds_coauthor(make_library):
    """共著者名でも作品が引ける（修正前は取りこぼしていた回帰テスト）。"""
    lib = make_library(_HEITAI + _MEROSU)
    hits = lib.by_author('鈴木三重吉')
    assert [w.work_id for w in hits] == ['045183']


def test_search_matches_coauthor(make_library):
    lib = make_library(_HEITAI + _MEROSU)
    hits = lib.search('みえきち')
    assert [w.work_id for w in hits] == ['045183']


def test_work_authors_default_single():
    """手組みの Work（_authors 未指定）は author から単著として導出。"""
    w = Work(work_id='1', title='t', title_yomi='', author='太宰治',
             author_yomi='だざいおさむ', card_url='', text_url='',
             copyrighted=False)
    assert len(w.authors) == 1
    assert w.authors[0].name == '太宰治' and w.authors[0].yomi == 'だざいおさむ'


def test_fetch_rejects_error_body(tmp_path, monkeypatch):
    """Pyodide(pyodide_http)は404でも例外にしない。エラー本文をキャッシュに残さない。"""
    import urllib.request
    from pybunko import catalog

    class _Resp:
        status = 404

        def read(self):
            return b'404: Not Found'

    monkeypatch.setattr(urllib.request, 'urlopen', lambda *a, **k: _Resp())
    cache = tmp_path / 'catalog.zip'
    with pytest.raises(OSError):
        catalog._fetch('http://127.0.0.1/catalog.zip', cache)
    assert not cache.exists()


def test_mirror_env_override():
    """PYBUNKO_MIRROR で取得元を差し替えられる（末尾スラッシュは補う）。"""
    import os
    import pathlib
    import subprocess
    import sys

    out = subprocess.run(
        [sys.executable, '-c',
         'from pybunko import catalog; print(catalog.MIRROR); print(catalog.CATALOG_URL)'],
        env={**os.environ, 'PYBUNKO_MIRROR': 'https://mirror.example/aozora'},
        cwd=pathlib.Path(__file__).parent.parent,
        capture_output=True, text=True, check=True).stdout.split()
    assert out[0] == 'https://mirror.example/aozora/'
    assert out[1] == ('https://mirror.example/aozora/'
                      'index_pages/list_person_all_extended_utf8.zip')
