"""属性ごとの戦闘効果。以前は battle.py の damage_calc/_hit/_buff/_special に散らばっていた分岐を、属性ごとの小さなクラスに集めた。

  火   : 当たると火傷(ぶつり与ダメージ減・最大HP減)      → FireEffect.on_hit
  水   : 当たるとスロー(水濡れ)                            → WaterEffect.on_hit
  風   : 25%で2回こうげき(各×0.75)/ バフで MP 無料        → WindEffect.can_double / on_buff
  土   : 守備を15%無視(貫通)                               → EarthEffect.pierce
  ほか : バフを受けたときの属性ボーナス(ELEMENT_BUFF_BONUS の表)は基底クラス ElementEffect.on_buff

乱数を引く順番・条件は元のコードと同じ(テストの回帰ゴールデンで確認)。数値は data.py の定数を呼び出し時に読む。
"""
from __future__ import annotations
from . import data
from .events import Event


class ElementEffect:
    key = "none"
    can_double = False          # 2回こうげきの抽選をするか(風だけ)

    def __init__(self, key: str | None = None):
        if key is not None:
            self.key = key

    # --- ダメージ計算 ---
    def pierce(self) -> float:
        """守備にかける倍率(土だけ 1-15%)。"""
        return 1.0

    # --- 2回こうげき ---
    def double_chance(self) -> float:
        return 0.0

    def double_power(self) -> float:
        return 1.0

    double_text = ""

    # --- 当たったあとの追加効果(landed かつ dealt のときだけ呼ばれる) ---
    def on_hit(self, battle, atk, status_tgt) -> list[Event]:
        return []

    # --- 属性つきバフを受けたとき ---
    def on_buff(self, battle, a) -> list[Event]:
        spec = data.ELEMENT_BUFF_BONUS.get(self.key)
        if not spec:
            return []
        battle._buff(a, spec[0], 1)
        return [Event("buff", a, text=f"{a.name}に属性の加護!")]


class FireEffect(ElementEffect):
    key = "fire"

    def on_hit(self, battle, atk, status_tgt):
        if battle.rng.random() < data.BURN_CHANCE:
            battle._buff(status_tgt, "burn", data.BURN_TURNS)
            return [Event("buff", atk, status_tgt, text=f"{status_tgt.name}は火傷した！")]
        return []


class WaterEffect(ElementEffect):
    key = "water"

    def on_hit(self, battle, atk, status_tgt):
        if battle.rng.random() < data.WATER_SLOW_CHANCE:
            battle._buff(status_tgt, "water_slow", 1)
            return [Event("buff", atk, status_tgt, text=f"{status_tgt.name}はずぶぬれで動きがにぶった！")]
        return []


class WindEffect(ElementEffect):
    key = "wind"
    can_double = True
    double_text = "風がうずまきもう一度こうげき！"

    def double_chance(self):
        return data.WIND_DOUBLE_CHANCE

    def double_power(self):
        return data.WIND_DOUBLE_POWER

    def on_buff(self, battle, a):
        if battle.rng.random() < data.WIND_BUFF_FREE_MP_CHANCE:
            battle._buff(a, "free_mp", 1)
            return [Event("buff", a, text=f"{a.name}はMPをつかわずにすむ！")]
        return []


class EarthEffect(ElementEffect):
    key = "earth"

    def pierce(self):
        return 1.0 - data.EARTH_DEF_PIERCE      # 土は常に守備の15%を無視。地響きは 0.5×0.85


_REGISTRY = {e.key: e for e in (FireEffect(), WaterEffect(), WindEffect(), EarthEffect())}


def effect_for(element: str | None) -> ElementEffect:
    """属性名 → 効果クラス。効果のない属性(草・光・闇・なし)は基底クラス(バフ表だけ参照)。"""
    return _REGISTRY.get(element) or ElementEffect(element or "none")
