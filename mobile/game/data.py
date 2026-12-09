"""データテーブル(純ロジック・Ursina非依存)。文字列は日本語、IDは英語。"""
import math

MAX_STAGE = 30
MAX_PARTY = 2
# 中ボス(ヌシ)は 5/15/25、まおうは区切りの 10/20/30。ステージ30クリアでラン終了。
MIDBOSS_STAGES = (5, 15, 25)
BOSS_STAGES = (10, 20, 30)
MIDBOSS_STAGE = MIDBOSS_STAGES[0]   # 互換: 最初の中ボス
BOSS_STAGE = BOSS_STAGES[-1]        # 最終ボス(=MAX_STAGE)

# ---- 属性(内部のみ・画面には出さない): ぶつり / まほう ----
# 違う属性の相手を攻撃すると有利(×ATTR_ADV)。同じ属性は×1。
PHYS, MAGIC, BOTH, NEUTRAL = "phys", "magic", "both", "neutral"
ATTR_ADV = 1.25
MAGIC_ARMOR_RATE = 0.7   # マジックアーマー装備中: まほう属性の被ダメージ×0.7

# ---- 表示用(ステージの見た目のテーマ。ダメージには関係しない) ----
ELEMENT_NAMES = {"fire": "火", "water": "水", "grass": "草", "earth": "土", "wind": "風", "light": "光", "dark": "闇", "none": "無"}  # earth/wind/light はマップ属性には使わない

# ---- ゲージ/バトル定数 ----
# ゲージの進み方は「相対」(第4弾): 戦闘にいる中でいちばん速いユニットの基本SPDを基準にする。
#   rel = clamp(基本SPD / いちばん速い基本SPD, SPD_REL_MIN, 1.0)   ← クランプは「基本SPD」だけ
#   毎秒の進み = GAUGE_BASE_RATE × rel × (バフ・デバフ・防御などの倍率)   ← 倍率はクランプのあとで掛ける(1.0超え/0.5未満もあり)
GAUGE_BASE_RATE = 0.66   # いちばん速いユニット(rel=1.0)の毎秒の進み(ゲージ全長=1.0)。約1.5秒で右→左(第4弾で 0.33→0.66。相対の計算は同じ)
GAUGE_ANIM_SPEED = 2.0   # 見た目/テンポだけ: 全員のゲージ進行を同じ倍率で速くする。相対SPD・GAUGE_BASE_RATE・バランス計算は変えない
SPD_REL_MIN = 0.5        # 基本SPDの相対下限(いちばん遅くても速い人の半分=差は最大2倍)。調整はここだけ
START_LEAD = 0.30        # 開始時: SPD順位(密な順位)で 30%, 30-30/N%, … (N=戦闘に出ている人数)
GUARD_SPEED_MULT = 1.6   # 防御中のゲージ進行倍率(次の行動まで)
GUARD_DMG_RATE = 0.25    # 防御中の被ダメージ倍率(75%カット。第4弾で 0.5→0.25)。まもりのゆびわ(×0.7)などとは掛け算
GUARD_MP_REGEN = 3       # 防御時のMP回復量
DAMAGE_VARIANCE = 0.1    # ダメージ乱数幅 ±10%

# ---- バフ(「行動回数」で数える。かけた行動そのものでは減らない) ----
BUFF_MULT = {"self_haste": 1.5, "mb_slow": 0.8, "guard_spd": 1.5, "barrier": 2.0, "def_up": 1.5, "spd_up": 1.3, "atk_up": 1.25, "self_slow": 0.85,
              "fight_spirit": 1.10, "spd_half": 0.5, "boss_aoe_slow": 0.8, "water_slow": 0.9,
              "elem_atk": 1.10, "elem_spd": 1.10, "elem_def": 1.15,
              "dragon_enrage_atk": 1.25, "dragon_enrage_def": 1.25, "dragon_enrage_spd": 2.5}
BUFF_NAMES = {"self_haste": "SPD↑", "mb_slow": "SPD↓", "guard_spd": "SPD↑", "barrier": "DEF×2", "def_up": "DEF↑", "spd_up": "SPD↑", "atk_up": "ATK↑", "regen": "リジェネ", "self_slow": "SPD↓",
              "buff_spd_add": "SPD+", "fight_spirit": "闘気", "spd_half": "SPD↓", "boss_aoe_slow": "SPD↓", "poison": "どく", "burn": "火傷", "dragon_enrage": "激昂", "cover": "かばう",
              "water_slow": "SPD↓", "elem_atk": "ATK+", "elem_spd": "SPD+", "elem_def": "DEF+", "free_mp": "MP0"}
DEBUFF_KEYS = {"mb_slow", "self_slow", "spd_half", "poison", "boss_aoe_slow", "water_slow", "burn"}          # デバフ。受けた側の「バフ直後SPD+10%」は付かない
BATTLE_BUFFS = {"fight_spirit"}                 # 戦闘中ずっと残る(行動回数では減らない)
BUFF_SPD_ADD = 0.10                             # バフを受けたユニット: 次の行動が終わるまで (他倍率の積) +0.10(足し算。重ならない・かけ直しは延長)
REGEN_RATE = 0.15

