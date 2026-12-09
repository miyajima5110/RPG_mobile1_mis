"""戦闘イベント(ビューが再生する記録)。battle.py から分けた小さなデータクラス。"""
from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .entities import Actor


@dataclass
class Event:
    kind: str                 # ready/attack/special/guard/item/damage/heal/buff/knockback/slow/taunt/miss_mp/defeat/win/lose
    actor: Actor | None = None
    target: Actor | None = None
    value: int = 0
    text: str = ""
