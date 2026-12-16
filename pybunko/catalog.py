"""catalog.py — 作品カタログ（検索・取得・キャッシュ）

データ源は aozorabunko/aozorabunko GitHubミラーの静的ファイルのみ。
公式サーバー（aozora.gr.jp）には一切アクセスしない。

ミラーは同じディレクトリ構成（index_pages/・cards/）の静的配信なら何でもよく、
環境変数 PYBUNKO_MIRROR で差し替えられる。
"""
from __future__ import annotations

import csv
import io
import os
import re
import zipfile
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

_DEFAULT_MIRROR = 'https://raw.githubusercontent.com/aozorabunko/aozorabunko/master/'
MIRROR = os.environ.get('PYBUNKO_MIRROR', _DEFAULT_MIRROR).rstrip('/') + '/'
_TIMEOUT = 30  # ミラー取得のタイムアウト秒（応答停滞での無限ハングを防ぐ）
CATALOG_URL = MIRROR + 'index_pages/list_person_all_extended_utf8.zip'
_AOZORA_URL_RE = re.compile(r'https?://www\.aozora\.gr\.jp/(cards/.+)')


def default_cache_dir() -> Path:
    return Path.home() / '.cache' / 'aozorabunko'


@dataclass(frozen=True)
class Author:
    """作品に関わる人物1件（著者・共著者）。

    カタログCSVは「1行=1作品×1人物」なので、翻訳もの・共著は
    同じ作品IDに複数の著者行が並ぶ（例: 一本足の兵隊 = アンデルセン＋鈴木三重吉）。
    """
    name: str
    yomi: str = ''
    person_id: str = ''     # 青空文庫の人物ID（'000019' 等。手組みでは空）
    role: str = '著者'      # 役割フラグ（将来: 翻訳者/編者…の収容余地）


@dataclass(frozen=True)
class Work:
    """作品1件。text() で本文（注記付きテキスト）を取得する。"""
    work_id: str
    title: str
    title_yomi: str
    author: str
    author_yomi: str
    card_url: str
    text_url: str
    copyrighted: bool
    ndc: str = ''   # NDC分類（正規化済み: '913' / 'K933'=児童 / '756 914'=複数）
    _cache_dir: Path = field(repr=False, compare=False,
                             default_factory=default_cache_dir)
    _authors: tuple = field(repr=False, compare=False, default=())

    @property
    def authors(self) -> tuple:
        """代表著者を先頭とする全著者（Author のタプル）。常に1件以上。

        不変条件: authors[0].name == author / authors[0].yomi == author_yomi。
        手組みの Work（_authors 未指定）でも author から単著として導出する。
        """
        return self._authors or (Author(self.author, self.author_yomi),)

    @property
    def mirror_url(self) -> str:
        m = _AOZORA_URL_RE.match(self.text_url)
        return MIRROR + m.group(1) if m else self.text_url

    def text(self) -> str:
        """注記付きテキスト（正本）を返す。取得結果はローカルにキャッシュ。"""
        cache = self._cache_dir / self.mirror_url.rsplit('/', 1)[-1]
        data = _fetch(self.mirror_url, cache)
        if data[:2] == b'PK':
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                name = next((n for n in zf.namelist() if n.endswith('.txt')), None)
                if name is None:
                    raise ValueError(f'zipに.txtが無い: {self.mirror_url}')
                data = zf.read(name)
        return data.decode('shift_jis', errors='replace')

    def document(self):
        """パース済みDocument（タイトル・著者・段落構造）を返す。"""
        from .parser import parse
        # 挿絵はテキストと同じ files/ ディレクトリ（ミラー）を基準に解決する
        image_base = self.mirror_url.rsplit('/', 1)[0] + '/'
        return parse(self.text(), image_base=image_base)

    def card(self) -> dict:
        """図書カードの詳細メタデータ（底本・入力者・生没年・ファイル一覧等）。

        カタログCSVに無い詳細を cardNNNN.html から構造化して返す（CC BY 4.0）。
        取得はミラー経由・キャッシュ必須（二度目からオフライン）。
        """
        from . import card as card_mod
        m = _AOZORA_URL_RE.match(self.card_url)
        url = MIRROR + m.group(1) if m else self.card_url
        cache = self._cache_dir / url.rsplit('/', 1)[-1]
        data = _fetch(url, cache)
        return card_mod.parse_card(card_mod.decode_card(data))


