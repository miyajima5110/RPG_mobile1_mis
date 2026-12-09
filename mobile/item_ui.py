"""装備の見た目(アイコン・属性バッジ・レア度の枠と名前の色・比較ボックス)。mobile/app.py から分けた描画の部品。

MobileGame に混ぜ込んで使う(self.canvas / self.font / self.small / self.big / self.text を前提)。
game/ のロジックは触らない。レア度の判定は game.rarity、色や漢字マークは game.data の表を読むだけ。
"""
from __future__ import annotations
import pygame
from game import data, rarity

STAT_LABEL = data.STAT_LABEL

SLOT_FILLED = (200, 200, 208)                    # 装備あり: 明るいグレーの台(#C8C8D0)
SLOT_EMPTY_BG, SLOT_EMPTY_MARK = (22, 22, 40), (58, 58, 96)   # 装備なし: 濃い藍色のマーク
# 装備マスのアイコン(9x9)。# =色
SLOT_ICONS = {
    "head":   [".........", "...###...", "..#####..", ".#######.", ".#######.", "#########", "#########", ".........", "........."],
    "chest":  ["##.....##", "###...###", "#########", ".#######.", ".#######.", ".#######.", ".#######.", ".#######.", "........."],
    "legs":   [".#######.", ".#######.", ".###.###.", ".###.###.", ".##...##.", ".##...##.", ".##...##.", "###...###", "........."],
    "weapon": ["#.......#", ".#.....#.", "..#...#..", "...#.#...", "....#....", "...#.#...", "..#...#..", ".#.....#.", "#.......#"],
    "sword":  [".......##", "......###", ".....###.", "....###..", "#..###...", ".####....", "..##.....", ".#.#.....", "#........"],
    "staff":  ["......##.", ".....####", "......##.", ".....#...", "....#....", "...#.....", "..#......", ".#.......", "#........"],
    "punch":  ["..##.#...", ".####.#..", ".#..###..", ".##.#.#..", "..#####..", "...###...", "...#.#...", "..#...#..", "........."],
    "accessory": [".........", "...###...", "..#...#..", ".#.....#.", ".#.....#.", ".#.....#.", "..#...#..", "...###...", "........."],
}
ICON_COL = {"head": (110, 80, 50), "chest": (70, 110, 160), "legs": (90, 70, 50), "sword": (90, 100, 120),
            "staff": (130, 80, 40), "punch": (140, 80, 180), "accessory": (200, 160, 40)}


def wrap(s: str, n: int) -> list[str]:
    return [s[i:i + n] for i in range(0, len(s), n)] or [""]


