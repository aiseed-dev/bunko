#!/usr/bin/env python3
"""新館（apps/shinkan）の静的Webビルド（開発時のみ）。

    python tools/build_web.py [出力先]      # 既定: web-dist/

ブラウザ内（Pyodide）で動く静的サイトを作る。配信はファイルを置くだけ。

- pybunko は PyPI に無いので wheel にして成果物の直下へ置き、requirements から
  同一オリジンの絶対パス（/pybunko-*.whl）で引かせる。サイトのルートに
  配置する前提（サブディレクトリ配信は未対応）。
- assets/catalog.zip を aozora_cache/ に同梱する。カタログはミラーに取りに
  行かずに開く（Library は cache_dir の catalog.zip を先に見る）。
- assets/fonts/（IPAex明朝）を fonts/ に置く。外字を実文字で描くための本文フォント。
- 作品本文は読むときにミラー（pybunko.MIRROR）から取る。

要: flet と flet-cli の入った Python で実行すること（apps/kobo の pin に合わせ flet==0.86.0）。
"""
import importlib.metadata
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent  # bunko リポルート
APP = ROOT / 'apps' / 'shinkan' / 'aozora_shinkan.py'
APP_NAME = '青空てのひら文庫 新館'


def main() -> None:
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / 'web-dist').resolve()
    flet = pathlib.Path(sys.executable).with_name('flet')
    if not flet.exists():
        sys.exit(f'flet コマンドが無い: {flet}（pip install flet==0.86.0 flet-cli）')

    with tempfile.TemporaryDirectory(prefix='bunko-web-') as tmp:
        tmp = pathlib.Path(tmp)

        # 1) pybunko の wheel。ソースを写してから作る（リポ直下に build/ を残さない）
        src = tmp / 'src'
        src.mkdir()
        shutil.copytree(ROOT / 'pybunko', src / 'pybunko',
                        ignore=shutil.ignore_patterns('__pycache__'))
        for name in ('pyproject.toml', 'README.md', 'LICENSE'):
            shutil.copy(ROOT / name, src / name)
        subprocess.run([sys.executable, '-m', 'pip', 'wheel', str(src), '--no-deps',
                        '-q', '-w', str(tmp / 'wheels')], check=True)
        wheel = next((tmp / 'wheels').glob('pybunko-*.whl'))

        # 2) アプリ一式（スクリプト＋requirements＋同梱カタログ）
        stage = tmp / 'app'
        (stage / 'aozora_cache').mkdir(parents=True)
        shutil.copy(APP, stage / APP.name)
        shutil.copy(ROOT / 'assets' / 'catalog.zip', stage / 'aozora_cache' / 'catalog.zip')
        (stage / 'requirements.txt').write_text(
            f"flet=={importlib.metadata.version('flet')}\n"
            'pyodide-http\n'
            f'pybunko @ /{wheel.name}\n', encoding='utf-8')

        # 3) flet publish → 出力先を作り直す
        if out.exists():
            shutil.rmtree(out)
        subprocess.run([str(flet), 'publish', APP.name, '--app-name', APP_NAME,
                        '--distpath', str(out)], cwd=stage, check=True)
        shutil.copy(wheel, out / wheel.name)
        # 4) 外字まで描ける本文フォント（アプリは web では fonts/ipaexm.ttf を引く。ライセンス文同梱）
        shutil.copytree(ROOT / 'assets' / 'fonts', out / 'fonts')

    size = sum(p.stat().st_size for p in out.rglob('*') if p.is_file()) / 1024 / 1024
    print(f'{out}: {size:.0f} MB（{wheel.name} 同梱）')


if __name__ == '__main__':
    main()
