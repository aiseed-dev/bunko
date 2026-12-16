# server/SETUP.md ── kobo / koboapi の配信手順（deb2）

`kobo.aiseed.page`（閲覧アプリ「新館」）と `koboapi.aiseed.page`（検索API）を、
家の Web の入口 **deb2**（192.168.100.3）に置く手順。2026-12-16 に決めた形。

```
利用者 → Cloudflare（プロキシ。元は家の固定の番地）
          → ルーターの静的NAT（443 → deb2。変えない）
            → deb2 の Caddy（aiai が管理。サイトは /etc/caddy/sites/ に 1 つずつ）
               ├ kobo.aiseed.page    → /srv/kobo（tools/build_web.py の生成物）
               └ koboapi.aiseed.page → 127.0.0.1:8030 の検索API（aozora.db を読むだけ）
```

- deb2 の Caddy・証明書の置き場・ポートの台帳は **aiai の持ち場**
  （`~/dev/aiai/kanri/caddy/`、`~/ops/aiai/daichou/ports.toml`）。変える前に aiai の管理者と話す。
- debpc（開発機）は外から開ける口を持たない。配信の物を debpc に入れない。
- 役割: **[本人]** push と Cloudflare の画面、**[debpc]** ビルドと送り出し（sudo 無し）、
  **[deb2 root]** deb2 に置く作業。

## 置く物

| 場所（deb2） | 中身 | 持ち主 |
|---|---|---|
| `/opt/aozora-api/bunko/` | このリポジトリの clone（API 本体・pybunko・`assets/aozora.db`） | root（誰でも読める） |
| `/opt/aozora-api/.venv/` | Debian の python3 の venv（fastapi・uvicorn だけ） | root |
| `/etc/systemd/system/aozora-api.service` | `server/deploy/aozora-api.service` | root |
| `/srv/kobo/` | 新館の静的ファイル（`web-dist/` の写し） | root（誰でも読める） |
| `/etc/caddy/sites/kobo.aiseed.page.caddy` | `server/deploy/kobo.aiseed.page.caddy` | root |
| `/etc/caddy/snippets/cf-page.caddy` | aiseed.page 用の共通の部品 `(cf_page)`（aiai が置く） | root |
| `/etc/caddy/certs/origin-page-2026-12.pem` `.key` | Cloudflare Origin CA の証明書と鍵 | root:caddy 640 |

サービスの利用者 `aozora-api`（ログインしない）は、コードも DB も読むだけ。
pybunko は標準ライブラリだけで動くので、venv に入れず clone を `PYTHONPATH` で読む。

## 1. [本人] push

```bash
git -C ~/dev/bunko push
```

## 2. [本人] 証明書（Cloudflare の画面）

aiseed.page → SSL/TLS → Origin Server → Create Certificate。

- 鍵は Cloudflare に作らせる（RSA 2048）。有効期間は 15 年。
- **ホスト名は `kobo.aiseed.page` と `koboapi.aiseed.page` の 2 つだけ**にする。
  既定の `*.aiseed.page` と `aiseed.page` は消す（ワイルドカードの証明書は作らない。
  鍵が漏れた時に、ゾーンの全部の名前を名乗られるため）。
- 表示された証明書と鍵を、deb2 に直に置く。次の命令を 1 行ずつ打ち、画面の中身を貼って、
  改行してから Ctrl-D。**鍵は画面を閉じると二度と表示されない。**

```bash
sudo install -o root -g caddy -m 640 /dev/stdin /etc/caddy/certs/origin-page-2026-12.pem
sudo install -o root -g caddy -m 640 /dev/stdin /etc/caddy/certs/origin-page-2026-12.key
sudo ls -l /etc/caddy/certs/
```

- SSL/TLS → Overview を **Full (strict)** にする。ゾーン全体の設定なので、aiseed.page に
  ほかの名前があれば、その元が正しい証明書を持っているかを先に見る。
- DNS は `kobo` と `koboapi` の A レコード（プロキシ有り、家の固定の番地）。
- 証明書と鍵は、リポジトリにもチャットにも入れない。

## 3. [debpc] ビルドして送る（sudo 無し）

