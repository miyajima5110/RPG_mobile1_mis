"""ステージ生成とシード設計。

- GLOBAL_SEED 固定: 全体マップ(各ステージの属性表示)は毎回同じ。
- 個体モンスター: 戦闘直前に stage 由来シードで生成 (セーブしない)。
- 乱数は必ず random.Random インスタンス。グローバル random は使わない。
- Pythonの hash() は起動ごとに変わるため、sha256 で安定ハッシュ化する。
"""
from __future__ import annotations
import hashlib
import random
from dataclasses import dataclass
from . import data, rarity
from .entities import Actor, make_enemy
from .enemy_scaling import (apply_elite_stats, apply_midboss_mods, boss_scale, elite_scale,
                            level_scale)

GLOBAL_SEED = 20261203


def stable_seed(*parts) -> int:
    """('monster', 3) などから実行環境に依存しない整数シードを作る。"""
    h = hashlib.sha256(":".join(str(p) for p in (GLOBAL_SEED, *parts)).encode()).digest()
    return int.from_bytes(h[:8], "big")


def make_rng(*parts) -> random.Random:
    return random.Random(stable_seed(*parts))


@dataclass(frozen=True)
class StageInfo:
    stage: int
    element: str   # マップ上に表示する属性(セーブしない・固定シードから毎回再計算)
    boss: bool


def build_map() -> list[StageInfo]:
    """全体マップ(ステージ1..10の属性)。固定シードなので毎回同一。"""
    elems = ["fire", "water", "grass"]
    out = []
    for s in range(1, data.MAX_STAGE + 1):
        if data.is_boss_stage(s):
            out.append(StageInfo(s, "dark", True))
        else:
            out.append(StageInfo(s, make_rng("map", s).choice(elems), False))
    return out


def stage_info(stage: int) -> StageInfo:
    return build_map()[stage - 1]


def roll_level_offset(rng: random.Random) -> int:
    """敵1体のレベル差: 同じ35% / +1 15% / -1 35% / -2 15%。"""
    x, acc = rng.random(), 0.0
    for off, w in data.ENEMY_LEVEL_OFFSETS:
        acc += w
        if x < acc:
            return off
    return data.ENEMY_LEVEL_OFFSETS[-1][0]


def midboss_pattern(seed: int, stage: int | None = None) -> str:
    """このラン(サイクル)の中ボスのパターン。サイクルのシードで決まる(1/3ずつ。コンティニューでも同じ)。"""
    return make_rng("midboss_pattern", seed, *([stage] if stage is not None else [])).choice(data.MIDBOSS_PATTERNS)


def fixed_boss_rng(boss_id: str = "demon_king"):
    """テスト用: ボス抽選を1体に固定する。"""
    class _R:
        def choice(self, seq):
            return boss_id if boss_id in seq else seq[0]
        def random(self):
            return 0.0
    return _R()


def _spawn_pool(stage: int, info) -> tuple[list, random.Random]:
    """通常ステージに出る敵の候補。ステージ属性の敵 + 闇の放浪(25%ずつ) + 土の放浪(25%ずつ・別シード)。
    返す rng は "monster" シードで、闇の放浪の抽選に使ったあとの状態(体数・種類・ばらつきの抽選に続けて使う)。"""
    rng = make_rng("monster", stage)
    normal = lambda k, m: m["tier"] <= stage and not data.is_boss_id(k)
    pool = [k for k, m in data.MONSTERS.items() if normal(k, m) and m["element"] == info.element]
    pool += [k for k, m in data.MONSTERS.items()   # 闇の放浪(やみコウモリ・スケルトン等): それぞれ25%
             if normal(k, m) and m["element"] == "dark" and rng.random() < 0.25]
    # 土属性はステージ属性に無いので放浪。別シードにして既存の monster 乱数列はずらさない
    wrng = make_rng("earth_wanderer", stage)
    pool += [k for k, m in data.MONSTERS.items()
             if normal(k, m) and m["element"] == "earth" and wrng.random() < 0.25]
    return pool, rng


def _is_elite_stage(stage: int) -> bool:
    """4以降は別シードで20%がエリート単体。1-3は必ず通常1体。"""
    return stage > 3 and make_rng("elite_single", stage).random() < data.ELITE_SINGLE_CHANCE


def _generate_elite(stage: int, kind: str) -> Actor:
    """エリート単体: レベル+5 の倍率で生成(ばらつきなし) → ENEMY_ATK_MULT のあと HP×2.5 / ATK×1.3 / SPD×1.3 / DEF×1.2。"""
    a = make_enemy("e0", kind, elite_scale(stage), level=stage + data.ELITE_LEVEL_BONUS,
                   exp=data.enemy_exp(0, stage), spell_rng=make_rng("goblin_spells", stage, 0), stage=stage)
    return apply_elite_stats(a, stage)


