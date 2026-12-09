"""敵の強さの調整を1か所に集めたモジュール(ステージ倍率・ボス/中ボス/エリートの補正・ATK×1.25)。

以前は stage.py(ボス倍率・中ボスの HP/ATK/DF/SPD 補正)と entities.py(エリート補正・ATK 倍率)に
同じ形の「ステを掛けて丸める」処理が別々に書かれていた。ここでは StatMods(掛け率+丸め方)に統一する。
丸め方は元のまま: 中ボス=round(銀行丸め)、エリート/ATK倍率=int(x+0.5)。Actor には依存しない(entities から import される)。
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable
from . import data


def _half_up(x: float) -> int:
    return int(x + 0.5)


@dataclass(frozen=True)
class StatMods:
    """ステータスの掛け率。0以下のステ(スケルトンのDEF0など)は 0 のまま、それ以外は最低1。"""
    hp: float = 1.0
    atk: float = 1.0
    df: float = 1.0
    spd: float = 1.0
    rounder: Callable[[float], int] = round

    def apply(self, a):
        """個体にその場で適用して返す。hp は max_hp と一緒に更新する。"""
        for attr, mult in (("max_hp", self.hp), ("atk", self.atk), ("df", self.df), ("spd", self.spd)):
            if mult == 1.0:
                continue
            v = getattr(a, attr)
            if v <= 0:
                continue
            setattr(a, attr, max(1, self.rounder(v * mult)))
        if self.hp != 1.0:
            a.hp = a.max_hp
        return a


# ---- ステージ倍率 ----
def boss_scale(stage: int) -> float:
    """ボス(10/20/30): ステージ10を倍率1.0とした相対値。"""
    return data.enemy_stage_scale(stage) / data.enemy_stage_scale(10)


def elite_scale(stage: int) -> float:
    """エリートは レベル+5 のステージ倍率で生成(ばらつきなし)。"""
    return data.enemy_stage_scale(stage + data.ELITE_LEVEL_BONUS)


def level_scale(stage: int, offset: int) -> float:
    """ふつうの敵の強さ倍率 = ステージ倍率(1+0.10×(ステージ-1)) × (1 + 0.05×レベル差)。"""
    return data.enemy_stage_scale(stage) * (1 + data.ENEMY_LEVEL_STAT_STEP * offset)


# ---- 種類別の補正(定数は呼び出し時に data から読む) ----
def midboss_mods() -> StatMods:
    return StatMods(hp=data.MIDBOSS_HP_MULT, atk=data.MIDBOSS_ATK_MULT, df=data.MIDBOSS_DF_MULT)


def midboss_pattern_mods(pattern: str) -> StatMods | None:
    """パターン別の追加補正: A=SPD上げ / C=ATK下げ(B は無し)。"""
    if pattern == "A":
        return StatMods(spd=data.MIDBOSS_A_SPD_MULT)
    if pattern == "C":
        return StatMods(atk=data.MIDBOSS_C_ATK_MULT)
    return None


def elite_mods() -> StatMods:
    return StatMods(hp=data.ELITE_HP_MULT, atk=data.ELITE_ATK_MULT, df=data.ELITE_DF_MULT,
                    spd=data.ELITE_SPD_MULT, rounder=_half_up)


def apply_enemy_atk_mult(atk: int) -> int:
    """生成の最後にATK×ENEMY_ATK_MULT。0は0のまま。0.5は切り上げ(int(x+0.5))。"""
    if atk <= 0:
        return 0
    return max(1, _half_up(atk * data.ENEMY_ATK_MULT))


def apply_midboss_mods(boss, pattern: str):
    """中ボスの補正を順に適用(HP/ATK/DF → パターンCのATK → 最後にATK×ENEMY_ATK_MULT)。
    パターンAのSPDは、戦闘開始時の敵SPD上限をかけたあとに apply_midboss_a_spd で乗せる。"""
    midboss_mods().apply(boss)
    if pattern == "C":
        midboss_pattern_mods(pattern).apply(boss)
    boss.atk = apply_enemy_atk_mult(boss.atk)
    return boss


def apply_midboss_a_spd(boss):
    """中ボスAのはやて: 基礎SPD(上限適用後)に ×MIDBOSS_A_SPD_MULT。"""
    if boss.spd > 0:
        boss.spd = max(1, round(boss.spd * data.MIDBOSS_A_SPD_MULT))
    return boss


def party_spd_bounds(party) -> tuple[int | None, int]:
    """バフを除いた味方の基礎SPD(レベル+装備込み)。(勇者のSPD or None, パーティ最大)。"""
    members = [p for p in party if getattr(p, "is_player", False)]
    if not members:
        members = list(party)
    party_max = max((p.spd for p in members), default=1)
    hero = next((p for p in members if p.uid == data.HERO_UID), None)
    return (hero.spd if hero is not None else None, party_max)


def apply_enemy_spd_cap(enemies, party, stage: int) -> int | None:
    """戦闘開始時: 各敵の基礎SPDを上限で切り、そのあと中ボスAのはやてを乗せる。上限値を返す(11面以降は None)。"""
    hero_spd, party_max = party_spd_bounds(party)
    cap = data.enemy_spd_cap(stage, hero_spd, party_max)
    for e in enemies:
        if cap is not None:
            e.spd = min(e.spd, cap)
        if getattr(e, "is_midboss", False) and e.pattern == "A":
            apply_midboss_a_spd(e)
    return cap


def apply_elite_stats(a, stage: int):
    """エリート: すでに stage+5 倍率で作った個体に HP×2.5 / ATK×1.3 / SPD×1.3 / DEF×1.2(DEF0は0のまま)。"""
    elite_mods().apply(a)
    a.hp = a.max_hp
    a.is_elite = True
    a.level = stage + data.ELITE_LEVEL_BONUS
    return a
