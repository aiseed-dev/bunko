"""db.py — 図書カード・書架情報を SQLite に、作品本文の細部は JSON のまま。

メタデータ（作家・作品・図書カード・五十音行）は SQLite に入れて検索・グループ化・
結合を速くする。作品本文の構造化データ（Document）は細かいので、正規化せず
`works.doc` 列に **JSON のまま** 載せる（必要になったら取得して埋める）。

依存は標準ライブラリ `sqlite3` のみ ── ゼロ依存を保つ。

    from pybunko import Library
    lib = Library()
    lib.build_sqlite('aozora.db')                 # カタログ（メタデータ）を投入
    lib.build_sqlite('aozora.db', documents=True, limit=100)  # 本文JSONも埋める

    from pybunko import db
    db.search('aozora.db', '芥川')                # メタ検索（速い）
    doc = db.load_document('aozora.db', '000074') # 本文JSON → dict
"""
from __future__ import annotations

import json
import sqlite3

from . import corpus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS works(
  work_id      TEXT PRIMARY KEY,
  title        TEXT, title_yomi  TEXT,
  author       TEXT, author_yomi TEXT,
  row          TEXT,            -- 五十音行（あ/か/…/その他）
  card_url     TEXT, text_url   TEXT,
  copyrighted  INTEGER,
  ndc          TEXT,           -- NDC分類（'913'/'K933'/'756 914'。分野別インデックス用）
  doc          TEXT,            -- 作品本文の構造化データ（JSONのまま）。NULL=未取得
  card         TEXT             -- 図書カード詳細（底本・入力者等, JSONのまま）。NULL=未取得
);
CREATE INDEX IF NOT EXISTS ix_author_yomi ON works(author_yomi);
CREATE INDEX IF NOT EXISTS ix_title_yomi  ON works(title_yomi);
CREATE INDEX IF NOT EXISTS ix_row         ON works(row);
"""

# 共著の正規化。works は作品単位（author=代表著者・図書カードの持ち主）のまま、
# 著者の全件は work_authors に持つ。seq=0 が代表（works.author と一致）。
_AUTHORS_SCHEMA = """
CREATE TABLE IF NOT EXISTS work_authors(
  work_id     TEXT NOT NULL,
  person_id   TEXT NOT NULL DEFAULT '',   -- 青空文庫の人物ID（手組みWorkでは空）
  author      TEXT NOT NULL,
  author_yomi TEXT,
  row         TEXT,                        -- 五十音行（書架タブ用）
  seq         INTEGER NOT NULL DEFAULT 0,  -- 0 = 代表著者
  role        TEXT NOT NULL DEFAULT '著者',
  PRIMARY KEY(work_id, person_id, author)
);
CREATE INDEX IF NOT EXISTS ix_wa_work        ON work_authors(work_id);
CREATE INDEX IF NOT EXISTS ix_wa_author      ON work_authors(author);
CREATE INDEX IF NOT EXISTS ix_wa_author_yomi ON work_authors(author_yomi);
"""


def _migrate(con: sqlite3.Connection) -> None:
    """既存DBに後から増えた列・表を足す（破壊的変更はしない）。"""
    cols = {r[1] for r in con.execute("PRAGMA table_info(works)")}
    if 'card' not in cols:
        con.execute("ALTER TABLE works ADD COLUMN card TEXT")
    if 'ndc' not in cols:
        con.execute("ALTER TABLE works ADD COLUMN ndc TEXT")
    con.executescript(_AUTHORS_SCHEMA)
    if not con.execute("SELECT 1 FROM work_authors LIMIT 1").fetchone():
        # 旧DBの種付け: works の代表著者を1件ずつ移す（共著はカタログ再投入で補完）
        con.execute(
            "INSERT OR IGNORE INTO work_authors"
            "(work_id, person_id, author, author_yomi, row, seq, role) "
            "SELECT work_id, '', author, author_yomi, row, 0, '著者' FROM works "
            "WHERE author IS NOT NULL AND author <> ''")


def migrate(path: str) -> None:
    """既存DBを最新スキーマへ（列・work_authors 表の追加のみ。データは消さない）。"""
    con = sqlite3.connect(path)
    try:
        _migrate(con)
        con.commit()
    finally:
        con.close()


def _has_work_authors(con: sqlite3.Connection) -> bool:
    """読み取り専用DB（同梱資産・旧配布物）への互換判定。"""
    return con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='work_authors'"
    ).fetchone() is not None

_UPSERT = """
INSERT INTO works
  (work_id,title,title_yomi,author,author_yomi,row,card_url,text_url,copyrighted,ndc)
  VALUES(:work_id,:title,:title_yomi,:author,:author_yomi,:row,:card_url,:text_url,:copyrighted,:ndc)
