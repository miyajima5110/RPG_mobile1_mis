"""モンスターのドット絵データ(テキスト)の読み込み・検証・描画。

正本は mobile/monsters.txt(ユーザーが用意したテキスト)。ビルドにそのまま入れ、起動時にここで読む。
書式(1体=1ブロック。ブロックは「名前:」で始まる):
    名前: みずスライム
    サイズ: 12x12            # 12x12 / 16x16 / 24x24
    色:                      # 1文字 = 1色(大文字小文字は別の文字)
    . = 透明
    k = #101018  黒          # #RRGGBB か R,G,B。そのあとのメモは自由
    # = 体色                 # ゲーム側の敵の color
    o = 体の影               # 体色の0.6倍
    絵:
    ............             # 行数・各行の文字数 = サイズ
  色違い: 「名前:」「もとの絵: X」「体色: #RRGGBB」だけのブロック(その絵だけの体色の上書き)。

pygame は描画(render)のときだけ使う。パースと検証は pygame なしで動く(テストしやすいように)。
"""
from __future__ import annotations
import math
import re
import unicodedata
from dataclasses import dataclass, field

SIZES = (12, 16, 24)
MAX_COLORS = 16                       # 透明を除く色の数の上限
SHADE = 0.6                           # 体の影 = 体色 × 0.6(旧パレット方式の o と同じ)
BODY, SHADOW, CLEAR = "体色", "体の影", "透明"
# 画面上の目標サイズ(ゲーム画面 270x480 上のピクセル数)
# TARGET_BACK は味方のうしろ姿(24x24 なら x2 で 48)
TARGET_NORMAL, TARGET_MIDBOSS, TARGET_BOSS, TARGET_BACK = 48, 72, 96, 48

_HEX = re.compile(r"#([0-9A-Fa-f]{6})(?![0-9A-Za-z])")
_RGB = re.compile(r"(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?!\d)")


@dataclass
class Art:
    name: str
    size: int
    rows: list[str]
    colors: dict[str, object]                 # 文字 → (r,g,b) / BODY / SHADOW / None(透明)
    body: tuple | None = None                 # 色違いの体色(この絵だけに効く上書き)
    base: str | None = None                   # 色違いのもとの絵の名前
    line: int = 0


@dataclass
class Issue:
    block: str
    line: int
    msg: str
    fixed: bool = False                       # True=自動で直して取り込んだ
    info: bool = False                        # True=お知らせ(取り込みには影響しない)

    def __str__(self):
        tag = "お知らせ" if self.info else "直した" if self.fixed else "エラー"
        return f"[{tag}] {self.block}(行{self.line}): {self.msg}"


@dataclass
class Result:
    arts: dict[str, Art] = field(default_factory=dict)      # 取り込めた絵(色違いは解決ずみ)
    issues: list[Issue] = field(default_factory=list)
    blocks: list[str] = field(default_factory=list)         # テキストに書かれていた名前(順)

    @property
    def errors(self):
        return [i for i in self.issues if not i.fixed and not i.info]

    @property
    def fixes(self):
        return [i for i in self.issues if i.fixed and not i.info]


def scale_for(size: int, target: int) -> int:
    """目標サイズ ÷ 絵のサイズ に最も近い整数倍(最低1)。ちょうど真ん中(例 72÷16=4.5)は小さいほう(はみ出さない側)。"""
    return max(1, math.ceil(target / size - 0.5))


def _parse_color(value: str):
    """色の表の右辺 → (r,g,b) / BODY / SHADOW / None(透明)。ダメなら ValueError。"""
    v = value.strip()
    if v.startswith(CLEAR):
        return None
    if v.startswith(SHADOW):
        return SHADOW
    if v.startswith(BODY):
        return BODY
    m = _HEX.match(v)
    if m:
        h = m.group(1)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = _RGB.match(v)
    if m:
        rgb = tuple(int(x) for x in m.groups())
        if max(rgb) > 255:
            raise ValueError(f"RGBが255を超えています: {v}")
        return rgb
    raise ValueError(f"色を読めません: {v!r}(#RRGGBB・R,G,B・体色・体の影・透明のどれか)")


def _norm(s: str) -> str:
    """全角の記号・英数字・コロン・スペースを半角にそろえる(NFKC)。"""
    return unicodedata.normalize("NFKC", s)