# ---- 特殊技 ----
# attr: ぶつり/まほう。target: one/all/self/party。kinds: 追加効果
SKILLS = {
    # Lv5まで(習得するまで)の初期特殊
    # 数値は SKILL_GRADES の「強化段階0」と同じ値(強化段階が上がると SKILL_GRADES の値に差し替わる)。desc は {キー} をその強化段階の値に置き換える
    "power_slash": {"name": "ノックバックブレード", "mp": 4, "power": 1.25, "attr": PHYS, "knockback": 0.15,
                    "desc": "ダメージ(威力{power})+ゲージ{knockback_pct}%もどす"},
    "fire_ball":   {"name": "ファイアボール", "mp": 5, "power": 1.75, "attr": MAGIC, "slow": True,
                    "desc": "まほうダメージ(威力{power})+SLOW"},   # 旧初期特殊(セーブ互換)。アイスボールと同じ値
    "ice_ball":    {"name": "アイスボール", "mp": 5, "power": 1.75, "attr": MAGIC, "slow": True,
                    "fx": (140, 200, 255), "desc": "まほうダメージ(威力{power})+SLOW"},  # 属性(element)はまだ付けない
    # ゆうしゃ: Lv5から習得(5つから3つ出て1つえらぶ)
    "h_gauge":  {"name": "ゲージブレイク", "mp": 3, "power": 0, "attr": PHYS, "knockback": 0.35, "target": "all",
                 "self_haste": 1, "self_haste_mult": 1.5,
                 "desc": "てき全員のゲージ{knockback_pct}%もどす+じぶんSPD×{self_haste_mult}"},
    "h_drain":  {"name": "ドレインぎり", "mp": 4, "power": 1.3, "attr": PHYS, "drain": 0.5,
                 "desc": "ダメージ(威力{power})+半分かいふく"},
    "h_taunt":  {"name": "ちょうはつ", "mp": 2, "power": 0, "attr": PHYS, "taunt": True, "target": "none", "follow_attack": False,
                 "desc": "てき全員のねらいを自分に{follow}"},
    "h_sweep":  {"name": "なぎはらい", "mp": 5, "power": 0.85, "attr": PHYS, "target": "all",
                 "desc": "てき全体にこうげき(威力{power})"},
    "h_wall":   {"name": "てっぺき", "mp": 4, "power": 0, "attr": PHYS, "target": "party",
                 "buff": ("def_up", 2), "buff_mult": 1.5, "desc": "みかたDEF×{buff_mult}(2回)"},
    # まほうつかい
    "m_haste":  {"name": "ヘイスト", "mp": 5, "power": 0, "attr": MAGIC, "target": "party",
                 "buff": ("spd_up", 3), "buff_mult": 1.3, "desc": "みかたSPD×{buff_mult}(3回)"},
    "m_regen":  {"name": "リジェネ", "mp": 6, "power": 0, "attr": MAGIC, "target": "party",
                 "buff": ("regen", 3), "regen_rate": 0.15, "desc": "みかた行動ごとHP{regen_rate_pct}%かいふく(3回)"},
    "m_burst":  {"name": "マジックバースト", "mp": 13, "power": 2.2, "attr": MAGIC, "self_slow": True, "self_slow_mult": 0.85,
                 "desc": "まほうダメージ(威力{power})+自分SPD×{self_slow_mult}"},
    "m_enchant": {"name": "エンチャント", "mp": 6, "power": 0, "attr": MAGIC, "target": "party",
                  "buff": ("atk_up", 3), "buff_mult": 1.25, "desc": "みかたATK×{buff_mult}(3回)"},
    # みかた全員DEF×barrier_mult。術者(まほうつかい)がこのあとN回行動したら切れる(N回目の行動が終わった時点)
    "m_barrier": {"name": "マジックバリア", "mp": 6, "power": 0, "attr": MAGIC, "target": "party",
                  "barrier": 3, "barrier_mult": 2.0, "desc": "みかたDEF×{barrier_mult}(自分が{barrier}回行動するまで)"},
    # バトルモンク
    "mk_heal":     {"name": "治癒", "mp": 6, "power": 0, "attr": MAGIC, "target": "ally",
                    "heal_pct": 0.45, "desc": "みかた1人を回復(術者の最大HPの{heal_pct_pct}%)"},
    "mk_heal_all": {"name": "全体回復", "mp": 9, "power": 0, "attr": MAGIC, "target": "party",
                    "heal_pct": 0.36, "desc": "みかた全員を回復(術者の最大HPの{heal_pct_pct}%)"},
    "mk_aura":     {"name": "闘気解放", "mp": 14, "power": 0, "attr": PHYS, "target": "party",
                    "battle_buff": "fight_spirit", "buff_mult": 1.10, "desc": "戦闘中ずっと みんなのATK・DEF×{buff_mult}"},
    "mk_trip":     {"name": "足払い", "mp": 6, "power": 0.8, "attr": PHYS, "target": "all",
                    "element": "earth", "knockback": 0.25,
                    "desc": "土属性。てき全体に威力{power}+ゲージ25%もどす。守備の15%を無視"},
    # 敵の特殊
    "flame_breath": {"name": "ほのおのいき", "mp": 4, "power": 1.6, "attr": MAGIC, "element": "fire"},
    "tidal_wave":  {"name": "なみのり", "mp": 4, "power": 1.6, "attr": MAGIC, "element": "water"},
    "vine_whip":   {"name": "つるのむち", "mp": 3, "power": 1.5, "attr": PHYS, "element": "grass"},
    "dark_claw":   {"name": "やみのつめ", "mp": 5, "power": 2.0, "attr": MAGIC, "element": "dark"},
    "pollen_mist": {"name": "かふんのきり", "mp": 3, "power": 1.5, "attr": MAGIC, "element": "grass"},
    "dust_cloud":  {"name": "すなけむり", "mp": 4, "power": 1.5, "attr": MAGIC, "element": "earth"},
    # ダッター
    "poison_mist": {"name": "どくのきり", "mp": 6, "power": 0, "attr": MAGIC, "target": "all_field",
                    "poison_all": True, "desc": "場にいる全員(自分含む)にどく。攻撃ではないのでシールドでも防げない"},
    "datter_hex":  {"name": "のろい", "mp": 4, "power": 1.1, "attr": MAGIC,
                    "debuff": ("spd_half", 1), "desc": "ダメージ+次の行動が終わるまでSPD×0.5"},
    # ゴブリン一族
    "goblin_scratch": {"name": "すばやいひっかき", "mp": 3, "power": 1.3, "attr": PHYS,
                       "desc": "すばやくひっかく(威力1.3)。エージェント追加のとくしゅ"},
    "goblin_cover": {"name": "かばう", "mp": 0, "power": 0, "attr": PHYS, "target": "cover",
                     "desc": "みかた1体を次の自分の行動開始までかばう(被ダメ×0.8)"},
    "gs_fire":  {"name": "ファイア", "mp": 4, "power": 1.4, "attr": MAGIC, "element": "fire"},
    "gs_water": {"name": "アクア",   "mp": 4, "power": 1.4, "attr": MAGIC, "element": "water"},
    "gs_grass": {"name": "リーフ",   "mp": 4, "power": 1.4, "attr": MAGIC, "element": "grass"},
    "gs_earth": {"name": "ストーン", "mp": 4, "power": 1.4, "attr": MAGIC, "element": "earth"},
    "gm_fire":  {"name": "ファイア", "mp": 4, "power": 1.5, "attr": MAGIC, "element": "fire"},
    "gm_water": {"name": "アクア",   "mp": 4, "power": 1.5, "attr": MAGIC, "element": "water"},
    "gm_grass": {"name": "リーフ",   "mp": 4, "power": 1.5, "attr": MAGIC, "element": "grass"},
    "gm_earth": {"name": "ストーン", "mp": 4, "power": 1.5, "attr": MAGIC, "element": "earth"},
    # ゴブリンロード
    "lord_aoe":    {"name": "全体攻撃", "mp": 8, "power": 0.9, "attr": PHYS, "target": "all",
                    "desc": "ぶつりの全体こうげき"},
    "trip":        {"name": "足払い", "mp": 6, "power": 1.0, "attr": PHYS, "trip_gauge": True,
                    "desc": "単体こうげき。防御中でなければ進みを最大50%に抑える(既に50%未満なら変化なし)"},
    "lord_summon": {"name": "仲間呼び", "mp": 12, "power": 0, "attr": PHYS, "target": "none",
                    "summon_goblins": True, "desc": "ゴブリンを呼ぶ(初回2体、以降1体。場は最大3)"},
    "lord_fire":   {"name": "ごうか", "mp": 10, "power": 1.1, "attr": MAGIC, "element": "fire", "target": "all",
                    "desc": "火属性のまほう全体こうげき"},
    "lord_rally":  {"name": "鼓舞", "mp": 10, "power": 0, "attr": PHYS, "target": "side",
                    "side_buffs": [("atk_up", 3), ("spd_up", 3)],
                    "desc": "味方全員のATK×1.25とSPD×1.3(各3行動。かけ直しは上書き)"},
    # ドラゴン
    "dragon_fire_breath": {"name": "火の息", "mp": 8, "power": 1.1, "attr": MAGIC, "element": "fire", "target": "all"},
    "dragon_ice_breath":  {"name": "氷の息", "mp": 8, "power": 1.1, "attr": MAGIC, "element": "water", "target": "all",
                           "desc": "氷は4/6属性では水として扱う"},
    "dragon_wind_breath": {"name": "吹き飛ばしの息", "mp": 10, "power": 1.0, "attr": MAGIC, "element": "wind",
                           "target": "all", "knockback": 0.25, "desc": "風属性の全体+ゲージを25%戻す"},
    "dragon_bite": {"name": "噛みつき", "mp": 6, "power": 1.7, "attr": PHYS,
                    "desc": "無属性の強いぶつり単体(威力1.7)"},
    "dragon_quake": {"name": "地響き", "mp": 10, "power": 0.95, "attr": MAGIC, "element": "earth", "target": "all",
                     "half_def": True, "enrage_only": True,
                     "desc": "激昂中のみ。全体・土属性。守備の半分を無視。通常の全体ブレス(1.1)の約0.86倍"},
    "dragon_fang": {"name": "竜牙魔撃", "mp": 12, "power": 1.6, "attr": PHYS, "element": None,
                    "combo_hits": ("phys", "magic"), "combo_guard_extra": True, "enrage_only": True,
                    "desc": "激昂中のみ。単体2連(ぶつり→まほう、各威力1.6)。防御中はさらに×0.5"},
}
SKILL_POOLS = {"hero": ["h_gauge", "h_drain", "h_taunt", "h_sweep", "h_wall"],
               "mage": ["m_haste", "m_regen", "m_burst", "m_enchant", "m_barrier"],
               "monk": ["mk_heal_all", "mk_aura", "mk_trip"]}

# ---- スキルの強化段階(0〜3)。キーごとに [強化段階0, 1, 2, 3] の値。SKILLS の同名キーを強化段階の値で上書きして使う ----
# 最大強化段階 = リストの長さ-1(ちょうはつは2要素 → 最大1。載っていない技は強化できない)
SKILL_GRADES = {
    "power_slash": {"power": [1.25, 1.35, 1.40, 1.5], "knockback": [0.15, 0.20, 0.25, 0.35]},
    "h_gauge":     {"knockback": [0.35, 0.40, 0.50, 0.60], "self_haste_mult": [1.5, 1.6, 1.7, 1.8]},
    "h_drain":     {"power": [1.3, 1.5, 1.6, 1.75]},
    "h_taunt":     {"follow_attack": [False, True]},                  # 強化段階1: ちょうはつのあと通常こうげき
    "h_sweep":     {"power": [0.85, 0.9, 1.0, 1.1]},
    "h_wall":      {"buff_mult": [1.5, 2.0, 3.0, 4.0]},
    "ice_ball":    {"power": [1.75, 2.0, 2.25, 2.5]},
    "m_haste":     {"buff_mult": [1.3, 1.35, 1.4, 1.5]},
    "m_regen":     {"regen_rate": [0.15, 0.18, 0.21, 0.25]},
    "m_burst":     {"power": [2.2, 2.5, 3.0, 3.5], "self_slow_mult": [0.85, 1.0, 0.75, 0.5]},   # 単調ではないが指定どおり
    "m_enchant":   {"buff_mult": [1.25, 1.3, 1.35, 1.4]},
    "m_barrier":   {"barrier_mult": [2.0, 2.3, 2.7, 3.0], "barrier": [3, 4, 5, 6]},
    "mk_heal":     {"heal_pct": [0.45, 0.50, 0.55, 0.70]},
    "mk_heal_all": {"heal_pct": [0.36, 0.40, 0.45, 0.55]},
    "mk_aura":     {"buff_mult": [1.1, 1.13, 1.17, 1.2]},
    "mk_trip":     {"power": [0.8, 0.85, 0.9, 1.0]},
}
SKILL_GRADES["fire_ball"] = SKILL_GRADES["ice_ball"]                 # 旧初期特殊(セーブ互換)はアイスボールと同じ値
GRADE_SKILL_NAME = "スキル強化"          # 技えらびの強化メニューの名前(コインの「アップグレード」とは別)
# 強化画面の before→after に出す項目名: キー → (ラベル, 単位)。単位 "%" は ×100 して%表示、"x" は ×付き、"" はそのまま
GRADE_LABELS = {"power": ("威力", ""), "knockback": ("ゲージもどし", "%"), "self_haste_mult": ("じぶんSPD", "x"),
                "buff_mult": ("こうか", "x"), "regen_rate": ("かいふく", "%"), "self_slow_mult": ("じぶんSPD", "x"),
                "barrier_mult": ("DEF", "x"), "barrier": ("もつ回数", "かい"), "heal_pct": ("かいふく", "%"),
                "follow_attack": ("あとで通常こうげき", "bool")}
GRADE_BUFF_LABEL = {"h_wall": "DEF", "m_haste": "SPD", "m_enchant": "ATK", "mk_aura": "ATK・DEF"}   # buff_mult のラベル(技ごと)


def max_grade(skill: str) -> int:
    """その技の最大強化段階(カッコの数)。強化できない技は 0。"""
    g = SKILL_GRADES.get(skill)
    return max(len(v) - 1 for v in g.values()) if g else 0


def clamp_grade(skill: str, grade) -> int:
    try:
        return max(0, min(max_grade(skill), int(grade)))
    except (TypeError, ValueError):
        return 0


def graded_skill(skill: str, grade: int = 0) -> dict:
    """SKILLS[skill] のうち、強化段階で変わる数値をその強化段階の値に差し替えたコピー(強化できない技はそのまま返す)。"""
    sk = SKILLS[skill]
    g = SKILL_GRADES.get(skill)
    if not g:
        return sk
    grade = clamp_grade(skill, grade)
    out = dict(sk)
    for key, vals in g.items():
        out[key] = vals[min(grade, len(vals) - 1)]
    return out


