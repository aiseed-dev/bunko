# -*- coding: utf-8 -*-
"""aozora-api — aozora.db を配る検索API（deb2 / 127.0.0.1:8030 専用）

前段の Caddy が TLS 終端を担う。ここは loopback でのみ listen。
客の番地は Caddy が X-Forwarded-For に 1 つだけ入れ、uvicorn（--proxy-headers）が
request.client に写す。ヘッダーを自分では読まない（先頭は客が好きに書ける）。
DB は読み取り専用（pybunko.db の検索系関数はスキーマを変更しない）。
"""
import ipaddress
import os
import time

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from pybunko import db

DB_PATH = os.environ.get('AOZORA_DB', '/opt/aozora-api/bunko/assets/aozora.db')
ALLOW_ORIGINS = os.environ.get(
    'AOZORA_CORS',
    'https://kobo.aiseed.page,https://aiseed.dev,https://www.aiseed.dev'
).split(',')

app = FastAPI(title='aozora-api', docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=ALLOW_ORIGINS,
                   allow_methods=['GET'], allow_headers=[])

# 素朴なIP別トークンバケット（守りはアプリ側でも持つ）
_RATE, _BURST = 10.0, 20.0   # 10 req/s・バースト20
_MAX_BUCKETS = 10_000
_buckets: dict[str, tuple[float, float]] = {}   # 並びは「最後に来た順」（古い物が先頭）


def _client_key(host: str) -> str:
    """回数を数える単位。IPv6 は 1 人が番地を幾つも持てるので /64 でまとめる。"""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if ip.version == 6:
        return f'{ipaddress.ip_network((ip, 64), strict=False).network_address}/64'
    return str(ip)


@app.middleware('http')
async def _ratelimit(request: Request, call_next):
    ip = _client_key(request.client.host if request.client else '-')
    now = time.monotonic()
    tokens, last = _buckets.pop(ip, (_BURST, now))
    tokens = min(_BURST, tokens + (now - last) * _RATE)
    limited = tokens < 1.0
    _buckets[ip] = (tokens if limited else tokens - 1.0, now)   # 末尾（最新）に置き直す
    while len(_buckets) > _MAX_BUCKETS:   # 溢れたら、最後に来たのが一番古い物から消す
        del _buckets[next(iter(_buckets))]
    if limited:
        return JSONResponse({'detail': 'rate limited'}, status_code=429)
    return await call_next(request)


@app.get('/healthz')
def healthz() -> dict:
    return {'ok': os.path.exists(DB_PATH)}


@app.get('/search')
def search(q: str = Query(min_length=1, max_length=100),
           limit: int = Query(default=30, ge=1, le=100)) -> dict:
    """作品名・著者名・よみ の部分一致検索（共著者も対象・メタデータのみ）。"""
    return {'query': q, 'results': db.search(DB_PATH, q, limit=limit)}


@app.get('/authors')
def authors() -> dict:
    """書架: 作家別の作品数（よみ順・五十音行付き・共著は各著者に計上）。"""
    return {'authors': db.authors(DB_PATH)}


@app.get('/works/{work_id}')
def work(work_id: str) -> dict:
    """作品本文の構造化データ（Document JSON）。未取得は404。"""
    doc = db.load_document(DB_PATH, work_id)
    if doc is None:
        raise HTTPException(404, '本文は未収録です（work_id不明または未取得）')
    return doc


@app.get('/works/{work_id}/card')
def card(work_id: str) -> dict:
    """図書カード詳細（底本・入力者等）。未取得は404。"""
    c = db.load_card(DB_PATH, work_id)
    if c is None:
        raise HTTPException(404, '図書カードは未収録です')
    return c


@app.get('/works/{work_id}/authors')
def work_authors(work_id: str) -> dict:
    """作品の全著者（代表が先頭・共著対応）。"""
    rows = db.authors_of(DB_PATH, work_id)
    if not rows:
        raise HTTPException(404, 'work_id不明')
    return {'work_id': work_id, 'authors': rows}
