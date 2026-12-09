"""装備のレア度(ノーマル/レア/グレート/レジェンド)。data.py に並んでいた判定・倍率・ボーナス付与を、段ごとの小さなクラスに分けた。

  ロール   : roll_tier(source, rng) … 1回の乱数を レジェンド→グレート→レア の順の絶対確率(排他)に当てる
  倍率     : Tier.scale_stats() … RARITY_MULT を int(x+0.5)・最低+1 で掛ける
  レア     : 属性なしの装備だけ RARE_ELEMENT_CHANCE で属性(RARE_ELEMENT_WEIGHTS)をつける
  グレート : アクセサリ効果を半分の強さで1つ(GREAT_BONUS_KEYS から抽選)
  レジェンド: 倍率のみ(固定属性・ロールなし)
乱数を引く順番は元のコードと同じ。確率や倍率の数値は data.py の定数(RARITY_RATES など)を呼び出し時に読む。
"""
from __future__ import annotations
from . import data

NORMAL, RARE, GREAT, LEGEND = data.RARITY_NORMAL, data.RARITY_RARE, data.RARITY_GREAT, data.RARITY_LEGEND
ROLL_ORDER = (LEGEND, GREAT, RARE)         # 抽選の並び(上のレアほど先に切り出す)


class Tier:
    key = NORMAL

    def apply(self, item: dict, rng) -> dict:
        """個体(コピー済み)にレア度を付ける。ノーマルは何もしない。"""
        return item

    def _mark(self, item: dict) -> None:
        item["rarity"] = self.key
        item["stats"] = rarity_apply_stats(item.get("stats") or {}, self.key)


class NormalTier(Tier):
    key = NORMAL


class RareTier(Tier):
    key = RARE

    def apply(self, item, rng):
        self._mark(item)
        if not data.template_element(item["id"]) and rng.random() < data.RARE_ELEMENT_CHANCE:
            item["element"] = pick_rare_element(rng)
        return item


class GreatTier(Tier):
    key = GREAT

    def apply(self, item, rng):
        self._mark(item)
        set_great_bonus(item, rng.choice(list(data.GREAT_BONUS_KEYS)))
        return item


class LegendTier(Tier):
    key = LEGEND

    def apply(self, item, rng):
        self._mark(item)
        return item


TIERS = {t.key: t for t in (NormalTier(), RareTier(), GreatTier(), LegendTier())}


def item_rarity(item) -> str:
    if not item:
        return NORMAL
    r = item.get("rarity") or NORMAL
    return r if r in data.RARITY_NAMES else NORMAL


def rarity_apply_stats(stats: dict, rarity: str) -> dict:
    """倍率。切り上げ寄り(int(x+0.5))、ノーマルより最低+1。"""
    if rarity not in data.RARITY_MULT or not stats:
        return dict(stats)
    mult = data.RARITY_MULT[rarity]
    out = {}
    for k, v in stats.items():
        nv = int(v * mult + 0.5)
        if nv <= v:
            nv = v + 1
        out[k] = nv
    return out


def pick_rare_element(rng) -> str:
    keys, w = zip(*data.RARE_ELEMENT_WEIGHTS.items())
    return rng.choices(list(keys), weights=list(w), k=1)[0]


def set_great_bonus(item: dict, key: str) -> None:
    """グレートボーナス(半分の強さ)を個体に書く。セーブの読み込み検証でも同じ形になる。"""
    item[key] = data.GREAT_BONUS_HALF[key]
    item["great_bonus"] = key


def roll_tier(source: str, rng) -> str:
    """ドロップ元(normal/midboss/boss)の確率表でレア度を1つ決める。乱数は1回。"""
    rates = data.RARITY_RATES.get(source) or data.RARITY_RATES["normal"]
    r0 = rng.random()
    acc = 0.0
    for key in ROLL_ORDER:
        acc += rates.get(key, 0.0)
        if r0 < acc:
            return key
    return NORMAL


def roll_rarity_and_bonus(item: dict, source: str, rng) -> dict:
    """武器/防具ドロップにレア度を付ける。アクセは対象外。treasure乱数列とは別の乱数を渡すこと。
    判定は絶対確率(排他)。レジェンドはボスのみ(RARITY_RATESで0なら出ない)。"""
    tier = TIERS[roll_tier(source, rng)]
    return tier.apply(dict(item), rng)