def parse(text: str) -> Result:
    """テキスト全体を読む。ブロックごとに検証し、取り込めないものは Result.issues(エラー)に残して飛ばす。"""
    res = Result()
    lines = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff").split("\n")
    # --- ブロックに分ける ---
    blocks: list[tuple[int, list[tuple[int, str]]]] = []
    for no, raw in enumerate(lines, 1):
        if _norm(raw).strip().startswith("名前") and re.match(r"\s*名前\s*:", _norm(raw)):
            blocks.append((no, []))
        if blocks:
            blocks[-1][1].append((no, raw))
    raw_arts: dict[str, Art] = {}
    variants: list[tuple[str, str, tuple | None, int]] = []     # (名前, もとの絵, 体色, 行)
    for first, body in blocks:
        name = re.match(r"\s*名前\s*:\s*(.*)", _norm(body[0][1])).group(1).strip()
        label = name or f"(名前なし・行{first})"
        res.blocks.append(label)

        def err(line, msg):
            res.issues.append(Issue(label, line, msg))

        def fix(line, msg):
            res.issues.append(Issue(label, line, msg, fixed=True))

        if not name:
            err(first, "名前が空です"); continue
        if name in raw_arts or any(v[0] == name for v in variants):
            err(first, "同じ名前のブロックが2つあります(あとのほうを無視)"); continue
        size = None; colors: dict[str, object] = {}; rows: list[tuple[int, str]] = []
        base = None; body_col = None; section = "head"; bad = False
        for no, raw in body[1:]:
            if section == "pix":
                if raw.strip(" \t\u3000") == "":
                    section = "end"; continue
                stripped = raw.strip(" \t\u3000")
                norm = _norm(stripped)
                if norm != raw:
                    kinds = []
                    if raw != stripped:
                        kinds.append("行頭・行末の空白")
                    if norm != stripped:
                        kinds.append("全角文字を半角へ")
                    fix(no, "絵の行を直しました: " + "・".join(kinds) + f" ({raw!r} → {norm!r})")
                rows.append((no, norm)); continue
            if section == "end":
                if raw.strip(" \t\u3000") != "":
                    err(no, f"絵のあとに余計な行があります: {raw.strip()!r}"); bad = True
                continue
            n = _norm(raw)
            if n.strip() == "":
                continue
            if section == "col":
                if re.match(r"\s*絵\s*:", n):
                    section = "pix"; continue
                m = re.match(r"\s*(\S)\s*[=＝]\s*(.*)$", raw)
                if not m:
                    err(no, f"色の表の行を読めません: {raw.strip()!r}(例: k = #101018  黒)"); bad = True; continue
                key_raw, val_raw = m.group(1), m.group(2)
                key, val = _norm(key_raw), _norm(val_raw)
                tok_raw = (val_raw.split() or [""])[0]
                if key != key_raw or _norm(tok_raw) != tok_raw or "＝" in raw:
                    fix(no, f"全角の文字を半角にしました: {raw.strip()!r}")
                try:
                    c = _parse_color(val)
                except ValueError as e:
                    err(no, f"'{key}': {e}"); bad = True; continue
                if key in colors:
                    if colors[key] == c:
                        fix(no, f"'{key}' が同じ色で2回書かれていました(1つにしました)")
                    else:
                        err(no, f"'{key}' に2回ちがう色が当てられています"); bad = True
                    continue
                colors[key] = c; continue
            # head
            if re.match(r"\s*色\s*:", n):
                section = "col"; continue
            if re.match(r"\s*絵\s*:", n):
                section = "pix"; continue
            m = re.match(r"\s*サイズ\s*:\s*(\d+)\s*[xX×*]\s*(\d+)\s*$", n)
            if m:
                w, h = int(m.group(1)), int(m.group(2))
                if w != h or w not in SIZES:
                    err(no, f"サイズは 12x12 / 16x16 / 24x24 のどれかです: {w}x{h}"); bad = True
                else:
                    size = w
                continue
            if re.match(r"\s*サイズ\s*:", n):
                err(no, f"サイズを読めません: {raw.strip()!r}"); bad = True; continue
            m = re.match(r"\s*もとの絵\s*:\s*(.+?)\s*$", n)
            if m:
                base = m.group(1); continue
            m = re.match(r"\s*体色\s*:\s*(.*)$", n)
            if m:
                try:
                    c = _parse_color(m.group(1))
                    if not isinstance(c, tuple):
                        raise ValueError("体色には #RRGGBB か R,G,B を書いてください")
                    body_col = c
                except ValueError as e:
                    err(no, str(e)); bad = True
                continue
            err(no, f"読めない行: {raw.strip()!r}"); bad = True
        if bad:
            continue
        if base is not None:                                   # ---- 色違いブロック ----
            if rows or colors or size:
                err(first, "「もとの絵」と、サイズ・色・絵は一緒に書けません"); continue
            variants.append((name, base, body_col, first)); continue
        # ---- 絵のあるブロック: 検証 ----
        if size is None:
            err(first, "サイズがありません"); continue
        if not rows:
            err(first, "絵がありません"); continue
        if len(rows) != size:
            err(rows[0][0], f"行数が{len(rows)}行です(サイズ{size}x{size}なら{size}行)"); continue
        wrong = [(no, len(r)) for no, r in rows if len(r) != size]
        if wrong:
            err(wrong[0][0], "文字数がサイズと合わない行があります: " +
                ", ".join(f"行{no}={n}文字" for no, n in wrong) + f"(サイズ{size}x{size}なら{size}文字)"); continue
        used = {ch for _, r in rows for ch in r}
        undefined = sorted(c for c in used if c not in colors and c != ".")
        if undefined:
            where = next(no for no, r in rows if any(c in r for c in undefined))
            err(where, "色の表にない文字: " + " ".join(f"'{c}'" for c in undefined)); continue
        ncolors = sum(1 for k, v in colors.items() if v is not None)
        if ncolors > MAX_COLORS:
            err(first, f"色が{ncolors}色あります(上限{MAX_COLORS}色・透明は数えない)"); continue
        colors.setdefault(".", None)
        for k in sorted(set(colors) - used - {"."}):
            res.issues.append(Issue(label, first, f"色の表の '{k}' は絵で使われていません(取り込みには影響しません)", info=True))
        raw_arts[name] = Art(name, size, [r for _, r in rows], colors, line=first)
    # --- 色違いを解決 ---
    for name, base, body_col, line in variants:
        drawn = {n: a for n, a in raw_arts.items() if a.base is None}      # 自分の絵をもつブロックだけが「もとの絵」になれる
        src = base if base in drawn else None
        cands: list[str] = []
        if src is None:
            cands = [n for n in drawn if n.endswith(base) or base.endswith(n)]
            if len(cands) == 1:
                src = cands[0]
                res.issues.append(Issue(name, line, f"「もとの絵: {base}」という名前の絵はないので、"
                                        f"名前の末尾が一致する唯一の絵「{src}」を使いました", fixed=True))
        if src is None:
            res.issues.append(Issue(name, line, f"もとの絵「{base}」が存在しません" +
                                    ("(候補が複数: " + "・".join(cands) + ")" if len(cands) > 1 else "")))
            continue
        a = raw_arts[src]
        raw_arts[name] = Art(name, a.size, a.rows, a.colors, body=body_col, base=src, line=line)
    res.arts = raw_arts
    return res