ON CONFLICT(work_id) DO UPDATE SET
  title=excluded.title, title_yomi=excluded.title_yomi,
  author=excluded.author, author_yomi=excluded.author_yomi, row=excluded.row,
  card_url=excluded.card_url, text_url=excluded.text_url,
  copyrighted=excluded.copyrighted, ndc=excluded.ndc
"""   # doc は上書きしない（本文JSONは保持）


_INSERT_AUTHOR = """
INSERT INTO work_authors(work_id, person_id, author, author_yomi, row, seq, role)
  VALUES(:work_id, :person_id, :author, :author_yomi, :row, :seq, :role)
ON CONFLICT(work_id, person_id, author) DO UPDATE SET
  author_yomi=excluded.author_yomi, row=excluded.row,
  seq=excluded.seq, role=excluded.role
"""


def build_catalog(works, path: str) -> str:
    """作品メタデータ（図書カード・書架情報）を SQLite に投入。本文doc列は保持。

    works は作品単位（work_id 一意）を前提とする。work_authors は対象作品の
    行を張り替える（DELETE→INSERT。共著者が外れたときの残骸を残さない）。
    """
    works = list(works)
    con = sqlite3.connect(path)
    try:
        con.executescript(_SCHEMA)
        _migrate(con)
        con.executemany(_UPSERT, [{
            'work_id': w.work_id, 'title': w.title, 'title_yomi': w.title_yomi,
            'author': w.author, 'author_yomi': w.author_yomi,
            'row': corpus._kana_row(w.author_yomi),
            'card_url': w.card_url, 'text_url': w.text_url,
            'copyrighted': int(w.copyrighted),
            'ndc': getattr(w, 'ndc', ''),
        } for w in works])
        con.executemany("DELETE FROM work_authors WHERE work_id=?",
                        [(w.work_id,) for w in works])
        con.executemany(_INSERT_AUTHOR, [{
            'work_id': w.work_id, 'person_id': a.person_id, 'author': a.name,
            'author_yomi': a.yomi, 'row': corpus._kana_row(a.yomi),
            'seq': i, 'role': a.role,
        } for w in works for i, a in enumerate(w.authors)])
        con.commit()
    finally:
        con.close()
    return path


def store_documents(path: str, items) -> int:
    """(work_id, doc) を works.doc に格納。doc は dict か JSON文字列。"""
    rows = [((json.dumps(d, ensure_ascii=False) if not isinstance(d, str) else d), wid)
            for wid, d in items]
    con = sqlite3.connect(path)
    try:
        con.executemany("UPDATE works SET doc=? WHERE work_id=?", rows)
        con.commit()
        return con.total_changes
    finally:
        con.close()


def store_document(path: str, work_id: str, doc) -> None:
    store_documents(path, [(work_id, doc)])


def load_document(path: str, work_id: str) -> dict | None:
    """works.doc（本文JSON）→ dict。未取得なら None。"""
    con = sqlite3.connect(path)
    try:
        r = con.execute("SELECT doc FROM works WHERE work_id=?", (work_id,)).fetchone()
    finally:
        con.close()
    return json.loads(r[0]) if r and r[0] else None


def store_cards(path: str, items) -> int:
    """(work_id, card) を works.card に格納。card は dict か JSON文字列。"""
    rows = [((json.dumps(c, ensure_ascii=False) if not isinstance(c, str) else c), wid)
            for wid, c in items]
    con = sqlite3.connect(path)
    try:
        _migrate(con)
        con.executemany("UPDATE works SET card=? WHERE work_id=?", rows)
        con.commit()
        return con.total_changes
    finally:
        con.close()


def store_card(path: str, work_id: str, card) -> None:
    store_cards(path, [(work_id, card)])


def load_card(path: str, work_id: str) -> dict | None:
    """works.card（図書カード詳細JSON）→ dict。未取得なら None。"""
    con = sqlite3.connect(path)
    try:
        r = con.execute("SELECT card FROM works WHERE work_id=?",
                        (work_id,)).fetchone()
    finally:
        con.close()
    return json.loads(r[0]) if r and r[0] else None


def search(path: str, q: str, limit: int = 30) -> list[dict]:
    """作品名・著者名・よみ の部分一致検索（メタデータのみ・速い。共著者も対象）。"""
    # q 中の LIKE ワイルドカード(% _)と escape 記号をリテラル化する
    esc = q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    like = f'%{esc}%'
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        # work_authors があれば共著者名でもヒットさせる（EXISTS なので行は増えない）。
        # 無い旧配布DBでは従来の works 列のみで検索（読み取り専用互換）。
        coauthor = (
            "OR EXISTS (SELECT 1 FROM work_authors wa "
            "WHERE wa.work_id = works.work_id AND "
            "(wa.author LIKE ? ESCAPE '\\' OR wa.author_yomi LIKE ? ESCAPE '\\')) "
            if _has_work_authors(con) else "")
        params = [like] * (6 if coauthor else 4) + [q, limit]
        rows = con.execute(
            "SELECT work_id,title,title_yomi,author,author_yomi,row,card_url "
            "FROM works WHERE title LIKE ? ESCAPE '\\' OR title_yomi LIKE ? ESCAPE '\\' "
            "OR author LIKE ? ESCAPE '\\' OR author_yomi LIKE ? ESCAPE '\\' "
            + coauthor +
            "ORDER BY (title=?) DESC, author_yomi, title_yomi LIMIT ?",
            params).fetchall()
    finally:
        con.close()
    return [dict(r) for r in rows]


def authors(path: str) -> list[dict]:
    """書架: 作家別の作品数（よみ順・五十音行付き）。共著は各著者に計上。"""
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        if _has_work_authors(con):
            rows = con.execute(
                "SELECT author, author_yomi, row, COUNT(DISTINCT work_id) AS count "
                "FROM work_authors GROUP BY author, author_yomi "
                "ORDER BY author_yomi").fetchall()
        else:   # 旧配布DB（work_authors 無し）
            rows = con.execute(
                "SELECT author, author_yomi, row, COUNT(*) AS count "
                "FROM works GROUP BY author, author_yomi "
                "ORDER BY author_yomi").fetchall()
    finally:
        con.close()
    return [dict(r) for r in rows]


def authors_of(path: str, work_id: str) -> list[dict]:
    """作品の全著者（代表が先頭）。旧配布DBでは works.author から1件返す。"""
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        if _has_work_authors(con):
            rows = con.execute(
                "SELECT author, author_yomi, person_id, role, seq "
                "FROM work_authors WHERE work_id=? ORDER BY seq",
                (work_id,)).fetchall()
            if rows:
                return [dict(r) for r in rows]
        r = con.execute("SELECT author, author_yomi FROM works WHERE work_id=?",
                        (work_id,)).fetchone()
    finally:
        con.close()
    return ([{'author': r['author'], 'author_yomi': r['author_yomi'],
              'person_id': '', 'role': '著者', 'seq': 0}] if r else [])


def works_by_author(path: str, author: str, limit: int = 200) -> list[dict]:
    """著者名（完全一致）の全作品。共著作品もどの著者からも引ける。書架のドリルダウン用。"""
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        if _has_work_authors(con):
            rows = con.execute(
                "SELECT w.work_id, w.title, w.title_yomi, w.author, w.card_url "
                "FROM work_authors wa JOIN works w USING(work_id) "
                "WHERE wa.author = ? ORDER BY w.title_yomi, w.title LIMIT ?",
                (author, limit)).fetchall()
        else:
            rows = con.execute(
                "SELECT work_id, title, title_yomi, author, card_url "
                "FROM works WHERE author = ? ORDER BY title_yomi, title LIMIT ?",
                (author, limit)).fetchall()
    finally:
        con.close()
    return [dict(r) for r in rows]


def stats(path: str) -> dict:
    con = sqlite3.connect(path)
    try:
        _migrate(con)
        n = con.execute("SELECT COUNT(*) FROM works").fetchone()[0]
        nd = con.execute("SELECT COUNT(*) FROM works WHERE doc IS NOT NULL").fetchone()[0]
        nc = con.execute("SELECT COUNT(*) FROM works WHERE card IS NOT NULL").fetchone()[0]
        # 区切り文字入りで連結（'ab'+'c' と 'a'+'bc' の衝突を防ぐ）
        na = con.execute("SELECT COUNT(DISTINCT author||char(31)||author_yomi) "
                         "FROM work_authors").fetchone()[0]
        nl = con.execute("SELECT COUNT(*) FROM work_authors").fetchone()[0]
    finally:
        con.close()
    return {'works': n, 'authors': na, 'documents': nd, 'cards': nc,
            'author_links': nl}