```bash
cd ~/dev/bunko
python tools/build_web.py                       # web-dist/ ができる。要 flet==0.86.0 と flet-cli
find web-dist -type l                           # 何も出ないこと（シンボリックリンクは送らない）
rsync -a --delete web-dist/ deb2:kobo-dist/     # deb2 の ~dev/kobo-dist/ へ
```

deb2 には flet を入れない（サーバーに要らない物を増やさない）。

## 4. [deb2 root] 検索API

```bash
getent passwd aozora-api || sudo useradd --system --user-group --home-dir /opt/aozora-api \
    --no-create-home --shell /usr/sbin/nologin aozora-api
sudo install -d -o root -g root -m 755 /opt/aozora-api
sudo git clone https://github.com/aiseed-dev/bunko.git /opt/aozora-api/bunko
sudo git -C /opt/aozora-api/bunko log --oneline -1      # debpc の main の先頭と同じか
sudo python3 -m venv /opt/aozora-api/.venv
sudo /opt/aozora-api/.venv/bin/pip install -q -r /opt/aozora-api/bunko/server/requirements.txt
sudo install -m 644 /opt/aozora-api/bunko/server/deploy/aozora-api.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now aozora-api
sleep 3; curl -s http://127.0.0.1:8030/healthz; echo      # → {"ok":true}
ss -tln | grep 8030                                       # 127.0.0.1 だけで待っている
```

`pybunko.db.stats()` は書き込みを伴うので、配信機では呼ばない。

## 5. [deb2 root] 新館の静的ファイル

```bash
sudo install -d -o root -g root -m 755 /srv/kobo
sudo rsync -a --no-links --delete --chown=root:root --chmod=D755,F644 /home/dev/kobo-dist/ /srv/kobo/
```

`--no-links` は外さない。Caddy はリンクをたどり、Caddy の利用者は証明書の鍵を読める。
リンクをそのまま写すと、`kobo-dist/` に鍵へのリンクを 1 つ置かれるだけで、鍵が外から読める。

## 6. [deb2 root] Caddy

先に、aiai の管理者が `/etc/caddy/snippets/cf-page.caddy`（`(cf_page)`）を置く。
確かめは Caddy の利用者でする（root で確かめると、記録のファイルが root の物になる）。

```bash
sudo install -m 644 /opt/aozora-api/bunko/server/deploy/kobo.aiseed.page.caddy /etc/caddy/sites/
sudo -u caddy env HOME=/var/lib/caddy caddy validate --config /etc/caddy/Caddyfile 2>&1 | tail -1
sudo systemctl reload caddy       # Valid configuration と出てから
```

ルーターと deb2 の ufw は変えない（443 は Cloudflare の番地と家の網からだけ）。

## 7. 確かめ

- deb2 の中: `curl -s http://127.0.0.1:8030/healthz`、`systemctl status aozora-api`
- 外の道: `https://koboapi.aiseed.page/healthz`、`https://koboapi.aiseed.page/search?q=メロス`、
  `https://kobo.aiseed.page/`。Cloudflare を通る名前で開けば、家の網の中からでも外を回る。
  家の固定の番地を家の中から直に叩いても確かめにならない（ルーターが自分で答える）。

## 更新

| 変えた物 | やる事 |
|---|---|
| API・pybunko・`aozora.db` | push → [deb2 root] `sudo git -C /opt/aozora-api/bunko pull --ff-only` → `sudo systemctl restart aozora-api` |
| unit | 上に加えて、4 の `install` と `daemon-reload` |
| サイトの `.caddy` | 上の pull の後、6 の `install`・`validate`・`reload` |
| 新館 | 3 と 5 |
| venv の中身 | `server/requirements.txt` の版を、手元で確かめてから書き替えて push → [deb2 root] pull の後 `sudo /opt/aozora-api/.venv/bin/pip install -q -r /opt/aozora-api/bunko/server/requirements.txt` → restart（apt では新しくならない） |

## いまの制約

GitHub ミラーが参照できない間（2026-08-23 の告知以降）、新館は書架と検索までは
動くが、作品本文は開けない（「取得失敗 HTTP 404」と表示される）。検索APIは
`aozora.db` だけで動くので影響を受けない。