def check_names(res: Result, game_names: set[str]) -> list[Issue]:
    """ゲームのモンスター名と突き合わせる。ゲームにない名前の絵は取り除く。"""
    out = []
    for name in list(res.arts):
        if name not in game_names:
            a = res.arts.pop(name)
            out.append(Issue(name, a.line, "ゲームのモンスターにない名前です(使いません)"))
    res.issues.extend(out)
    return out


def palette(art: Art, body_color) -> dict:
    """文字 → (r,g,b)。体色は(色違いの上書き > ゲーム側の color)。影は体色×0.6。透明は入れない。"""
    col = tuple(art.body or body_color)
    shade = tuple(int(c * SHADE) for c in col)
    pal = {}
    for k, v in art.colors.items():
        if v is None:
            continue
        pal[k] = col if v == BODY else shade if v == SHADOW else v
    return pal


def render(art: Art, body_color, target: int):
    """絵 → 目標サイズ(target)に最も近い整数倍に拡大した Surface(nearest・ドット感を維持)。"""
    import pygame
    pal = palette(art, body_color)
    s = pygame.Surface((art.size, art.size), pygame.SRCALPHA)
    for y, row in enumerate(art.rows):
        for x, ch in enumerate(row):
            c = pal.get(ch)
            if c is not None:
                s.set_at((x, y), c)
    k = scale_for(art.size, target)
    return pygame.transform.scale(s, (art.size * k, art.size * k))


def load(path, game_names: set[str] | None = None) -> Result:
    """ファイルを読む。読めない・壊れていてもゲームは止めない(絵は空・issues にエラーを残す)。"""
    try:
        with open(path, encoding="utf-8") as f:
            res = parse(f.read())
    except OSError as e:
        res = Result(); res.issues.append(Issue("(ファイル)", 0, f"読めません: {e}"))
    if game_names is not None:
        check_names(res, game_names)
    return res
