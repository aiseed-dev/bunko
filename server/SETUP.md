# server/SETUP.md ── kobo / koboapi の配信手順

`kobo.aiseed.page`（閲覧アプリ「新館」）と `koboapi.aiseed.page`（検索API）を
1台の Debian 機で配る手順。2026-12-16 時点の配信機は debpc（192.168.100.5）。

```
利用者 → Cloudflare（プロキシ。origin は自宅の固定IP）
          → ルーターの静的NAT（443 → 配信機）
            → Caddy（TLS は Cloudflare Origin CA 証明書）
               ├ kobo.aiseed.page    → /srv/kobo（tools/build_web.py の生成物）
               ├ koboapi.aiseed.page → 127.0.0.1:8080 の検索API（aozora.db を読むだけ）
               └ http://192.168.100.5 → 同じAPI（LAN用）
```

sudo が要る行はユーザーが実行する。以下、リポジトリは `/home/dev/dev/bunko` にある前提。

## 1. TLS 証明書（Cloudflare ダッシュボード）

aiseed.page → SSL/TLS → Origin Server → Create Certificate（ホストは既定の
`*.aiseed.page, aiseed.page`、15年）。表示された証明書を `origin.pem`、秘密鍵を
`origin.key` として手元に保存する。秘密鍵は画面を閉じると二度と表示されない。
**どちらもリポジトリに入れない。**

## 2. ビルド（sudo 不要）

```bash
cd /home/dev/dev/bunko
python tools/build_web.py     # web-dist/ ができる。要 flet==0.86.0 と flet-cli の入った Python
```

`web-dist/` には pybunko の wheel も入る。検索APIもこの wheel を使う。

## 3. 検索API

```bash
sudo apt install -y caddy
sudo useradd --system --home-dir /opt/aozora-api --shell /usr/sbin/nologin aozora-api || true
sudo mkdir -p /opt/aozora-api /var/lib/aozora-api /etc/caddy/certs /srv/kobo
sudo /opt/miniforge3/bin/conda create -y -p /opt/aozora-api/env \
    python=3.13 fastapi uvicorn uvloop httptools websockets
sudo /opt/aozora-api/env/bin/pip install /home/dev/dev/bunko/web-dist/pybunko-0.1.0-py3-none-any.whl
sudo cp /home/dev/dev/bunko/server/app/main.py /opt/aozora-api/
sudo install -o root -g aozora-api -m 640 /home/dev/dev/bunko/assets/aozora.db /var/lib/aozora-api/
sudo chown -R root:root /opt/aozora-api
sudo cp /home/dev/dev/bunko/server/deploy/aozora-api.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now aozora-api
sleep 3; curl http://127.0.0.1:8080/healthz      # → {"ok":true}
```

リポジトリを直接 `pip install` しない（root 所有の build/ がリポジトリに残る）。
`pybunko.db.stats()` は書き込みを伴うので配信機では呼ばない。

## 4. 新館の配置と Caddy

```bash
sudo rsync -a --delete /home/dev/dev/bunko/web-dist/ /srv/kobo/
sudo install -o root -g caddy -m 640 origin.pem origin.key /etc/caddy/certs/
sudo cp /home/dev/dev/bunko/server/deploy/Caddyfile /etc/caddy/Caddyfile
sudo caddy validate --config /etc/caddy/Caddyfile && sudo systemctl enable --now caddy && sudo systemctl reload caddy
sudo ufw allow 443/tcp
sudo ufw allow from 192.168.100.0/24 to any port 80 proto tcp
```

外向きに開けるのは 443 だけ。80 は LAN 内のみ（証明書の更新に 80 は使わない）。

## 5. 確認

- 配信機の中: `curl http://127.0.0.1:8080/healthz`、`ss -tln` で 8080 が 127.0.0.1 のみ
- **外からの確認は、必ず外の回線から行う**（スマホの回線など）。
  `https://koboapi.aiseed.page/healthz` と `https://kobo.aiseed.page/`。
  LAN 内から自宅の固定IPを直接叩いても確認にならない。ルーター（RTX830）は
  内側からの折り返しを転送せず、自分で応答する（80 は管理画面、443 は拒否）。
  Cloudflare 経由の名前で開くぶんには LAN 内からでも外を回る。

## 更新

| 変えたもの | やること |
|---|---|
| `aozora.db` | §3 の `install` 行 → `sudo systemctl restart aozora-api` |
| pybunko / API | `python tools/build_web.py` → §3 の `pip install`（`--force-reinstall` を付ける）と `cp main.py` → restart |
| 新館 | `python tools/build_web.py` → §4 の `rsync` |
| conda 環境 | `sudo /opt/miniforge3/bin/conda update -y -p /opt/aozora-api/env --all` → restart（apt では更新されない） |

## いまの制約

GitHub ミラーが参照できない間（2026-08-23 の告知以降）、新館は書架と検索までは
動くが、作品本文は開けない（「取得失敗 HTTP 404」と表示される）。検索APIは
`aozora.db` だけで動くので影響を受けない。
