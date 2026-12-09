"""ボスの選び方と順番(ステージ10/20/30に出る3体)。run.py と save.py にあった処理を1か所に集めた。

ルール: ランごとに BOSS_IDS 3体を重複なしで並べて、セーブ(cycle["boss_order"])に残す。
 - 並べ替えは非シード乱数(rng を渡せばテスト用に固定できる)
 - 旧セーブで欠けているときは、すでに倒したボス(fought_bosses)を前の枠に残し、残りを後ろへ
"""
from __future__ import annotations
import random
from . import data


def shuffled(rng=None) -> list:
    """ボス3体を重複なしでランダムに並べる(新しいランの最初)。"""
    ids = list(data.BOSS_IDS)
    (rng or random.Random()).shuffle(ids)
    return ids


def is_complete(order) -> bool:
    return isinstance(order, list) and len(order) == len(data.BOSS_IDS) and set(order) == set(data.BOSS_IDS)


def unique_fought(fought) -> list:
    """倒したボスの一覧から、未知のIDと重複を除く(出現順は保つ)。"""
    seen, out = set(), []
    for b in fought or []:
        if b in data.BOSS_IDS and b not in seen:
            out.append(b)
            seen.add(b)
    return out


def ensure(cycle: dict, rng=None) -> list:
    """cycle の boss_order を返す。欠けていれば作って cycle に書き込む。"""
    order = cycle.get("boss_order") or []
    if is_complete(order):
        return list(order)
    fought = unique_fought(cycle.get("fought_bosses"))
    rest = [b for b in data.BOSS_IDS if b not in fought]
    (rng or random.Random()).shuffle(rest)
    order = (fought + rest)[:3]
    for b in data.BOSS_IDS:                      # 足りなければ未使用を足す
        if len(order) >= 3:
            break
        if b not in order:
            order.append(b)
    cycle["boss_order"] = order
    return list(order)


def boss_for_stage(order, stage: int) -> str:
    """このステージ(10/20/30)に出るボス。"""
    return order[data.BOSS_STAGES.index(stage)]


def record_defeat(cycle: dict, boss_id: str) -> None:
    """倒したボスを fought_bosses に記録(重複しない)。"""
    fought = list(cycle.get("fought_bosses") or [])
    if boss_id in data.BOSS_IDS and boss_id not in fought:
        fought.append(boss_id)
        cycle["fought_bosses"] = fought


def sanitize(raw_order) -> list:
    """セーブ読み込み用: 3体そろって重複なしならそのまま、でなければ空(ロード側で作り直す)。"""
    order = [b for b in (raw_order or []) if b in data.BOSS_IDS]
    return order if len(order) == len(data.BOSS_IDS) and len(set(order)) == len(data.BOSS_IDS) else []
