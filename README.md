# RPG_mobile1_mis — TOON TWEAK

スマホ向けのATBゲージ制パーティバトルRPG「TOON TWEAK」です。
Python + Pygame CE で書かれ、Pygbag で WebAssembly 化して
スマホのブラウザで動かします。`main` に push すると GitHub Actions が
ソースから `web-dist.zip` をビルドし、展開して GitHub Pages にデプロイします。

## 構成

- `mobile/` — ゲーム本体のソース
  - `main.py` — Pygbag のエントリポイント（表示 540x960、論理 270x480）
  - `app.py` — 描画とタッチ入力のフロントエンド
  - `game/` — バトル、ステージ、セーブ、属性、レア度などのロジック
  - `sprites.py` / `item_ui.py` — ドット絵データの読み込みと装備UI
  - `monsters.txt` / `classes.txt` — モンスターと職業のドット絵テキストデータ
- `web/` — 公開ページ側のファイル
  - `index.html` — ローディング画面付きの起動ページ
  - `changelog.html` — 更新履歴ページ
- `tools/build_web.py` — `web-dist.zip` を再構成するビルドスクリプト
- `web-dist.zip` — バイナリ素材の保管用（下記「バイナリ素材について」参照）。
  公開用zipは Actions が毎回ソースから再ビルドするので、手で更新する必要はありません
- `.github/workflows/deploy.yml` — GitHub Pages へのデプロイ

## バイナリ素材について

フォント（DotGothic16 の TTF）、favicon、ローディング画像、
Pygbag の `cdn/` ツリーなどのバイナリ素材は、現状このリポジトリに
単体ファイルとしては置かれておらず、`web-dist.zip` の中に入っています。
ビルドスクリプトは既存の `web-dist.zip` からそれらを取り出して使います。
そのため、ビルド前に `web-dist.zip` が存在している必要があります。

## ビルド方法

```sh
python3 -m venv venv
./venv/bin/pip install pygbag==0.9.3
./venv/bin/python tools/build_web.py
```

これで `web-dist.zip` が再構成されます。別の場所に出力したい場合は
`--output` を指定してください（例: `--output /tmp/web-dist.zip`）。
詳しいオプションは `./venv/bin/python tools/build_web.py --help` を参照。

ビルドの流れは、検証済みの手順をそのまま実装しています。

1. `mobile/` から Pygbag プロジェクト（`command-rpg/`）を組み立て、
   フォントを既存 `web-dist.zip` 内のバンドルから取り出して配置する
   （favicon はプロジェクトに入れない。入れるとバンドルに混入するため）
2. Pygbag 0.9.3 で `--width 540 --height 960 --title "TOON TWEAK"` でビルド
3. ローカルCDN参照（`--cdn "cdn/0.9.3/"`）と `--ume_block 0` で再ビルド
4. 既存の `cdn/`・ローディング画像と、このリポジトリの
   `web/index.html`・`web/changelog.html` を保持し、
   新しくビルドしたバンドルだけを差し替えて `web-dist.zip` を作る

## 提出手順

1. `mobile/`（または `web/`）を修正する
2. 変更内容が分かるコミットメッセージで、ソースの変更を `main` に push する
   （`web-dist.zip` は push し直さなくてよい。バイナリ素材の保管用に残してあるだけ）
3. GitHub Actions が `tools/build_web.py` でソースからビルドし、
   GitHub Pages にデプロイする
4. 公開URLでスマホ実機確認する（タッチ操作、セーブ、音）

ローカルで事前にビルド確認したい場合は、上記「ビルド方法」で
`web-dist.zip` を再構成できます（確認用。提出には不要）。

なお `command-rpg.apk` は Pygbag のバンドルであり、Android APK の
再ビルドはこの手順には含まれません。
