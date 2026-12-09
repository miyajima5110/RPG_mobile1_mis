"""Actor(味方/敵共通)。Ursinaに依存しない。"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from . import data
from .enemy_scaling import apply_enemy_atk_mult


@dataclass
class Actor:
    uid: str
    name: str
    is_player: bool
    attr: str = data.PHYS          # 属性(内部のみ): phys / magic / neutral
    element: str = "none"          # 見た目のテーマ(ダメージには関係しない)
    special: str | None = None     # 初期特殊(習得前)/敵の特殊
    color: tuple = (1, 1, 1)
    level: int = 1
    max_hp: int = 1
    max_mp: int = 0
    atk: int = 1
    df: int = 0
    spd: int = 1
    exp_reward: int = 0            # 敵: 倒したときの経験値
    exp: int = 0                   # 味方: 現在の経験値
    hp: int = 1
    mp: int = 0
    is_boss: bool = False
    is_midboss: bool = False       # ステージ5の中ボス(スプライト大きめ)
    is_elite: bool = False         # 通常ステージの単体エリート(赤枠・Lv+5・HP×2.5 / ATK×1.3 / SPD×1.3 / DEF×1.2)
    monster_id: str = ""           # 敵テンプレID(見た目・生成用。味方は空)
    race: str = ""                 # 種族(種族弱点用。味方は空)
    atk_attr: str = ""             # 通常攻撃の属性。空なら attr(BOTH のときは magic)
    covering: object | None = None # かばう対象(Actor)。次の自分の行動開始 or KO まで
    summon_count: int = 0          # 仲間呼びの使用回数(ロード)
    no_bite: bool = False          # ドラゴン: 直前がブレスだったので次は噛みつき不可
    enraged: bool = False
    enrage_used: bool = False      # 激昂は1戦闘1回
    enrage_left: int = 0           # 残りの激昂行動回数(次の行動から数える)
    enrage_specials_used: list = field(default_factory=list)
    pending_enrage: bool = False   # 行動の途中で発火 → 次の行動からカウント
    pattern: str = ""              # 中ボスのパターン A / B / C
    shields: int = 0               # シールドの数(敵味方共通。1枚=次に受ける1回の攻撃のダメージ×0.5で消える)
    turns: int = 0                 # この戦闘で行動した回数(中ボスのパターン用)
    freeze_actions: int = 0        # 復活したおとも: ほかのユニットの行動があと何回終わるまでゲージ停止か
    skills: list = field(default_factory=list)      # 味方: 特殊技スロット(最大3。最初の1つは初期特殊。左から習得順)
    atk_bonus: int = 0                              # 味方: アップグレード「ATKアップ」(基礎ATKに足す・そのランの間ずっと)
    df_bonus: int = 0                               # 味方: アップグレード「DEFアップ」
    spd_bonus: int = 0                              # 味方: アップグレード「SPDアップ」(基礎SPD。敵SPD上限にも反映)
    hp_bonus: int = 0                               # 味方: アップグレード「HPアップ」の最大HPボーナス(そのランの間ずっと)
    skill_grades: dict = field(default_factory=dict)  # 味方: 技の強化段階 {技ID: 1〜3}(無い=強化段階0)
    skill_picks: int = 0                            # 味方: 技えらびを済ませた回数(覚えない/入れ替えも1回に数える)
    # --- 戦闘中の状態 ---
    pos: float = 1.0               # モーションゲージ位置: 1.0=右端(開始) → 0.0=左端(行動可能)
    ready: bool = False            # 左端に到達し行動待ち
    guarding: bool = False         # 防御中(次の行動まで)
    slowed: bool = False           # スロー中(次の行動が終わるまでゲージ×SLOW_MULT)
    buffs: dict = field(default_factory=dict)       # {"def_up": 残り行動回数, ...}
    buff_vals: dict = field(default_factory=dict)   # バフの強さ(強化段階で変わる技用) {"def_up": 2.0, ...}。無いバフは data.BUFF_MULT / REGEN_RATE の標準値
    intent: list = field(default_factory=list)      # 敵: 次に狙う味方(リスト=複数ターゲット)
    plan: str = ""                 # ボス: 次の番の行動プラン(aoe / attack_buff)
    healed: bool = False           # ボス: 1戦1回の回復を使ったか
    equipment: dict = field(default_factory=dict)   # 味方: {slot: 装備個体|None}(キャラごと)
    equip_bonus: dict = field(default_factory=dict)
    passive: str = ""              # 味方: サイクルのパッシブ(p_lead / p_guard / p_rally)
    rage: int = 0                  # いかりのゆびわ: この戦闘(ステージ)で重ねた回数
    run_passives: tuple = ()       # 第5弾: ラン中の強いパッシブ(パーティ共通のIDタプル)
    bonus_action: bool = False     # 二回行動の2回目(この行動では再抽選しない)

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def is_boss_class(self) -> bool:
        """ボスまたは中ボス(ゲージ抵抗・大物ドロップ・名前の色など、まとめて扱う側)。"""
        return self.is_boss or self.is_midboss

    @property
    def drop_source(self) -> str:
        """ドロップのレア度表で使う区分: boss / midboss / normal(エリート単体は normal)。"""
        return "boss" if self.is_boss else "midboss" if self.is_midboss else "normal"

    @property
    def magic_guard(self) -> bool:
        return any(it and data.EQUIPMENT[it["id"]].get("magic_guard") for it in self.equipment.values())

    def reset_gauge(self) -> None:
        self.pos, self.ready = 1.0, False

    # ---- バフ込みの実効値 ----
    @property
    def accessory(self):
        return self.equipment.get("accessory") if self.is_player else None

    def acc(self, key: str, default=0.0):
        """全部位の効果を足し算(指輪とグレート装備が同じ効果なら加算)。"""
        total = 0.0
        if not self.is_player:
            return default
        for it in self.equipment.values():
            if it:
                total += data.acc_effect(it, key, 0.0)
        return total if total else default

    def eff_atk(self) -> int:
        """ATK × (1+0.05×いかり) × 1.3(はいすいのじん: HP50%以下) × 1.25(ATK↑)。最後に切り捨て。"""
        mult = 1.0
        if self.rage:
            mult *= 1 + self.acc("rage") * self.rage
        pr = data.PASSIVES.get(self.passive, {})
        if pr.get("hp") and self.hp <= self.max_hp * pr["hp"]:
            mult *= pr["mult"]
        if self.buffs.get("atk_up"):
            mult *= self.buff_mult("atk_up")
        if self.buffs.get("fight_spirit"):
            mult *= self.buff_mult("fight_spirit")
        if self.enraged:
            mult *= data.DRAGON_ENRAGE_ATK          # 激昂: 基礎ATK×1.25を他バフと掛け算
        if self.buffs.get("elem_atk"):
            mult *= data.BUFF_MULT["elem_atk"]
        return math.floor(self.atk * mult + 1e-9) if mult != 1.0 else self.atk

    def buff_mult(self, key: str) -> float:
        """バフの倍率。技の強化段階でかかった強さがあればそれ、なければ標準値(BUFF_MULT)。"""
        return self.buff_vals.get(key, data.BUFF_MULT[key])

    def grade_of(self, skill: str) -> int:
        return data.clamp_grade(skill, self.skill_grades.get(skill, 0)) if self.is_player else 0

    def mp_cost(self, skill: str) -> int:
        """とくしゅのMP。内なる気(半分)→けんじゃのゆびわ(20%へらす)。きりすて・最低1。free_mp中は0。"""
        if self.buffs.get("free_mp"):
            return 0
        mp = data.SKILLS[skill]["mp"]
        if mp > 0 and "rp_mp" in getattr(self, "run_passives", ()):
            mp = max(1, math.floor(mp * 0.5))
        cut = self.acc("mp_cut")
        return max(1, math.floor(mp * (1 - cut))) if cut and mp > 0 else mp

    def eff_df(self) -> float:
        mult = 1.0
        for k in ("barrier", "def_up"):  # 重ねがけは大きい方だけ(×2 と ×1.5 → ×2)
            if self.buffs.get(k):
                mult = max(mult, self.buff_mult(k))
        if self.buffs.get("fight_spirit"):
            mult *= self.buff_mult("fight_spirit")   # 闘気は掛け算で乗せる(+10%〜)
        if self.enraged:
            mult *= data.DRAGON_ENRAGE_DEF
        if self.buffs.get("elem_def"):
            mult *= data.BUFF_MULT["elem_def"]
        return self.df * mult

    def rel_base(self, ref_spd: float | None = None) -> float:
        """相対の基本SPD = clamp(基本SPD / 戦闘中いちばん速い基本SPD, SPD_REL_MIN, 1.0)。ref省略=自分が基準(1.0)。"""
        my = self.spd * (data.DRAGON_ENRAGE_SPD if self.enraged else 1.0)
        ref = ref_spd if ref_spd else my
        return min(1.0, max(data.SPD_REL_MIN, my / ref)) if ref > 0 else 1.0

    def gauge_speed(self, ref_spd: float | None = None) -> float:
        """毎秒のゲージ進行量 = GAUGE_BASE_RATE × 相対の基本SPD(クランプ) × 倍率(防御・スロー・バフ。クランプのあと)。
        ref_spd = 戦闘中いちばん速い基本SPD(Battleが渡す)。"""
        mult = data.GUARD_SPEED_MULT if self.guarding else 1.0
        if self.is_midboss:              # 中ボス: A=スローの効き目3倍(0.9→0.7) / B=シールドの回のあとSPD×0.8。合計の下限0.30
            down = 1.0
            if self.slowed:
                down *= 1 - (1 - data.SLOW_MULT) * (data.MIDBOSS_SLOW_MULT if self.pattern == "A" else 1)
            if self.buffs.get("mb_slow"):
                down *= data.BUFF_MULT["mb_slow"]
            mult *= max(data.MIDBOSS_SPD_FLOOR, down)
        elif self.slowed:
            mult *= data.SLOW_MULT
        for k in ("spd_up", "self_slow", "guard_spd", "self_haste", "spd_half", "boss_aoe_slow", "water_slow", "elem_spd"):
            if self.buffs.get(k):
                mult *= self.buff_mult(k)
        if self.buffs.get("buff_spd_add"):               # バフを受けた直後: 他倍率の積に +0.10(足し算。1.5→1.6)
            mult += data.BUFF_SPD_ADD
        return data.GAUGE_BASE_RATE * self.rel_base(ref_spd) * mult

    @property
    def knockback_mult(self) -> float:
        """ゲージを戻される効果の倍率(中ボスAだけ2倍)。"""
        return data.MIDBOSS_KNOCKBACK_MULT if self.is_midboss and self.pattern == "A" else 1.0

    def gain_exp(self, amount: int) -> int:
        """経験値加算(EXPは0〜99、100でLvアップして100を引く。余りは持ち越し)。上がったレベル数を返す。"""
        if not self.is_player:
            return 0
        self.exp += max(0, amount)
        ups = 0
        while self.exp >= data.exp_to_next(self.level) and self.level < data.MAX_LEVEL:
            self.exp -= data.exp_to_next(self.level)
            self.level += 1
            ups += 1
        if self.level >= data.MAX_LEVEL:
            self.level, self.exp = data.MAX_LEVEL, min(self.exp, data.EXP_MAX - 1)
        if ups:
            self.apply_stats(self.uid, full_heal=True)   # レベルアップは全回復
        return ups

    def apply_stats(self, member_id: str, full_heal: bool = False) -> None:
        st = data.base_stats(member_id, self.level)
        b = self.equip_bonus
        self.max_hp = st["hp"] + b.get("hp", 0) + self.hp_bonus
        self.max_mp = st["mp"] + b.get("mp", 0)
        self.atk = st["atk"] + b.get("atk", 0) + self.atk_bonus
        self.df = st["df"] + b.get("df", 0) + self.df_bonus
        self.spd = st["spd"] + b.get("spd", 0) + self.spd_bonus
        if full_heal:
            self.hp, self.mp = self.max_hp, self.max_mp
        else:
            self.hp, self.mp = min(self.hp, self.max_hp), min(self.mp, self.max_mp)

    def set_item(self, slot: str, item) -> None:
        self.equipment[slot] = item
        self.equip_bonus = equipment_bonus(self.equipment)
        self.apply_stats(self.uid)


def equipment_bonus(equipment: dict) -> dict:
    """装備 {slot: 個体|None} → ステ加算の合計。"""
    total: dict = {}
    for item in equipment.values():
        for k, v in data.item_stats(item).items():
            total[k] = total.get(k, 0) + v
    return total


def starting_equipment(job: str | None = None) -> dict:
    """初期装備。job で相方(mage/monk…)を決める。"""
    out = {}
    for mid in data.party_ids(job):
        eq = data.STARTING_EQUIPMENT.get(mid, {})
        out[mid] = {slot: (data.starter_item(eq[slot]) if eq.get(slot) else None) for slot in data.SLOTS}
    return out


def make_party(level: int = 1, equipment: dict | None = None, progress: dict | None = None,
               job: str | None = None) -> list[Actor]:
    """味方パーティ(最大2人)。equipment = {member_id: {slot: 個体|None}}(省略時は初期装備)。
    progress = {member_id: {"level", "exp", "skills", "picks", "grades"(省略可)}}(省略時は level 引数・EXP0・技は初期特殊だけ)。
    job = 相方の職業(省略時はまほうつかい)。"""
    equipment = equipment if equipment is not None else starting_equipment(job)
    progress = progress or {}
    party = []
    for mid in data.party_ids(job)[: data.MAX_PARTY]:
        t = data.PARTY_TEMPLATES[mid]
        eq = {slot: None for slot in data.SLOTS}
        eq.update({k: v for k, v in (equipment.get(mid) or {}).items() if k in eq})
        pr = progress.get(mid, {})
        a = Actor(uid=mid, name=t["name"], is_player=True, attr=t["attr"], special=t["special"], color=t["color"],
                  level=pr.get("level", level), exp=pr.get("exp", 0), skills=list(pr.get("skills") or [t["special"]]), skill_picks=pr.get("picks", 0),
                  skill_grades={k: int(v) for k, v in (pr.get("grades") or {}).items() if v},
                  equipment=eq, equip_bonus=equipment_bonus(eq))
        a.apply_stats(mid, full_heal=True)
        party.append(a)
    return party


def _scale_stat(base: int, scale: float) -> int:
    """敵ステの倍率。基本値が0なら常に0(スケルトンのDEF)。それ以外は最低1。"""
    if base <= 0:
        return 0
    return max(1, round(base * scale))


def scale_enemy_spd(base: int, scale: float, stage: int | None = None) -> int:
    """敵SPD: 元の基礎値に段階倍率をかけ、従来の (0.9 + 0.1×scale) で丸める。stage が無いときは段階倍率なし。"""
    band = data.enemy_spd_mult(stage) if stage is not None else 1.0
    return max(1, round(base * band * (0.9 + 0.1 * scale)))


def make_enemy(uid: str, monster_id: str, scale: float, level: int = 1, exp: int | None = None,
               spell_rng=None, apply_atk_mult: bool = True, stage: int | None = None) -> Actor:
    m = data.MONSTERS[monster_id]
    hp = _scale_stat(m["hp"], scale)
    boss = data.is_boss_id(monster_id)
    specials = list(m.get("specials") or ([m["special"]] if m.get("special") else []))
    element = m["element"]
    if m.get("spell_pool"):
        import random as _rnd
        rng = spell_rng if spell_rng is not None else _rnd.Random(0)
        specials = rng.sample(list(m["spell_pool"]), 2)
        element = data.SKILLS[specials[0]].get("element") or element
    special = specials[0] if specials else None
    if m.get("atk_attr"):
        atk_attr = m["atk_attr"]
    elif m["attr"] in (data.PHYS, data.MAGIC):
        atk_attr = m["attr"]
    else:
        atk_attr = data.PHYS
    atk = _scale_stat(m["atk"], scale)
    if apply_atk_mult:
        atk = apply_enemy_atk_mult(atk)
    return Actor(uid=uid, name=m["name"], is_player=False, attr=m["attr"], element=element, special=special,
                 color=m["color"], max_hp=hp, hp=hp, max_mp=m["mp"], mp=m["mp"], atk=atk,
                 df=_scale_stat(m["df"], scale), spd=scale_enemy_spd(m["spd"], scale, stage),
                 exp_reward=data.enemy_base_exp(stage) if exp is None else exp, is_boss=boss, level=level, monster_id=monster_id,
                 race=m.get("race", ""), atk_attr=atk_attr, skills=list(specials))