class ItemUIMixin:
    """装備まわりの描画。"""
    def icon(self, name, col):
        key = (name, col)
        if key not in self._icon_cache:
            surf = pygame.Surface((9, 9), pygame.SRCALPHA)
            for yy, row in enumerate(SLOT_ICONS[name]):
                for xx, ch in enumerate(row):
                    if ch == "#":
                        surf.set_at((xx, yy), col)
            self._icon_cache[key] = surf
        return self._icon_cache[key]

    def slot_icon_name(self, slot, item):
        if slot == "weapon" and item:
            users = data.EQUIPMENT[item["id"]]["users"]
            if users == ["mage"]:
                return "staff"
            if users == ["monk"]:
                if item and item.get("id") == "magic_punch":
                    return "punch"
                return "weapon"   # こぶしは汎用の武器マーク
            return "sword"
        return slot

    def rarity_color(self, item, default=(255, 255, 255)):
        r = rarity.item_rarity(item) if item else rarity.NORMAL
        return data.RARITY_FRAME.get(r, default) if r != rarity.NORMAL else default

    def draw_element_badge(self, key, x, y, size=11):
        """1漢字の小さな四角バッジ。土は茶色の枠。"""
        c = self.canvas
        col = data.ELEMENT_MARK_COLORS.get(key, (200, 200, 200))
        pygame.draw.rect(c, (16, 16, 24), (x, y, size, size))
        pygame.draw.rect(c, col, (x, y, size, size), 1)
        self.text(data.ELEMENT_MARK.get(key, "?"), (x + size / 2, y + size / 2), self.small, col, center=True)

    def draw_item_label(self, item, pos, font=None, col=None, prefix="", center=False):
        """装備名 + 属性マーク。レア度があれば名前の色を枠色に合わせる。"""
        font = font or self.small
        name = prefix + (data.item_name(item) if item else "なし")
        col = col or self.rarity_color(item)
        marks = data.item_marks(item) if item else []
        w = font.size(name)[0]
        extra = (12 * len(marks) + (2 if marks else 0))
        x = pos[0] - (w + extra) / 2 if center else pos[0]
        y = pos[1]
        self.text(name, (x, y), font, col)
        for i, key in enumerate(marks):
            self.draw_element_badge(key, x + w + 2 + i * 12, y)

    def draw_slot(self, slot, item, sx, sy):
        """装備1マス(13x13)。なし=濃い藍色のマーク / あり=明るいグレーの台にアイコンが浮いて見える。"""
        c = self.canvas
        if item:
            name = self.slot_icon_name(slot, item)
            pygame.draw.rect(c, (16, 16, 24), (sx - 1, sy - 1, 15, 15))
            pygame.draw.rect(c, SLOT_FILLED, (sx, sy, 13, 13))
            pygame.draw.rect(c, (232, 232, 238), (sx, sy, 13, 2))            # 上のハイライト
            c.blit(self.icon(name, (120, 120, 132)), (sx + 3, sy + 3))       # 影(1px下)
            c.blit(self.icon(name, ICON_COL.get(name, (60, 60, 80))), (sx + 2, sy + 1))   # 浮いたアイコン
            rar = rarity.item_rarity(item)
            if rar in data.RARITY_FRAME:
                pygame.draw.rect(c, data.RARITY_FRAME[rar], (sx - 1, sy - 1, 15, 15), 1)
        else:
            pygame.draw.rect(c, SLOT_EMPTY_BG, (sx, sy, 13, 13))
            pygame.draw.rect(c, (40, 40, 66), (sx, sy, 13, 13), 1)
            c.blit(self.icon(slot, SLOT_EMPTY_MARK), (sx + 2, sy + 2))

    def draw_slots(self, a, x, y):
        """装備5マス(あたま/からだ/あし/ぶき/アクセ)。いまは「装備あり/なし」だけ(等級の色は今後)。"""
        self.text("そうび", (x, y), self.small, (190, 190, 200))
        for k, slot in enumerate(data.SLOTS):
            self.draw_slot(slot, a.equipment.get(slot), x + 40 + k * 16, y)

    def stat_lines(self, item, base=None):
        """装備の数値を [(ラベル, 値, 色)]。base(比べる装備)より高い=緑・低い=赤・同じ=色なし。"""
        st = data.item_stats(item)
        bs = data.item_stats(base) if base is not None else None
        keys = [k for k in data.STATS if k in st or (bs and k in bs)]
        out = []
        for k in keys:
            v = st.get(k, 0)
            col = (255, 255, 255)
            if bs is not None:
                bv = bs.get(k, 0)
                col = (90, 230, 110) if v > bv else (240, 70, 70) if v < bv else (255, 255, 255)
            out.append((STAT_LABEL[k], v, col))
        return out

    def draw_item_box(self, rect, label, item, base=None, dim=False, note=""):
        c = self.canvas
        bx, by, bw, bh = rect
        pygame.draw.rect(c, (0, 0, 0), (bx - 2, by - 2, bw + 4, bh + 4))
        pygame.draw.rect(c, (52, 52, 60) if not dim else (30, 30, 36), (bx, by, bw, bh))
        if item and rarity.item_rarity(item) in data.RARITY_FRAME:
            pygame.draw.rect(c, data.RARITY_FRAME[rarity.item_rarity(item)], (bx, by, bw, bh), 2)
        pygame.draw.rect(c, (16, 16, 24), (bx, by, bw, 24))
        self.text(label, (bx + bw / 2, by + 12), self.font, (255, 220, 80) if not dim else (120, 110, 70), center=True)
        if note:
            self.text(note, (bx + bw / 2, by + 50), self.small, (170, 170, 180), center=True)
            return
        if item:
            slot = data.EQUIPMENT[item["id"]]["slot"]
            self.draw_slot(slot, item, bx + 8, by + 32)
        self.draw_item_label(item, (bx + bw / 2 + 8, by + 38), self.small, center=True)
        if item and data.EQUIPMENT[item["id"]]["slot"] == "accessory":   # アクセ: 数値でなく効果の文
            for k, line in enumerate(wrap(data.item_desc(item), 9)):
                self.text(line, (bx + 8, by + 58 + k * 16), self.small, (230, 235, 255))
            if base and base["id"] == item["id"]:
                self.text("おなじこうか", (bx + bw / 2, by + bh - 16), self.small, (170, 170, 180), center=True)
            return
        for k, (lab, v, col) in enumerate(self.stat_lines(item, base) if item else []):
            yy = by + 58 + k * 22
            self.text(lab, (bx + 12, yy), self.small, (190, 190, 200))
            self.text(str(v), (bx + bw - 14, yy + 7), self.big if k == 0 else self.font, col, center=True)
