"""スマホ向けフロントエンド(pygame-ce)。Pygbag で WebAssembly 化してスマホのブラウザで動かす。

- 論理解像度 270x480(縦9:16)に描いて、整数倍(nearest)で拡大 → ドット絵がにじまない
- 入力はタッチ(FINGERDOWN)。タッチを一度でも検知したらマウスの疑似イベントは無視、タッチ未検知(PC)ならクリックも受け付ける
- ロジックは game/ をそのまま使い、ここは描画と入力だけ
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
import pygame
from game import data, element, save, stage as stg
from game.battle import ATTACK, SPECIAL, GUARD
from game.run import GameRun
from game.storage import auto_storage
from game.save import default_path
import sprites as dots                           # ドット絵データ(mobile/monsters.txt / classes.txt)の読み込みと描画
from item_ui import ItemUIMixin, wrap            # 装備の描画部品(アイコン・バッジ・レア度の枠。旧: このファイル内)

W, H = 270, 480                      # 論理キャンバス(9:16)
SCALE = 2                            # 表示 540x960
HERE = Path(__file__).resolve().parent
FONT_PATH = next(p for p in (HERE / "assets/fonts/DotGothic16-Regular.ttf",          # Web版(ビルド時にコピー)
                             HERE.parent / "assets/fonts/DotGothic16-Regular.ttf")   # リポジトリ直実行
                 if p.exists())
WEB = sys.platform == "emscripten"

C_BG, C_PANEL, C_SCENE, C_FLOOR = (0, 0, 0), (52, 52, 60), (28, 28, 52), (40, 44, 70)
BTN = {ATTACK: (220, 60, 60), SPECIAL: (70, 110, 230), GUARD: (60, 170, 90)}
BTN_LABEL = {ATTACK: "こうげき", SPECIAL: "とくしゅ", GUARD: "ぼうぎょ"}
BTN_RECT = {ATTACK: pygame.Rect(6, 352, 82, 118), SPECIAL: pygame.Rect(94, 352, 82, 118),
            GUARD: pygame.Rect(182, 352, 82, 118)}
GAUGE_X0, GAUGE_X1, GAUGE_Y = 18, 252, 322
TITLE = "TOON TWEAK"
START_RECT = pygame.Rect(50, 318, 170, 52)       # スタートボタン(下のコマンドボタンと重ならない位置)
PANEL_H = 86                                     # 上のステータス欄の高さ
TEXT_CACHE_MAX = 600                             # 文字画像キャッシュの上限(超えたら一度空にする)
SHAKE_TIME, SHAKE_AMP, SHAKE_HZ = 0.3, 5, 8          # 攻撃した側/攻撃を受けた側の左右シェイク(位置だけ動かす)
HOLD_AFTER_ACTION = 0.7                          # 行動を見せるための間(秒)。この間ゲージは止まる
CONT_RECT = pygame.Rect(35, 236, 200, 52)        # ゲームオーバー: コンティニュー
TITLE_RECT = pygame.Rect(35, 300, 200, 52)       # ゲームオーバー: タイトルへ
EQUIP_RECT = pygame.Rect(8, 352, 123, 118)       # 比較画面: そうびする
KEEP_RECT = pygame.Rect(139, 352, 123, 118)      # 比較画面: そのまま(すてる)
SKILL_RECTS = [pygame.Rect(6, 352, 82, 118), pygame.Rect(94, 352, 82, 118), pygame.Rect(182, 352, 82, 118)]
REPLACE_RECTS = [pygame.Rect(10, 170 + i * 88, 250, 78) for i in range(3)]   # 技の入れ替え: 忘れる技のカード
REPLACE_NO_RECT = pygame.Rect(10, 438, 122, 34)    # 技の入れ替え: 覚えない
REPLACE_BACK_RECT = pygame.Rect(138, 438, 122, 34) # 技の入れ替え: もどる(候補にもどる)
EMPTY_SLOT = "― 未習得 ―"
BACK_RECT = pygame.Rect(196, 310, 68, 30)        # わざ選択: もどる
BACK_MEMBER_RECT = pygame.Rect(194, 112, 68, 28) # キャラ選択: もどる
MEMBER_RECTS = {"hero": pygame.Rect(8, 236, 123, 234), "mage": pygame.Rect(139, 236, 123, 234)}
PICK_RECTS = [pygame.Rect(10, 150 + i * 98, 250, 88) for i in range(3)]   # 技をおぼえる: 候補3つ
SKILL_UP_RECT = pygame.Rect(10, 442, 250, 30)       # 技をおぼえる: 「スキル強化」(持ち技を1つ つよくする)
SKILL_UP_CARDS = [pygame.Rect(10, 152 + i * 92, 250, 84) for i in range(3)]   # スキル強化: 強化できる持ち技のカード
SKILL_UP_BACK_RECT = pygame.Rect(70, 428, 130, 34)  # スキル強化: もどる(新しい技の候補があるときだけ)
UPGRADE_RECT = pygame.Rect(60, 440, 150, 32)      # タイトルの一番下: アップグレード
UP_RESET_RECT = pygame.Rect(10, 48, 250, 24)      # アップグレード画面の一番上: リセット(確認なし)
UP_ROW_RECTS = [pygame.Rect(10, 74 + i * 40, 250, 38) for i in range(5)]  # アップグレード画面: 項目(タップで買う)
# 職業選択(アップグレードの下)。2列×4行(7職業)
JOB_HEAD_Y = 276
JOB_RECTS = [pygame.Rect(10 + (i % 2) * 128, 290 + (i // 2) * 26, 122, 24) for i in range(len(data.JOB_ORDER))]
UP_PER_PAGE = 5                                   # アップグレード画面は1ページ5項目(項目が増えたらページを足す)
UP_BACK_RECT = pygame.Rect(10, 430, 120, 34)      # アップグレード画面: もどる
UP_PAGE_RECT = pygame.Rect(140, 430, 120, 34)     # アップグレード画面: ページ切り替え(1/2 ⇔ 2/2)
# 戦闘画面のステージ番号: ステータス欄とメッセージ欄のすぐ下・右寄せ(文字にかぶらない位置)
STAGE_LABEL_RECT = pygame.Rect(W - 100, PANEL_H + 24, 96, 14)
START_TEXT_TIME = data.STAGE_START_FREEZE        # 「ゲームスタート」表示(この間ゲージ停止)
# 第4弾: 味方の小アイコン(16x16・仮)。装備では変わらない。戦闘スプライトとは別
# k=黒 #=キャラ色 w=白 o=影 c=マント(赤) y=杖の玉 b=杖(茶) s=手
PARTY_ICONS = {
    "hero": ["................", "......kkkk......", ".....k####k.....", "....k#wkkw#k....",
             "....k######k....", ".....kkkkkk.....", "...kckk##kkck...", "..kcck####kcck..",
             "..kcck####kcck..", ".kccck#oo#kccck.", ".kccck####kccck.", ".kcccck##kcccck.",
             "kccccck##kccccck", "kcccckk..kkcccck", ".kkkk.k..k.kkkk.", "................"],
    "mage": [".............yy.", "............yyyy", "....kkkkk....yy.", "...k#####k...b..",
             "...k#wk#wk...b..", "...k#####k...b..", "..kk#####kk..b..", ".k#########kssb.",
             ".k##o###o###kb..", "k###o###o####b..", "k###########kb..", "k####o##o####b..",
             "k############b..", "k############kb.", ".kkkkkkkkkkkk.b.", "................"],
    "monk": ["................", "......kkkk......", ".....kiiiik.....", "....kijwijik....",
             "....kiiiiik.....", ".....kkkkkk.....", "...kk######kk...", "..k##########k..",
             "..k##ii##ii##k..", "..k##########k..", "..k##########k..", "...k##kkkk##k...",
             "....k##..##k....", "....k#k..k#k....", "...kkkk..kkkk...", "................"],
}
# 第4弾: 吹き出し用の小アイコン(うしろ姿・仮・16x16)。敵のほうを向いていて顔は見えない
PARTY_ICONS_BACK = {
    "hero": ["................", "......kkkk....g.", ".....k####k..gk.", "....k######k.g..",
             "....k##oo##kg...", ".....kkkkkk.....", "...kkccccccck...", "..kccccddccccck.",
             "..kcccddddcccck.", ".kccccddddccccck", ".kcccccddcccccck", ".kccccccccccccck",
             ".kcccckkkkcccck.", "..kkkkk..kkkkk..", "................", "................"],
    "mage": [".............yy.", "............yyyy", "....kkkkk....yy.", "...k#####k...b..",
             "...k#####k...b..", "...k##o##k...b..", "..kkkkkkkkk..b..", ".k#########k.b..",
             ".k##o###o##kkb..", "k###o###o###kb..", "k###########kb..", "k####o###o###b..",
             "k############kb.", "k#############b.", ".kkkkkkkkkkkk.b.", "................"],
    "monk": ["................", "......kkkk......", ".....kiiiik.....", "....kiiiiik.....",
             "....k#oo#ik.....", ".....kkkkkk.....", "...kk######kk...", "..k##########k..",
             "..k##oo##oo##k..", "..k##########k..", "..k##########k..", "...k##kkkk##k...",
             "....k##..##k....", "....k#k..k#k....", "...kkkk..kkkk...", "................"],
}
ICON_PAL = {"k": (16, 16, 24), "w": (250, 250, 250), "c": (200, 50, 60), "y": (255, 220, 80),
            "b": (130, 80, 40), "s": (240, 200, 160), "d": (140, 30, 44), "g": (205, 210, 225),
            "i": (240, 200, 160), "j": (20, 20, 28)}
REVEAL_RECT = pygame.Rect(35, 400, 200, 52)      # 開始ボーナス: つぎへ
REST_RECTS = [pygame.Rect(10, 168 + i * 92, 250, 84) for i in range(3)]   # 休憩所: たたかう/きゅうけい/アップグレード
REST_UP_CARDS = [pygame.Rect(10, 140 + i * 46, 250, 42) for i in range(6)]  # 休憩所アップグレード: 技カード(最大6)
REST_BACK_RECT = pygame.Rect(70, 428, 130, 34)   # 休憩所アップグレード: もどる
AFFINITY_RECT = pygame.Rect(218, 128, 48, 94)    # 戦闘画面右側: 属性相性図(表示のみ)
INPUT_LOCK_AFTER_START = 0.4                     # スタート直後のタップ(疑似マウス含む)で戦闘ボタンを誤爆しない

# ---- ドット絵(12x12)。# =本体色 o=影 w=白 k=黒 ----
SPRITES = {
    "human": ["....kkkk....", "...k####k...", "...kwkkwk...", "...k####k...", "....kkkk....",
              "..koooooook.", ".ko######ok.", ".ko######ok.", "..k######k..", "...k#kk#k...",
              "...k#k.k#k..", "...kk..kk..."],
    "blob":  ["............", "....kkkk....", "...k####k...", "..k######k..", ".k##w##w##k.",
              ".k##k##k##k.", "k##########k", "k###oooo###k", "k#oo####oo#k", ".koooooooook",
              "..kkkkkkkk..", "............"],
    "beast": ["k..........k", "kk..kkkk..kk", ".k#k####k#k.", ".k##w##w##k.", "..k#k##k#k..",
              "..k######k..", ".k#oooooo#k.", "k##o####o##k", "k#o######o#k", ".k#o#kk#o#k.",
              "..kk#..#kk..", "...kk..kk..."],
    "wisp":  ["............", ".....kk.....", "....k##k....", "...k####k...", "..k##ww##k..",
              "..k#wkkw#k..", ".k###kk###k.", ".k########k.", "..koo##ook..", "...k#oo#k...",
              "....k##k....", ".....kk....."],
    # 第5弾: 骨色のスケルトン(剣) / スケルトン弓兵(弓)。#=骨色 w=明るい骨 g=武具
    "skeleton": [
        "....kkkk....", "...kwwwwk...", "...kwkkwk...", "...kwwwwk...",
        "....kkkk....", "...k#kk#k.g.", "..k#wwww#kg.", "..k#wkk#k.g.",
        "...k#kk#k...", "...k#..#k...", "...k#..#k...", "...kk..kk..."],
    "skeleton_archer": [
        "....kkkk..g.", "...kwwwwk.g.", "...kwkkwk.g.", "...kwwwwk.g.",
        "....kkkk..g.", "...k#kk#kgg.", "..k#wwww#k..", "..k#wkk#k...",
        "...k#kk#k...", "...k#..#k...", "...k#..#k...", "...kk..kk..."],
    "zombie": [
        "...kkkk.....", "..k#ww#k....", "..k#kk#k....", "..k####k....",
        "...kkkk.e...", "..k#oo#ke...", ".k######k...", ".k#o##o#k...",
        "..k#kk#k....", "..ke..ek....", "..k#..#k....", "..kk..kk...."],
    "datter": [
        "............", "....kkkk....", "..kk#ww#kk..", ".k##wkk#w#k.",
        ".k########k.", "..k#oooo#k..", "...kk##kk...", "....k##k.k..",
        "....k##kk...", "...k#..#k...", "...k#..kk...", "...kk......."],
    "goblin": [
        "..k......k..", ".k#k....k#k.", "..k#kkkk#k..", "...kwkk#k...",
        "...k####k...", "..k######k..", "..k#oooo#k..", "...k####k...",
        "...kk##kk...", "...k#..#k...", "...k#..#k...", "...kk..kk..."],
    "goblin_soldier": [
        "..k......k..", ".kgkkkkkk#k.", "..kgwwwwgk..", "...k#kk#k.s.",
        "...k####k.s.", "..k######ks.", "..k#oooo#ks.", "...k####k.s.",
        "...kk##kk...", "...k#..#k...", "...k#..#k...", "...kk..kk..."],
    "goblin_elite": [
        "c.k......k.c", "ck#kkkkkk#kc", ".ck#wwww#kc.", "..ck#kk#kc.s",
        "...k####k.s.", "..k######ks.", "..k#oooo#ks.", "...k####k.s.",
        "...kk##kk...", "...k#..#k...", "...k#..#k...", "...kk..kk..."],
    "goblin_shaman": [
        ".....kk.....", "....k##k....", "..k......k..", ".k#k....k#k.",
        "..k#kkkk#k.y", "...kwkk#k.y.", "...k####k.y.", "..k#oooo#ky.",
        "...kk##kk...", "...k#..#k...", "...k#..#k...", "...kk..kk..."],
    "goblin_mage": [
        ".....k......", "....k#k.....", "...k###k....", "..k#####k...",
        "..k......k.y", ".k#kkkkkk#ky", "..kw#kk#kw.y", "...k####k.y.",
        "..k#oooo#k..", "...kk##kk...", "...k#..#k...", "...kk..kk..."],
    "dragon": [
        "k........k..", "#k.kkkk.k#k.", ".k#w##w#k#k.", ".k######k#k.",
        ".kk#oo#kkkk.", "k.k####k..k.", "..kk##kk..k.", "...k##k..kk.",
        "...k##kkkk..", "...k#..#k...", "..kk#..#kk..", "..kk....kk.."],
    "goblin_lord": [
        "c.k.y..y.k.c", "ck#kkkkkk#kc", ".ck#wwww#kc.", "..k##kk##k.s",
        "..gk####kg.s", ".gk######kgs", ".gk#oooo#kgs", "..gk####kg.s",
        "...kk##kk...", "...k#..#k...", "...k#..#k...", "..kkk..kkk.."],
}


# 第4弾: 味方の戦闘スプライト(うしろ姿・仮・12x12)。敵のほうを向いている(顔は見えない)
# c=マント(赤) d=マントの影 g=けん(鋼) b=杖(茶) y=杖の玉
SPRITES_BACK = {
    "hero": ["....kkkk..g.", "...k####kgk.", "...k####kk..", "...k#oo#k...", "..kkkkkkkk..",
             ".kccccccccck", ".kcccddcccck", ".kccdddddcck", ".kcccddddcck", ".kccccddcck.",
             "..kcckkcck..", "...kk..kk..."],
    "mage": ["...kkkk...yy", "..k####k..yy", "..k####k..b.", "..k#oo#k..b.", "...kkkk...b.",
             "..k#####k.b.", ".k#######kb.", ".k#o###o#kb.", "k##o###o##b.", "k#########b.",
             "k##########k", ".kkkkkkkkkk."],
    "monk": ["....kkkk....", "...kiiiik...", "...kiooik...", "....kkkk....",
             "..k######k..", ".k########k.", ".k#oooooo#k.", ".k########k.",
             "..kk####kk..", "..kikkikki..", "...k#..#k...", "...kk..kk..."],
}
BACK_PAL = {"c": (200, 50, 60), "d": (140, 30, 44), "g": (205, 210, 225), "b": (130, 80, 40), "y": (255, 220, 80),
            "i": (240, 200, 160)}  # 肌(モンクの頭。s は中ボスのナタ刃で使う)
# 中ボス専用パレット(固定色。敵テンプレの体色には依存しない)
# t=明るい木 n=暗い木 s=ナタの刃 m=刃の影 f/h=葉 p/r=毒リンゴ e=毒緑 l=茎の葉
MIDBOSS_PAL = {
    "t": (160, 108, 58), "n": (96, 62, 32), "s": (200, 204, 214), "m": (120, 124, 132),
    "f": (48, 128, 48), "h": (28, 84, 32), "p": (92, 36, 112), "r": (42, 20, 58),
    "e": (48, 92, 40), "l": (170, 196, 56),
}
# 12x12。A=切りかぶ+両手にナタ / B=木のモンスター+細長い木の盾 / C=毒リンゴ+小枝の手足
SPRITES.update({
    "midboss_A": [
        "s..........s", "ss.kkkkkk.ss", ".sk######ks.", "ssk#oooo#kss",
        ".sk######ks.", "..kk####kk..", "...t####t...", "...t#oo#t...",
        "...tt##tt...", "..ttkkkktt..", ".tt......tt.", "..t......t.."],
    "midboss_B": [
        "..hhhffhh...", ".hhff##ffh.t", ".hf##kk##f.t", "..n######ntt",
        "..n##oo##ntt", "..n######ntt", "..nn####nntt", "..n######ntt",
        "..n##kk##n.t", "..nk....kn.t", "..n......n..", ".nn......nn."],
    "midboss_C": [
        ".....ll.....", "......n.....", "..eepkkpee..", ".pp##rr##pp.",
        ".p##rkkr##p.", ".pp######pp.", "n.pp####pp.n", "nn.pppppp.nn",
        ".n..n..n..n.", "....n..n....", "....n..n....", "...nn..nn..."],
})
MIDBOSS_KIND = {"A": "midboss_A", "B": "midboss_B", "C": "midboss_C"}
MIDBOSS_COL = {"A": (150, 100, 50), "B": (70, 120, 45), "C": (90, 40, 110)}
for _k, _rows in ((k, SPRITES[k]) for k in MIDBOSS_KIND.values()):
    assert all(len(r) == 12 for r in _rows) and len(_rows) == 12, _k


def make_sprite(kind: str, col, target: int) -> pygame.Surface:
    """旧12x12の文字絵 → Surface。target=画面上の目標サイズ(270x480上のpx。雑魚48/中ボス72/ボス96/味方の後ろ姿48)。
    倍率は target ÷ 絵のサイズ に最も近い整数(絵の行数からサイズを読む)。"""
    rows = SPRITES_BACK[kind[:-5]] if kind.endswith("_back") else SPRITES[kind]
    n = len(rows)
    shade = tuple(int(c * 0.6) for c in col)
    pal = {"#": col, "o": shade, "w": (255, 255, 255), "k": (16, 16, 24), **BACK_PAL, **MIDBOSS_PAL}
    s = pygame.Surface((n, n), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in pal:
                s.set_at((x, y), pal[ch])
    k = dots.scale_for(n, target)
    return pygame.transform.scale(s, (n * k, n * k))   # nearest(ドット感を維持)


# ---- モンスターのドット絵(テキストデータ。名前でゲームのモンスターに対応) ----
MONSTER_ART_PATH = next(p for p in (HERE / "monsters.txt", HERE.parent / "mobile/monsters.txt") if p.exists())
MONSTER_ART = dots.load(MONSTER_ART_PATH, {m["name"] for m in data.MONSTERS.values()})   # 壊れたブロックは飛ばす(旧絵のまま)

# 職業のうしろ姿(mobile/classes.txt)。名前のゆれは data.class_id_from_art_name で id に直す。
_CLASS_CANDIDATES = (HERE / "classes.txt", HERE.parent / "mobile/classes.txt")
CLASS_ART_PATH = next((p for p in _CLASS_CANDIDATES if p.exists()), _CLASS_CANDIDATES[0])
CLASS_ART_RESULT = dots.load(CLASS_ART_PATH)                  # 名前突き合わせは check_names を使わない(モンスター用の文言のため)
CLASS_ART = {}
for _n, _a in CLASS_ART_RESULT.arts.items():
    _uid = data.class_id_from_art_name(_n)
    if _uid:
        CLASS_ART[_uid] = _a


def monster_art_sprite(monster_id: str, col, target: int):
    """データにそのモンスターの絵があれば Surface、なければ None(→ 旧絵)。色違いは絵ごとの体色の上書きが効く。"""
    art = MONSTER_ART.arts.get((data.MONSTERS.get(monster_id) or {}).get("name", ""))
    return dots.render(art, col, target) if art else None


def class_art_sprite(uid: str, target: int):
    """職業のうしろ姿。固定パレット(ゲームの color では再着色しない)。データがなければ None(→ 旧12x12)。"""
    art = CLASS_ART.get(uid)
    return dots.render(art, (0, 0, 0), target) if art else None


# 24x24 のうしろ姿から、頭〜肩が収まる 16x16 の切り出し位置(再サンプリングしない)
CLASS_ICON_CROP = {
    "hero": (4, 0),
    "mage": (6, 0),
    "magic_knight": (4, 0),
    "ninja": (6, 0),
    "mercenary": (6, 0),
    "monk": (4, 0),
    "hunter": (2, 0),
    "knight": (7, 0),
}


def class_icon(uid: str):
    """職業絵の頭〜肩を 16x16 で切り出す。絵が無ければ None。ピクセルは混ぜない。"""
    art = CLASS_ART.get(uid)
    if not art or art.size != 24:
        return None
    src = dots.render(art, (0, 0, 0), art.size)          # 24x24(等倍)
    ox, oy = CLASS_ICON_CROP.get(uid, (4, 0))
    icon = pygame.Surface((16, 16), pygame.SRCALPHA)
    icon.blit(src, (0, 0), pygame.Rect(ox, oy, 16, 16))
    return icon


def make_party_icon(uid: str, col, back: bool = False) -> pygame.Surface:
    """味方の小アイコン(16x16)。職業絵があれば頭〜肩の切り出し(固定色)。なければ旧16x16。"""
    icon = class_icon(uid)
    if icon is not None:
        return icon
    surf = pygame.Surface((16, 16), pygame.SRCALPHA)
    shade = tuple(int(v * 0.6) for v in col)
    rows = (PARTY_ICONS_BACK if back else PARTY_ICONS).get(uid)
    if not rows:
        return surf
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch == "#":
                surf.set_at((x, y), col)
            elif ch == "o":
                surf.set_at((x, y), shade)
            elif ch in ICON_PAL:
                surf.set_at((x, y), ICON_PAL[ch])
    return surf


def to255(c):
    return tuple(int(v * 255) for v in c)


class MobileGame(ItemUIMixin):
    def __init__(self):
        self.font = pygame.font.Font(str(FONT_PATH), 16)
        self.small = pygame.font.Font(str(FONT_PATH), 12)
        self.big = pygame.font.Font(str(FONT_PATH), 24)
        self.canvas = pygame.Surface((W, H))
        self.storage = auto_storage(default_path())   # ブラウザ=localStorage / それ以外=ファイル
        self.run = GameRun(storage=self.storage)     # 起動時に自動ロード(コインは別キー/別ファイル)
        self.coin_notice = 0.0                       # 「コイン獲得!」の残り表示時間
        self.seen_finger = False
        self.ignored = 0
        self.popups: list[list] = []                 # [text, x, y, 残り秒, 色]
        self.flash: dict[str, float] = {}            # uid/ボタン → 白フラッシュ残り時間
        self.msg = ""
        self.banner, self.banner_t = "", 0.0
        self.t = 0.0
        self.scene = "title"                         # title → battle(スタートを押すまで戦闘は始まらない)
        self.hold = 0.0
        self.lock = 0.0
        self.continued = False
        self.start_t = 0.0                           # 「ゲームスタート」残り表示時間
        self.upgrade_screen = False                  # タイトル → アップグレード画面
        self.upgrade_page = 0                        # アップグレード画面のページ(0始まり。1ページ UP_PER_PAGE 項目。職業は1ページ目)
        self.skill_menu = False                      # 特殊技が2つ以上 → えらぶ画面
        self.skill_upgrade_view = False              # 技えらび: 「スキル強化」(持ち技の強化)画面を開いている
        self.rest_upgrade_view = False               # 休憩所: アップグレード(必殺技強化)画面を開いている
        self.choose_member = False                   # 比較画面で「そうびする」→ キャラをえらぶ
        self.shake: dict[str, float] = {}            # uid → シェイク残り時間
        self.debug_t = 0.0
        self.taps = 0
        self.sprites: dict[str, pygame.Surface] = {}
        self._icon_cache: dict = {}
        self._text_cache: dict = {}                  # (フォント,文字,色) → 描画ずみの文字画像
        self.icons_back: dict[str, pygame.Surface] = {}   # 小アイコン(吹き出し用。職業絵の切り出し)
        self.icons: dict[str, pygame.Surface] = {}   # 味方の小アイコン(16x16。名前欄・装備画面など)
        self.sprites_title = {"human": make_sprite("human", (230, 204, 51), 72),
                              "mage": make_sprite("human", (153, 102, 230), 72),
                              "blob": make_sprite("blob", (77, 153, 255), 72)}
        self.prepare_battle()

    def start_game(self):
        if self.scene != "title":
            return
        self.scene, self.lock, self.hold = "battle", INPUT_LOCK_AFTER_START, 0.0
        self.show_battle()

    # ---------- 進行 ----------
    def prepare_battle(self):
        b = self.run.battle
        self.sprites.clear(); self.shake.clear()
        kinds = ["blob", "beast", "wisp"]
        for a in b.party:
            self.sprites[a.uid] = (class_art_sprite(a.uid, dots.TARGET_BACK)
                                   or make_sprite(a.uid + "_back", to255(a.color), dots.TARGET_BACK))
            self.icons_back[a.uid] = make_party_icon(a.uid, to255(a.color), back=True)
            self.icons[a.uid] = make_party_icon(a.uid, to255(a.color))     # 16x16 の味方アイコン(装備で変わらない)
        # 準備中の職業も含め、絵があるクラスは全部アイコンを用意(装備・開始ボーナス画面用)
        for uid, art in CLASS_ART.items():
            if uid in self.icons:
                continue
            col = to255((data.PARTY_TEMPLATES.get(uid) or {}).get("color") or (0.8, 0.8, 0.8))
            self.icons_back[uid] = make_party_icon(uid, col, back=True)
            self.icons[uid] = make_party_icon(uid, col)
        for a in b.enemies:
            mid = getattr(a, "monster_id", "") or ""
            spr = (data.MONSTERS.get(mid) or {}).get("sprite")
            if a.is_boss:
                self.sprites[a.uid] = (monster_art_sprite(mid, to255(a.color), dots.TARGET_BOSS)
                                       or make_sprite(spr if spr in SPRITES else "beast", to255(a.color), dots.TARGET_BOSS))
            elif a.is_midboss:
                # データにその名前(サラマンダー等)の絵があればそれを優先。なければパターン用の絵(A/B/C)
                self.sprites[a.uid] = (monster_art_sprite(mid, to255(a.color), dots.TARGET_MIDBOSS)
                                       or (make_sprite(MIDBOSS_KIND[a.pattern], MIDBOSS_COL[a.pattern], dots.TARGET_MIDBOSS)
                                           if a.pattern in MIDBOSS_KIND else
                                           make_sprite("beast", to255(a.color), dots.TARGET_MIDBOSS)))
            else:
                kind = spr if spr in SPRITES else kinds[sum(map(ord, a.name.replace("ヌシ", ""))) % 3]
                self.sprites[a.uid] = (monster_art_sprite(mid, to255(a.color), dots.TARGET_NORMAL)
                                       or make_sprite(kind, to255(a.color), dots.TARGET_NORMAL))

    def _ensure_enemy_sprite(self, a):
        """仲間呼びなど、戦闘中に追加された敵のスプライトを足す。"""
        if a.uid in self.sprites:
            return
        mid = getattr(a, "monster_id", "") or ""
        spr = (data.MONSTERS.get(mid) or {}).get("sprite")
        kind = spr if spr in SPRITES else "blob"
        self.sprites[a.uid] = (monster_art_sprite(mid, to255(a.color), dots.TARGET_NORMAL)
                               or make_sprite(kind, to255(a.color), dots.TARGET_NORMAL))

    def show_battle(self):
        self.prepare_battle()
        r = self.run
        mb = next((e for e in r.battle.enemies if e.is_midboss), None)
        msg = f"ヌシ:{data.MIDBOSS_PATTERN_NAMES[mb.pattern]}がた" if mb else "たたかいはじまる!"
        if r.in_bonus_battle:
            msg = "きゅうけいしょの たたかい!"
        if self.continued:
            msg = "コンティニュー!"
            self.continued = False
        elif r.last_exp and r.stage > 1 and r.phase == "battle":     # 直前の勝利の経験値
            msg = f"EXP+{r.last_exp}"
            r.last_exp = 0
        self.msg = msg
        self.banner = ""
        self.skill_menu = self.choose_member = False
        self.start_t = START_TEXT_TIME                # 「ゲームスタート」0.5秒。その間ゲージは止める
        self.hold = START_TEXT_TIME

    def set_banner(self, text, secs=0.0):
        self.banner, self.banner_t = text, secs   # secs=0 → 消えない

    def on_events(self, events):
        for ev in events:
            print(f"[SE] {ev.kind}")             # 音のプレースホルダ(ファイルが入ったら再生に差し替え)
            if ev.text:
                self.msg = ev.text
            if ev.kind in ("attack", "special") and ev.actor:
                self.shake[ev.actor.uid] = SHAKE_TIME          # 攻撃した側がシェイク
            if ev.kind == "damage" and ev.target:
                self.shake[ev.target.uid] = SHAKE_TIME         # 攻撃を受けた側もシェイク
            if ev.kind in ("attack", "special", "guard", "item"):
                self.hold = HOLD_AFTER_ACTION          # 行動を見せる間はゲージを止める(ターン制のテンポ)
            if ev.kind == "special" and ev.text and "アイスボール" in ev.text:
                self._skill_fx = data.SKILLS["ice_ball"].get("fx")        # 氷の青(既存のポップアップ色に合わせる)
            if ev.kind in ("damage", "poison") and ev.target:
                x, y = self.actor_pos(ev.target)
                fx = getattr(self, "_skill_fx", None)
                if ev.kind == "poison":
                    col = (150, 210, 60)
                elif fx and ev.actor and ev.actor.is_player:
                    col = fx
                else:
                    col = (255, 230, 60) if not ev.target.is_player else (255, 90, 90)
                self.popups.append([str(ev.value), x, y - (4 if not ev.target.is_player else 20), 0.8, col])
                self.flash[ev.target.uid] = 0.12
                self._skill_fx = None
            if ev.kind == "summon" and ev.target:
                self._ensure_enemy_sprite(ev.target)
            if ev.kind == "shield" and ev.target:               # シールドで半減(ダメージ数字とは別に小さく)
                x, y = self.actor_pos(ev.target)
                self.popups.append(["シールド½", x, y - 14, 0.8, (150, 200, 255)])
            if ev.kind == "block" and ev.target:
                x, y = self.actor_pos(ev.target)
                self.popups.append(["ブロック!", x, y - 4, 0.8, (150, 200, 255)])
                self.shake[ev.target.uid] = SHAKE_TIME
            if ev.kind == "heal" and ev.target:
                x, y = self.actor_pos(ev.target)
                self.popups.append([f"+{ev.value}", x, y - 20, 0.8, (120, 240, 140)])
            if ev.kind == "miss_mp":
                self.flash["btn_" + SPECIAL] = 0.25
        self.after_events()

    def after_events(self):
        r = self.run
        res = r.check_battle_end()
        if res == "win" and r.last_coins:
            self.coin_notice = 2.5                   # 「コイン獲得!」
        if res == "lose":
            self.banner = ""
            self.lock = self.hold + INPUT_LOCK_AFTER_START      # 選択画面が出た直後の誤タップ防止
        elif res == "win":
            if r.phase == "victory":
                self.set_banner("クリア! おめでとう!\nタップでタイトルへ")
                self.lock = self.hold + INPUT_LOCK_AFTER_START
            elif r.phase in ("drop", "skill", "milestone", "rest"):
                self.banner = ""
                self.choose_member = self.skill_menu = False
                self.lock = self.hold + INPUT_LOCK_AFTER_START  # 技えらび/比較画面(行動の余韻のあとに出る)
            else:
                self.show_battle()

    def after_reward_step(self):
        """技えらび/ドロップを1つ処理したあと: 次の画面へ。戦闘に戻ったら(新ステージなら)開始演出。"""
        r = self.run
        self.choose_member = False
        self.skill_upgrade_view = False
        self.rest_upgrade_view = False
        self.lock = INPUT_LOCK_AFTER_START
        if r.phase == "battle":
            self.show_battle()

    def continue_stage(self):
        self.run.continue_stage()
        self.continued = True
        self.lock = INPUT_LOCK_AFTER_START
        self.show_battle()

    def return_to_title(self):
        self.run.new_run()               # セーブはステージ1・初期装備に戻る
        self.scene, self.banner, self.popups = "title", "", []
        self.lock = INPUT_LOCK_AFTER_START
        self.prepare_battle()

    # ---------- 入力(タッチのみ) ----------
    def handle(self, e):
        if e.type == pygame.FINGERDOWN:              # x,y は 0..1 に正規化済み(画面の拡大率に依存しない)
            self.seen_finger = True
            self.tap(e.x * W, e.y * H)
        elif e.type == pygame.MOUSEBUTTONDOWN and getattr(e, "button", 1) == 1 and not self.seen_finger:
            sw, sh = pygame.display.get_surface().get_size()   # PCのクリック(タッチ未検知のときだけ)
            self.tap(e.pos[0] * W / sw, e.pos[1] * H / sh)
        elif e.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
            self.ignored += 1
            # ※ブラウザはタッチから疑似マウスイベントも作るため、タッチ検知後のマウスは無視(1タップ2回押し防止)

    def tap(self, x, y):
        self.taps += 1
        r = self.run
        if self.lock > 0 or (self.hold > 0 and r.phase != "battle"):
            return
        if self.scene == "title":
            if self.upgrade_screen:                  # コインでアップグレードを買う(買うとすぐ反映・いまのラン開始前だけ)
                if UP_BACK_RECT.collidepoint(x, y):
                    self.upgrade_screen = False
                    self.upgrade_page = 0
                elif UP_PAGE_RECT.collidepoint(x, y):
                    self.upgrade_page = (self.upgrade_page + 1) % self.upgrade_pages()
                elif UP_RESET_RECT.collidepoint(x, y):
                    if r.reset_upgrades():           # 確認なし。払った分だけ返金(初期25は足し直さない)
                        self.flash["up_reset"] = 0.25
                        r.refresh_fresh_run(); self.prepare_battle()
                else:
                    handled = False
                    for rect, u in zip(UP_ROW_RECTS, self.upgrade_page_items()):
                        if rect.collidepoint(x, y) and r.buy_upgrade(u["id"]):
                            self.flash["up_" + u["id"]] = 0.25
                            r.refresh_fresh_run(); self.prepare_battle(); handled = True
                            break
                    if not handled and self.upgrade_page == 0:        # 職業は1ページ目だけ
                        for rect, jid in zip(JOB_RECTS, data.JOB_ORDER):
                            if not rect.collidepoint(x, y):
                                continue
                            if jid not in r.jobs_unlocked and data.JOBS[jid]["cost"] > 0:
                                if r.buy_job(jid):
                                    self.flash["job_" + jid] = 0.25
                                    r.refresh_fresh_run(); self.prepare_battle()
                            elif r.select_job(jid):
                                self.flash["job_" + jid] = 0.25
                                r.refresh_fresh_run(); self.prepare_battle()
                            break
                return
            if UPGRADE_RECT.collidepoint(x, y):
                self.upgrade_screen = True
            elif START_RECT.collidepoint(x, y):
                self.start_game()
            return
        if r.phase == "boon":                        # 開始ボーナスの発表 → タップでつぎへ
            if r.weapon_pick_pending:                # ぶき: 2本からえらぶ(技えらびと同じカード)
                for i, rect in enumerate(PICK_RECTS[:len(r.cycle["options"])]):
                    if rect.collidepoint(x, y):
                        r.choose_weapon(i); self.after_reward_step()
                        return
                return
            r.reveal_done()
            self.after_reward_step()
            return
        if r.phase == "rest":
            if self.rest_upgrade_view:
                if REST_BACK_RECT.collidepoint(x, y):
                    self.rest_upgrade_view = False
                    return
                for rect, (who, sk) in zip(REST_UP_CARDS, r.rest_upgradable()):
                    if rect.collidepoint(x, y) and r.choose_rest_upgrade(who.uid, sk):
                        self.after_reward_step()
                        return
                return
            for i, rect in enumerate(REST_RECTS):
                if not rect.collidepoint(x, y):
                    continue
                if i == 0 and r.choose_rest_fight():
                    self.after_reward_step()
                elif i == 1 and r.choose_rest_heal():
                    self.after_reward_step()
                elif i == 2:
                    self.rest_upgrade_view = True
                return
            return
        if r.phase == "gameover":
            if CONT_RECT.collidepoint(x, y):
                self.continue_stage()
            elif TITLE_RECT.collidepoint(x, y):
                self.return_to_title()
            return
        if r.phase == "victory":
            self.return_to_title(); return
        if r.phase == "milestone":
            r.dismiss_milestone(); self.after_reward_step(); return
        if r.phase == "skill":
            pend = r.pending_skill
            if r.pending_replace:                    # スロットが満杯: どれを忘れるか / 覚えない / もどる
                if REPLACE_NO_RECT.collidepoint(x, y):
                    r.replace_skill(None); self.after_reward_step()
                elif REPLACE_BACK_RECT.collidepoint(x, y):
                    r.cancel_replace()
                elif pend:
                    for i, rect in enumerate(REPLACE_RECTS[:len(pend[0].skills)]):
                        if rect.collidepoint(x, y):
                            r.replace_skill(i); self.after_reward_step()
                            break
                return
            if self.skill_up_open():                 # スキル強化: 持ち技を1つえらぶ(+1段階)。新しい技の候補があれば もどれる
                for rect, sk in zip(SKILL_UP_CARDS, r.pending_upgrades):
                    if rect.collidepoint(x, y):
                        r.choose_upgrade(sk)
                        self.skill_upgrade_view = False
                        self.after_reward_step()
                        return
                if pend and pend[1] and SKILL_UP_BACK_RECT.collidepoint(x, y):
                    self.skill_upgrade_view = False
                return
            if pend and r.pending_upgrades and SKILL_UP_RECT.collidepoint(x, y):
                self.skill_upgrade_view = True
                return
            for rect, sk in zip(PICK_RECTS, pend[1] if pend else []):
                if rect.collidepoint(x, y):
                    r.choose_skill(sk)
                    if not r.pending_replace:         # 満杯なら入れ替え選択の画面へ(まだ次へ進まない)
                        self.after_reward_step()
                    return
            return
        if r.phase == "drop":
            if self.choose_member:                   # 勇者(左) / 魔法使い(右)。装備できない方は押せない
                if BACK_MEMBER_RECT.collidepoint(x, y):
                    self.choose_member = False
                    return
                for uid, rect in self.member_rects().items():
                    if rect.collidepoint(x, y) and data.can_equip(uid, r.drop):
                        r.resolve_drop(True, uid); self.after_reward_step()
                        return
                return
            if EQUIP_RECT.collidepoint(x, y) and r.eligible():
                self.flash["btn_equip"] = 0.15
                self.choose_member = True
                self.lock = 0.25
            elif KEEP_RECT.collidepoint(x, y):
                self.flash["btn_keep"] = 0.15
                r.resolve_drop(equip=False); self.after_reward_step()
            return
        if self.skill_menu:                          # わざえらび(2つ以上のとき)
            cur = r.battle.current
            if BACK_RECT.collidepoint(x, y) or cur is None:
                self.skill_menu = False
                return
            for rect, sk in zip(SKILL_RECTS, r.battle.specials(cur)):      # 空きスロットは押せない
                if rect.collidepoint(x, y):
                    self.skill_menu = False
                    self.flash["btn_" + SPECIAL] = 0.15
                    self.on_events(r.battle.command(SPECIAL, skill=sk))
                    return
            if r.phase == "battle" and r.battle.can_select():             # メニューを開いたまま敵をタップして狙いを変えられる
                for a in r.battle.alive(r.battle.enemies):
                    if self.enemy_rect(a).inflate(8, 8).collidepoint(x, y):
                        r.battle.select(a)
                        return
            return                                                       # オーバーレイのほかの場所は無視(こうげきボタンなどは押させない)
        for cmd, rect in BTN_RECT.items():
            if rect.collidepoint(x, y):
                self.press(cmd)
                return
        if r.phase == "battle" and r.battle.can_select():   # 敵をタップ → 狙いをえらぶ(白い枠)
            for a in r.battle.alive(r.battle.enemies):
                if self.enemy_rect(a).inflate(8, 8).collidepoint(x, y):
                    r.battle.select(a)
                    return

    def skill_up_open(self) -> bool:
        """技えらびで「スキル強化」画面を出すか。ボタンで開いたとき、または新しい技の候補がもう無いとき。"""
        r = self.run
        pend = r.pending_skill
        return bool(r.phase == "skill" and pend and not r.pending_replace and r.pending_upgrades
                    and (self.skill_upgrade_view or not pend[1]))

    def press(self, cmd):
        r = self.run
        if r.phase == "battle" and r.battle.current:
            if cmd == SPECIAL:
                self.skill_menu = True               # 第4弾: いつも3スロットのメニューを開く(空きは「未習得」)
                return
            self.flash["btn_" + cmd] = 0.15
            print("[SE] button")
            self.on_events(r.battle.command(cmd))

    # ---------- 更新 ----------
    def update(self, dt):
        self.t += dt
        r = self.run
        self.lock = max(0.0, self.lock - dt)
        self.start_t = max(0.0, self.start_t - dt)
        self.coin_notice = max(0.0, self.coin_notice - dt)
        if self.hold > 0:
            self.hold -= dt                          # 行動の余韻(全員停止)
        elif self.scene == "battle" and r.phase == "battle" and r.battle.result is None:
            self.on_events(r.battle.update(dt))
            if r.battle.current and r.battle.result is None and not self.msg.endswith("のばん!") \
                    and not any(p[3] > 0.3 for p in self.popups):
                self.msg = f"{r.battle.current.name}のばん!"
        for p in self.popups:
            p[2] -= 30 * dt; p[3] -= dt
        self.popups = [p for p in self.popups if p[3] > 0]
        self.shake = {k: v - dt for k, v in self.shake.items() if v - dt > 0}
        self.flash = {k: v - dt for k, v in self.flash.items() if v - dt > 0}
        if self.banner_t > 0:
            self.banner_t -= dt
            if self.banner_t <= 0:
                self.banner = ""
        self.debug_t += dt
        if WEB and self.debug_t > 0.25:              # 動作確認用の状態ダンプ(sessionStorage。ゲームには無関係)
            self.debug_t = 0
            try:
                import platform as pf
                b = r.battle
                pf.window.sessionStorage.setItem("rpg_debug", json.dumps({
                    "scene": self.scene, "phase": r.phase, "stage": r.stage, "taps": self.taps, "finger": self.seen_finger, "ignored": self.ignored,
                    "guarding": [a.uid for a in b.actors if a.guarding],
                    "current": b.current.uid if b.current else None, "result": b.result,
                    "gauge": {a.uid: round(a.pos, 3) for a in b.actors},
                    "hp": {a.uid: a.hp for a in b.actors},
                    "exp": {a.uid: a.exp for a in b.party}, "lv": {a.uid: a.level for a in b.party},
                    "spd": {a.uid: a.spd for a in b.actors},
                    "intent": {a.uid: [t.uid for t in a.intent] for a in b.enemies},
                    "slowed": [a.uid for a in b.actors if a.slowed], "drop": r.drop, "drops": len(r.drops),
                    "skills": {p.uid: p.skills for p in b.party}, "grades": {p.uid: dict(p.skill_grades) for p in b.party},
                    "upgrade_view": self.skill_up_open(), "pending_upgrades": list(r.pending_upgrades), "buffs": {a.uid: a.buffs for a in b.actors},
                    "pending": [r.pending_skill[0].uid, r.pending_skill[1]] if r.pending_skill else None, "replace": r.pending_replace,
                    "upgrade_screen": self.upgrade_screen, "upgrade_page": self.upgrade_page, "coins": r.coins, "upgrades": r.upgrades, "start_t": round(self.start_t, 2), "skill_menu": self.skill_menu, "choose_member": self.choose_member,
                    "job": r.job, "jobs": list(r.jobs_unlocked), "run_passives": list((r.cycle or {}).get("run_passives") or []),
                    "last_passive": r.last_passive, "rest_pending": (r.cycle or {}).get("rest_pending"),
                    "bonus_stage": (r.cycle or {}).get("bonus_stage"), "partner": r.party[1].uid if len(r.party) > 1 else None,
                    "stage_label": [STAGE_LABEL_RECT.x, STAGE_LABEL_RECT.y, STAGE_LABEL_RECT.w, STAGE_LABEL_RECT.h],
                    "equipment": {p.uid: p.equipment for p in b.party}, "lock": round(self.lock, 2),
                    "cycle": r.cycle, "elv": {a.uid: a.level for a in b.enemies},
                    "selected": b.selected_target.uid if b.selected_target else None}))
            except Exception:
                pass

    # ---------- 描画 ----------
    def actor_pos(self, a):
        b = self.run.battle
        side = b.enemies if not a.is_player else b.party
        i, n = side.index(a), len(side)
        x = W / 2 + (i - (n - 1) / 2) * (80 if not a.is_player else 90)
        return x, (176 if not a.is_player else 264)

    def member_rects(self) -> dict:
        """そうびする人をえらぶ枠。左=ゆうしゃ、右=相方(まほうつかい/モンクなど)。"""
        left, right = pygame.Rect(8, 236, 123, 234), pygame.Rect(139, 236, 123, 234)
        uids = [p.uid for p in self.run.party]
        if len(uids) >= 2:
            return {uids[0]: left, uids[1]: right}
        return {uids[0]: left} if uids else {"hero": left}

    def draw_stage_label(self):
        """戦闘画面右上: ステータスとメッセージのすぐ下にステージ番号(かぶらない位置)。"""
        c, r = self.canvas, self.run
        pygame.draw.rect(c, (0, 0, 0), STAGE_LABEL_RECT)
        pygame.draw.rect(c, (80, 80, 100), STAGE_LABEL_RECT, 1)
        self.text(f"ステージ {r.stage}/{data.MAX_STAGE}", (STAGE_LABEL_RECT.right - 2, STAGE_LABEL_RECT.y + 1),
                  self.small, (255, 230, 120), right=True)
        pas = list((r.cycle or {}).get("run_passives") or [])
        if pas:
            shorts = "  ".join(data.RUN_PASSIVES[k]["short"] for k in pas if k in data.RUN_PASSIVES)
            self.text(shorts, (STAGE_LABEL_RECT.right - 2, STAGE_LABEL_RECT.bottom + 1),
                      self.small, (180, 255, 200), right=True)

    def draw_milestone(self):
        """ステージ10/20クリアの強いパッシブ発表。"""
        c, r = self.canvas, self.run
        pid = r.last_passive
        d = data.RUN_PASSIVES.get(pid, {"name": "?", "desc": ""})
        pygame.draw.rect(c, (0, 0, 0), (14, 120, W - 28, 200))
        pygame.draw.rect(c, (255, 220, 80), (14, 120, W - 28, 200), 2)
        self.text("強いパッシブを てにいれた!", (W / 2, 140), self.font, (255, 220, 80), center=True)
        self.text(d["name"], (W / 2, 172), self.big, (255, 255, 255), center=True)
        # wrap desc
        desc = d.get("desc", "")
        y = 204
        line, wmax = "", 22
        for ch in desc:
            if len(line) >= wmax:
                self.text(line, (W / 2, y), self.small, (230, 235, 255), center=True); y += 16; line = ""
            line += ch
        if line:
            self.text(line, (W / 2, y), self.small, (230, 235, 255), center=True); y += 20
        have = [data.RUN_PASSIVES[k]["short"] for k in (r.cycle or {}).get("run_passives") or [] if k in data.RUN_PASSIVES]
        if have:
            self.text("もっている: " + "  ".join(have), (W / 2, y + 6), self.small, (180, 255, 200), center=True)
        self.text("タップで つぎへ", (W / 2, 300), self.small, (255, 230, 120), center=True)

    def enemy_rect(self, a):
        spr = self.sprites[a.uid]
        return spr.get_rect(center=self.actor_pos(a))

    def outline(self, spr, rect, col=(255, 255, 255)):
        """スプライトのふちに沿った白い枠(マスクの輪郭)。"""
        mask = pygame.mask.from_surface(spr)
        pts = mask.outline()
        if len(pts) > 2:
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                pygame.draw.lines(self.canvas, col, True, [(rect.x + px + dx, rect.y + py + dy) for px, py in pts], 1)

    def gauge_selected(self, a) -> bool:
        """ゲージの白枠を出す敵か(敵が2体以上のときだけ。えらんだ敵 = スプライトの白枠と同じ)。"""
        b = self.run.battle
        return (not a.is_player) and a.alive and b.can_select() and b.selected_target is a

    def gauge_frame_rect(self, a) -> pygame.Rect:
        gx = GAUGE_X0 + a.pos * (GAUGE_X1 - GAUGE_X0)
        return pygame.Rect(round(gx) - 7, GAUGE_Y + 5 - 4, 14, 14)

    def shake_dx(self, uid):
        """シェイクのX方向ずれ(px)。振幅は時間とともに減衰。画像は変えず描画位置だけ動かす。"""
        left = self.shake.get(uid, 0.0)
        if left <= 0:
            return 0
        import math
        return round(math.sin((SHAKE_TIME - left) * SHAKE_HZ * 2 * math.pi + 0.8) * SHAKE_AMP * left / SHAKE_TIME)

    def render_line(self, font, line, col):
        """1行ぶんの文字画像。同じ(フォント,文字,色)はキャッシュして毎フレームの render を避ける(見た目は同じ)。"""
        key = (id(font), line, tuple(col))
        img = self._text_cache.get(key)
        if img is None:
            if len(self._text_cache) >= TEXT_CACHE_MAX:
                self._text_cache.clear()
            img = self._text_cache[key] = font.render(line, False, col)       # antialias=False でドット感
        return img

    def text(self, s, pos, font=None, col=(255, 255, 255), center=False, right=False):
        font = font or self.font
        for k, line in enumerate(s.split("\n")):
            img = self.render_line(font, line, col)
            r = img.get_rect()
            y = pos[1] + k * (font.get_height() + 2)
            if center:
                r.center = (pos[0], y)
            elif right:
                r.topright = (pos[0], y)
            else:
                r.topleft = (pos[0], y)
            self.canvas.blit(img, r)

    def draw_title(self, screen):
        c = self.canvas
        c.fill((16, 16, 36))
        for k in range(0, 64):                          # 星(固定の見た目・乱数は使わない)
            sx, sy = (k * 97) % W, (k * 53) % 250
            if (k + int(self.t * 2)) % 7:
                pygame.draw.rect(c, (90, 96, 140), (sx, sy, 2, 2))
        pygame.draw.rect(c, C_FLOOR, (0, 250, W, 60))
        for gx in range(0, W, 18):
            pygame.draw.line(c, (50, 56, 88), (gx, 250), (gx, 310))
        for name, x in (("human", 70), ("mage", 135), ("blob", 205)):
            spr = self.sprites_title[name]
            c.blit(spr, spr.get_rect(midbottom=(x, 280 + (3 if int(self.t * 3) % 2 else 0) * (name == "blob"))))
        t1 = self.big.render(TITLE, False, (255, 220, 80))
        t1 = pygame.transform.scale(t1, (t1.get_width() * 2, t1.get_height() * 2))
        t2 = pygame.transform.scale(self.big.render(TITLE, False, (0, 0, 0)), t1.get_size())
        c.blit(t2, t2.get_rect(center=(W // 2 + 2, 112 + 2)))
        c.blit(t1, t1.get_rect(center=(W // 2, 112)))
        self.text("モーションゲージRPG", (W / 2, 160), self.font, (200, 210, 255), center=True)
        lit = int(self.t * 2) % 2 == 0
        col = (240, 80, 80) if lit else (200, 60, 60)
        pygame.draw.rect(c, (0, 0, 0), START_RECT.inflate(4, 4))
        pygame.draw.rect(c, col, START_RECT)
        pygame.draw.rect(c, tuple(min(255, v + 60) for v in col), (START_RECT.x, START_RECT.y, START_RECT.w, 4))
        self.text("START", START_RECT.center, self.big, center=True)
        if self.run.stage > 1:
            self.text(f"つづきから ステージ{self.run.stage}", (W / 2, 384), self.small, (255, 230, 120), center=True)
        self.text("タップ / クリックではじまる", (W / 2, 402), self.small, (150, 160, 200), center=True)
        self.draw_coin(W // 2 - 50, 422)
        self.text(f"コイン × {self.run.coins}", (W / 2 + 6, 422), self.font, (255, 230, 120), center=True)
        self.draw_button(UPGRADE_RECT, "アップグレード", (70, 110, 230))       # 一番下
        if self.upgrade_screen:
            self.draw_upgrades()
        pygame.transform.scale(c, screen.get_size(), screen)

    def draw_upgrades(self):
        """アップグレード画面(タイトルの下から)。データの UPGRADES を並べるだけ=項目は data に足せば増える。"""
        c, r = self.canvas, self.run
        c.fill((16, 16, 36))
        self.text("アップグレード", (W / 2, 8), self.big, (255, 220, 80), center=True)
        self.draw_coin(W // 2 - 50, 30)
        self.text(f"コイン × {r.coins}", (W / 2 + 6, 30), self.font, (255, 230, 120), center=True)
        refund = save.spent_total(save.spent_or_default(r.spent, r.upgrades)) + sum(int(v) for v in r.job_spent.values())
        can_reset = refund > 0 or any(r.upgrades.values()) or bool(r.jobs_unlocked)
        rr = UP_RESET_RECT
        base = (180, 70, 70) if can_reset else (60, 64, 90)
        col = tuple((v + 2 * 255) // 3 for v in base) if "up_reset" in self.flash else base
        pygame.draw.rect(c, (0, 0, 0), rr.inflate(4, 4))
        pygame.draw.rect(c, col, rr)
        pygame.draw.rect(c, tuple(min(255, v + 60) for v in col), (rr.x, rr.y, rr.w, 4))
        self.text("リセット", (rr.x + 8, rr.y + 4), self.small, (255, 255, 255) if can_reset else (170, 170, 190))
        self.text(f"つかったコインを かえす  ×{refund}" if can_reset else "かえすコインなし",
                  (rr.x + 70, rr.y + 6), self.small, (255, 230, 200) if can_reset else (150, 150, 170))
        for rect, u in zip(UP_ROW_RECTS, self.upgrade_page_items()):
            lv, mx = r.upgrade_level(u["id"]), data.upgrade_max_level(u)
            cost = r.upgrade_cost(u["id"])
            done = cost is None
            can = (not done) and r.coins >= cost
            base = (50, 110, 70) if done else (70, 110, 230) if can else (60, 64, 90)
            col = tuple((v + 2 * 255) // 3 for v in base) if "up_" + u["id"] in self.flash else base
            pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
            pygame.draw.rect(c, col, rect)
            pygame.draw.rect(c, tuple(min(255, v + 60) for v in col), (rect.x, rect.y, rect.w, 4))
            if u["kind"] == "tier":
                nxt = u["values"][min(lv, mx - 1)]
                self.text(f"Lv {lv}/{mx}", (rect.right - 50, rect.y + 6), self.small, (255, 255, 160))
                desc = u["desc"].format(v=u["values"][-1]) + " (さいだい)" if done else u["desc"].format(v=nxt)
            else:
                self.text("かいほうずみ" if done else "みかいほう", (rect.right - 84, rect.y + 6), self.small, (255, 255, 160))
                desc = u["desc"]
            self.text(u["name"], (rect.x + 8, rect.y + 2), self.small, (255, 255, 255) if (can or done) else (170, 170, 190))
            self.text(desc, (rect.x + 8, rect.y + 16), self.small, (230, 235, 255))
            if done:
                self.text("さいだい!" if u["kind"] == "tier" else "もっている!", (rect.x + 8, rect.y + 26), self.small, (190, 255, 190))
            else:
                self.draw_coin(rect.x + 14, rect.y + 30, 3)
                self.text(f"× {cost}", (rect.x + 24, rect.y + 24), self.small, (255, 230, 120) if can else (200, 160, 160))
        if self.upgrade_page == 0:
            self.draw_upgrade_jobs()
        else:
            self.draw_upgrade_notes()
        if r.stage > 1:
            self.text("※ いまの つづきのランには はんえいされません", (W / 2, 400), self.small, (255, 200, 120), center=True)
        self.draw_button(UP_BACK_RECT, "もどる", (90, 90, 110))
        self.draw_button(UP_PAGE_RECT, f"つぎへ {self.upgrade_page + 1}/{self.upgrade_pages()}", (90, 90, 140))

    def upgrade_pages(self) -> int:
        return max(1, -(-len(data.UPGRADES) // UP_PER_PAGE))

    def upgrade_page_items(self) -> list:
        return data.UPGRADES[self.upgrade_page * UP_PER_PAGE:(self.upgrade_page + 1) * UP_PER_PAGE]

    def draw_upgrade_notes(self):
        """2ページ目の下: 新しいアップグレードの説明(シールドのしくみ)。"""
        lines = ["ステータスアップは ぜんいんの", "きほんの数字に たされます(SPDは", "てきのSPDじょうげんにも はんえい)",
                 "", "シールド(てきも みかたも):", "つぎに うける こうげき1かい", "ダメージが はんぶんになる(1まいきえる)",
                 "れんぞく・ぜんたいは 1にんに1まい"]
        for i, s in enumerate(lines):
            self.text(s, (W / 2, JOB_HEAD_Y + 4 + i * 14), self.small, (200, 210, 240), center=True)

    def draw_upgrade_jobs(self):
        c, r = self.canvas, self.run
        self.text("しょくぎょう（あいて）", (W / 2, JOB_HEAD_Y), self.small, (255, 220, 80), center=True)
        for rect, jid in zip(JOB_RECTS, data.JOB_ORDER):
            spec = data.JOBS[jid]
            unlocked = spec["cost"] <= 0 or jid in r.jobs_unlocked
            selected = (r.job == jid)
            waiting = unlocked and not spec["ready"]
            can_buy = (not unlocked) and r.coins >= spec["cost"]
            if selected:
                base = (50, 110, 70)
            elif waiting:
                base = (90, 80, 50)
            elif unlocked:
                base = (70, 110, 230)
            elif can_buy:
                base = (80, 90, 160)
            else:
                base = (60, 64, 90)
            col = tuple((v + 2 * 255) // 3 for v in base) if "job_" + jid in self.flash else base
            pygame.draw.rect(c, (0, 0, 0), rect.inflate(2, 2))
            pygame.draw.rect(c, col, rect)
            label = spec["name"]
            if selected:
                sub = "せんたくちゅう"
            elif waiting:
                sub = "準備中"
            elif unlocked:
                sub = "せんたく"
            else:
                sub = f"×{spec['cost']}"
            tc = (255, 255, 255) if (selected or unlocked or can_buy) else (170, 170, 190)
            self.text(label, (rect.x + 4, rect.y + 1), self.small, tc)
            self.text(sub, (rect.right - 4, rect.y + 12), self.small,
                      (190, 255, 190) if selected else (255, 230, 140) if waiting else (230, 235, 255), right=True)

    def draw_coin(self, x, y, r=5):
        """コインの仮アイコン(黄色い丸)。"""
        pygame.draw.circle(self.canvas, (16, 16, 24), (x, y), r + 1)
        pygame.draw.circle(self.canvas, (240, 200, 60), (x, y), r)
        pygame.draw.circle(self.canvas, (255, 240, 150), (x - 1, y - 1), max(1, r - 3))

    def draw_bubble(self, rect, targets):
        """敵の頭の上(入らなければ横)に吹き出し。中身は狙っている味方の小アイコン(複数でも横に並ぶ)。"""
        icons = [self.icons_back[t.uid] for t in targets if t.uid in self.icons_back]
        if not icons:
            return
        c = self.canvas
        bw, bh = 4 + 18 * len(icons), 20
        above = rect.top - bh - 6 >= PANEL_H + 24
        if above:
            bx, by = rect.centerx - bw // 2, rect.top - bh - 5
            tail = [(rect.centerx - 3, by + bh - 1), (rect.centerx + 3, by + bh - 1), (rect.centerx, by + bh + 4)]
        else:                                     # 大きいボスはメッセージ欄にかかるので右横に出す
            bx, by = min(rect.right + 5, W - bw - 2), rect.top + 6
            tail = [(bx + 1, by + 6), (bx + 1, by + 14), (bx - 5, by + 10)]
        pygame.draw.rect(c, (16, 16, 24), (bx - 1, by - 1, bw + 2, bh + 2))
        pygame.draw.rect(c, (250, 250, 250), (bx, by, bw, bh))
        pygame.draw.polygon(c, (250, 250, 250), tail)
        for k, ic in enumerate(icons):
            c.blit(ic, (bx + 3 + k * 18, by + 2))

    def draw_button(self, rect, label, base, enabled=True, key=""):
        c = self.canvas
        col = base if enabled else tuple(v // 3 for v in base)
        if key and key in self.flash:
            col = tuple((v + 2 * 255) // 3 for v in base)
        pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
        pygame.draw.rect(c, col, rect)
        pygame.draw.rect(c, tuple(min(255, v + 60) for v in col), (rect.x, rect.y, rect.w, 4))
        lines = label.count("\n") + 1
        self.text(label, (rect.centerx, rect.centery - 9 * (lines - 1)), self.font,
                  (255, 255, 255) if enabled else (150, 150, 150), center=True)

    def draw_compare(self):
        """入手した装備の比較画面: 左=いまの装備 / 右=入手。高い=緑・低い=赤・同じ=色なし。
        「そうびする」→ 勇者(左)/魔法使い(右)をえらぶ(装備できない方は暗く押せない)。"""
        c, r = self.canvas, self.run
        item = r.drop
        slot = data.EQUIPMENT[item["id"]]["slot"]
        who = r.drop_candidate()
        pygame.draw.rect(c, (20, 20, 34), (0, PANEL_H, W, H - PANEL_H))
        pygame.draw.rect(c, (0, 0, 0), (0, PANEL_H, W, 22))
        rest = f" のこり{len(r.drops)}" if len(r.drops) > 1 else ""
        self.text(f"そうびをてにいれた!({data.SLOT_NAMES[slot]}){rest}", (W / 2, PANEL_H + 11), self.small, center=True)
        if self.choose_member:
            self.text("だれが そうびする?", (10, 116), self.font, (255, 255, 160))
            self.draw_button(BACK_MEMBER_RECT, "もどる", (90, 90, 110))
            pygame.draw.rect(c, (52, 52, 60), (8, 146, 254, 80))
            self.draw_slot(slot, item, 16, 154)
            self.draw_item_label(item, (36, 154), self.small, (255, 220, 80), prefix="入手 ")
            acc = slot == "accessory"
            summary = data.item_desc(item) if acc else "  ".join(f"{data.STAT_LABEL[k]}{v}" for k, v in data.item_stats(item).items())
            for k, line in enumerate(wrap(summary, 19) if acc else [summary]):
                self.text(line, (16, 176 + k * 16), self.small if acc else self.font)
            for uid, rect in self.member_rects().items():
                m = r.member(uid)
                ok = data.can_equip(uid, item)
                cur = m.equipment.get(slot)
                pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
                pygame.draw.rect(c, (52, 52, 60) if ok else (28, 28, 34), rect)
                pygame.draw.rect(c, (16, 16, 24), (rect.x, rect.y, rect.w, 24))
                self.text(m.name, (rect.centerx + 9, rect.y + 12), self.font, (255, 220, 80) if ok else (110, 100, 70), center=True)
                if uid in self.icons:
                    c.blit(self.icons[uid], (rect.x + 6, rect.y + 4))
                if not ok:
                    self.text("そうびできない", (rect.centerx, rect.y + 90), self.small, (150, 150, 160), center=True)
                    continue
                self.draw_item_label(cur, (rect.x + 6, rect.y + 32), self.small, (190, 190, 200), prefix="いま: ")
                self.text("入手にすると", (rect.x + 6, rect.y + 54), self.small, (190, 190, 200))
                if acc:                                     # アクセ: 効果の文(同じなら「おなじこうか」)
                    same = cur is not None and cur["id"] == item["id"]
                    lines = ["おなじこうか"] if same else wrap(data.item_desc(item), 9)
                    for k, line in enumerate(lines):
                        self.text(line, (rect.x + 8, rect.y + 76 + k * 16), self.small, (230, 235, 255))
                    if cur:
                        self.text("いまのこうか:", (rect.x + 6, rect.y + 150), self.small, (150, 150, 165))
                        for k, line in enumerate(wrap(data.item_desc(cur), 9)[:3]):
                            self.text(line, (rect.x + 8, rect.y + 166 + k * 14), self.small, (150, 150, 165))
                for k, (lab, v, col) in enumerate([] if acc else self.stat_lines(item, cur)):
                    yy = rect.y + 76 + k * 26
                    self.text(lab, (rect.x + 10, yy + 2), self.small, (190, 190, 200))
                    self.text(str(v), (rect.right - 22, yy + 9), self.big, col, center=True)
                pygame.draw.rect(c, (90, 230, 110), rect.inflate(2, 2), 2)
                self.text("タップでそうび", (rect.centerx, rect.bottom - 14), self.small, (90, 230, 110), center=True)
            return
        if who is None:
            self.text("だれも そうびできない…", (W / 2, PANEL_H + 36), self.font, (255, 150, 150), center=True)
            cur = None
        else:
            names = "・".join(p.name for p in r.eligible())
            self.text(f"{names} が そうびできる", (W / 2, PANEL_H + 36), self.small, (255, 255, 160), center=True)
            cur = who.equipment.get(slot)
        left_label = f"{who.name}" if who else "いまのそうび"
        self.draw_item_box((8, 130, 123, 200), left_label, cur, note="—" if who is None else "")
        self.draw_item_box((139, 130, 123, 200), "入手", item, cur if who else None)
        self.text("→", (W / 2, 230), self.font, (190, 190, 200), center=True)
        self.draw_button(EQUIP_RECT, "そうびする", (60, 170, 90), bool(r.eligible()), "btn_equip")
        self.draw_button(KEEP_RECT, "そのまま\n(すてる)", (150, 110, 70), True, "btn_keep")

    def wrap_px(self, s, font, maxw):
        """1行の幅(ピクセル)に収まるように、文字ごとに折り返した行のリスト。"""
        lines, line = [], ""
        for ch in s:
            if line and font.size(line + ch)[0] > maxw:
                cut = max(line.rfind("+"), line.rfind("。") + 1)          # できれば「+」の前か「。」のあとで折り返す
                if cut > 0:
                    lines.append(line[:cut]); line = line[cut:]
                else:
                    lines.append(line); line = ""
            line += ch
        return lines + ([line] if line else [])

    def draw_skill_pick(self):
        """Lv5(以降5ごと): 特殊技を3つから1つえらぶ。持ち技を強化する「スキル強化」もえらべる。"""
        c, r = self.canvas, self.run
        pend = r.pending_skill
        pygame.draw.rect(c, (20, 20, 34), (0, PANEL_H, W, H - PANEL_H))
        pygame.draw.rect(c, (0, 0, 0), (0, PANEL_H, W, 22))
        if not pend:
            return
        who, choices = pend
        self.text(f"{who.name} Lv{who.level}", (W / 2 + 9, PANEL_H + 11), self.font, (255, 255, 160), center=True)
        if who.uid in self.icons:
            c.blit(self.icons[who.uid], (W / 2 - 52, PANEL_H + 3))
        if r.pending_replace:
            return self.draw_skill_replace(who)
        if self.skill_up_open():
            return self.draw_skill_upgrade(who, bool(choices))
        if r.cycle.get("kind") == "skill" and who.skill_picks == 0 and who.level < data.SKILL_UNLOCK_LEVEL:
            self.text("かいしボーナス!", (W / 2, PANEL_H + 60), self.small, (255, 220, 80), center=True)
        self.text("とくしゅわざを 1つ おぼえよう!", (W / 2, PANEL_H + 32), self.font, center=True)
        full = len(who.skills) >= data.MAX_SKILLS
        self.text(f"もちわざ {len(who.skills)}/{data.MAX_SKILLS}" + ("  いっぱい: えらぶと入れかえ" if full else ""),
                  (W / 2, PANEL_H + 52), self.small, (255, 220, 80) if full else (170, 170, 190), center=True)
        for rect, sk in zip(PICK_RECTS, choices):
            d = data.SKILLS[sk]
            pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
            pygame.draw.rect(c, (70, 110, 230), rect)
            pygame.draw.rect(c, (130, 170, 255), (rect.x, rect.y, rect.w, 4))
            self.text(d["name"], (rect.x + 10, rect.y + 12), self.font)
            self.text(f"MP{d['mp']}", (rect.right - 40, rect.y + 14), self.small, (200, 220, 255))
            self.text("\n".join(self.wrap_px(data.skill_desc(sk, 0), self.small, rect.w - 20)[:3]),
                      (rect.x + 10, rect.y + 40), self.small, (230, 235, 255))
        if r.pending_upgrades:                       # 持ち技の強化(コインの「アップグレード」とは別)
            self.draw_button(SKILL_UP_RECT, f"{data.GRADE_SKILL_NAME}(もちわざ+1)", (200, 130, 40))

    def draw_skill_upgrade(self, who, can_back):
        """スキル強化: 強化できる持ち技のカード。強化後の変化を「前→後」で出す。"""
        c, r = self.canvas, self.run
        self.text("どのわざを つよくする?", (W / 2, PANEL_H + 32), self.font, center=True)
        self.text("えらんだ技が +1 つよくなる(さいだい +3)", (W / 2, PANEL_H + 52), self.small, (255, 220, 80), center=True)
        for rect, sk in zip(SKILL_UP_CARDS, r.pending_upgrades):
            g = who.skill_grades.get(sk, 0)
            d = data.SKILLS[sk]
            pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
            pygame.draw.rect(c, (190, 120, 40), rect)
            pygame.draw.rect(c, (250, 190, 100), (rect.x, rect.y, rect.w, 4))
            self.text(d["name"] + (f" {data.grade_mark(g)}" if g else ""), (rect.x + 10, rect.y + 10), self.font)
            self.text(f"+{g} → +{g + 1}", (rect.right - 10, rect.y + 12), self.small, (255, 255, 170), right=True)
            self.text("\n".join(data.skill_grade_diff(sk, g)[:3]), (rect.x + 10, rect.y + 36), self.small, (255, 245, 225))
        if can_back:
            self.draw_button(SKILL_UP_BACK_RECT, "もどる", (90, 90, 110))

    def draw_skill_replace(self, who):
        """スロットが満杯: あたらしい技を覚えるために、どの技を忘れるかをえらぶ(覚えない/もどる)。"""
        c, r = self.canvas, self.run
        new = data.SKILLS[r.pending_replace]
        self.text("どのわざを わすれる?", (W / 2, PANEL_H + 31), self.font, center=True)
        self.text(f"あたらしい: {new['name']}  MP{new['mp']}", (W / 2, PANEL_H + 51), self.small, (255, 255, 160), center=True)
        self.text(data.skill_desc(r.pending_replace, 0), (W / 2, PANEL_H + 66), self.small, (210, 215, 235), center=True)
        for rect, sk in zip(REPLACE_RECTS, who.skills):
            d = data.SKILLS[sk]
            g = who.skill_grades.get(sk, 0)
            pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
            pygame.draw.rect(c, (150, 70, 70), rect)
            pygame.draw.rect(c, (210, 130, 130), (rect.x, rect.y, rect.w, 4))
            self.text(d["name"], (rect.x + 10, rect.y + 12), self.font)
            self.text("わすれる", (rect.right - 56, rect.y + 14), self.small, (255, 210, 210))
            if g:
                self.text(f"強化{data.grade_mark(g)}", (rect.right - 10, rect.y + 28), self.small, (255, 230, 90), right=True)
            self.text(f"MP{d['mp']}  " + data.skill_desc(sk, g), (rect.x + 10, rect.y + 44), self.small, (255, 235, 235))
        self.draw_button(REPLACE_NO_RECT, "おぼえない", (90, 90, 110))
        self.draw_button(REPLACE_BACK_RECT, "もどる", (70, 110, 230))

    def draw_boon(self):
        """第4弾: サイクル開始ボーナスの発表(自動でえらばれたカテゴリと中身)。タップでつぎへ。"""
        c, r = self.canvas, self.run
        cy = r.cycle
        kind, g = cy.get("kind"), cy.get("grant") or {}
        pygame.draw.rect(c, (20, 20, 34), (0, PANEL_H, W, H - PANEL_H))
        pygame.draw.rect(c, (0, 0, 0), (0, PANEL_H, W, 22))
        self.text("かいしボーナス!", (W / 2, PANEL_H + 11), self.font, (255, 220, 80), center=True)
        self.text(f"カテゴリ: {data.BOON_KIND_NAMES.get(kind, '-')}", (W / 2, PANEL_H + 40), self.big, center=True)
        y = PANEL_H + 66
        if r.weapon_pick_pending:                    # ぶき: プレイヤーがえらぶ(技えらびと同じカード+キャラアイコン)
            self.text("つかうぶきを 1つ えらぼう!", (W / 2, PANEL_H + 40), self.font, center=True)
            pygame.draw.rect(c, (20, 20, 34), (0, PANEL_H + 26, W, 30))
            self.text("カテゴリ: ぶき ― 1つ えらぼう!", (W / 2, PANEL_H + 40), self.font, center=True)
            for rect, o in zip(PICK_RECTS, cy.get("options", [])):
                owner = data.EQUIPMENT[o["id"]]["users"][0]
                pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
                pygame.draw.rect(c, (70, 110, 230), rect)
                pygame.draw.rect(c, (130, 170, 255), (rect.x, rect.y, rect.w, 4))
                big = pygame.transform.scale(self.icons[owner], (32, 32))
                c.blit(big, (rect.x + 8, rect.y + 10))
                self.draw_slot("weapon", o, rect.x + 48, rect.y + 12)
                self.draw_item_label(o, (rect.x + 66, rect.y + 10), self.font)
                self.text(f"{r.member(owner).name}よう", (rect.x + 66, rect.y + 32), self.small, (200, 220, 255))
                self.text("  ".join(f"{data.STAT_LABEL[k]}+{v}" for k, v in data.item_stats(o).items()),
                          (rect.x + 48, rect.y + 52), self.small, (230, 235, 255))
            return
        if kind in ("weapon", "armor"):
            granted = g.get("item")
            for o in cy.get("options", []):
                hit = granted is not None and o == granted
                rect = pygame.Rect(10, y, 250, 56)
                pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
                pygame.draw.rect(c, (40, 80, 50) if hit else (40, 40, 50), rect)
                if hit:
                    pygame.draw.rect(c, (90, 230, 110), rect, 2)
                slot = data.EQUIPMENT[o["id"]]["slot"]
                self.draw_slot(slot, o, rect.x + 8, rect.y + 8)
                self.draw_item_label(o, (rect.x + 28, rect.y + 6), self.small, (255, 255, 255) if hit else (170, 170, 180))
                line = data.item_desc(o) if slot == "accessory" else "  ".join(
                    f"{data.STAT_LABEL[k]}+{v}" for k, v in data.item_stats(o).items())
                self.text(wrap(line, 19)[0], (rect.x + 8, rect.y + 28), self.small, (230, 235, 255) if hit else (140, 140, 150))
                if hit:
                    self.text("GET!", (rect.right - 30, rect.y + 6), self.small, (90, 230, 110))
                y += 64
            if granted:
                m = r.member(g["member"])
                msg = f"{m.name}が そうびした!"
                tw = self.font.size(msg)[0]
                c.blit(self.icons[m.uid], (W // 2 - (tw + 18) // 2, y + 4))
                self.text(msg, (W // 2 - (tw + 18) // 2 + 18, y + 6), self.font, (90, 230, 110))
        elif kind == "skill":
            m = r.member(g["member"])
            big = pygame.transform.scale(self.icons[m.uid], (48, 48))
            c.blit(big, big.get_rect(center=(W // 2, y + 34)))
            self.text(f"{m.name}が とくしゅわざを", (W / 2, y + 76), self.font, center=True)
            self.text("いますぐ 1つ おぼえる!", (W / 2, y + 98), self.font, center=True)
            self.text("(3つから えらぶ・最大3つにふくむ)", (W / 2, y + 122), self.small, (170, 170, 190), center=True)
        elif kind == "passive":
            for pid in cy.get("options", []):
                d = data.PASSIVES[pid]
                hit = pid == g.get("id")
                rect = pygame.Rect(10, y, 250, 50)
                pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
                pygame.draw.rect(c, (40, 80, 50) if hit else (40, 40, 50), rect)
                if hit:
                    pygame.draw.rect(c, (90, 230, 110), rect, 2)
                    self.text("GET!", (rect.right - 30, rect.y + 6), self.small, (90, 230, 110))
                self.text(d["name"], (rect.x + 8, rect.y + 6), self.small, (255, 255, 255) if hit else (170, 170, 180))
                self.text(d["desc"], (rect.x + 8, rect.y + 26), self.small, (230, 235, 255) if hit else (140, 140, 150))
                y += 58
            self.text("パーティ全体に こうか(このサイクル中)", (W / 2, y + 8), self.small, (90, 230, 110), center=True)
        self.draw_button(REVEAL_RECT, "タップでつぎへ", (220, 60, 60))

    def draw_skill_menu(self):
        """とくしゅを押したとき: 3スロット(左から習得順)。空きは「未習得」で押せない。MPが足りない技は暗い。"""
        c, r = self.canvas, self.run
        cur = r.battle.current
        if cur is None:
            return
        pygame.draw.rect(c, (16, 16, 24), (0, 306, W, H - 306))
        self.text("どのわざ?", (8, 316), self.font, (255, 220, 80))
        self.draw_button(BACK_RECT, "もどる", (90, 90, 110))
        sp = r.battle.specials(cur)
        for i, rect in enumerate(SKILL_RECTS):
            if i >= len(sp):                         # 空きスロット
                pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
                pygame.draw.rect(c, (30, 30, 44), rect)
                pygame.draw.rect(c, (60, 60, 84), (rect.x, rect.y, rect.w, 4))
                self.text("― 未習得 ―", rect.center, self.small, (110, 110, 140), center=True)
                continue
            sk = sp[i]
            d = data.SKILLS[sk]
            g = cur.grade_of(sk)
            name = d["name"]
            if len(name) > 5:
                name = name[:5] + "\n" + name[5:]
            ok = r.battle.can_special(cur, sk)
            self.draw_button(rect, "", (70, 110, 230), ok)
            col = (255, 255, 255) if ok else (150, 150, 150)
            nl = name.count("\n") + 1
            lh = self.font.get_height() + 2
            y0 = rect.y + 30 if nl > 1 else rect.y + 34
            self.text(name, (rect.centerx, y0), self.font, col, center=True)
            y1 = y0 + (nl - 1) * lh + 22
            self.text(f"MP{cur.mp_cost(sk)}", (rect.centerx, y1), self.small, (200, 220, 255) if ok else (130, 140, 160), center=True)
            if g:                                    # 強化ずみの技: 右上に +段階
                self.text(data.grade_mark(g), (rect.right - 5, rect.y + 5), self.small, (255, 230, 90) if ok else (150, 140, 90), right=True)
            for k, line in enumerate(data.skill_brief(sk, g)[:2]):   # いまの段階の数値(威力・ゲージもどし・倍率など)
                self.text(line, (rect.centerx, y1 + 16 + k * 14), self.small, (235, 240, 255) if ok else (140, 140, 150), center=True)

    def draw_rest(self):
        """休憩所: たたかう/きゅうけい/アップグレードの3択。アップグレードは必殺技えらび。"""
        c, r = self.canvas, self.run
        pygame.draw.rect(c, (20, 20, 34), (0, PANEL_H, W, H - PANEL_H))
        pygame.draw.rect(c, (0, 0, 0), (0, PANEL_H, W, 22))
        self.text("きゅうけいしょ", (W / 2, PANEL_H + 11), self.font, (255, 220, 80), center=True)
        if self.rest_upgrade_view:
            self.text("どの ひっさつわざを つよくする?", (W / 2, PANEL_H + 36), self.font, center=True)
            opts = r.rest_upgradable()
            if not opts:
                self.text("つよくできる ひっさつわざが", (W / 2, 220), self.font, center=True)
                self.text("ありません", (W / 2, 244), self.font, center=True)
            for rect, (who, sk) in zip(REST_UP_CARDS, opts):
                g = who.skill_grades.get(sk, 0)
                d = data.SKILLS[sk]
                pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
                pygame.draw.rect(c, (190, 120, 40), rect)
                pygame.draw.rect(c, (250, 190, 100), (rect.x, rect.y, rect.w, 4))
                if who.uid in self.icons:
                    c.blit(self.icons[who.uid], (rect.x + 8, rect.y + 12))
                self.text(d["name"] + (f" {data.grade_mark(g)}" if g else ""),
                          (rect.x + 30, rect.y + 6), self.small)
                self.text(f"+{g} → +{g + 1}", (rect.right - 10, rect.y + 6), self.small,
                          (255, 255, 170), right=True)
                diff = data.skill_grade_diff(sk, g)
                if diff:
                    self.text(diff[0], (rect.x + 30, rect.y + 24), self.small, (255, 245, 225))
            self.draw_button(REST_BACK_RECT, "もどる", (90, 90, 110))
            return
        self.text(f"つぎは ステージ {r.rest_next_stage}", (W / 2, PANEL_H + 36), self.font, center=True)
        hp_line = "  ".join(f"{p.name} HP{p.hp}/{p.max_hp}" for p in r.party)
        self.text(hp_line, (W / 2, PANEL_H + 58), self.small, (200, 220, 255), center=True)
        choices = [
            ("たたかう", "モンスターと たたかう\nかてば けいけんちと ドロップ", (220, 60, 60)),
            ("きゅうけい", "HPを 60% かいふく\nたおれた あいかたは 30%で ふっき", (60, 170, 90)),
            ("アップグレード", "ひっさつわざを 1つ +1 つよくする", (200, 130, 40)),
        ]
        for rect, (label, desc, base) in zip(REST_RECTS, choices):
            pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
            pygame.draw.rect(c, base, rect)
            pygame.draw.rect(c, tuple(min(255, v + 60) for v in base), (rect.x, rect.y, rect.w, 4))
            self.text(label, (rect.centerx, rect.y + 20), self.font, center=True)
            self.text(desc, (rect.centerx, rect.y + 46), self.small, (245, 245, 255), center=True)

    def _draw_arrow(self, start, end, color=(255, 255, 255)):
        """相性図の矢印(線+矢じり)。"""
        import math
        pygame.draw.line(self.canvas, color, start, end, 2)
        ang = math.atan2(end[1] - start[1], end[0] - start[0])
        for da in (2.65, -2.65):
            tip = (end[0] + 6 * math.cos(ang + da), end[1] + 6 * math.sin(ang + da))
            pygame.draw.line(self.canvas, color, end, tip, 2)

    def draw_affinity(self):
        """戦闘画面右側: 属性相性図(表示のみ。ダメージには未接続)。
        水→火→土→風→水 のサイクルと 光⇔闇。矢印の先が弱い側。"""
        c = self.canvas
        panel = pygame.Surface(AFFINITY_RECT.size, pygame.SRCALPHA)
        panel.fill((10, 10, 20, 165))
        c.blit(panel, AFFINITY_RECT.topleft)
        pygame.draw.rect(c, (120, 120, 150), AFFINITY_RECT, 1)
        cx, cy = AFFINITY_RECT.centerx, AFFINITY_RECT.y + 34
        # サイクル順(攻撃側→弱い側): 水→火→土→風→水
        order = ["water", "fire", "earth", "wind"]
        assert all(element.ELEMENT_WEAK_TO[order[(i + 1) % 4]] == order[i] for i in range(4))
        pos = {order[0]: (cx, cy - 20), order[1]: (cx + 13, cy),
               order[2]: (cx, cy + 20), order[3]: (cx - 13, cy)}
        for i, el in enumerate(order):
            a, b = pos[el], pos[order[(i + 1) % 4]]
            # 円の縁から縁へ少し短く引く
            import math
            dx, dy = b[0] - a[0], b[1] - a[1]
            dist = math.hypot(dx, dy) or 1
            start = (a[0] + dx / dist * 10, a[1] + dy / dist * 10)
            end = (b[0] - dx / dist * 10, b[1] - dy / dist * 10)
            self._draw_arrow(start, end, (235, 235, 245))
        def node(el, center):
            col = data.ELEMENT_MARK_COLORS[el]
            pygame.draw.circle(c, col, center, 9)
            pygame.draw.circle(c, (0, 0, 0), center, 9, 1)
            self.text(data.ELEMENT_NAMES[el], center, self.small, (0, 0, 0), center=True)
        for el in order:
            node(el, pos[el])
        ly = AFFINITY_RECT.bottom - 13
        node("light", (cx - 11, ly))
        node("dark", (cx + 11, ly))
        self._draw_arrow((cx - 2, ly - 3), (cx + 2, ly - 3), (235, 235, 245))
        self._draw_arrow((cx + 2, ly + 3), (cx - 2, ly + 3), (235, 235, 245))

    def draw_gameover(self):
        c = self.canvas
        dim = pygame.Surface((W, H - PANEL_H), pygame.SRCALPHA); dim.fill((0, 0, 0, 170))
        c.blit(dim, (0, PANEL_H))
        pygame.draw.rect(c, (0, 0, 0), (14, 150, W - 28, 220))
        pygame.draw.rect(c, (255, 255, 255), (14, 150, W - 28, 220), 2)
        self.text("ゲームオーバー", (W / 2, 180), self.big, (255, 90, 90), center=True)
        self.text(f"ステージ {self.run.stage} で ぜんめつ…", (W / 2, 210), self.small, center=True)
        for rect, label, base in ((CONT_RECT, "コンティニュー", (220, 60, 60)), (TITLE_RECT, "タイトルへ", (70, 110, 230))):
            col = base if self.lock <= 0 else tuple(v // 2 for v in base)
            pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
            pygame.draw.rect(c, col, rect)
            pygame.draw.rect(c, tuple(min(255, v + 60) for v in col), (rect.x, rect.y, rect.w, 4))
            self.text(label, rect.center, self.font, center=True)

    def draw(self, screen):
        c, r = self.canvas, self.run
        if self.scene == "title":
            self.draw_title(screen)
            return
        b = r.battle
        c.fill(C_BG)
        # 上: ステータス(2人 × [名前Lv / HP+ATK / MP+DEF / SPD+EXP / HPバー / EXPバー])
        pygame.draw.rect(c, C_PANEL, (0, 0, W, PANEL_H))
        for i, a in enumerate(b.party):
            x = 6 + i * 135
            col = (255, 255, 120) if b.current is a else (255, 255, 255)
            if a.guarding:
                col = (120, 220, 255)                 # 防御中は名前が水色(+キャラの上に「ぼうぎょ」)
            if a.uid in self.icons:
                c.blit(self.icons[a.uid], (x - 2, -1))          # 味方アイコン(16x16)
            self.text(f"{a.name} Lv{a.level}", (x + 16, 1), self.small, col)
            self.text(f"HP {a.hp}/{a.max_hp}", (x, 14), self.small)
            self.text(f"ATK {a.atk}", (x + 80, 14), self.small, (255, 170, 150))
            self.text(f"MP {a.mp}/{a.max_mp}", (x, 27), self.small)
            self.text(f"DEF {a.df}", (x + 80, 27), self.small, (150, 200, 255))
            self.text(f"SPD {a.spd}", (x, 40), self.small, (255, 230, 120))
            self.text(f"EXP {a.exp}", (x + 80, 40), self.small, (190, 255, 190))
            pygame.draw.rect(c, (20, 20, 20), (x, 56, 123, 6))
            hpw = int(123 * a.hp / a.max_hp)
            pygame.draw.rect(c, (120, 230, 60) if a.hp > a.max_hp * 0.3 else (230, 60, 60), (x, 56, hpw, 6))
            pygame.draw.rect(c, (20, 20, 20), (x, 65, 123, 4))
            pygame.draw.rect(c, (90, 200, 255), (x, 65, int(123 * a.exp / data.EXP_MAX), 4))
            self.draw_slots(a, x, 72)
        # 中央: 戦闘シーン
        pygame.draw.rect(c, C_SCENE, (0, PANEL_H, W, 306 - PANEL_H))
        pygame.draw.rect(c, C_FLOOR, (0, 220, W, 86))
        for gx in range(0, W, 18):
            pygame.draw.line(c, (50, 56, 88), (gx, 220), (gx, 306))
        pygame.draw.rect(c, (0, 0, 0), (0, PANEL_H, W, 22))
        self.text(self.msg, (W / 2, PANEL_H + 11), self.font, center=True)
        if r.phase in ("battle", "milestone", "skill", "drop", "victory", "gameover", "boon", "rest"):
            self.draw_stage_label()
        for a in b.actors:
            if not a.alive:
                continue
            spr = self.sprites[a.uid]
            if a.uid in self.flash:
                spr = spr.copy(); spr.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
            x, y = self.actor_pos(a)
            rect = spr.get_rect(center=(x + self.shake_dx(a.uid), y))
            if b.current is a and int(self.t * 4) % 2 == 0:
                rect.y -= 3                           # 行動待ちのキャラはぴょこぴょこ
            c.blit(spr, rect)
            if not a.is_player and getattr(a, "is_elite", False):
                self.outline(spr, rect, (220, 40, 40))   # エリートは赤い輪郭
            if a.shields:                             # 中ボスB: シールドの数(盾のアイコン+×n)
                sx, sy = rect.x + 2, rect.y + 2
                pygame.draw.polygon(c, (16, 16, 24), [(sx - 1, sy - 1), (sx + 13, sy - 1), (sx + 13, sy + 9), (sx + 6, sy + 16), (sx - 1, sy + 9)])
                pygame.draw.polygon(c, (150, 200, 255), [(sx, sy), (sx + 12, sy), (sx + 12, sy + 8), (sx + 6, sy + 14), (sx, sy + 8)])
                pygame.draw.line(c, (255, 255, 255), (sx + 6, sy + 2), (sx + 6, sy + 11))
                self.text(f"×{a.shields}", (sx + 15, sy + 1), self.small, (190, 225, 255))
            if not a.is_player and b.can_select() and b.selected_target is a:
                self.outline(self.sprites[a.uid], rect)       # えらんだ敵(敵が2体以上のときだけ)
            if not a.is_player and a.intent and r.phase == "battle":
                self.draw_bubble(rect, [t for t in a.intent if t.alive])
            ty = rect.bottom + 6
            if not a.is_player:                       # 第4弾: 敵のレベル
                lvt = f"Lv{a.level}" + (f" {data.MIDBOSS_PATTERN_NAMES[a.pattern]}" if a.is_midboss else "")
                if getattr(a, "is_elite", False):
                    lvt += " エリート"
                ncol = (220, 50, 50) if getattr(a, "is_elite", False) else (
                    (255, 150, 150) if a.is_boss_class else (230, 230, 230))
                self.text(lvt, (rect.centerx, ty), self.small, ncol, center=True)
                ty += 12
            if (not a.is_player) and a.element in data.ELEMENT_NAMES and a.element not in ("none",):
                self.text(data.ELEMENT_NAMES[a.element], (rect.centerx, ty), self.small, (200, 210, 160), center=True)
                ty += 11
            tags = (["SLOW"] if a.slowed else []) + [data.BUFF_NAMES[k] for k in a.buffs if k in data.BUFF_NAMES]
            if tags:                                  # 状態(スロー/バフ)は文字で。スプライトは変えない
                col = (255, 140, 60) if "火傷" in tags else ((150, 210, 60) if "どく" in tags else ((200, 120, 255) if a.slowed else (120, 230, 255)))
                self.text(" ".join(tags), (rect.centerx, ty), self.small, col, center=True)
            if a.guarding:
                self.text("ぼうぎょ", (rect.centerx, rect.top - 8), self.small, (120, 220, 255), center=True)
        for text, x, y, t, col in self.popups:
            self.text(text, (x + 1, y + 1), self.big, (0, 0, 0), center=True)
            self.text(text, (x, y), self.big, col, center=True)
        if r.phase == "battle":
            self.draw_affinity()
        # モーションゲージ(右端=開始 → 左端=行動)
        pygame.draw.rect(c, (16, 16, 24), (0, 306, W, 44))
        pygame.draw.rect(c, (90, 90, 100), (GAUGE_X0, GAUGE_Y - 2, GAUGE_X1 - GAUGE_X0, 4))
        pygame.draw.rect(c, (255, 220, 80), (GAUGE_X0 - 4, GAUGE_Y - 8, 4, 16))
        self.text("こうどう", (GAUGE_X0 - 4, 334), self.small, (255, 220, 80))
        for a in b.actors:
            if not a.alive:
                continue
            gx = GAUGE_X0 + a.pos * (GAUGE_X1 - GAUGE_X0)
            gy = GAUGE_Y - 11 if a.is_player else GAUGE_Y + 5
            pygame.draw.rect(c, (0, 0, 0), (gx - 4, gy - 1, 8, 8))
            pygame.draw.rect(c, to255(a.color), (gx - 3, gy, 6, 6))
            if not a.is_player and self.gauge_selected(a):      # えらんだ敵のコマに白い枠(スプライトの白枠と連動)
                pygame.draw.rect(c, (255, 255, 255), self.gauge_frame_rect(a), 2)
            if a.slowed:                              # スロー中はゲージのコマも紫の枠
                pygame.draw.rect(c, (200, 120, 255), (gx - 4, gy - 1, 8, 8), 1)
        # 下: 3ボタン
        active = r.phase == "battle" and b.current is not None
        cur = b.current
        for cmd, rect in BTN_RECT.items():
            base = BTN[cmd]
            col = base if active else tuple(v // 3 for v in base)
            if "btn_" + cmd in self.flash:
                ok = cmd != SPECIAL or cur is None or b.can_special(cur)
                col = tuple((v + 2 * 255) // 3 for v in base) if ok else (110, 110, 110)   # 押下フラッシュ / MP不足はグレー
            pygame.draw.rect(c, (0, 0, 0), rect.inflate(4, 4))
            pygame.draw.rect(c, col, rect)
            pygame.draw.rect(c, tuple(min(255, v + 60) for v in col), (rect.x, rect.y, rect.w, 4))
            label = BTN_LABEL[cmd]
            if cmd == SPECIAL and cur:
                sp = b.specials(cur)
                label = f"とくしゅ\n{len(sp)}/{data.MAX_SKILLS}"      # もっている技の数(いつも3スロットのメニューが開く)
            tc = (255, 255, 255) if active else (150, 150, 150)
            self.text(label, (rect.centerx, rect.centery - (9 if "\n" in label else 0)), self.font, tc, center=True)
        # バナー
        if self.banner:
            lines = self.banner.split("\n")
            bh = len(lines) * (self.font.get_height() + 2) + 16
            pygame.draw.rect(c, (0, 0, 0), (14, 120, W - 28, bh))
            pygame.draw.rect(c, (255, 255, 255), (14, 120, W - 28, bh), 2)
            self.text(self.banner, (W / 2, 136), self.font, center=True)
        if self.skill_menu and r.phase == "battle":
            self.draw_skill_menu()
        if self.start_t > 0 and r.phase == "battle":        # ステージ開始「ゲームスタート」(0.5秒・ゲージ停止)
            pygame.draw.rect(c, (0, 0, 0), (14, 150, W - 28, 60))
            pygame.draw.rect(c, (255, 220, 80), (14, 150, W - 28, 60), 2)
            self.text("ゲームスタート", (W / 2, 180), self.big, (255, 220, 80), center=True)
        if r.phase == "boon":
            self.draw_boon()
        elif self.hold <= 0 and r.phase == "milestone":
            self.draw_milestone()
        elif self.hold <= 0 and r.phase == "skill":
            self.draw_skill_pick()
        elif self.hold <= 0 and r.phase == "drop" and r.drop:
            self.draw_compare()
        elif self.hold <= 0 and r.phase == "gameover":
            self.draw_gameover()
        elif self.hold <= 0 and r.phase == "rest":
            self.draw_rest()
        if self.coin_notice > 0:                       # コイン獲得のお知らせ(どの画面でも上に小さく)
            pygame.draw.rect(c, (0, 0, 0), (60, PANEL_H + 26, 150, 26))
            pygame.draw.rect(c, (255, 220, 80), (60, PANEL_H + 26, 150, 26), 2)
            self.draw_coin(76, PANEL_H + 39)
            self.text(f"コイン獲得! +{self.run.last_coins}", (142, PANEL_H + 39), self.small, (255, 230, 120), center=True)
        pygame.transform.scale(c, screen.get_size(), screen)   # nearest 拡大
