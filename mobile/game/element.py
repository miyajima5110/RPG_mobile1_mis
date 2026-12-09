"""属性サイクル(定義のみ)。ダメージ計算には接続しない。

6属性サイクル: fire < water < wind < earth < fire、および light <-> dark。
ゲーム内のステージ/モンスターは fire/water/grass/earth/dark を見た目テーマとして使う。
grass はこのサイクルには含まれない(将来フック側では等倍)。

ダメージに効くのは種族弱点 `data.race_weakness_mult` だけ。
こちら `element_weakness_mult` は将来用で、damage_calc からは呼ばない。
"""

ELEMENTS = ("fire", "water", "wind", "earth", "light", "dark")
# 攻撃側属性がこの表の値なら、守備側はその属性に弱い(将来用の倍率)。
ELEMENT_WEAK_TO = {
    "fire": "water",
    "water": "wind",
    "wind": "earth",
    "earth": "fire",
    "light": "dark",
    "dark": "light",
}
ELEMENT_ADV = 1.5  # 将来フック用。damage_calc では未使用


def element_weakness_mult(defender_element: str, attack_element: str | None) -> float:
    """属性サイクルの被ダメージ倍率。未使用フック(damage_calc は呼ばない)。"""
    if not attack_element or attack_element not in ELEMENTS:
        return 1.0
    if ELEMENT_WEAK_TO.get(defender_element) == attack_element:
        return ELEMENT_ADV
    return 1.0