def _num(x) -> str:
    """1.0→'1' / 1.40→'1.4' / 0.85→'0.85'(浮動小数の端数を丸めて、末尾の0を消す)"""
    x = round(float(x), 4)
    return str(int(x)) if x == int(x) else f"{x:g}"


def skill_desc(skill: str, grade: int = 0) -> str:
    """技の説明文。数値はその強化段階の値で表示する。"""
    sk = graded_skill(skill, grade)
    vals = {}
    for k, v in sk.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            vals[k] = _num(v)
            vals[k + "_pct"] = _num(v * 100)
    vals["follow"] = "+そのあと通常こうげき" if sk.get("follow_attack") else ""
    return sk.get("desc", "").format_map(vals)


def _fmt_grade_val(key: str, v) -> str:
    unit = GRADE_LABELS[key][1]
    if unit == "%":
        return _num(v * 100) + "%"
    if unit == "x":
        return "×" + _num(v)
    if unit == "bool":
        return "あり" if v else "なし"
    return _num(v) + (unit if unit else "")


def skill_grade_diff(skill: str, grade: int) -> list[str]:
    """強化段階 grade → grade+1 で変わる項目を「ラベル 前→後」の文字列リストで返す(強化画面用)。"""
    g = SKILL_GRADES.get(skill, {})
    out = []
    if grade >= max_grade(skill):
        return out
    for key, vals in g.items():
        a, b = vals[min(grade, len(vals) - 1)], vals[min(grade + 1, len(vals) - 1)]
        if a == b or key not in GRADE_LABELS:
            continue
        label = GRADE_LABELS[key][0]
        if key == "buff_mult":
            label = GRADE_BUFF_LABEL.get(skill, label)
        out.append(f"{label} {_fmt_grade_val(key, a)}→{_fmt_grade_val(key, b)}")
    return out


# 技メニューのカードに出す短い数値表示: キー → 書式(ここに無いキーは出さない)
BRIEF_FMT = {"power": "威力{v}", "knockback": "戻し{p}%", "self_haste_mult": "自SPD×{v}", "buff_mult": "×{v}",
             "regen_rate": "回復{p}%", "self_slow_mult": "自SPD×{v}", "barrier_mult": "DEF×{v}", "barrier": "{v}回行動",
             "heal_pct": "回復{p}%"}


def skill_brief(skill: str, grade: int = 0) -> list[str]:
    """強化できる数値だけを短く並べた表示(戦闘の技メニューのカード用。例: ['威力1.35', '戻し20%'])。"""
    sk = graded_skill(skill, grade)
    out = []
    for key in SKILL_GRADES.get(skill, {}):
        v = sk.get(key)
        if key == "follow_attack":
            if v:
                out.append("+通常こうげき")
        elif key in BRIEF_FMT and isinstance(v, (int, float)):
            out.append(BRIEF_FMT[key].format(v=_num(v), p=_num(v * 100)))
    return out


def grade_mark(grade: int) -> str:
    """技名のよこに付ける強化段階表示(0は無し)。"""
    return f"+{grade}" if grade > 0 else ""


SKILL_UNLOCK_LEVEL = 5   # Lv5で1つ目。Lv10からは5レベルごとにもう1つ
LEGACY_SPECIALS = {"mage": ["fire_ball"]}  # 旧初期特殊(セーブ互換。習得プールには入らない)
MAX_SKILLS = 3          # 特殊技のスロット数(1人3つ)。最初の1つは初期特殊。習得は空きスロットへ→満杯なら入れ替え選択


