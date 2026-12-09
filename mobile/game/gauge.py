"""モーションゲージを戻す/止める効果と、ボス・中ボスの抵抗(BOSS_GAUGE_RESIST)。battle.py から分けた。"""
from __future__ import annotations
from . import data


def resist(target) -> float:
    """ゲージを戻される量にかかる抵抗。ボス・中ボスだけ半減。"""
    return data.BOSS_GAUGE_RESIST if target.is_boss_class else 1.0


def knock_back(target, amount: float) -> float:
    """ゲージを戻す量(戻した量を返す)。中ボスAは2倍(knockback_mult)、ボス・中ボスは抵抗で半減。右端(1.0)で止まる。"""
    kb = amount * target.knockback_mult
    if target.is_boss_class:
        kb *= resist(target)
    target.pos = min(1.0, target.pos + kb)
    return kb


def trip(target, cap: float = 0.5) -> bool:
    """進みを最大 cap(50%)に。ボス・中ボスは戻し量だけ半分。変化があれば True。"""
    cur = 1.0 - target.pos
    if cur <= cap:
        return False
    red = cur - cap
    if target.is_boss_class:
        red *= resist(target)
    target.pos = 1.0 - (cur - red)
    return True
