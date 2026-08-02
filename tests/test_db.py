"""SQLite（メタデータ）＋JSON（本文doc列）のテスト。標準ライブラリのみ・オフライン。"""
import sqlite3

from pybunko import db, Work, Author, Library


def _w(wid, title, tyomi, author, ayomi, authors=()):
    return Work(work_id=wid, title=title, title_yomi=tyomi, author=author,
                author_yomi=ayomi, card_url='c', text_url='t', copyrighted=False,
                _authors=tuple(authors))


# 共著の実例（一本足の兵隊）を縮小したフィクスチャ
_HEITAI = _w('045183', '一本足の兵隊', 'いっぽんあしのへいたい',
             'アンデルセンハンス・クリスチャン', 'あんでるせんはんす・くりすちゃん',
             authors=[Author('アンデルセンハンス・クリスチャン',
                             'あんでるせんはんす・くりすちゃん', '000019'),
                      Author('鈴木三重吉', 'すずきみえきち', '000107')])


def test_build_search_authors(tmp_path):
    path = str(tmp_path / "a.db")
    works = [_w('1', 'こころ', 'こころ', '夏目漱石', 'なつめそうせき'),
             _w('2', '羅生門', 'らしょうもん', '芥川龍之介', 'あくたがわりゅうのすけ')]
    db.build_catalog(works, path)
    st = db.stats(path)
    assert st == {'works': 2, 'authors': 2, 'documents': 0, 'cards': 0,
                  'author_links': 2}
    # メタ検索
    hits = db.search(path, '芥川')
    assert hits and hits[0]['title'] == '羅生門' and hits[0]['row'] == 'あ'
    # 書架（作家よみ順）
    au = db.authors(path)
    assert [a['author'] for a in au] == ['芥川龍之介', '夏目漱石']
    assert au[0]['count'] == 1


def test_document_json_column(tmp_path):
    path = str(tmp_path / "b.db")
    db.build_catalog([_w('1', 'こころ', 'こころ', '夏目漱石', 'なつめ')], path)
    assert db.load_document(path, '1') is None
    # 本文の細部は JSON のまま doc 列へ
    db.store_document(path, '1', {'title': 'こころ', 'paragraphs': [{'seg': [{'t': '私'}]}]})
    got = db.load_document(path, '1')
    assert got['title'] == 'こころ' and got['paragraphs'][0]['seg'][0]['t'] == '私'
    assert db.stats(path)['documents'] == 1
    # 再ビルドしてもメタは更新・docは保持
    db.build_catalog([_w('1', 'こゝろ', 'こころ', '夏目漱石', 'なつめ')], path)
    assert db.search(path, 'こゝろ')[0]['title'] == 'こゝろ'
    assert db.load_document(path, '1')['title'] == 'こころ'   # docは消えない


def test_library_build_sqlite(tmp_path):
    lib = Library.__new__(Library)
    works = [_w('9', '走れメロス', 'はしれめろす', '太宰治', 'だざいおさむ')]
    p = str(tmp_path / "c.db")
    lib.build_sqlite(p, works=works)
    assert db.stats(p)['works'] == 1 and db.search(p, 'メロス')[0]['work_id'] == '9'


def test_build_catalog_multi_author(tmp_path):
    """共著: works は1行のまま、work_authors に全著者（seq順・代表が0）。"""
    p = str(tmp_path / "m.db")
    db.build_catalog([_HEITAI], p)
    st = db.stats(p)
    assert st['works'] == 1 and st['authors'] == 2 and st['author_links'] == 2
    au = db.authors_of(p, '045183')
    assert [a['author'] for a in au] == ['アンデルセンハンス・クリスチャン', '鈴木三重吉']
    assert au[0]['seq'] == 0 and au[0]['person_id'] == '000019'


def test_authors_shelf_counts_coauthor(tmp_path):
    """書架: 共著は両作家の棚に1冊ずつ載る（works の行数とは別勘定）。"""
    p = str(tmp_path / "s.db")
    db.build_catalog([_HEITAI, _w('1', 'こころ', 'こころ', '夏目漱石', 'なつめ')], p)
    au = {a['author']: a['count'] for a in db.authors(p)}
    assert au == {'アンデルセンハンス・クリスチャン': 1, '鈴木三重吉': 1, '夏目漱石': 1}
    assert db.stats(p)['works'] == 2


def test_search_finds_coauthor(tmp_path):
    """共著者名の検索で作品がヒットし、かつ行が重複しない（EXISTS）。"""
    p = str(tmp_path / "q.db")
    db.build_catalog([_HEITAI], p)
    hits = db.search(p, '鈴木')
    assert len(hits) == 1 and hits[0]['work_id'] == '045183'
    # 返る author は代表著者（既存カラム構成は不変）
    assert hits[0]['author'] == 'アンデルセンハンス・クリスチャン'
    assert db.works_by_author(p, '鈴木三重吉')[0]['work_id'] == '045183'


def test_rebuild_drops_stale_author(tmp_path):
    """再構築で共著者が外れたら work_authors から消える（冪等）。doc は保持。"""
    p = str(tmp_path / "r.db")
    db.build_catalog([_HEITAI], p)
    db.store_document(p, '045183', {'title': '一本足の兵隊'})
    solo = _w('045183', '一本足の兵隊', 'いっぽんあしのへいたい',
              'アンデルセンハンス・クリスチャン', 'あんでるせん')
    db.build_catalog([solo], p)
    assert [a['author'] for a in db.authors_of(p, '045183')] == \
        ['アンデルセンハンス・クリスチャン']
    assert db.load_document(p, '045183')['title'] == '一本足の兵隊'


_LEGACY_SCHEMA = """
CREATE TABLE works(
  work_id TEXT PRIMARY KEY, title TEXT, title_yomi TEXT,
  author TEXT, author_yomi TEXT, row TEXT,
  card_url TEXT, text_url TEXT, copyrighted INTEGER, doc TEXT);
"""


def test_migrate_legacy_db(tmp_path):
    """旧スキーマ（card/ndc/work_authors 無し）→ migrate で列・表が増え doc は残る。"""
    p = str(tmp_path / "old.db")
    con = sqlite3.connect(p)
    con.executescript(_LEGACY_SCHEMA)
    con.execute("INSERT INTO works VALUES('1','こころ','こころ','夏目漱石','なつめ',"
                "'な','c','t',0,'{\"title\":\"こころ\"}')")
    con.commit()
    con.close()
    db.migrate(p)
    assert db.load_document(p, '1')['title'] == 'こころ'        # doc 非破壊
    assert db.authors(p) == [{'author': '夏目漱石', 'author_yomi': 'なつめ',
                              'row': 'な', 'count': 1}]          # 種付け済み
    assert db.stats(p)['author_links'] == 1


def test_search_on_db_without_work_authors(tmp_path):
    """work_authors の無い旧配布DB（読み取り専用相当）でも search/authors が動く。"""
    p = str(tmp_path / "dist.db")
    con = sqlite3.connect(p)
    con.executescript(_LEGACY_SCHEMA)
    con.execute("INSERT INTO works VALUES('1','羅生門','らしょうもん','芥川龍之介',"
                "'あくたがわ','あ','c','t',0,NULL)")
    con.commit()
    con.close()
    assert db.search(p, '芥川')[0]['title'] == '羅生門'
    assert db.authors(p)[0]['author'] == '芥川龍之介'
    assert db.authors_of(p, '1')[0]['author'] == '芥川龍之介'