def skill_picks_due(level: int) -> int:
    """そのレベルまでに習得できる回数(Lv5=1, Lv10=2, Lv15=3, 上限3)。スロット(3)とは別の数え方。"""
    if level < SKILL_UNLOCK_LEVEL:
        return 0
    return min(MAX_SKILLS, 1 + (level - SKILL_UNLOCK_LEVEL) // 5)


# ---- パーティ(最大2人): 基礎値 + レベルごとの成長 ----
# grow: 毎レベルの基本成長。main=成長が大きい「主ステ」, sub=それ以外
#   5の倍数Lv: 主ステ+1 / 10の倍数Lv: 副ステ+1 / Lv5到達: 全ステ+1(1回だけ)
PARTY_TEMPLATES = {
    "hero": {"name": "ゆうしゃ", "attr": PHYS, "special": "power_slash", "color": (0.9, 0.8, 0.2),
             "hp": 60, "mp": 12, "atk": 14, "df": 6, "spd": 11,
             "grow": {"hp": 5, "mp": 1, "atk": 2, "df": 2, "spd": 1}, "main": ["hp", "atk", "df"]},
    "mage": {"name": "まほうつかい", "attr": MAGIC, "special": "ice_ball", "color": (0.6, 0.4, 0.9),
             "hp": 45, "mp": 24, "atk": 9, "df": 4, "spd": 14,
             "grow": {"hp": 1, "mp": 2, "atk": 2, "df": 1, "spd": 2}, "main": ["mp", "atk", "spd"]},
    # バトルモンク(仮の基礎値): まほうつかいより HP・MP・DEF を高く。ATKは少し上、SPDはまほうつかいとゆうしゃのあいだ。
    "monk": {"name": "バトルモンク", "attr": PHYS, "special": "mk_heal", "color": (0.86, 0.51, 0.24),
             "hp": 58, "mp": 30, "atk": 10, "df": 7, "spd": 12,
             "grow": {"hp": 4, "mp": 2, "atk": 1, "df": 2, "spd": 1}, "main": ["hp", "mp", "df"]},
}
DEFAULT_JOB = "mage"
# 職業(相方)。初期はまほうつかい。ほかは20コインで解放。ready=False は解放できても選択不可(準備中)。
JOB_UNLOCK_COST = 20
JOBS = {
    "mage":          {"name": "まほうつかい", "cost": 0,  "ready": True},
    "monk":          {"name": "バトルモンク", "cost": JOB_UNLOCK_COST, "ready": True},
    "magic_knight":  {"name": "魔法戦士",     "cost": JOB_UNLOCK_COST, "ready": False},
    "hunter":        {"name": "ハンター",     "cost": JOB_UNLOCK_COST, "ready": False},
    "ninja":         {"name": "忍者",         "cost": JOB_UNLOCK_COST, "ready": False},
    "knight":        {"name": "騎士",         "cost": JOB_UNLOCK_COST, "ready": False},
    "mercenary":     {"name": "傭兵",         "cost": JOB_UNLOCK_COST, "ready": False},  # 原文は「傭兵」(傅兵は誤記と解釈)
}
JOB_ORDER = list(JOBS)

# 職業ドット絵テキストの名前ゆれ。ファイルは変えず、コードでゲーム名に合わせる。
CLASS_ART_ALIASES = {"勇者": "ゆうしゃ"}


def class_id_from_art_name(name: str) -> str | None:
    """絵のブロック名をメンバーIDにする。別名(勇者など)はゲームの表示名に直してから探す。"""
    resolved = CLASS_ART_ALIASES.get(name, name)
    for uid, spec in PARTY_TEMPLATES.items():
        if spec["name"] == resolved:
            return uid
    for uid, spec in JOBS.items():
        if spec["name"] == resolved:
            return uid
    return None


def party_ids(job: str | None = None) -> list:
    """いまのパーティ構成 [ゆうしゃ, 相方]。未解放・準備中の職業は初期(まほうつかい)に戻す。"""
    j = job if job in JOBS and JOBS[job]["ready"] else DEFAULT_JOB
    return ["hero", j]


PARTY_ORDER = ["hero", "mage"]          # 既定(まほうつかい)。実際の編成は party_ids(job)
MEMBER_IDS = ["hero"] + JOB_ORDER       # セーブ互換で認めうるメンバーID
MONK_HEAL_RATE = 0.45                   # 単体「治癒」= 術者の最大HP × 45%(仮)
STATS = ["hp", "mp", "atk", "df", "spd"]


def level_gain(member_id: str, level: int) -> dict:
    """Lv(level-1)→level に上がったときの成長量。"""
    t = PARTY_TEMPLATES[member_id]
    g = dict(t["grow"])
    if level % 5 == 0:
        for k in t["main"]:
            g[k] += 1
    if level % 10 == 0:
        for k in STATS:
            if k not in t["main"]:
                g[k] += 1
    if level == 5:
        for k in STATS:
            g[k] += 1
    return g


def base_stats(member_id: str, level: int) -> dict:
    t = PARTY_TEMPLATES[member_id]
    st = {k: t[k] for k in STATS}
    for lv in range(2, level + 1):
        for k, v in level_gain(member_id, lv).items():
            st[k] += v
    return st


# ---- モンスター: tier=出現しはじめるステージ。attr=ぶつり/まほう ----
ENEMY_EXP = 30           # 11面以降の敵1体あたりの経験値(2体なら60)。中ボス・大ボスは別定数
ENEMY_EXP_EARLY = 50     # 1〜10面の通常の敵1体あたりの基本EXP(5面に着くレベルを上げるため。中ボス200・大ボス100は変えない)
ENEMY_EXP_EARLY_MAX_STAGE = 10
# スライムの基準(第5弾): 旧 HP30/SPD8 に HP×1.2・SPD×0.67 → HP36 / SPD5。属性差はその上に少しだけ。基礎SPDへの段階倍率は enemy_spd_mult()。
SKELETON_NAME = "スケルトン"            # 表示名は定数(改名しやすい)
SKELETON_ARCHER_NAME = "スケルトン弓兵"
DATTER_NAME = "ダッター"
GOBLIN_MAGE_NAME = "ゴブリンメイジ"
ZOMBIE_NAME = "ゾンビ"
DRAGON_NAME = "ドラゴン"
GOBLIN_LORD_NAME = "ゴブリンロード"

# 種族弱点(ダメージに使用)。属性サイクル(game/element.py)とは別系統。
# キー "magic"/"phys" はこうげき属性(BOTHはまほう扱い)。fire/earth などは攻撃の element タグ。
RACE_WEAKNESS = {
    "zombie": {"fire": 2.0, "magic": 1.5},
    "goblin": {"earth": 1.5},
    "demon": {"light": 2.0, "water": 1.25},  # まおう。属性サイクルとは別
}
RACE_ATTR_KEYS = {"magic", "phys", "both"}

def race_weakness_mult(race: str, attack_attr: str, attack_element: str | None = None) -> float:
    """種族弱点の被ダメージ倍率。damage_calc がこれを使う(属性サイクルは使わない)。"""
    table = RACE_WEAKNESS.get(race) or {}
    m = 1.0
    el = (attack_element or "").strip() or None
    if el and el not in RACE_ATTR_KEYS and el in table:
        m *= table[el]
    if "magic" in table and attack_attr in (MAGIC, BOTH):
        m *= table["magic"]
    if "phys" in table and attack_attr == PHYS:
        m *= table["phys"]
    return m

# どく(ゾンビの通常攻撃 / どくのきり)
POISON_TURNS = 3
POISON_RATE = 0.05          # 行動のあと最大HPの5%(切り捨て・最低1)。KOあり(復活パッシブは通常どおり)
POISON_CHANCE = 0.50        # ゾンビの攻撃が当たったときの付与率

# 属性こうげきの付加 / 属性バフ(既存バフには element を付けない。フックのみ)
BURN_CHANCE = 0.15
BURN_TURNS = 3
BURN_PHYS_CUT = 0.15       # 火傷中のぶつり与ダメージ ×0.85
BURN_MAXHP_CUT = 0.05      # 3行動終了時に最大HP-5%(最低1)。戦闘終了で戻す
WATER_SLOW_CHANCE = 0.30
WATER_SLOW = 0.9           # 次の自分の行動が終わるまで SPD×0.9
WIND_DOUBLE_CHANCE = 0.25
WIND_DOUBLE_POWER = 0.75   # 二回とも威力×0.75。連鎖なし。MPは1回分
WIND_BUFF_FREE_MP_CHANCE = 0.25
EARTH_DEF_PIERCE = 0.15    # 土属性こうげきは eff_df×0.85。地響きは 0.5×0.85=0.425
FIRE_BUFF_ATK = 0.10
WATER_BUFF_SPD = 0.10
EARTH_BUFF_DEF = 0.15
# 属性バフのステ補正。wind は確率で free_mp。持続はまおうの1ターンバフと同じ(受けた側の次の1行動が終わるまで)
ELEMENT_BUFF_BONUS = {
    "fire": ("elem_atk", 1.10),
    "water": ("elem_spd", 1.10),
    "earth": ("elem_def", 1.15),
    "wind": ("free_mp", None),  # 25%で付与。倍率ではなくMP0
}

# かばう(スキル。兵士/エリート/ロードがシャーマン・メイジ・ロードを対象。自分は不可)
COVER_DMG_CUT = 0.2         # かばった側が受けるダメージ ×(1-0.2)
COVER_SKILL_USE_RATE = 0.25 # AIがかばうを選ぶ控えめな確率
COVER_HOLDERS = ("goblin_soldier", "goblin_elite", "goblin_lord")
COVER_TARGETS = ("goblin_shaman", "goblin_mage", "goblin_lord")

# 場の敵の上限(ロード含む)
MAX_ENEMIES = 3

# ---- 第5弾追加: 敵ATK、エリート、ボスゲージ抵抗、相方ドロップ名、レア度 ----
ENEMY_ATK_MULT = 1.375         # 生成の最後(中ボス倍率のあと)にATKへ1回だけ。従来1.25にさらに×1.1。四捨五入は 0.5切り上げ(int(x+0.5))
ELITE_SINGLE_CHANCE = 0.20     # 通常ステージ4以降: 20%で1体エリート、80%は2体以上
ELITE_HP_MULT = 2.5            # エリート単体: ステージ倍率・ATK補正・SPD帯のあと HP×2.5
ELITE_ATK_MULT = 1.3           # 同 ATK×1.3
ELITE_SPD_MULT = 1.3           # 同 SPD×1.3。1〜10面のSPD上限はこのあと戦闘開始時にかかる
ELITE_DF_MULT = 1.2            # DEFは従来の一律補正のまま
ELITE_STAT_MULT = ELITE_DF_MULT  # 互換名(旧: 全ステ×1.2)。いまは DEF に使う
ELITE_LEVEL_BONUS = 5          # レベル表示 +5。ステは stage+5 の倍率で作ってから個別倍率
BOSS_GAUGE_RESIST = 0.5        # ボス・中ボス: ゲージを戻す量を半分に(SPD低下は対象外)
PARTNER_JOBS = ("mage", "monk")
MONK_DROP_NAMES = ("拳法着", "道着", "黒帯", "王者の道着")  # モンク相方のドロップ表示名。入手時に1つ選んで固定
# レア度。内部id great = 表示「グレート」。確率は武器/防具ドロップ1個あたりの絶対値
RARITY_NORMAL, RARITY_RARE, RARITY_GREAT, RARITY_LEGEND = "normal", "rare", "great", "legend"
RARITY_NAMES = {RARITY_NORMAL: "ノーマル", RARITY_RARE: "レア", RARITY_GREAT: "グレート", RARITY_LEGEND: "レジェンド"}
RARITY_FRAME = {RARITY_RARE: (40, 200, 80), RARITY_GREAT: (170, 70, 220), RARITY_LEGEND: (240, 200, 50)}
RARITY_MULT = {RARITY_RARE: 1.4, RARITY_GREAT: 1.4, RARITY_LEGEND: 2.0}   # レジェンド×2.0は確定。グレート/レジェンドも固定属性(ロールなし)
RARITY_RATES = {   # ソース別・武器防具1個あたりの絶対確率(排他)。アクセ/初期装備は対象外
    "normal":  {"rare": 0.10, "great": 0.025, "legend": 0.0},    # 通常(エリート単体も含む): レア+合計12.5%
    "midboss": {"rare": 0.30, "great": 0.075, "legend": 0.0},    # 中ボスは通常の3倍。合計37.5%・レジェンドなし
    "boss":    {"rare": 0.70, "great": 0.25,  "legend": 0.05},   # 大ボス: 必ずレア以上(ノーマル0%)。レア70/グレート25/レジェンド5
}
RARE_ELEMENT_CHANCE = 0.50     # レアのみ。ベースに属性がある装備(こて等)は振らない
RARE_ELEMENT_WEIGHTS = {"fire": 1.0, "water": 1.0, "wind": 1.0, "earth": 1.0, "grass": 1.0, "light": 0.5, "dark": 0.5}
# グレート専用: アクセ効果を半分で1つ付与(レア/レジェンドには付かない)
GREAT_BONUS_KEYS = ("dmg_cut", "rage", "phoenix", "regen", "lead", "mp_cut")
GREAT_BONUS_HALF = {"dmg_cut": 0.15, "rage": 0.025, "phoenix": 0.125, "regen": 0.025, "lead": 0.05, "mp_cut": 0.10}
GREAT_BONUS_DESC = {
    "dmg_cut": "うけるダメージ-15%", "rage": "こうげき・とくしゅごとにATK+2.5%",
    "phoenix": "1回だけHP12.5%でふっかつ", "regen": "行動のあとHP2.5%かいふく",
    "lead": "かいしゲージ+5%", "mp_cut": "とくしゅのMP-10%",
}
# 属性マーク(装備名の横)。色はゲーム用の属性カラー(既存の専用定数が無かったのでここで定義。土は茶)
ELEMENT_MARK = {"fire": "火", "water": "水", "wind": "風", "earth": "土", "dark": "闇", "light": "光", "grass": "草", "magic": "魔"}
ELEMENT_MARK_COLORS = {
    "fire": (220, 80, 50), "water": (50, 120, 220), "wind": (80, 190, 160),
    "earth": (150, 95, 45), "dark": (130, 70, 180), "light": (240, 220, 90),
    "grass": (70, 170, 70), "magic": (160, 90, 200),
}



# ドラゴンの被ダメージ表(攻撃の element。未タグ=無属性)。phys/magic とは別。
# 最終: 無属性×0.85、火×0.85、光×1.5、闇×1.5、水/風/土/草×1.0
DRAGON_ATTR_TAKEN = {None: 0.85, "neutral": 0.85, "none": 0.85, "fire": 0.85, "light": 1.5, "dark": 1.5}
DRAGON_ENRAGE_HP = 0.50
DRAGON_ENRAGE_TURNS = 3
DRAGON_ENRAGE_SPD = 2.5
DRAGON_ENRAGE_ATK = 1.25
DRAGON_ENRAGE_DEF = 1.25
DRAGON_BREATHS = ("dragon_fire_breath", "dragon_ice_breath", "dragon_wind_breath")
DRAGON_ENRAGE_SPECIALS = ("dragon_quake", "dragon_fang")  # 激昂中のみ・各1回。追加しやすいリスト
COMBO_GUARD_EXTRA = 0.5     # 竜牙魔撃: 防御中は通常のGUARD_DMG_RATEにさらに掛ける(0.25×0.5=0.125)

GOBLIN_SPECIES = ("goblin", "goblin_soldier", "goblin_elite", "goblin_shaman", "goblin_mage")
GOBLIN_SHAMAN_SPELLS = ("gs_fire", "gs_water", "gs_grass", "gs_earth")
GOBLIN_MAGE_SPELLS = ("gm_fire", "gm_water", "gm_grass", "gm_earth")

MONSTERS = {
    "slime":    {"name": "みずスライム", "element": "water", "attr": PHYS, "tier": 1, "special": None, "sprite": "blob",
                 "race": "slime", "hp": 36, "mp": 0, "atk": 9, "df": 3, "spd": 5, "color": (0.3, 0.6, 1.0)},
    "slime_fire": {"name": "ほのおスライム", "element": "fire", "attr": PHYS, "tier": 1, "special": None, "sprite": "blob",
                 "race": "slime", "hp": 36, "mp": 0, "atk": 11, "df": 2, "spd": 5, "color": (1.0, 0.35, 0.15)},
    "slime_grass": {"name": "くさスライム", "element": "grass", "attr": PHYS, "tier": 1, "special": None, "sprite": "blob",
                 "race": "slime", "hp": 40, "mp": 0, "atk": 9, "df": 3, "spd": 4, "color": (0.35, 0.75, 0.25)},
    "slime_earth": {"name": "つちスライム", "element": "earth", "attr": PHYS, "tier": 1, "special": None, "sprite": "blob",
                 "race": "slime", "hp": 36, "mp": 0, "atk": 9, "df": 5, "spd": 4, "color": (0.62, 0.45, 0.28)},
    # 火の玉: 旧「ひのたま」。id は ember のまま(セーブ互換)。新規の火オーブは作らない。
    "ember":    {"name": "火の玉",       "element": "fire", "attr": MAGIC, "tier": 1, "special": "flame_breath", "sprite": "wisp",
                 "race": "wisp", "hp": 28, "mp": 12, "atk": 10, "df": 3, "spd": 10, "color": (1.0, 0.4, 0.2)},
    "water_orb": {"name": "水玉",        "element": "water", "attr": MAGIC, "tier": 1, "special": "tidal_wave", "sprite": "wisp",
                 "race": "wisp", "hp": 32, "mp": 12, "atk": 10, "df": 3, "spd": 9, "color": (0.4, 0.75, 1.0)},
    "pollen":   {"name": "花粉",         "element": "grass", "attr": MAGIC, "tier": 1, "special": "pollen_mist", "sprite": "wisp",
                 "race": "wisp", "hp": 28, "mp": 15, "atk": 8, "df": 3, "spd": 10, "color": (0.88, 0.92, 0.4)},
    "dust":     {"name": "土ぼこり",     "element": "earth", "attr": MAGIC, "tier": 1, "special": "dust_cloud", "sprite": "wisp",
                 "race": "wisp", "hp": 28, "mp": 12, "atk": 10, "df": 5, "spd": 8, "color": (0.72, 0.58, 0.38)},
    "sprout":   {"name": "ドングリん", "element": "grass", "attr": PHYS, "tier": 1, "special": "vine_whip",
                 "race": "plant", "hp": 34, "mp": 9, "atk": 9, "df": 4, "spd": 7, "color": (0.3, 0.8, 0.3)},
    "bat":      {"name": "やみコウモリ", "element": "dark", "attr": MAGIC, "tier": 2, "special": "dark_claw",
                 "race": "beast", "hp": 24, "mp": 15, "atk": 12, "df": 4, "spd": 13, "color": (0.4, 0.2, 0.5)},  # HP 36→24
    "skeleton": {"name": SKELETON_NAME, "element": "dark", "attr": PHYS, "tier": 3, "special": None, "sprite": "skeleton",
                 "race": "skeleton", "hp": 40, "mp": 0, "atk": 13, "df": 0, "spd": 12, "color": (0.92, 0.90, 0.82)},
    "skeleton_archer": {"name": SKELETON_ARCHER_NAME, "element": "dark", "attr": PHYS, "tier": 11, "special": None,
                 "sprite": "skeleton_archer", "race": "skeleton",
                 "hp": 46, "mp": 0, "atk": 15, "df": 0, "spd": 14, "color": (0.94, 0.92, 0.84)},
    "zombie":   {"name": ZOMBIE_NAME, "element": "dark", "attr": PHYS, "tier": 3, "special": None, "sprite": "zombie",
                 "race": "zombie", "on_hit_poison": True,
                 "hp": 70, "mp": 0, "atk": 10, "df": 5, "spd": 4, "color": (0.42, 0.58, 0.28)},
    "datter":   {"name": DATTER_NAME, "element": "dark", "attr": BOTH, "atk_attr": MAGIC, "tier": 3,
                 "specials": ["poison_mist", "datter_hex"], "sprite": "datter", "race": "datter",
                 "hp": 30, "mp": 16, "atk": 10, "df": 4, "spd": 9, "color": (0.55, 0.25, 0.62)},
    "goblin":   {"name": "ゴブリン", "element": "grass", "attr": PHYS, "tier": 2, "special": "goblin_scratch",
                 "sprite": "goblin", "race": "goblin",
                 "hp": 32, "mp": 6, "atk": 10, "df": 3, "spd": 15, "color": (0.40, 0.70, 0.22)},
    "goblin_soldier": {"name": "ゴブリン兵士", "element": "grass", "attr": PHYS, "tier": 11,
                 "specials": ["goblin_scratch", "goblin_cover"], "sprite": "goblin_soldier", "race": "goblin",
                 "hp": 37, "mp": 8, "atk": 12, "df": 4, "spd": 17, "color": (0.38, 0.62, 0.22)},
    "goblin_elite": {"name": "ゴブリンエリート", "element": "grass", "attr": PHYS, "tier": 21,
                 "specials": ["goblin_scratch", "goblin_cover"], "sprite": "goblin_elite", "race": "goblin",
                 "hp": 42, "mp": 10, "atk": 14, "df": 6, "spd": 19, "color": (0.28, 0.52, 0.18)},
    "goblin_shaman": {"name": "ゴブリンシャーマン", "element": "grass", "attr": MAGIC, "tier": 6,
                 "spell_pool": GOBLIN_SHAMAN_SPELLS, "sprite": "goblin_shaman", "race": "goblin",
                 "hp": 26, "mp": 20, "atk": 13, "df": 2, "spd": 16, "color": (0.45, 0.68, 0.30)},
    "goblin_mage": {"name": GOBLIN_MAGE_NAME, "element": "grass", "attr": MAGIC, "tier": 16,
                 "spell_pool": GOBLIN_MAGE_SPELLS, "sprite": "goblin_mage", "race": "goblin",
                 "hp": 30, "mp": 24, "atk": 15, "df": 3, "spd": 18, "color": (0.50, 0.42, 0.72)},
    "salamander": {"name": "サラマンダー", "element": "fire", "attr": MAGIC, "tier": 4, "special": "flame_breath",
                 "race": "beast", "hp": 70, "mp": 20, "atk": 18, "df": 8, "spd": 11, "color": (1.0, 0.25, 0.1)},
    "kraken":   {"name": "クラーケン",   "element": "water", "attr": MAGIC, "tier": 4, "special": "tidal_wave",
                 "race": "beast", "hp": 80, "mp": 20, "atk": 17, "df": 9, "spd": 9, "color": (0.1, 0.4, 0.9)},
    "treant":   {"name": "トレント",     "element": "grass", "attr": PHYS, "tier": 4, "special": "vine_whip",
                 "race": "plant", "hp": 90, "mp": 15, "atk": 16, "df": 10, "spd": 7, "color": (0.1, 0.6, 0.2)},
    # ボス3種。10/20/30では毎回ランダムに1体(非シード)。倍率は scale(s)/scale(10)。
    "demon_king": {"name": "まおう",     "element": "dark", "attr": NEUTRAL, "tier": 10, "special": None,
                 "race": "demon", "sprite": "beast",
                 "hp": 400, "mp": 99, "atk": 30, "df": 15, "spd": 11, "color": (0.5, 0.0, 0.3)},  # DEF14→15, SPD10→11 約+10%
    "dragon":   {"name": DRAGON_NAME, "element": "fire", "attr": NEUTRAL, "atk_attr": PHYS, "tier": 10,
                 "specials": ["dragon_fire_breath", "dragon_ice_breath", "dragon_wind_breath", "trip", "dragon_bite"],
                 "race": "dragon", "sprite": "dragon",
                 "hp": 400, "mp": 99, "atk": 32, "df": 14, "spd": 10, "color": (0.85, 0.25, 0.12)},
    "goblin_lord": {"name": GOBLIN_LORD_NAME, "element": "earth", "attr": PHYS, "tier": 10,
                 "specials": ["lord_aoe", "trip", "lord_summon", "lord_fire", "lord_rally", "goblin_cover"],
                 "race": "goblin", "sprite": "goblin_lord",
                 "hp": 440, "mp": 150, "atk": 33, "df": 16, "spd": 11, "color": (0.22, 0.48, 0.16)},
}

BOSS_ID = "demon_king"          # 互換: 旧コード用。ボス判定は is_boss_id()
BOSS_IDS = ("demon_king", "dragon", "goblin_lord")

def is_boss_id(monster_id: str) -> bool:
    return monster_id in BOSS_IDS

BOSS_LOW_HP = 0.40       # HPがこれ以下になると「こうげき+かいふく」が候補に入る
BOSS_HEAL_CHANCE = 0.40  # 候補に入ったときの重み=40%(残り60%は予告どおりの行動)。1戦1回まで
BOSS_HEAL_RATE = 0.15
BOSS_AOE_CHANCE = 0.30   # 2回ぶんの行動を使って全体こうげき
BOSS_AOE_POWER = 0.9
BOSS_AOE_SLOW = 0.8          # 全体こうげきを受けた味方: 次の自分の行動が終わるまでSPD×0.8
BOSS_AOE_GAUGE_CUT = 0.2     # 同じく、進み(1-pos)を現在値の20%減らす(進み*=0.8)。最大値へのセットではない
BOSS_BUFFS = ["def_up", "spd_up", "atk_up"]   # こうげき+バフ(1ターン)
DEMON_KING_SPELL_MP = 8
DEMON_KING_SPELL_ELEMENTS = ("dark", "fire", "water", "grass", "earth")

# ---- 装備: キャラごとに5スロット(あたま/からだ/あし/ぶき/アクセ) ----
# 装備は「個体」: {"id": テンプレID, "stats": {"atk": 7, ...}}。テンプレは名前・部位・装備できるキャラ・数値の振れ幅
# users: そうびできるキャラ(None=だれでも)。剣・金属の武器=ゆうしゃ専用、杖=まほうつかい専用
# roll : 部位ごとの数値。base + round(ステージ進行度(0〜1) × 乱数(0〜span))
SLOTS = ["head", "chest", "legs", "weapon", "accessory"]
SLOT_NAMES = {"head": "あたま", "chest": "からだ", "legs": "あし", "weapon": "ぶき", "accessory": "アクセ"}
SLOT_STATS = {"head": ["df"], "chest": ["hp", "df"], "legs": ["df", "spd"], "weapon": ["atk"], "accessory": []}
STAT_LABEL = {"hp": "HP", "mp": "MP", "atk": "ATK", "df": "DEF", "spd": "SPD"}
EQUIPMENT = {
    # ぶき(ゆうしゃ: 剣・金属)
    "wood_sword":   {"name": "きのつるぎ", "slot": "weapon", "users": ["hero"], "starter": True,
                     "base": {"atk": 3}},
    "bronze_sword": {"name": "どうのつるぎ", "slot": "weapon", "users": ["hero"], "base": {"atk": 4},
                     "span": {"atk": 8}},
    "iron_sword":   {"name": "てつのつるぎ", "slot": "weapon", "users": ["hero"], "base": {"atk": 5},
                     "span": {"atk": 9}},
    "steel_axe":    {"name": "はがねのおの", "slot": "weapon", "users": ["hero"], "base": {"atk": 6},
                     "span": {"atk": 9}},
    # ぶき(まほうつかい: 杖)  mp_bonus: まほうつかい装備はMPが追加で付くことがある
    "oak_staff":    {"name": "かしのつえ", "slot": "weapon", "users": ["mage"], "starter": True,
                     "base": {"atk": 2}},
    "magic_staff":  {"name": "まどうしのつえ", "slot": "weapon", "users": ["mage"], "base": {"atk": 3},
                     "span": {"atk": 7}, "mp_bonus": True},
    "crystal_rod":  {"name": "すいしょうのつえ", "slot": "weapon", "users": ["mage"], "base": {"atk": 4},
                     "span": {"atk": 5, "mp": 3}, "mp_bonus": True},
    "iron_knuckle": {"name": "てっこう", "slot": "weapon", "users": ["monk"], "starter": True,
                     "base": {"atk": 2}, "element": "earth"},
    "steel_knuckle":{"name": "はがねのこて", "slot": "weapon", "users": ["monk"], "base": {"atk": 4},
                     "span": {"atk": 5}, "element": "earth"},
    "spike_knuckle":{"name": "とげのこて", "slot": "weapon", "users": ["monk"], "base": {"atk": 5},
                     "span": {"atk": 7}, "element": "earth"},
    "magic_punch":  {"name": "マジックパンチ", "slot": "weapon", "users": ["monk"],
                     "base": {"atk": 5}, "span": {"atk": 5}, "element": "earth", "attr": MAGIC},
    # あたま(DEF)
    "leather_cap":  {"name": "かわのぼうし", "slot": "head", "users": None, "base": {"df": 1}, "span": {"df": 3}},
    "iron_helm":    {"name": "てつかぶと", "slot": "head", "users": ["hero"], "base": {"df": 2}, "span": {"df": 3}},
    "tsubaari_bo":  {"name": "ツバアリボー", "slot": "head", "users": ["mage"], "base": {"df": 1},
                     "span": {"df": 2}, "mp_bonus": True},
    # からだ(HP+DEF)
    "cloth":        {"name": "ぬののふく", "slot": "chest", "users": None, "starter": True,
                     "base": {"hp": 3, "df": 1}},
    "chain_mail":   {"name": "くさりかたびら", "slot": "chest", "users": ["hero"], "base": {"hp": 4, "df": 2},
                     "span": {"hp": 10, "df": 3}},
    "robe":         {"name": "まどうしのローブ", "slot": "chest", "users": ["mage"], "base": {"hp": 3, "df": 1},
                     "span": {"hp": 8, "df": 2}, "mp_bonus": True},
    "magic_armor":  {"name": "マジックアーマー", "slot": "chest", "users": None, "base": {"hp": 3, "df": 1},
                     "span": {"hp": 8, "df": 2}, "magic_guard": True},
    # あし(DEF+SPD)
    "leather_pants": {"name": "かわのズボン", "slot": "legs", "users": None, "base": {"df": 1, "spd": 1},
                      "span": {"df": 2, "spd": 2}},
    "swift_boots":  {"name": "はやてのくつ", "slot": "legs", "users": None, "base": {"df": 1, "spd": 1},
                     "span": {"df": 1, "spd": 3}},
    # はじめの装備(アップグレードで解放。ドロップしない=starter)
    "starter_pants": {"name": "はじめのズボン", "slot": "legs", "users": None, "starter": True, "base": {"df": 2}},
    "starter_helm":  {"name": "はじめのヘルメット", "slot": "head", "users": None, "starter": True, "base": {"df": 2}},
    # アクセ(ゆびわ): ドロップしない。第4弾「ラン開始のえらぶ」の防具から1つだけ手に入る。ステは無く効果だけ
    "ring_guard":   {"name": "まもりのゆびわ", "slot": "accessory", "users": None, "base": {},
                     "dmg_cut": 0.30, "desc": "うけるダメージ-30%"},
    "ring_rage":    {"name": "いかりのゆびわ", "slot": "accessory", "users": None, "base": {},
                     "rage": 0.05, "desc": "こうげき・とくしゅごとにATK+5%"},
    "ring_phoenix": {"name": "ふしちょうのゆびわ", "slot": "accessory", "users": None, "base": {},
                     "phoenix": 0.25, "desc": "1回だけHP25%でふっかつ"},
    # ドロップするアクセ(だれでも装備可)。ひかえめな数値
    "ring_heal":    {"name": "いやしのゆびわ", "slot": "accessory", "users": None, "base": {}, "drop_acc": True,
                     "regen": 0.05, "desc": "行動のあとHP5%かいふく"},
    "ring_dash":    {"name": "はやがけのゆびわ", "slot": "accessory", "users": None, "base": {}, "drop_acc": True,
                     "lead": 0.10, "desc": "かいしゲージ+10%"},
    "ring_sage":    {"name": "けんじゃのゆびわ", "slot": "accessory", "users": None, "base": {}, "drop_acc": True,
                     "mp_cut": 0.20, "desc": "とくしゅのMP-20%"},
}
# アクセのドロップ: 通常のドロップ(武器/防具)が この確率でアクセに置きかわる(1体1個のルールは同じ)
ACCESSORY_MIX_NORMAL = 0.05   # ふつうの敵
ACCESSORY_MIX_BOSS = 0.175    # 中ボス・ボス
ACCESSORY_RARE_SHARE = 0.20   # アクセのうちレア(まもり/いかり/ふしちょう)の割合(仮)。のこり80%はふつう(いやし/はやがけ/けんじゃ)
LOW_ROLL_CHANCE = 0.35   # 複数ステの防具: この確率で「1つのステだけ」上がる低ロール
MP_BONUS_CHANCE = 0.6    # まほうつかい装備: この確率でMPが追加で付く
MP_BONUS_BASE, MP_BONUS_SPAN = 2, 5
STARTING_EQUIPMENT = {                               # 初期: からだ と ぶき だけ装備
    "hero": {"chest": "cloth", "weapon": "wood_sword"},
    "mage": {"chest": "cloth", "weapon": "oak_staff"},
    "monk": {"chest": "cloth", "weapon": "iron_knuckle"},
}
STAGE_CLEAR_HEAL = 0.4   # ステージクリア→次へ進むとき HP/MP を最大値の40%ずつ回復(上限まで)
SLOW_MULT = 0.9          # まほうつかいの特殊: 次の行動が終わるまでゲージ速度×0.9(SKILLS["ice_ball"]["slow"])
STAGE_START_FREEZE = 0.5 # ステージ開始時「ゲームスタート」表示中はゲージ停止(秒)


def starter_item(item_id: str) -> dict:
    return {"id": item_id, "stats": dict(EQUIPMENT[item_id]["base"])}


def item_name(item) -> str:
    if not item:
        return "なし"
    if item.get("display_name"):
        return item["display_name"]
    return EQUIPMENT[item["id"]]["name"]


def item_stats(item) -> dict:
    return dict(item["stats"]) if item else {}


def can_equip(member_id: str, item) -> bool:
    item_id = item["id"] if isinstance(item, dict) else item
    t = EQUIPMENT.get(item_id)
    if t is None:
        return False
    if t["users"] is None or member_id in t["users"]:
        return True
    # まほうつかい用の杖/ローブ等は、いまの相方(モンク含む)も装備できる。こて・マジックパンチはmonkのみのまま
    if member_id in PARTNER_JOBS and t["users"] == ["mage"]:
        return True
    return False


def drop_pool() -> list:
    """ドロップするテンプレ(初期装備とアクセ以外。レア度はまだ無し=同じ重み)。"""
    return [k for k, v in EQUIPMENT.items() if not v.get("starter") and v["slot"] != "accessory"]


def acc_drop_pool() -> list:
    """ふつうにドロップするアクセ(8%)。"""
    return [k for k, v in EQUIPMENT.items() if v.get("drop_acc")]


def rare_acc_pool() -> list:
    """レアアクセ(2%)。サイクル開始ボーナスの候補 A/B/C と同じもの。"""
    return list(BOON_ACCESSORIES)


def acc_effect(item, key: str, default=0.0):
    """1つの装備個体の効果値。個体にキーがあればそちら(グレートボーナス)、なければテンプレ。"""
    if not item:
        return default
    if key in item and key in GREAT_BONUS_KEYS:
        return item[key]
    return EQUIPMENT[item["id"]].get(key, default)


def item_desc(item) -> str:
    if not item:
        return ""
    parts = []
    base = EQUIPMENT[item["id"]].get("desc", "")
    if base:
        parts.append(base)
    for k in GREAT_BONUS_KEYS:
        if k in item:
            parts.append(GREAT_BONUS_DESC.get(k, k))
    return " / ".join(parts)


def item_element(item) -> str | None:
    """個体の属性、なければテンプレ。攻撃やマークに使う。"""
    if not item:
        return None
    el = item.get("element") or EQUIPMENT[item["id"]].get("element")
    if el in ("", "none", "neutral", None):
        return None
    return el


def item_atk_attr(item) -> str | None:
    if not item:
        return None
    return EQUIPMENT[item["id"]].get("attr")


def item_marks(item) -> list[str]:
    """装備名の横に出すマークのキー(element および attr=MAGIC なら magic)。"""
    if not item:
        return []
    out = []
    el = item_element(item)
    if el and el in ELEMENT_MARK:
        out.append(el)
    if item_atk_attr(item) == MAGIC and "magic" not in out:
        out.append("magic")
    return out


def template_element(item_id: str) -> str | None:
    el = EQUIPMENT[item_id].get("element")
    return None if el in ("", "none", "neutral", None) else el


def roll_item(item_id: str, stage: int, rng) -> dict:
    """装備の個体を作る。数値 = base + round(進行度 × 乱数(0〜span))。インフレは控えめ。"""
    t = EQUIPMENT[item_id]
    prog = (stage - 1) / max(1, MAX_STAGE - 1)
    keys = list(t["base"])
    if len(keys) > 1 and rng.random() < LOW_ROLL_CHANCE:   # 低ロール: 1つのステだけ
        keys = [rng.choice(keys)]
    stats = {}
    for k in keys:
        stats[k] = t["base"][k] + round(prog * rng.uniform(0, t.get("span", {}).get(k, 0)))
    if t.get("mp_bonus") and rng.random() < MP_BONUS_CHANCE:
        stats["mp"] = MP_BONUS_BASE + round(prog * rng.uniform(0, MP_BONUS_SPAN))
    return {"id": item_id, "stats": stats}


# ---- アイテム(スタブ: 所持品は実行中のみ・セーブしない) ----
ITEMS = {"potion": {"name": "やくそう", "heal_hp": 40}, "ether": {"name": "まほうのせいすい", "heal_mp": 15}}

# ---- 経験値 ----
EXP_MAX = 100            # EXPは0〜99を表示。100に達したらレベルアップして100を引く(余りは持ち越し)
MAX_LEVEL = 99


def exp_to_next(level: int) -> int:
    return EXP_MAX


# ---- 第4弾: ラン(サイクル)開始時のボーナス(自動・ランダム) ----
# サイクル = タイトルから始めて、全滅して「タイトルへ」(またはクリア)で終わるまで。コンティニューは同じサイクル。
# 開始時に4カテゴリから1つを均等ランダムで自動決定し、最初から効果あり(開始時に結果を表示)。
BOON_KINDS = ["weapon", "armor", "skill", "passive"]
BOON_KIND_NAMES = {"weapon": "ぶき", "armor": "ぼうぐ", "skill": "スキル", "passive": "パッシブ"}
BOON_WEAPONS = {"hero": ["iron_sword", "steel_axe"], "mage": ["magic_staff", "crystal_rod"],
                   "monk": ["steel_knuckle", "spike_knuckle", "magic_punch"]}  # 候補=ゆうしゃ1本+相方1本(相方はプールから1つ)
BOON_ROLL = 0.35          # ボーナス装備の数値 = base + ceil(span × 0.35)(低ロールなし)。初期装備より強く、終盤ドロップよりは弱め
BOON_MP_BONUS = 3         # まほうつかい用(mp_bonus)は MP+3 が必ず付く
BOON_ARMOR_POOL = ["leather_cap", "iron_helm", "tsubaari_bo", "chain_mail", "robe", "magic_armor",
                   "leather_pants", "swift_boots"]
BOON_ACCESSORIES = ["ring_guard", "ring_rage", "ring_phoenix"]
BOON_ARMOR_CHOICES = 3    # 候補3つ(アクセは最大1つ)→ 1つをランダムで装備できるキャラにランダムで
# パッシブ(パーティ全体・サイクル中ずっと)
PASSIVES = {
    "p_lead":  {"name": "せんせい", "desc": "かいしゲージ50%いじょう/アクセで80%", "lead": 0.50, "lead_acc": 0.80,
                "cap": 0.80},
    "p_guard": {"name": "まもりのはやさ", "desc": "ぼうぎょのあとSPD×1.5(2回)", "mult": 1.5, "turns": 2},
    "p_rally":  {"name": "はいすいのじん", "desc": "HP50%いかでATK×1.3", "hp": 0.50, "mult": 1.3},
    "p_revive": {"name": "きしがえし", "desc": "たおれたときHP10%でふっかつ(1人1回・必ず)", "revive": 0.10},
}
# 第5弾: ステージ10/20クリアでランダムに1つ付く強いパッシブ(ラン中に重複しない。30はラン終了なので付与しない)
RUN_PASSIVE_STAGES = (10, 20)
RUN_PASSIVES = {
    "rp_wipe":   {"name": "不死の契り", "short": "全復活", "desc": "全滅したとき全員を全回復で復活(ランで1回)"},
    "rp_double": {"name": "連撃の心得", "short": "二回行動", "desc": "行動のあと15%でさらにもう1回行動する", "rate": 0.15},
    "rp_evade":  {"name": "見切り", "short": "回避", "desc": "攻撃を25%で回避する", "rate": 0.25},
    "rp_extra":  {"name": "追撃", "short": "追加ダメ", "desc": "通常攻撃のたび、そのダメージの66%を追加で与える", "rate": 0.66},
    "rp_regen3": {"name": "活泉", "short": "3回全快", "desc": "戦闘開始から味方の行動が3回終わると全員のHP/MP全回復(毎戦闘1回)"},
    "rp_levels": {"name": "急成長", "short": "Lv+3", "desc": "受け取ったとき味方全員のレベルが+3"},
    "rp_mp":     {"name": "内なる気", "short": "MP半減", "desc": "とくしゅの消費MPが半分(切り捨て・最低1)"},
}
RAGE_STEP = 0.05          # いかりのゆびわ: こうげき/とくしゅ1回ごとにATK+5%(足し算で重なる。上限なし)


def boon_item(item_id: str) -> dict:
    """えらぶ用の装備個体(固定値)。数値 = base + ceil(span × BOON_ROLL)。mp_bonus なら MP+3。"""
    import math as _m
    t = EQUIPMENT[item_id]
    stats = {k: v + _m.ceil(t.get("span", {}).get(k, 0) * BOON_ROLL) for k, v in t["base"].items()}
    if t.get("mp_bonus"):
        stats["mp"] = BOON_MP_BONUS
    return {"id": item_id, "stats": stats}


# ---- 第4弾: 敵レベルのばらつき(複数体のステージだけ) ----
# ステージの基準レベル = ステージ番号。1体だけのステージとボスは基準のまま
ENEMY_LEVEL_OFFSETS = [(0, 0.35), (1, 0.15), (-1, 0.35), (-2, 0.15)]   # 同じ35% / +1 15% / -1 35% / -2 15%
ENEMY_LEVEL_EXP_MULT = {1: 1.25, 0: 1.0, -1: 0.9, -2: 0.8}               # 30×倍率(四捨五入: 37.5→38)
ENEMY_SCALE_PER_LEVEL = 0.08   # ステージ1〜20の強さ倍率 = 1 + 0.08 × (ステージ-1)(20で×2.52)
ENEMY_SCALE_LATE_JUMP = 1.20   # 21以降: ステージ20時点の倍率にこの係数をかける(一段強くする)
ENEMY_SCALE_LATE = 0.15        # 21以降: さらに1ステージごとに +0.15
ENEMY_LEVEL_STAT_STEP = 0.05   # レベル差1つにつき ±5%(ふつうの敵とおともだけ。中ボス・まおうは対象外)


def enemy_base_exp(stage: int | None = None) -> int:
    """通常の敵1体の基本EXP: 1〜10面は ENEMY_EXP_EARLY(50)、11面以降は ENEMY_EXP(30)。stage省略は ENEMY_EXP。"""
    if stage is not None and stage <= ENEMY_EXP_EARLY_MAX_STAGE:
        return ENEMY_EXP_EARLY
    return ENEMY_EXP


def enemy_exp(offset: int, stage: int | None = None) -> int:
    """EXP = 基本EXP(enemy_base_exp) × レベル差倍率 を四捨五入(0.5は切り上げ)。
    1〜10面: +1=63, 0=50, -1=45, -2=40 / 11面以降(stage省略も): +1=38, 0=30, -1=27, -2=24。"""
    import math as _m
    return int(_m.floor(enemy_base_exp(stage) * ENEMY_LEVEL_EXP_MULT[offset] + 0.5))


# ---- 第4弾: ステージ5の中ボス(ステージ10のまおうを軽くした版) ----
def is_midboss_stage(stage: int) -> bool:
    return stage in MIDBOSS_STAGES


def is_boss_stage(stage: int) -> bool:
    return stage in BOSS_STAGES


# 敵の基礎SPDへの段階倍率。元の基礎値(一律×2する前)にかける。enemy_stage_scale とレベル差は別で、全ステに従来どおりかかる。
ENEMY_SPD_MULT_EARLY = 1.2   # 1〜10面
ENEMY_SPD_MULT_MID = 1.4     # 11〜20面
ENEMY_SPD_MULT_LATE = 1.6    # 21面以降(31面以降も同じ)


def enemy_spd_mult(stage: int) -> float:
    """ステージ帯に応じた敵の基礎SPD倍率。中ボス・大ボスも含む。味方は対象外。"""
    if stage <= 10:
        return ENEMY_SPD_MULT_EARLY
    if stage <= 20:
        return ENEMY_SPD_MULT_MID
    return ENEMY_SPD_MULT_LATE


# 敵SPDの上限(段階倍率をかけたあとの基礎SPD)。戦闘開始時に、バフを除いた味方の実SPD(レベル+装備)から決める。
# 11面以降は上限なし。中ボスAのはやてなど、戦闘中の倍率はこの上限のあとに乗る。
ENEMY_SPD_CAP_EARLY_MAX_STAGE = 5    # 1〜5面
ENEMY_SPD_CAP_LATE_MAX_STAGE = 10    # 6〜10面
ENEMY_SPD_CAP_HERO_PLUS = 3          # 1〜5面: 勇者のSPD + 3
ENEMY_SPD_CAP_PARTY_PLUS = 5         # 6〜10面: パーティ内の最大SPD + 5
HERO_UID = "hero"


def enemy_spd_cap(stage: int, hero_spd: int | None, party_max_spd: int) -> int | None:
    """ステージと味方の基礎SPDから敵のSPD上限を返す。11面以降は None(上限なし)。
    1〜5面で勇者がパーティにいないときは party_max_spd を勇者の代わりに使う。"""
    if stage <= ENEMY_SPD_CAP_EARLY_MAX_STAGE:
        ref = hero_spd if hero_spd is not None else party_max_spd
        return ref + ENEMY_SPD_CAP_HERO_PLUS
    if stage <= ENEMY_SPD_CAP_LATE_MAX_STAGE:
        return party_max_spd + ENEMY_SPD_CAP_PARTY_PLUS
    return None


def enemy_stage_scale(stage: int) -> float:
    """ステージの敵の基礎倍率。1〜20は +8%/段。21以降は一段強くし(×1.20)、そのあと +15%/段。全ステにかかる。"""
    if stage <= 20:
        return 1 + ENEMY_SCALE_PER_LEVEL * (stage - 1)
    return (1 + ENEMY_SCALE_PER_LEVEL * 19) * ENEMY_SCALE_LATE_JUMP + ENEMY_SCALE_LATE * (stage - 20)

MIDBOSS_BY_ELEMENT = {"fire": "salamander", "water": "kraken", "grass": "treant"}   # ステージの属性の tier4 モンスターを大きくする
MIDBOSS_HP_MULT, MIDBOSS_ATK_MULT, MIDBOSS_DF_MULT = 1.5, 1.1, 1.1   # 基準レベルの強さに上乗せ(HPは第5弾で 2.0→1.5。ATK/DEFは1.1のまま)
MIDBOSS_EXP = 200          # 中ボスのEXP(通常の ENEMY_EXP からは計算しない。旧100を2倍)
BOSS_EXP = 100              # 大ボスのEXP(通常の ENEMY_EXP からは計算しない。旧既定50を明示的に100へ)
MIDBOSS_PATTERNS = ["A", "B", "C"]          # ランごとに1つ(各1/3)。サイクルのシードで決まる(コンティニューでも同じ)
MIDBOSS_PATTERN_NAMES = {"A": "はやて", "B": "シールド", "C": "ふっかつ"}
MIDBOSS_ATTR = {"A": PHYS, "B": MAGIC, "C": MAGIC}     # こうげきの属性(ぼうぎょ側もこれ)
MIDBOSS_A_SPD_MULT = 1.15  # A「はやい」: SPD×1.15(仮の数値。1.4だとシミュレーションで越えられなかった)
MIDBOSS_C_ATK_MULT = 0.50   # C: 2回こうげきの回があるので ATK×0.5(仮。1.0だとシミュレーションで越えられなかった)
MIDBOSS_AFTER_SHIELD_SPD = 0.8   # B: シールドの回のあと、次の行動が終わるまでSPD×0.8
MIDBOSS_C_REVIVE_HP = 0.5        # C: ふっかつするおともののHP割合(仮)
MIDBOSS_MINION_LEVEL_2 = -2   # おとも2体なら2体とも-2(固定)。1体なら通常のレベル抽選
MIDBOSS_KNOCKBACK_MULT = 2.0   # Aだけ: ゲージを戻す効果が2倍(ノックバックブレード20%→40%、ゲージブレイク35%→70%)。右端(進み0%)で止まる
MIDBOSS_SLOW_MULT = 3.0        # Aだけ: SPDダウン(スロー)の効き目3倍: 0.9 → 1-0.1×3 = 0.7。下限0.30
MIDBOSS_SPD_FLOOR = 0.30

# ---- 第4弾: コイン(ランをまたいで残る) ----
COIN_MIDBOSS = 1          # 中ボス(5/15/25)をたおす: 毎回+1(ノーダウンのボーナスなし)
COIN_BOSS = 1             # まおう(10/20/30)をたおす: 毎回+1(確定)
COIN_BOSS_FLAWLESS = 1    # 最終ボス(ステージ30)で味方がだれも倒れなかった: +1
COIN_MAX_PER_RUN = 7      # 中ボス3+まおう3+ノーダウン1
INITIAL_COINS = 25            # はじめの所持コイン。新しいメタは25。既存セーブはフラグ付きで1回だけ+25
INITIAL_GRANT_KEY = "initial_grant"  # meta に一度書いたら、リセットしても二度と +25 しない

# ---- 第4弾: アップグレード(コインの使い道・枠組みだけ。ねだんと効果は仮) ----
# ラン開始時に反映(進行中のランには影響しない)。UPGRADES に足すだけで項目を増やせる。
#   tier: 段階式(values[i]=その段階の効果の合計値・置き換え / costs[i]=その段階を買うコイン)
#   once: 1回だけ(cost)。grant={"slot","item"}=ラン開始に全員が装備 / grant={"accessory": True}=ふつうのゆびわ1つをランダムな1人へ
UPGRADE_HP_VALUES = [5, 10, 15]     # 仮: 最大HP +5 / +10 / +15(段階は置き換え。最大でも合計+15)
UPGRADE_HP_COSTS = [3, 3, 3]        # 仮: 各段階3コイン
UPGRADE_LEGS_COST = 3               # 仮: はじめのズボン(DEF+2)
UPGRADE_HEAD_COST = 3               # 仮: はじめのヘルメット(DEF+2)
UPGRADE_ACC_COST = 8                # 仮: はじめのアクセ(ふつうのゆびわをランダムな1人に)
UPGRADE_START_VALUES = [5, 10, 15]  # 仮: 開始ゲージ +5 / +10 / +15%(段階は置き換え。最大でも合計+15)
UPGRADE_START_COSTS = [3, 3, 3]     # 仮: 各段階3コイン
START_POS_CAP = 0.95                # 仮: 開始ゲージの上限(95%。スタートダッシュを足したあとの上限)
# ステータスアップ(全員の基礎値に +1 ずつ・5段階・1段階ごとに同じねだん)。段階式の values は合計値(置き換え)。
UPGRADE_STAT_VALUES = [1, 2, 3, 4, 5]
UPGRADE_ATK_COSTS = [3] * 5         # ATKアップ: 1段階3コイン(合計15)
UPGRADE_SPD_COSTS = [3] * 5         # SPDアップ: 1段階3コイン(合計15)
UPGRADE_DEF_COSTS = [2] * 5         # DEFアップ: 1段階2コイン(合計10)
UPGRADE_FIRST_STRIKE_COST = 15      # 先手(中ボス戦だけ ゆうしゃのゲージ+100%・上限100%=すぐ行動)
UPGRADE_START_SHIELD_COST = 25      # はじめの盾(中ボス・大ボス戦で味方2人にシールド)
STAT_UPGRADE_KEYS = {"up_atk": "atk", "up_spd": "spd", "up_def": "df"}   # アップグレードid → cycle のキー用の能力名
FIRST_STRIKE_POS_BONUS = 1.0        # 中ボス戦の開始ゲージ加算(100%)。pos は 0=行動可能 なので 1.0-100% で上限に張りつく
SHIELD_DMG_RATE = 0.5               # シールド(敵味方共通): 次に受ける攻撃のダメージ×0.5(1枚=1回の攻撃で消える)
UPGRADES = [
    {"id": "hp", "name": "HPアップ", "kind": "tier", "values": UPGRADE_HP_VALUES, "costs": UPGRADE_HP_COSTS,
     "desc": "さいしょの さいだいHP +{v}"},
    {"id": "legs", "name": "はじめのズボン", "kind": "once", "cost": UPGRADE_LEGS_COST,
     "grant": {"slot": "legs", "item": "starter_pants"}, "desc": "さいしょから ズボン(DEF+2)を そうび"},
    {"id": "head", "name": "はじめのヘルメット", "kind": "once", "cost": UPGRADE_HEAD_COST,
     "grant": {"slot": "head", "item": "starter_helm"}, "desc": "さいしょから ヘルメット(DEF+2)を そうび"},
    {"id": "acc", "name": "はじめのアクセ", "kind": "once", "cost": UPGRADE_ACC_COST,
     "grant": {"accessory": True}, "desc": "ゆびわを ランダムな1人に そうび"},
    {"id": "start", "name": "スタートダッシュ", "kind": "tier", "values": UPGRADE_START_VALUES, "costs": UPGRADE_START_COSTS,
     "desc": "かいしゲージ +{v}%"},
    {"id": "up_atk", "name": "ATKアップ", "kind": "tier", "values": UPGRADE_STAT_VALUES, "costs": UPGRADE_ATK_COSTS,
     "desc": "ぜんいんの ATK +{v}"},
    {"id": "up_spd", "name": "SPDアップ", "kind": "tier", "values": UPGRADE_STAT_VALUES, "costs": UPGRADE_SPD_COSTS,
     "desc": "ぜんいんの SPD +{v}"},
    {"id": "up_def", "name": "DEFアップ", "kind": "tier", "values": UPGRADE_STAT_VALUES, "costs": UPGRADE_DEF_COSTS,
     "desc": "ぜんいんの DEF +{v}"},
    {"id": "first_strike", "name": "せんてひっしょう", "kind": "once", "cost": UPGRADE_FIRST_STRIKE_COST,
     "passive": "first_strike", "desc": "中ボスせん ゆうしゃが さきに こうどう"},
    {"id": "start_shield", "name": "はじめの盾", "kind": "once", "cost": UPGRADE_START_SHIELD_COST,
     "passive": "start_shield", "desc": "中ボス・大ボスせん ふたりに盾"},
]


def upgrade_def(uid: str) -> dict:
    return next(u for u in UPGRADES if u["id"] == uid)


def upgrade_max_level(u: dict) -> int:
    return len(u["values"]) if u["kind"] == "tier" else 1


def upgrade_next_cost(u: dict, level: int):
    """次に買うコスト。最大なら None。"""
    if level >= upgrade_max_level(u):
        return None
    return u["costs"][level] if u["kind"] == "tier" else u["cost"]
REVIVE_FREEZE_ACTIONS = 3  # 復活したおともは、ほかのユニット(味方/ボス/ほかのおとも)の行動が3回終わるまでゲージ停止