class Library:
    """青空文庫の全作品カタログ。

    >>> lib = Library()
    >>> works = lib.search('走れメロス')
    >>> print(works[0].document().to_html())
    """

    def __init__(self, cache_dir: Path | str | None = None,
                 public_domain_only: bool = True):
        self.cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.public_domain_only = public_domain_only
        self._works: list[Work] | None = None

    @property
    def works(self) -> list[Work]:
        if self._works is None:
            self._works = self._load()
        return self._works

    def _load(self) -> list[Work]:
        raw = _fetch(CATALOG_URL, self.cache_dir / 'catalog.zip')
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = zf.namelist()
            if not names:
                raise ValueError(f'空のzip: {CATALOG_URL}')
            text = zf.read(names[0]).decode('utf-8-sig')
        # カタログCSVは「1行=1作品×1人物」。共著・翻訳ものは同じ作品IDが
        # 複数行に割れるので、作品ID単位に束ねて Work 1件＋authors に集約する。
        groups: dict[str, list[dict]] = {}
        for row in csv.DictReader(io.StringIO(text)):
            if row['役割フラグ'] != '著者' or not row['テキストファイルURL']:
                continue
            groups.setdefault(row['作品ID'], []).append(row)
        works = []
        for wid, rows in groups.items():   # dict は挿入順＝カタログ初出順
            copyrighted = any(r['作品著作権フラグ'] == 'あり'
                              or r['人物著作権フラグ'] == 'あり' for r in rows)
            if self.public_domain_only and copyrighted:
                continue
            rep = _primary_row(rows)
            authors = tuple(
                Author(name=f"{r['姓']}{r['名']}",
                       yomi=f"{r['姓読み']}{r['名読み']}",
                       person_id=r.get('人物ID', ''))
                for r in [rep] + [r for r in rows if r is not rep])
            works.append(Work(
                work_id=wid,
                title=rep['作品名'], title_yomi=rep['作品名読み'],
                author=authors[0].name,
                author_yomi=authors[0].yomi,
                card_url=rep['図書カードURL'],
                text_url=rep['テキストファイルURL'],
                copyrighted=copyrighted,
                ndc=rep.get('分類番号', '').removeprefix('NDC').strip(),
                _cache_dir=self.cache_dir,
                _authors=authors))
        return works

    def search(self, query: str, limit: int = 20) -> list[Work]:
        """作品名・著者名・よみ の部分一致検索（共著者も対象）。"""
        q = query.strip()
        if not q:
            return []
        hits = [w for w in self.works
                if q in w.title or q in w.title_yomi
                or any(q in a.name or q in a.yomi for a in w.authors)]
        hits.sort(key=lambda w: (w.title != q, not w.title.startswith(q),
                                 all(a.name != q for a in w.authors),
                                 w.title_yomi))
        return hits[:limit]

    def by_author(self, author: str) -> list[Work]:
        """著者名（部分一致）の作品。共著作品はどの著者名からも引ける。"""
        return [w for w in self.works
                if any(author in a.name or author in a.yomi
                       for a in w.authors)]

    def export_parquet(self, path: str, works: list[Work] | None = None,
                       granularity: str = 'paragraph',
                       limit: int | None = None) -> str:
        """作品コーパスを Parquet に書き出す（要 `[parquet]` エクストラ）。

        granularity='paragraph'（段落1件=1行）/ 'work'（作品1件=1行）。
        取得はキャッシュ経由。取得やパースに失敗した作品はスキップする。
        """
        from . import corpus
        targets = _unique(works if works is not None else self.works)
        if limit is not None:
            targets = targets[:limit]
        rows: list[dict] = []
        for w in targets:
            try:
                doc = w.document()
            except Exception:
                continue  # 取得・パース不能な作品は飛ばす（全体を止めない）
            if granularity == 'work':
                rows.append(corpus.work_row(w, doc))
            else:
                rows.extend(corpus.paragraph_rows(w, doc))
        return corpus.to_parquet(rows, path)

    def build_sqlite(self, path: str, works: list[Work] | None = None,
                     documents: bool = False, cards: bool = False,
                     limit: int | None = None) -> str:
        """書架情報を SQLite に。documents/cards=True で本文・図書カードJSONも埋める。

        メタデータは即（カタログCSVから）。doc/card 列は取得を伴うので既定は入れない。
        依存は標準ライブラリ sqlite3 のみ。取得は必ずキャッシュ経由。
        """
        from . import db
        targets = _unique(works if works is not None else self.works)
        if limit is not None:
            targets = targets[:limit]
        db.build_catalog(targets, path)
        if documents:
            items = []
            for w in targets:
                try:
                    items.append((w.work_id, w.document().to_dict()))
                except Exception:
                    continue
            db.store_documents(path, items)
        if cards:
            items = []
            for w in targets:
                try:
                    items.append((w.work_id, w.card()))
                except Exception:
                    continue
            db.store_cards(path, items)
        return path

    def index(self, works: list[Work] | None = None) -> list[dict]:
        """作家別の目次データ（書架）。カタログから即・構造化データで返す。"""
        from . import corpus
        return corpus.author_index(works if works is not None else self.works)

    def export_index_json(self, path: str,
                          works: list[Work] | None = None) -> str:
        """目次（書架）を JSON で書き出す（依存なし）。表示はFlutter/ビューア側。"""
        import json
        data = {'authors': self.index(works)}
        data['total_authors'] = len(data['authors'])
        # 共著作品は複数の作家に載る（count合計 ≠ 作品数）。作品数は異なりで数える
        data['total_works'] = len({x['work_id'] for a in data['authors']
                                   for x in a['works']})
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        return path

    def export_json(self, path: str, works: list[Work] | None = None,
                    limit: int | None = None) -> str:
        """コーパスを JSONL（1作品1行）で書き出す。標準ライブラリのみ・依存なし。

        各行は構造化Unicodeデータ（外字解決済み・ルビは読みデータ）。
        「残すべき一次データ」を素直に資産化する形。取得失敗作品はスキップ。
        """
        import json
        from . import corpus
        targets = _unique(works if works is not None else self.works)
        if limit is not None:
            targets = targets[:limit]
        n = 0
        with open(path, 'w', encoding='utf-8') as f:
            for w in targets:
                try:
                    doc = w.document()
                except Exception:
                    continue
                f.write(json.dumps(corpus.work_json_row(w, doc),
                                   ensure_ascii=False) + '\n')
                n += 1
        return path


