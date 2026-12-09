"""相方(モンク)がもらうドロップの名前付け。run.py の _stamp_partner_drop_names と data.is_partner_item を1か所に集めた。

- 魔法つかいの相方: 既存の装備名のまま(display_name を付けない)
- モンクの相方: 相方専用スロット(杖・ローブ・こて等。アクセは除く)のドロップに、MONK_DROP_NAMES から1つ選んで個体に固定する
- 名前の抽選は別シード("partner_drop_name")なので、ドロップの種類や数の乱数列は変わらない
"""
from __future__ import annotations
from . import data
from .stage import make_rng


def is_partner_item(item) -> bool:
    """相方専用スロット(杖・ローブ・こて等)。ゆうしゃ専用・共用は含まない。"""
    item_id = item["id"] if isinstance(item, dict) else item
    t = data.EQUIPMENT.get(item_id)
    if not t or t["users"] is None:
        return False
    users = t["users"]
    return any(u in data.PARTNER_JOBS for u in users) and "hero" not in users


def needs_name(item) -> bool:
    """名前を付ける対象か(相方専用で、アクセではない)。"""
    return bool(item) and is_partner_item(item) and data.EQUIPMENT[item["id"]]["slot"] != "accessory"


def stamp_names(drops: list, job: str, stage: int, seed: int) -> None:
    """ドロップに display_name を付ける。モンク以外は何もしない。"""
    if job != "monk":
        return
    for i, it in enumerate(drops):
        if needs_name(it):
            it["display_name"] = make_rng("partner_drop_name", stage, seed, i).choice(list(data.MONK_DROP_NAMES))