def generate_enemies(stage: int, pattern: str | None = None, boss_rng=None, boss_id: str | None = None) -> list[Actor]:
    """戦闘直前に個体を生成。ふつうの敵は stage だけで決まる(セーブ不要)。
    ボス(10/20/30): boss_id で指定(本番のランはサイクルの boss_order=重複なしを渡す)。省略時は boss_rng で1体選ぶ。
    第4弾: 複数体のステージは1体ずつレベル差(+1/0/-1/-2)。1体だけのステージとボスは基準レベル(=ステージ番号)。
    強さ倍率 = (1 + 0.08×(ステージ-1)) × (1 + 0.05×レベル差) × 乱数0.9〜1.1。中ボス・ボスはレベル差なし。21面以降は一段強化のうえ +15%/段。
    レベル差の乱数は別シードなので、敵の種類と数は第3弾と同じ(土の放浪は別シード)。"""
    info = stage_info(stage)
    if info.boss or data.is_boss_stage(stage):
        if boss_id is None:
            boss_id = (boss_rng if boss_rng is not None else random.Random()).choice(list(data.BOSS_IDS))
        return [make_enemy("e0", boss_id, boss_scale(stage), level=stage, exp=data.BOSS_EXP, stage=stage)]
    if data.is_midboss_stage(stage):
        return generate_midboss_stage(stage, info, pattern or "A")
    pool, rng = _spawn_pool(stage, info)
    # 通常ステージの体数: 1-3は必ず1体。4以降は別シードで20%エリート単体、80%は2体以上
    elite = _is_elite_stage(stage)
    if stage <= 3 or elite:
        count = 1
    else:
        count = rng.randint(2, 3) if stage >= 21 else rng.randint(2, min(3, max(2, 1 + stage // 3)))
    lrng = make_rng("enemy_level", stage)
    if elite:
        return [_generate_elite(stage, rng.choice(pool))]
    out = []
    for i in range(count):
        kind, var = rng.choice(pool), rng.uniform(0.9, 1.1)
        off = roll_level_offset(lrng) if count > 1 else 0
        out.append(make_enemy(f"e{i}", kind, level_scale(stage, off) * var, level=max(1, stage + off),
                              exp=data.enemy_exp(off, stage), spell_rng=make_rng("goblin_spells", stage, i),
                              stage=stage))
    return out


def generate_bonus_enemies(stage: int, seed: int = 0) -> list[Actor]:
    """休憩所「たたかう」の追加戦: 次の面相当の強さの通常敵(ボス・中ボスにはしない)。

    体数・エリート率・レベル差・経験値は通常ステージと同じ規則で、
    乱数だけ休憩所専用シードにする(次の面の敵構成とは別抽選)。
    """
    info = stage_info(stage)
    rng = make_rng("bonus_monster", seed, stage)
    normal = lambda k, m: m["tier"] <= stage and not data.is_boss_id(k)  # noqa: E731
    pool = [k for k, m in data.MONSTERS.items() if normal(k, m) and m["element"] == info.element]
    pool += [k for k, m in data.MONSTERS.items()
             if normal(k, m) and m["element"] == "dark" and rng.random() < 0.25]
    wrng = make_rng("bonus_earth_wanderer", seed, stage)
    pool += [k for k, m in data.MONSTERS.items()
             if normal(k, m) and m["element"] == "earth" and wrng.random() < 0.25]
    if not pool:  # 属性テーマの敵がいない面(ボス面相当)でも通常敵を出す
        pool = [k for k, m in data.MONSTERS.items() if normal(k, m)]
    elite = stage > 3 and make_rng("bonus_elite_single", seed, stage).random() < data.ELITE_SINGLE_CHANCE
    if elite:
        kind = rng.choice(pool)
        a = make_enemy("e0", kind, elite_scale(stage), level=stage + data.ELITE_LEVEL_BONUS,
                       exp=data.enemy_exp(0, stage),
                       spell_rng=make_rng("bonus_goblin_spells", seed, stage, 0), stage=stage)
        return [apply_elite_stats(a, stage)]
    count = 1 if stage <= 3 else (rng.randint(2, 3) if stage >= 21
                                  else rng.randint(2, min(3, max(2, 1 + stage // 3))))
    lrng = make_rng("bonus_enemy_level", seed, stage)
    out = []
    for i in range(count):
        kind, var = rng.choice(pool), rng.uniform(0.9, 1.1)
        off = roll_level_offset(lrng) if count > 1 else 0
        out.append(make_enemy(f"e{i}", kind, level_scale(stage, off) * var,
                              level=max(1, stage + off), exp=data.enemy_exp(off, stage),
                              spell_rng=make_rng("bonus_goblin_spells", seed, stage, i),
                              stage=stage))
    return out


def generate_midboss_stage(stage: int, info, pattern: str = "A") -> list[Actor]:
    """ステージ5: 中ボス1体(基準レベル・大きめ)+ おとも。パターン A/B=おとも1〜2体(ランダム)、C=かならず2体。
    おとも2体 → 2体ともレベル-2(固定)/ 1体 → 通常のレベル抽選。並びは おとも・中ボス・おとも(中ボスが中央寄り)。
    中ボスは特殊を使わず、こうげきの属性はパターンで固定(A=ぶつり / B,C=まほう)。Cのおともはぶつり1回こうげきのみ。"""
    rng = make_rng("monster", stage)
    lrng = make_rng("enemy_level", stage)
    boss_id = data.MIDBOSS_BY_ELEMENT.get(info.element, "salamander")
    boss = make_enemy("eB", boss_id, data.enemy_stage_scale(stage), level=stage,
                      exp=data.MIDBOSS_EXP, apply_atk_mult=False, stage=stage)
    boss.name = "ヌシ" + boss.name
    boss.is_midboss, boss.pattern = True, pattern
    boss.attr, boss.special, boss.skills = data.MIDBOSS_ATTR[pattern], None, []
    apply_midboss_mods(boss, pattern)        # HP/ATK/DF → パターン別(A=SPD / C=ATK) → 最後に ATK×1.25
    pool = [k for k, m in data.MONSTERS.items()
            if m["tier"] < 4 and m["element"] in (info.element, "dark", "earth") and not data.is_boss_id(k)]
    n = rng.choice([1, 2])
    if pattern == "C":
        n = 2                                                   # Cはかならず2体(-2レベル)
    minions = []
    for i in range(n):
        off = data.MIDBOSS_MINION_LEVEL_2 if n == 2 else roll_level_offset(lrng)
        mid = rng.choice(pool)
        minions.append(make_enemy(f"e{i}", mid, level_scale(stage, off) * rng.uniform(0.9, 1.1),
                                  level=max(1, stage + off), exp=data.enemy_exp(off, stage),
                                  spell_rng=make_rng("goblin_spells", stage, "minion", i),
                                  stage=stage))
    if pattern == "C":
        for m in minions:
            m.attr, m.special, m.skills, m.atk_attr = data.PHYS, None, [], data.PHYS  # おともは ぶつり1回こうげき
    out = [minions[0], boss] + minions[1:]
    for i, a in enumerate(out):
        a.uid = f"e{i}"
    return out


def generate_drops(stage: int, count: int, seed: int = 0, boss_flags: list | None = None,
                   sources: list | None = None) -> list[dict]:
    """勝利後のドロップ: 倒した敵1体につき1個。テンプレ重みは均等。
    アクセ置換: ふつう ACCESSORY_MIX_NORMAL / 中ボス・ボス ACCESSORY_MIX_BOSS (boss_flags)。
    武器/防具のレア度は別シード drop_rarity で付与し、treasure の乱数列(種類と数値)はずらさない。
    sources: "normal" / "midboss" / "boss"(大物)。エリート単体は normal。省略時は boss_flags を midboss 扱い。"""
    rng = make_rng("treasure", stage) if not seed else make_rng("treasure", seed, stage)   # サイクルごとに変わる
    pool, accs, rares = data.drop_pool(), data.acc_drop_pool(), data.rare_acc_pool()
    out = []
    for i in range(max(0, count)):
        boss = bool(boss_flags[i]) if boss_flags and i < len(boss_flags) else False
        if sources and i < len(sources) and sources[i] in data.RARITY_RATES:
            src = sources[i]
        else:
            src = "midboss" if boss else "normal"   # 旧API: 中ボスとボスを区別できないのでレジェンドは出さない
        if rng.random() < (data.ACCESSORY_MIX_BOSS if boss else data.ACCESSORY_MIX_NORMAL):
            rare = rng.random() < data.ACCESSORY_RARE_SHARE
            out.append({"id": rng.choice(rares if rare else accs), "stats": {}})
        else:
            it = data.roll_item(rng.choice(pool), stage, rng)
            it = rarity.roll_rarity_and_bonus(it, src, make_rng("drop_rarity", stage, seed, i))
            out.append(it)
    return out


def battle_rng(stage: int) -> random.Random:
    """戦闘中のダメージ乱数・敵AI用。同じステージ・同じ入力なら同じ展開。"""
    return make_rng("battle", stage)