_CARD_PERSON_RE = re.compile(r'/cards/(\d+)/')


def _primary_row(rows: list[dict]) -> dict:
    """代表著者の行 = 図書カードURLのディレクトリ（人物ID）と一致する人物。

    実測（2026-07カタログ）: 全17,335作品でちょうど1行が一致する。
    CSVの行順は当てにならない（重複402作品中、先頭行が代表なのは258件のみ）。
    一致が無ければ先頭行に落とす。
    """
    for r in rows:
        m = _CARD_PERSON_RE.search(r.get('図書カードURL') or '')
        if m and m.group(1) == r.get('人物ID'):
            return r
    return rows[0]


def _unique(works) -> list:
    """work_id 単位に畳む（呼び出し側が重複リストを渡した場合の保険）。"""
    seen, out = set(), []
    for w in works:
        if w.work_id in seen:
            continue
        seen.add(w.work_id)
        out.append(w)
    return out


def _fetch(url: str, cache: Path) -> bytes:
    if cache.exists():
        return cache.read_bytes()
    cache.parent.mkdir(parents=True, exist_ok=True)
    resp = urllib.request.urlopen(url, timeout=_TIMEOUT)
    # Pyodide(pyodide_http)は404でも例外にしない。エラー本文をキャッシュに残さない
    status = getattr(resp, 'status', 200)
    if status != 200:
        raise OSError(f'取得失敗 HTTP {status}: {url}')
    data = resp.read()
    cache.write_bytes(data)
    return data
