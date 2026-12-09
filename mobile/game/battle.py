"""ATB「モーションゲージ」戦闘ロジック。Ursina非依存・ヘッドレスでテスト可能。

ゲージ: pos=1.0(右端)から SPD比例で 0.0(左端)へ進む。左端に着いたら行動可能。
開始時: SPD順(密な順位)に 30%, 30-30/N%, … 進んだ位置から(data.START_LEAD)。
 - 味方: ready になり command() を待つ
 - 敵  : 即座に簡易AIで行動(ボスは1ターンに2回ぶん行動)
行動後は右端へリセット。ビューは update()/command() が返す Event を再生するだけ。

ターン制のテンポ: 誰かが左端に着いたら全員のゲージが止まる。
 - 味方が着いた: command() が来るまで全員停止(誰も動かない)
 - 敵が着いた  : その場で行動し、行動後に全員のゲージが再開
 - update() は「最初の行動(または味方の到着)」までで打ち切って返す(残りの dt は捨てる)

属性(内部のみ): ぶつり/まほう。違う属性の相手には ×ATTR_ADV(1.25)。同じなら×1。
バフは「行動回数」で数える。かけた行動そのものでは減らない。
"""
from __future__ import annotations
import math
import random
from . import data, gauge
from .element_effects import effect_for
from .entities import Actor, make_enemy
from .enemy_scaling import apply_enemy_spd_cap
from .events import Event

ATTACK, SPECIAL, GUARD, ITEM = "attack", "special", "guard", "item"
STEP = 1 / 60  # ゲージ更新の最大刻み(フレームが粗くても順序が崩れない)


def attr_mult(attack_attr: str, defender_attr: str) -> float:
    """属性の相性。ぶつり⇔まほう は有利。BOTH(ぶつり+まほう)は相手に有利な方が使われる。"""
    if defender_attr not in (data.PHYS, data.MAGIC) or attack_attr not in (data.PHYS, data.MAGIC, data.BOTH):
        return 1.0
    if attack_attr == data.BOTH or attack_attr != defender_attr:
        return data.ATTR_ADV
    return 1.0


class Battle:
    def __init__(self, party: list[Actor], enemies: list[Actor], rng: random.Random,
                 cycle: dict | None = None, on_change=None, stage: int | None = None):
        assert 1 <= len(party) <= data.MAX_PARTY, "パーティは最大2人"
        self.party, self.enemies, self.rng = party, enemies, rng
        self.ready_queue: list[Actor] = []
        self.result: str | None = None   # None / "win" / "lose"
        self.barrier: dict | None = None # マジックバリア {"caster": Actor, "left": 残り行動回数, "fresh": bool}
        self._fresh: set = set()         # この行動中にかけた/かけ直したバフ (id(actor), key) → このターンは減らさない
        self.cycle = cycle if cycle is not None else {}   # サイクル状態(ふしちょうのゆびわを使ったか など)
        self.on_change = on_change       # サイクル状態が変わったら呼ぶ(セーブ用)
        self.selected: Actor | None = None   # プレイヤーがタップでえらんだ敵(単体こうげき/わざの狙い)
        self.ally_down = False           # この戦闘で味方がHP0になったか(復活しても True)
        self._revived_now: set = set()   # いまの行動でふっかつさせた敵(その行動の終わりではカウントしない)
        self.party_actions = 0           # この戦闘で味方が行動を終えた回数(活泉)
        self.regen3_done = False
        self._in_wind_extra = False      # 風の追加撃の最中(連鎖しない)
        self._shield_spent: set = set()  # 1回の攻撃(連撃・追撃・風の2撃目を含む)で、すでにシールドを使った相手(id)
        # stage を明示したときだけ敵SPD上限をかける(単体テストは省略時に上限なし。本番とゴールデンは必ず渡す)
        self.stage = 1 if stage is None else stage
        self.enemy_spd_cap = apply_enemy_spd_cap(self.enemies, self.party, stage) if stage is not None else None
        pas = tuple(self.cycle.get("run_passives") or ())
        for a in self.actors:
            a.reset_gauge(); a.guarding = False; a.slowed = False
            a.buffs = {}; a.buff_vals = {}; a.intent = []; a.plan = ""; a.healed = False; a.rage = 0; a.turns = 0; a.freeze_actions = 0; a.shields = 0   # いかりはステージごとにリセット
            a.bonus_action = False
            a.covering = None; a.no_bite = False; a.enraged = False; a.enrage_used = False
            a.enrage_left = 0; a.enrage_specials_used = []; a.pending_enrage = False; a.summon_count = 0
            a.dk_next_magic = False
            a._base_max_hp = a.max_hp   # 火傷の最大HP減は戦闘終了で戻す
            if a.is_player:
                a.run_passives = pas
        self._initial_positions()
        self._apply_start_passives()
        for e in self.enemies:           # 敵は動き出す時点で次の狙いを決める(吹き出しで予告)
            self._pick_intent(e)

    def _apply_start_passives(self) -> None:
        """アップグレードのパッシブ(サイクルに保存したフラグ)。開始位置のあとにかける。
        せんてひっしょう: 中ボス戦だけ、ゆうしゃのゲージ+100%(上限100%=すぐ行動できる)。
        はじめの盾: 中ボス・大ボス戦で、生きている味方全員にシールド1枚。"""
        cyc = self.cycle or {}
        mid = any(e.is_midboss for e in self.enemies)
        big = any(e.is_boss for e in self.enemies)
        if cyc.get("first_strike") and mid:
            for a in self.party:
                if a.alive and a.uid == data.HERO_UID:
                    a.pos = max(0.0, a.pos - data.FIRST_STRIKE_POS_BONUS)
        if cyc.get("start_shield") and (mid or big):
            for a in self.party:
                if a.alive:
                    a.shields = 1

    def _initial_positions(self) -> None:
        """開始位置: 全員(味方+敵)をSPDの高い順に並べ、step = 30%/N(N=人数)。
        いちばん速いキャラは30%進んだ位置、順位が1つ下がるごとに step ずつ少なく(30 - step×順位)。
        SPDが同じなら同じ位置(密な順位: 30,30,20… ではなく 1位,1位,2位…)。"""
        live = [a for a in self.actors if a.alive]
        if not live:
            return
        step = data.START_LEAD / len(live)
        speeds = sorted({a.spd for a in live}, reverse=True)
        for a in live:
            a.pos = 1.0 - (data.START_LEAD - step * speeds.index(a.spd))
        for a in self.party:             # 第4弾: パッシブ「せんせい」/ はやがけのゆびわ
            if not a.alive:
                continue
            pr = data.PASSIVES.get(a.passive, {})
            if pr.get("lead"):           # せんせい: アクセそうび中=80%(基本30%+50%) / なし=max(順位の位置, 50%)
                lead = pr["lead_acc"] if a.accessory else pr["lead"]
                a.pos = min(a.pos, 1.0 - lead)
            if a.acc("lead"):            # はやがけのゆびわ: さらに+10%
                a.pos = max(0.0, a.pos - a.acc("lead"))
            if pr.get("cap"):            # せんせい持ちは開始80%が上限
                a.pos = max(a.pos, 1.0 - pr["cap"])
        bonus = (self.cycle or {}).get("start_bonus", 0) / 100.0          # スタートダッシュ: 通常の開始ルールのあとで足す
        if bonus:
            for a in self.party:
                if a.alive:
                    a.pos = max(1.0 - data.START_POS_CAP, a.pos - bonus)  # 上限95%(仮)

    # ---------- 状態 ----------
    @property
    def run_passives(self) -> tuple:
        return tuple(self.cycle.get("run_passives") or ())

    @property
    def actors(self) -> list[Actor]:
        return self.party + self.enemies

    @property
    def current(self) -> Actor | None:
        """コマンド入力待ちの味方(先頭)。"""
        return self.ready_queue[0] if self.ready_queue and self.result is None else None

    def alive(self, side: list[Actor]) -> list[Actor]:
        return [a for a in side if a.alive]

    def ref_spd(self) -> float:
        """ゲージの基準 = 戦闘にいる(生きている)中でいちばん速い基本SPD。"""
        return max((a.spd * (data.DRAGON_ENRAGE_SPD if a.enraged else 1.0) for a in self.actors if a.alive), default=1)

    def gauge_speed(self, a: Actor) -> float:
        return a.gauge_speed(self.ref_spd())

    # ---------- 時間経過 ----------
    def update(self, dt: float) -> list[Event]:
        events: list[Event] = []
        if self.ready_queue:             # 味方がコマンド待ち → 全員停止
            return events
        while dt > 1e-9 and self.result is None:
            step = min(dt, STEP)
            dt -= step
            arrived = []
            ref = self.ref_spd()
            for a in self.actors:
                if not a.alive or a.ready or a.freeze_actions > 0:   # 復活直後のおともは止まったまま
                    continue
                a.pos -= a.gauge_speed(ref) * step * data.GAUGE_ANIM_SPEED  # 見た目の速さだけ(全員同じ倍率)
                if a.pos <= 0:
                    arrived.append(a)
            # 同一ステップで複数到達 → より行き過ぎた(=速い)方が先。同値ならSPD高い方
            arrived.sort(key=lambda a: (a.pos, -a.spd))
            for a in arrived:
                if self.result is not None or not a.alive:
                    continue
                a.pos, a.ready = 0.0, True
                if a.is_player:
                    self.ready_queue.append(a)
                    events.append(Event("ready", a))
                else:
                    events += self._enemy_act(a)
            if arrived:                  # 誰かが左端に着いた → ここで止めてビューに行動を見せる
                break
        return events

    # ---------- 狙いの選択(タップ) ----------
    def can_select(self) -> bool:
        """敵が2体以上生きているときだけ、タップで狙いをえらべる。"""
        return self.result is None and len(self.alive(self.enemies)) >= 2

    def select(self, target: Actor | None) -> bool:
        if target is None or target.is_player or not target.alive or target not in self.enemies or not self.can_select():
            return False
        self.selected = target
        return True

    @property
    def selected_target(self) -> Actor | None:
        """えらんだ敵。まだ無い/倒れた → いちばん左の生きている敵(すぐ白い枠が出る)。"""
        if self.selected is None or not self.selected.alive:
            live = self.alive(self.enemies)
            self.selected = live[0] if live else None
        return self.selected

    def revive_enemy(self, e: Actor, hp_rate: float = 0.5, in_action: bool = False) -> list[Event]:
        """倒れた敵(おとも)を復活。ゲージは右端で、ほかのユニットの行動が3回終わるまで止まる。
        (ボスの2回行動のターンは1回の行動として数える)"""
        if e.alive or e not in self.enemies or self.result is not None:
            return []
        e.hp = max(1, math.ceil(e.max_hp * hp_rate))
        e.reset_gauge(); e.slowed = False; e.buffs = {}
        e.freeze_actions = data.REVIVE_FREEZE_ACTIONS
        if in_action:                    # ふっかつさせた行動そのものは「あとの行動」に数えない
            self._revived_now.add(id(e))
        self._pick_intent(e)
        return [Event("heal", e, e, e.hp, f"{e.name}がふっかつした!")]

    # ---------- 特殊技 ----------
    def specials(self, actor: Actor) -> list[str]:
        """使える特殊技(スロットの中身。味方は初期特殊+習得した技)。敵は特殊が1つ。"""
        if actor.skills:
            return list(actor.skills)
        return [actor.special] if actor.special else []

    def can_special(self, actor: Actor, skill: str | None = None) -> bool:
        sp = self.specials(actor)
        skill = skill or (sp[0] if sp else None)
        return bool(skill) and skill in sp and actor.mp >= actor.mp_cost(skill)

    # ---------- コマンド ----------
    def command(self, cmd: str, target: Actor | None = None, item_id: str | None = None,
                skill: str | None = None) -> list[Event]:
        actor = self.current
        if actor is None:
            return []
        if cmd == SPECIAL:
            sp = self.specials(actor)
            skill = skill or (sp[0] if sp else None)
            if not self.can_special(actor, skill):
                return [Event("miss_mp", actor, text="MPがたりない!")]   # 行動は消費しない
        if cmd in (ATTACK, SPECIAL):
            if not (target and target.alive and not target.is_player):
                target = self.selected_target or self._first_alive(self.enemies)   # タップでえらんだ敵 → なければ先頭
        self.ready_queue.pop(0)
        before = self._begin_turn(actor)
        events = self._perform(actor, cmd, target, item_id, skill)
        if cmd in (ATTACK, SPECIAL) and actor.acc("rage"):      # いかりのゆびわ: 行動のあとATK+5%を重ねる
            actor.rage += 1
        if cmd == GUARD and data.PASSIVES.get(actor.passive, {}).get("turns"):   # まもりのはやさ
            pr = data.PASSIVES[actor.passive]
            self._buff(actor, "guard_spd", pr["turns"])
        events += self._end_turn(actor, before)
        events += self._maybe_double(actor)
        return events + self._check_end()

    # ---------- 内部: ターン ----------
    def _begin_turn(self, actor: Actor) -> dict:
        self._shield_spent.clear()      # 行動が変わったので、シールドの「1回の攻撃」を数え直す
        actor.guarding = False          # 防御は「次の行動」で解除
        if actor.covering is not None:  # かばうは次の自分の行動開始で終わる
            actor.covering = None
            actor.buffs.pop("cover", None)
        if actor.pending_enrage:
            actor.pending_enrage = False
            actor.enraged = True
            actor.enrage_left = data.DRAGON_ENRAGE_TURNS
        # 行動前から持っていたバフは「この行動でかけたもの」ではない。期限はこの行動の終わりに1減る。
        self._fresh = {t for t in self._fresh if t[0] != id(actor)}
        return dict(actor.buffs)

    def _end_turn(self, actor: Actor, before: dict) -> list[Event]:
        events: list[Event] = []
        rate = (actor.buff_vals.get("regen", data.REGEN_RATE) if before.get("regen") else 0) + actor.acc("regen")   # リジェネ15% + いやしのゆびわ5%
        if rate and actor.alive and actor.is_player:     # 行動のあとかいふく
            heal = min(actor.max_hp - actor.hp, math.ceil(actor.max_hp * rate))
            if heal > 0:
                actor.hp += heal
                events.append(Event("heal", actor, actor, heal, f"{actor.name}のHPが{heal}かいふく"))
        if before.get("poison") and actor.alive:         # どく: 自分の行動のあと、最大HPの5%(切捨て・最低1)。KOあり
            dmg = max(1, math.floor(actor.max_hp * data.POISON_RATE))
            evs, _ = self._deal_damage(actor, actor, dmg, kind="poison",
                                       text=f"{actor.name}は どくで {dmg}ダメージ!")
            events += evs
        if actor.enraged:
            actor.enrage_left -= 1
            if actor.enrage_left <= 0:
                actor.enraged = False
                events.append(Event("buff_end", actor, text=f"{actor.name}の激昂がおさまった!"))
        for k, v in before.items():     # この行動の前からあったバフだけ1回減らす(かけ直しは減らさない)
            if k == "barrier" or k in data.BATTLE_BUFFS or (id(actor), k) in self._fresh or k not in actor.buffs:
                continue                # バリア/戦闘中バフは回数で減らない。かけ直し(_fresh)も減らさない
            if actor.buffs[k] <= 1:
                actor.buffs.pop(k, None)
                if k == "burn" and actor.alive:
                    cut = max(1, math.floor(actor.max_hp * data.BURN_MAXHP_CUT))
                    actor.max_hp = max(1, actor.max_hp - cut)
                    actor.hp = min(actor.hp, actor.max_hp)
                    events.append(Event("buff_end", actor, value=cut, text=f"{actor.name}の火傷が消え、最大HPが{cut}下がった!"))
            else:
                actor.buffs[k] -= 1
        self._fresh = set()
        if self.barrier and self.barrier["caster"] is actor:             # バリアは術者の行動回数で数える
            if self.barrier["fresh"]:
                self.barrier["fresh"] = False
            else:
                self.barrier["left"] -= 1
                if self.barrier["left"] <= 0:
                    self._clear_barrier()
                    events.append(Event("buff_end", actor, text="マジックバリアがきえた"))
        for o in self.actors:           # 復活したおとものゲージ停止: ほかのユニットの行動が1回終わるごとに-1
            if o is not actor and o.freeze_actions > 0 and id(o) not in self._revived_now:
                o.freeze_actions -= 1   # 0になった瞬間から動き出す
        self._revived_now = set()
        actor.slowed = False            # スローは「自分の次の行動が終わったら」解除
        actor.reset_gauge()
        if not actor.is_player and self.result is None and actor.alive:
            self._pick_intent(actor)    # 右端から動き出す時点で次の狙いを決める
        if actor.is_player:
            self.party_actions += 1
            events += self._maybe_regen3()
        return events

    def _maybe_regen3(self) -> list[Event]:
        """活泉: 味方の行動が3回終わったあと、生存者のHP/MPを全回復(その戦闘1回)。"""
        if self.regen3_done or "rp_regen3" not in self.run_passives or self.party_actions < 3:
            return []
        self.regen3_done = True
        ev = []
        for p in self.alive(self.party):
            p.hp, p.mp = p.max_hp, p.max_mp
            ev.append(Event("heal", p, p, p.hp, f"{p.name}のHPとMPが 全回復!"))
        ev.append(Event("buff", text="活泉が みなを いやした!"))
        return ev

    def _maybe_double(self, actor: Actor) -> list[Event]:
        """連撃の心得: 味方の行動のあと15%で続けてもう1回(その2回目では再抽選しない)。"""
        if self.result is not None or not actor.alive or not actor.is_player:
            actor.bonus_action = False
            return []
        rate = (data.RUN_PASSIVES.get("rp_double") or {}).get("rate", 0)
        if "rp_double" in self.run_passives and not actor.bonus_action and self.rng.random() < rate:
            actor.bonus_action = True
            actor.pos, actor.ready = 0.0, True
            if actor not in self.ready_queue:
                self.ready_queue.insert(0, actor)
            return [Event("buff", actor, text=f"{actor.name}は つづけて うごける!")]
        actor.bonus_action = False
        return []

    def _buff(self, a: Actor, key: str, n: int, element: str | None = None, val: float | None = None) -> list:
        a.buffs[key] = n
        if val is None:
            a.buff_vals.pop(key, None)                # 標準の強さ
        else:
            a.buff_vals[key] = val                    # 技の強化段階で決まった強さ
        self._fresh.add((id(a), key))
        ev = []
        if key not in data.DEBUFF_KEYS and key != "buff_spd_add":
            self._refresh_buff_spd(a)                 # 有益なバフを受けた側: 次の行動終了まで SPD 積に +0.10
        if element:
            ev += self._apply_element_buff(a, element)
        return ev

    def _refresh_buff_spd(self, a: Actor) -> None:
        """複数のバフが行動前に来ても +0.10 は重ならず、期間だけやり直す。"""
        a.buffs["buff_spd_add"] = 1
        self._fresh.add((id(a), "buff_spd_add"))

    def _clear_barrier(self) -> None:
        for p in self.party:
            p.buffs.pop("barrier", None)
            p.buff_vals.pop("barrier", None)
        self.barrier = None

    # ---------- 内部: 行動 ----------
    def _attack_attr(self, actor: Actor, base_attr: str) -> str:
        """ゆうしゃはATK×1.25(エンチャント)中、ぶつり+まほう扱い(相手に有利な方)。"""
        if actor.uid == "hero" and actor.is_player and actor.buffs.get("atk_up"):
            return data.BOTH
        return base_attr

    def _resolve_attack(self, actor, targets, power, attr, element=None, allow_cover=False,
                        extra_guard=1.0, def_mult=1.0) -> list:
        """通常攻撃などの実ヒット。風属性は25%で2回とも×0.75（連鎖なし）。"""
        events: list = []
        double = self._roll_double(element)
        scale = 1.0
        if double:
            scale = effect_for(element).double_power()
            events.append(Event("buff", actor, text=effect_for(element).double_text))
        for t in list(targets):
            if t:
                events += self._hit(actor, t, power * scale, attr, element=element,
                                    allow_cover=allow_cover, extra_guard=extra_guard, def_mult=def_mult)
        if double:
            self._in_wind_extra = True
            foes = self.enemies if actor.is_player else self.party
            if len(targets) == 1:
                t = targets[0]
                if t is None or not t.alive:
                    live = self.alive(foes)
                    nxt = [self.rng.choice(live)] if live else []
                else:
                    nxt = [t]
            else:
                nxt = list(self.alive(foes))
            for t in nxt:
                events += self._hit(actor, t, power * scale, attr, element=element,
                                    allow_cover=allow_cover, extra_guard=extra_guard, def_mult=def_mult)
            self._in_wind_extra = False
        return events

    def _roll_double(self, element: str | None, enabled: bool = True) -> bool:
        """2回こうげきの抽選(風だけ)。追加撃の最中は引かない。乱数は条件が揃ったときだけ1回引く。"""
        eff = effect_for(element)
        return bool(eff.can_double and enabled and not self._in_wind_extra
                    and self.rng.random() < eff.double_chance())

    def _apply_knockback(self, target: Actor, amount: float) -> float:
        """ゲージを戻す量。ボス・中ボスは BOSS_GAUGE_RESIST で半減。(gauge.py)"""
        return gauge.knock_back(target, amount)

    def _apply_trip_gauge(self, target: Actor) -> bool:
        """進みを最大50%に。ボス・中ボスは戻し量だけ半分。変化があれば True。(gauge.py)"""
        return gauge.trip(target)

    def _perform(self, actor: Actor, cmd: str, target: Actor | None, item_id: str | None,
                 skill: str | None = None) -> list[Event]:
        events: list[Event] = []
        if cmd == ATTACK:
            events += self._normal_attack(actor, target)
        elif cmd == SPECIAL:
            events += self._special(actor, skill, target)
        elif cmd == GUARD:
            actor.guarding = True
            actor.mp = min(actor.max_mp, actor.mp + data.GUARD_MP_REGEN)
            events.append(Event("guard", actor, value=data.GUARD_MP_REGEN, text=f"{actor.name}はみをまもっている"))
        elif cmd == ITEM:                # スタブ: 回復アイテムのみ
            it = data.ITEMS.get(item_id or "", {})
            actor.hp = min(actor.max_hp, actor.hp + it.get("heal_hp", 0))
            actor.mp = min(actor.max_mp, actor.mp + it.get("heal_mp", 0))
            events.append(Event("item", actor, text=f"{actor.name}は{it.get('name', '?')}をつかった"))
        return events

    def _normal_attack(self, actor: Actor, target: Actor | None) -> list[Event]:
        """通常こうげき1回分(ちょうはつ強化段階1の追撃でも使う)。"""
        events: list[Event] = []
        events.append(Event("attack", actor, target, text=f"{actor.name}のこうげき!"))
        if actor.is_player:
            w = actor.equipment.get("weapon") if actor.equipment else None
            base = data.item_atk_attr(w) or data.PHYS
            el = data.item_element(w)
        else:
            base = actor.atk_attr or (data.MAGIC if actor.attr == data.BOTH else actor.attr)
            el = actor.element if actor.element in ("fire", "water", "grass", "earth", "wind", "light", "dark") else None
        attr = self._attack_attr(actor, base)
        events += self._resolve_attack(actor, [target], 1.0, attr, el, allow_cover=True)
        hit = events  # ついげき判定用
        if any(e.kind == "cover" for e in hit):
            target = next(e.actor for e in hit if e.kind == "cover")
        # 追撃: 通常攻撃のみ。シールド回避や回避のときは追加しない。対象が残っていればダメージの66%
        extra = (data.RUN_PASSIVES.get("rp_extra") or {}).get("rate", 0)
        if (actor.is_player and "rp_extra" in self.run_passives and target and target.alive
                and extra and not any(e.kind in ("block", "evade") for e in hit)):
            add = self._hit(actor, target, extra, attr, element=el)
            for e in add:
                if e.kind == "damage":
                    e.text = f"{target.name}に ついげき {e.value}ダメージ!"
            events += add
        return events

    def _taunt_follow_attack(self, actor: Actor, target: Actor | None) -> list[Event]:
        """ちょうはつ 強化段階1: ちょうはつのあと、続けて通常こうげき(狙いは通常こうげきと同じ=えらんだ敵、なければ先頭)。"""
        if not (target and target.alive and not target.is_player):
            target = self.selected_target if (self.selected_target and self.selected_target.alive) else self._first_alive(self.enemies)
        if target is None or self.result is not None:
            return []
        return self._normal_attack(actor, target)

    def _special(self, actor: Actor, skill: str, target: Actor | None, *,
                 charge_mp: bool = True, power_scale: float = 1.0) -> list[Event]:
        sk = data.graded_skill(skill, actor.grade_of(skill))      # 味方はその技の強化段階の値(敵・強化なしはそのまま)
        if charge_mp:
            actor.mp -= actor.mp_cost(skill)
        events = [Event("special", actor, target, text=f"{actor.name}の{sk['name']}{data.grade_mark(actor.grade_of(skill))}!")]
        if not charge_mp:
            events = []  # 風の2撃目はログを重ねすぎない
        attr = self._attack_attr(actor, sk["attr"]) if sk["attr"] == data.PHYS else sk["attr"]
        element = sk.get("element")
        foes = self.enemies if actor.is_player else self.party
        friends = self.party if actor.is_player else self.enemies
        kind = sk.get("target", "one")
        power = sk["power"] * power_scale
        do_double = self._roll_double(element, enabled=charge_mp and sk["power"] > 0)
        if do_double:
            power *= effect_for(element).double_power()
            events.append(Event("buff", actor, text=effect_for(element).double_text))
        ctx = (actor, sk, skill, target, kind, attr, element, power, do_double, foes, friends)
        if sk.get("poison_all") or kind == "all_field":
            return events + self._sp_poison_all(actor)
        if sk.get("summon_goblins"):
            return events + self._summon_goblins(actor)
        if kind == "cover" or sk.get("target") == "cover":
            return events + self._sp_cover(actor, target)
        if kind == "side" or sk.get("side_buffs"):
            return events + self._sp_side_buffs(actor, sk, friends)
        if sk.get("combo_hits"):
            return self._sp_combo(events, *ctx)
        if kind == "all":                                     # なぎはらい(85%)/ ゲージブレイク(全員のゲージ35%もどす・ダメージなし)
            return self._sp_all(events, *ctx)
        if kind == "ally":                                    # 単体回復: いちばん減っている味方(同率なら先頭)
            return events + self._apply_heal([self._lowest_ally() or actor], actor, sk.get("heal_pct", data.MONK_HEAL_RATE))
        if kind == "party":
            return events + self._sp_party(actor, sk, friends)
        if sk.get("taunt"):                                   # ちょうはつ: 敵全員の次の狙いを自分に
            events += self._sp_taunt(actor, foes)
            if sk.get("follow_attack") and charge_mp:        # 強化段階1: ちょうはつのあと通常こうげき(狙いは通常こうげきと同じ)
                events += self._taunt_follow_attack(actor, target)
            return events
        if target is None or not target.alive:
            return events
        return self._sp_single(events, *ctx)

    # ---- 特殊技の種類ごとの処理(_special から呼ぶ。乱数を引く順番は元のまま) ----
    def _sp_poison_all(self, actor):
        for t in list(self.alive(self.actors)):
            self._buff(t, "poison", data.POISON_TURNS)
        return [Event("buff", actor, text="すべてが どくに おかされた!")]

    def _sp_cover(self, actor, target):
        if (target and target.alive and target is not actor and not target.is_player
                and getattr(target, "monster_id", "") in data.COVER_TARGETS):
            actor.covering = target
            actor.buffs["cover"] = 1
            return [Event("buff", actor, target, text=f"{actor.name}は{target.name}をかばっている！")]
        return [Event("buff", actor, text="かばう あいてが いない!")]

    def _sp_side_buffs(self, actor, sk, friends):
        for p in self.alive(friends):
            for key, n in sk["side_buffs"]:
                self._buff(p, key, n)
        return [Event("buff", actor, value=len(self.alive(friends)), text=f"{sk['name']}! なかまのATKとSPDが上がった!")]

    def _sp_combo(self, events, actor, sk, skill, target, kind, attr, element, power, do_double, foes, friends):
        original = target
        extra = data.COMBO_GUARD_EXTRA if sk.get("combo_guard_extra") and original and original.guarding else 1.0
        for hit_attr in sk["combo_hits"]:
            if original is None or not original.alive:
                break
            ha = data.PHYS if hit_attr in ("phys", data.PHYS) else data.MAGIC
            events += self._hit(actor, original, power, ha, element=element, allow_cover=True, extra_guard=extra)
        return self._finish_wind_double(events, do_double, actor, skill, target, kind)

    def _sp_all(self, events, actor, sk, skill, target, kind, attr, element, power, do_double, foes, friends):
        for t in self.alive(foes):
            blocked = False
            if sk["power"] > 0:
                hit = self._hit(actor, t, power, attr, element=element, allow_cover=False,
                                def_mult=(0.5 if sk.get("half_def") else 1.0))
                blocked = any(x.kind == "block" for x in hit)
                events += hit
            if t.alive and not blocked and sk.get("knockback") and not t.ready:
                kb = self._apply_knockback(t, sk["knockback"])
                events.append(Event("knockback", actor, t, round(kb * 100), f"{t.name}のうごきがもどった!"))
        if sk.get("self_haste"):                              # 自分SPD×1.5〜(次の自分の行動が終わるまで)
            self._buff(actor, "self_haste", sk["self_haste"], val=sk.get("self_haste_mult"))
        return self._finish_wind_double(events, do_double, actor, skill, target, kind)

    def _sp_party(self, actor, sk, friends):
        if sk.get("heal_pct"):                                # 全体回復: 術者の最大HPの何%か(強化段階で変わる)
            return self._apply_heal(self.alive(friends), actor, sk["heal_pct"])
        if sk.get("battle_buff"):                             # 闘気解放: 戦闘中ずっと ATK/DEF+10%(受けた側にSPD+0.10ルールも)
            for p in self.alive(friends):
                self._buff(p, sk["battle_buff"], 1, val=sk.get("buff_mult"))
            return [Event("buff", actor, value=len(self.alive(friends)), text=f"{sk['name']}! みんなのATKとDEFが上がった!")]
        if sk.get("barrier"):                                 # マジックバリア: 全員DEF×2(術者が3回行動するまで)
            for p in self.alive(friends):
                p.buffs["barrier"] = 1
                p.buff_vals["barrier"] = sk.get("barrier_mult", data.BUFF_MULT["barrier"])
            self.barrier = {"caster": actor, "left": sk["barrier"], "fresh": True}
        else:
            key, n = sk["buff"]
            for p in self.alive(friends):
                self._buff(p, key, n, val=sk.get("regen_rate") if key == "regen" else sk.get("buff_mult"))
        return [Event("buff", actor, value=len(self.alive(friends)), text=f"{sk['name']}! みかたにこうか")]

    def _sp_taunt(self, actor, foes):
        for e in self.alive(foes):
            e.intent = [actor]
            if e.plan == "aoe":
                e.plan = "attack_buff"
        return [Event("taunt", actor, text="てきの ねらいが ゆうしゃに!")]

    def _sp_single(self, events, actor, sk, skill, target, kind, attr, element, power, do_double, foes, friends):
        """単体のとくしゅ: ダメージ → ゲージ戻し/スロー/ドレイン/デバフ/足払い(進み最大50%)/自分スロー。"""
        dmg, blocked = 0, False
        if sk["power"] > 0:
            hit = self._hit(actor, target, power, attr, element=element, allow_cover=True,
                            def_mult=(0.5 if sk.get("half_def") else 1.0))
            dmg = sum(e.value for e in hit if e.kind == "damage")
            blocked = any(e.kind == "block" for e in hit)           # (旧: シールドで完全にふせぐ。いまは半減で追加効果は通る=ふつうは False)
            events += hit
            if any(e.kind == "cover" for e in hit):
                target = next(e.actor for e in hit if e.kind == "cover")
        if target.alive and not blocked and sk.get("knockback") and not target.ready:     # ゲージを戻す(右端=進み0%で止まる)
            kb = self._apply_knockback(target, sk["knockback"])
            events.append(Event("knockback", actor, target, round(kb * 100), f"{target.name}のうごきがもどった!"))
        if target.alive and not blocked and sk.get("slow"):  # 次の行動が終わるまでスロー
            target.slowed = True
            events.append(Event("slow", actor, target, text=f"{target.name}はスローになった!"))
        if sk.get("drain") and dmg > 0:                       # 与えたダメージの半分かいふく
            heal = min(actor.max_hp - actor.hp, int(dmg * sk["drain"]))
            if heal > 0:
                actor.hp += heal
                events.append(Event("heal", actor, actor, heal, f"{actor.name}のHPが{heal}かいふく"))
        if target.alive and not blocked and sk.get("debuff"):
            key, n = sk["debuff"]
            self._buff(target, key, n)
            events.append(Event("buff", actor, target, text=f"{target.name}の{data.BUFF_NAMES.get(key, key)}!"))
        if target.alive and not blocked and sk.get("trip_gauge") and not target.guarding:
            if self._apply_trip_gauge(target):                # 進みを最大50%に。ボス・中ボスは戻し量だけ半分
                events.append(Event("knockback", actor, target, 50, f"{target.name}のうごきが とめられた!"))
        if sk.get("self_slow") and sk.get("self_slow_mult", 0.85) < 1.0:    # 自分のSPD×0.85〜(次の行動が終わるまで)。×1以上なら何も起きない
            self._buff(actor, "self_slow", 1, val=sk.get("self_slow_mult"))
        return self._finish_wind_double(events, do_double, actor, skill, target, kind)

    def damage_calc(self, atk: Actor, dfn: Actor, power: float, attr: str = data.PHYS,
                    element: str | None = None, extra_guard: float = 1.0, def_mult: float = 1.0) -> int:
        pierce = def_mult * effect_for(element).pierce()       # 土は常に守備の15%を無視。地響きは 0.5×0.85
        base = atk.eff_atk() * power - dfn.eff_df() * 0.5 * pierce
        for m in self._damage_mults(atk, dfn, attr, element):  # 乱数を引く前の倍率(順番は元のまま)
            base *= m
        base *= 1 + self.rng.uniform(-data.DAMAGE_VARIANCE, data.DAMAGE_VARIANCE)
        if dfn.guarding:
            base *= data.GUARD_DMG_RATE * extra_guard
        if dfn.acc("dmg_cut"):                                # まもりのゆびわ
            base *= 1 - dfn.acc("dmg_cut")
        return max(1, int(base))

    @staticmethod
    def _damage_mults(atk: Actor, dfn: Actor, attr: str, element: str | None):
        """ダメージのばらつき前にかかる倍率を順に返す(掛け算の順番を変えると端数が変わるので、元の並びのまま)。"""
        if atk.buffs.get("burn") and attr == data.PHYS:
            yield 1.0 - data.BURN_PHYS_CUT                    # 火傷中のぶつり与ダメージ×0.85。まほうは不変
        yield attr_mult(attr, dfn.attr)
        yield data.race_weakness_mult(getattr(dfn, "race", "") or "", attr, element)
        # element_weakness_mult は呼ばない(属性サイクルは未接続)
        if attr == data.MAGIC and dfn.magic_guard:            # マジックアーマー
            yield data.MAGIC_ARMOR_RATE
        if getattr(dfn, "monster_id", "") == "dragon":
            key = element if element and element not in ("none", "neutral", "") else None
            yield data.DRAGON_ATTR_TAKEN.get(key, 1.0)

    def _hit(self, atk: Actor, tgt: Actor, power: float, attr: str = data.PHYS,
             element: str | None = None, allow_cover: bool = False,
             extra_guard: float = 1.0, def_mult: float = 1.0) -> list[Event]:
        ev: list[Event] = []
        if allow_cover:
            cov, cev = self._try_cover_redirect(atk, tgt)
            if cov is not None:
                ev += cev
                tgt = cov
        rate = (data.RUN_PASSIVES.get("rp_evade") or {}).get("rate", 0)
        if tgt.is_player and "rp_evade" in self.run_passives and rate and self.rng.random() < rate:
            ev.append(Event("evade", atk, tgt, text=f"{tgt.name}は こうげきを かわした!"))
            return ev
        dmg = self.damage_calc(atk, tgt, power, attr, element=element, extra_guard=extra_guard, def_mult=def_mult)
        if any(e.kind == "cover" for e in ev):
            dmg = max(1, int(dmg * (1 - data.COVER_DMG_CUT)))
        if tgt.shields > 0 and id(tgt) not in self._shield_spent:
            # シールド(敵味方共通): 次に受ける攻撃のダメージ×0.5で1枚消える。1回の攻撃(連撃・追撃・風の2撃目)では最初の1発だけ。
            # 全体攻撃は相手ごとに1枚ずつ。どく・火傷・反動などの攻撃でないダメージでは消えない(この _hit を通らない)。
            tgt.shields -= 1
            self._shield_spent.add(id(tgt))
            dmg = max(1, int(dmg * data.SHIELD_DMG_RATE))
            ev.append(Event("shield", atk, tgt, tgt.shields, f"{tgt.name}のシールドでダメージが半分に!"))
        evs, status_tgt = self._deal_damage(atk, tgt, dmg)
        ev += evs
        # 当たったあとの追加効果(シールド/回避では付かない)。デスレジストで身代わりした相手に付く
        landed = status_tgt and status_tgt.alive and not any(e.kind in ("block", "evade") for e in ev)
        dealt = any(e.kind in ("damage", "poison") and e.value > 0 for e in ev)
        if landed:
            ev += self._poison_on_hit(atk, status_tgt)
            if dealt:
                ev += effect_for(element).on_hit(self, atk, status_tgt)   # 火=火傷 / 水=スロー
        self._last_hit_target = status_tgt
        self._last_hit_blocked = False
        return ev

    def _poison_on_hit(self, atk: Actor, status_tgt: Actor) -> list[Event]:
        """ゾンビ(や on_hit_poison の敵): 当たった攻撃の50%でどく。"""
        mid = getattr(atk, "monster_id", "")
        if mid == "zombie" or (data.MONSTERS.get(mid, {}) or {}).get("on_hit_poison"):
            if self.rng.random() < data.POISON_CHANCE:
                self._buff(status_tgt, "poison", data.POISON_TURNS)
                return [Event("buff", atk, status_tgt, text=f"{status_tgt.name}は どくに かかった!")]
        return []

    def _first_alive(self, side: list[Actor]) -> Actor:
        return next(a for a in side if a.alive)

    def _lowest_ally(self) -> Actor | None:
        """生存中でHP割合がいちばん低い味方。同率ならパーティ先頭(ゆうしゃ優先)。"""
        live = self.alive(self.party)
        if not live:
            return None
        return min(live, key=lambda a: (a.hp / max(1, a.max_hp), self.party.index(a)))

    def _apply_heal(self, targets: list[Actor], caster: Actor, pct: float) -> list[Event]:
        """術者の最大HPの pct(0.45=45%) ぶん回復。"""
        amt = max(1, math.ceil(round(caster.max_hp * pct, 6)))
        ev = []
        for t in targets:
            if not t.alive:
                continue
            heal = min(t.max_hp - t.hp, amt)
            if heal:
                t.hp += heal
                ev.append(Event("heal", caster, t, heal, f"{t.name}のHPが{heal}かいふく"))
        if not ev:
            ev.append(Event("heal", caster, text="かいふくするひつようがなかった"))
        return ev

    # ---------- 敵AI ----------
    def _pick_intent(self, e: Actor) -> None:
        """敵の次の狙い(リスト)。ボスは次の番のプランも決める(全体こうげきなら全員が狙い)。"""
        live = self.alive(self.party)
        if not live:
            e.intent = []
            return
        if e.is_boss:
            e.plan = "aoe" if self.rng.random() < data.BOSS_AOE_CHANCE else "attack_buff"
            e.intent = list(live) if e.plan == "aoe" else [self.rng.choice(live)]
        else:
            e.intent = [self.rng.choice(live)]

    def _enemy_act(self, e: Actor) -> list[Event]:
        """簡易AI: MPがあれば35%で特殊、それ以外は通常攻撃。狙いは予告(intent)どおり。"""
        if e.is_boss:
            if e.monster_id == "dragon":
                return self._dragon_turn(e)
            if e.monster_id == "goblin_lord":
                return self._lord_turn(e)
            return self._boss_turn(e)
        if e.is_midboss:
            return self._midboss_turn(e)
        live = [t for t in e.intent if t.alive]
        target = live[0] if live else self.rng.choice(self.alive(self.party))
        before = self._begin_turn(e)
        e.turns += 1
        events = self._normal_enemy_act(e, target)
        events += self._end_turn(e, before)
        return events + self._check_end()

    def _midboss_turn(self, e: Actor) -> list[Event]:
        """ステージ5の中ボス(パターン A/B/C)。こうげきの属性は明示(A=ぶつり / B,C=まほう)。
        A: 1行動1回こうげき(はやい)。
        B: 奇数行動=こうげき / 偶数行動=シールドを1枚はる→こうげき(2回行動)。そのあとSPD×0.8(次の行動が終わるまで)。
        C: 奇数行動=こうげき+たおれたおともをふっかつ / 偶数行動=こうげき2回(ふっかつなし)。"""
        before = self._begin_turn(e)
        e.turns += 1
        events: list[Event] = []
        attr = e.attr
        verb = "こうげき" if attr == data.PHYS else "まほう"

        def strike():
            if self.result is not None or not self.alive(self.party):
                return
            self._shield_spent.clear()                        # 2回こうげき(C偶数)は別々の攻撃(それぞれシールドを使う)
            live = [t for t in e.intent if t.alive] or [self.rng.choice(self.alive(self.party))]
            events.append(Event("attack", e, live[0], text=f"{e.name}の{verb}!"))
            events.extend(self._hit(e, live[0], 1.0, attr))

        if e.pattern == "B" and e.turns % 2 == 0:
            e.shields += 1
            events.append(Event("buff", e, value=e.shields, text=f"{e.name}はシールドをはった!(×{e.shields})"))
            self._refresh_buff_spd(e)                         # シールドもバフ: +0.10(mb_slow の×0.8とは別)
            strike()
            self._buff(e, "mb_slow", 1)                       # このあと次の行動が終わるまでSPD×0.8
        elif e.pattern == "C" and e.turns % 2 == 0:
            strike(); strike()
        elif e.pattern == "C":
            strike()
            if self.result is None and self.alive(self.party):
                for m in self.enemies:
                    if not m.alive and m is not e:
                        events += self.revive_enemy(m, data.MIDBOSS_C_REVIVE_HP, in_action=True)
        else:
            strike()
        events += self._end_turn(e, before)
        return events + self._check_end()

    def _boss_turn(self, e: Actor) -> list[Event]:
        """ボス: 1ターンに2回ぶん行動。ぶつり/まほうの両方を使う。
        - こうげき + バフ(DEF/SPD/ATKのどれか、次のターンまで)
        - 全体こうげき(2回ぶん使う)
        - HP40%以下: 「こうげき + 最大HP15%かいふく」が候補に入る(重み40%、1戦1回まで)"""
        before = self._begin_turn(e)
        events: list[Event] = []
        live = [t for t in e.intent if t.alive] or [self.rng.choice(self.alive(self.party))]
        low = e.hp <= e.max_hp * data.BOSS_LOW_HP
        if low and not e.healed and self.rng.random() < data.BOSS_HEAL_CHANCE:
            attr = self.rng.choice([data.PHYS, data.MAGIC])
            verb = "こうげき" if attr == data.PHYS else "まほう"
            e.healed = True
            events.append(Event("attack", e, live[0], text=f"{e.name}の{verb}!"))
            events += self._hit(e, live[0], 1.0, attr)
            heal = min(e.max_hp - e.hp, math.ceil(e.max_hp * data.BOSS_HEAL_RATE))
            e.hp += heal
            events.append(Event("heal", e, e, heal, f"{e.name}のHPが{heal}かいふく!"))
        elif e.plan == "aoe":
            attr = self.rng.choice([data.PHYS, data.MAGIC])
            verb = "こうげき" if attr == data.PHYS else "まほう"
            events.append(Event("special", e, None, text=f"{e.name}のぜんたい{verb}!"))
            for t in list(self.alive(self.party)):
                events += self._hit(e, t, data.BOSS_AOE_POWER, attr)
                if t.alive:  # 当たって生き残った味方のみ。KOした相手には付与しない
                    self._buff(t, "boss_aoe_slow", 1)          # 次の自分の行動が終わるまで SPD×0.8
                    progress = 1.0 - t.pos                     # 進み(0=未移動, 1=行動可能)
                    t.pos = 1.0 - progress * (1.0 - data.BOSS_AOE_GAUGE_CUT)  # 進みを現在値×0.8
            events.append(Event("slow", e, text="みんなの動きがにぶった！"))
        else:
            # attack_buff: ぶつり→まほう→…と交互。最初はぶつり。トグルはMP不足でも進む。
            use_magic = bool(getattr(e, "dk_next_magic", False))
            e.dk_next_magic = not use_magic
            if use_magic and e.mp >= data.DEMON_KING_SPELL_MP:
                e.mp -= data.DEMON_KING_SPELL_MP
                element = self.rng.choice(list(data.DEMON_KING_SPELL_ELEMENTS))
                elname = data.ELEMENT_NAMES.get(element, element)
                events.append(Event("special", e, live[0], text=f"{e.name}の{elname}のまほう！"))
                events += self._hit(e, live[0], 1.0, data.MAGIC, element=element)
            else:
                events.append(Event("attack", e, live[0], text=f"{e.name}のこうげき!"))
                events += self._hit(e, live[0], 1.0, data.PHYS)
            if self.result is None and self.alive(self.party):
                key = self.rng.choice(data.BOSS_BUFFS)
                self._buff(e, key, 1)                         # 次のターンが終わるまで
                events.append(Event("buff", e, value=1, text=f"{e.name}の{data.BUFF_NAMES[key]}!"))
        events += self._end_turn(e, before)
        return events + self._check_end()

    def _check_end(self) -> list[Event]:
        if self.result is None:
            if not self.alive(self.enemies):
                self.result = "win"
                self._restore_battle_caps()
                return [Event("win", text="たたかいにしょうりした!")]
            if not self.alive(self.party):
                if "rp_wipe" in self.run_passives and not self.cycle.get("wipe_used"):
                    self.cycle["wipe_used"] = True
                    ev = []
                    for p in self.party:
                        p.hp, p.mp = p.max_hp, p.max_mp
                        p.ready = False
                        p.reset_gauge()
                        ev.append(Event("heal", p, p, p.hp, f"{p.name}は 全回復で ふっかつした!"))
                    ev.append(Event("buff", text="不死の契りが みなを すくった!"))
                    if self.on_change:
                        self.on_change()
                    return ev

                self.result = "lose"
                self._restore_battle_caps()
                return [Event("lose", text="ぜんめつしてしまった…")]
        return []

    # ---------- 第5弾: かばう / どく / 召喚 / ボスAI ----------

    def _finish_wind_double(self, events, do_double, actor, skill, target, kind) -> list:
        """風の追加撃(威力は既に×0.75)。MPは消費しない。これ自体は再連鎖しない。"""
        if not do_double:
            return events
        foes = self.enemies if actor.is_player else self.party
        if kind == "all":
            nxt = target
        else:
            if target is None or not target.alive:
                live = self.alive(foes)
                nxt = self.rng.choice(live) if live else None
            else:
                nxt = target
            if nxt is None:
                return events
        self._in_wind_extra = True
        events += self._special(actor, skill, nxt, charge_mp=False, power_scale=effect_for("wind").double_power())
        self._in_wind_extra = False
        return events

    def _apply_element_buff(self, a: Actor, element: str) -> list:
        """属性つきバフを受けたとき(味方・敵とも)。持続は既存の1ターンバフと同じ(受けた側の次の1行動が終わるまで)。"""
        return effect_for(element).on_buff(self, a)

    def _restore_battle_caps(self) -> None:
        """火傷による最大HP減を戦闘終了で戻す。"""
        for a in self.actors:
            base = getattr(a, "_base_max_hp", None)
            if base is not None:
                a.max_hp = base
                if a.hp > a.max_hp:
                    a.hp = a.max_hp
            a.buffs.pop("burn", None)

    def _try_cover_redirect(self, atk: Actor, tgt: Actor) -> tuple[Actor | None, list]:
        """単体の味方こうげきのみ。かばう構え中の兵が100%受け止める。全体攻撃では呼ばない。"""
        if not atk.is_player or tgt is None or tgt.is_player:
            return None, []
        for e in self.alive(self.enemies):
            if e is not tgt and e.covering is tgt:
                return e, [Event("cover", e, tgt, text=f"{e.name}は{tgt.name}をかばった！")]
        return None, []

    def _deal_damage(self, atk: Actor | None, tgt: Actor, dmg: int, kind: str = "damage",
                     text: str | None = None) -> tuple[list, Actor]:
        """HPを減らす。ゴブリンロードの致死ダメージは他のゴブリン種族へ付け替え(同じ数値、再計算なし)。"""
        events: list[Event] = []
        if tgt.monster_id == "goblin_lord" and tgt.hp - dmg <= 0:
            others = [e for e in self.alive(self.enemies) if e is not tgt and getattr(e, "race", "") == "goblin"]
            if others:
                sub = self.rng.choice(others)
                tgt.hp = 1
                events.append(Event("buff", tgt, sub, text=f"{tgt.name}は{sub.name}を盾にした！"))
                events += self._apply_hp_loss(atk, sub, dmg, kind=kind,
                                              text=f"{sub.name}に{dmg}ダメージ!")
                self._maybe_dragon_enrage(tgt, events)
                return events, sub
        events += self._apply_hp_loss(atk, tgt, dmg, kind=kind,
                                      text=text or f"{tgt.name}に{dmg}ダメージ!")
        self._maybe_dragon_enrage(tgt, events)
        return events, tgt

    def _apply_hp_loss(self, atk: Actor | None, tgt: Actor, dmg: int, kind: str = "damage",
                       text: str = "") -> list[Event]:
        tgt.hp = max(0, tgt.hp - dmg)
        ev = [Event(kind, atk, tgt, dmg, text or f"{tgt.name}に{dmg}ダメージ!")]
        if not tgt.alive and tgt.is_player:
            self.ally_down = True
        if not tgt.alive and tgt.is_player:
            pr = data.PASSIVES.get(tgt.passive, {})
            used = self.cycle.setdefault("passive_revive_used", [])
            if pr.get("revive") and tgt.uid not in used:
                tgt.hp = max(1, math.ceil(tgt.max_hp * pr["revive"]))
                used.append(tgt.uid)
                ev.append(Event("heal", tgt, tgt, tgt.hp, f"{tgt.name}はふっかつした!"))
                if self.on_change:
                    self.on_change()
            elif tgt.acc("phoenix") and not self.cycle.get("phoenix_used"):
                tgt.hp = max(1, math.ceil(tgt.max_hp * tgt.acc("phoenix")))
                self.cycle["phoenix_used"] = True
                ev.append(Event("heal", tgt, tgt, tgt.hp, f"{tgt.name}はふっかつした!"))
                if self.on_change:
                    self.on_change()
        if not tgt.alive:
            tgt.ready = False
            tgt.covering = None
            tgt.buffs.pop("cover", None)
            # このユニットをかばっていた人も解除
            for e in self.enemies:
                if e.covering is tgt:
                    e.covering = None
                    e.buffs.pop("cover", None)
            if tgt in self.ready_queue:
                self.ready_queue.remove(tgt)
            ev.append(Event("defeat", tgt, text=f"{tgt.name}はたおれた"))
            if tgt.is_player:
                for e in self.enemies:
                    if e.alive and tgt in e.intent:
                        rest = [t for t in e.intent if t.alive]
                        if e.plan == "aoe" and rest:
                            e.intent = rest
                        else:
                            self._pick_intent(e)
                if self.barrier and self.barrier["caster"] is tgt:
                    self._clear_barrier()
        return ev

    def _maybe_dragon_enrage(self, tgt: Actor, events: list[Event]) -> None:
        if tgt.monster_id != "dragon" or tgt.enrage_used or not tgt.alive:
            return
        if tgt.hp <= tgt.max_hp * data.DRAGON_ENRAGE_HP:
            tgt.enrage_used = True
            tgt.pending_enrage = True
            tgt.buffs["dragon_enrage"] = 1
            events.append(Event("buff", tgt, text=f"{tgt.name}は激昂した！"))

    def _affordable(self, e: Actor) -> list[str]:
        out = []
        for sid in self.specials(e):
            if sid in data.SKILLS and e.mp >= e.mp_cost(sid):
                out.append(sid)
        return out

    def _eligible_cover_targets(self, actor: Actor) -> list[Actor]:
        covered = {id(c.covering) for c in self.alive(self.enemies) if c.covering}
        return [e for e in self.alive(self.enemies)
                if e is not actor and getattr(e, "monster_id", "") in data.COVER_TARGETS
                and id(e) not in covered]

    def _normal_enemy_act(self, e: Actor, target: Actor) -> list[Event]:
        cover_tgts = self._eligible_cover_targets(e) if "goblin_cover" in self.specials(e) else []
        if cover_tgts and self.rng.random() < data.COVER_SKILL_USE_RATE:
            pick = min(cover_tgts, key=lambda a: (a.hp / max(1, a.max_hp), self.enemies.index(a)))
            return self._special(e, "goblin_cover", pick)
        cands = [s for s in self._affordable(e) if s != "goblin_cover"]
        if cands and self.rng.random() < 0.35:
            return self._special(e, self.rng.choice(cands), target)
        return self._perform(e, ATTACK, target, None)

    def _next_enemy_uid(self) -> str:
        used = {a.uid for a in self.enemies}
        i = 0
        while f"e{i}" in used:
            i += 1
        return f"e{i}"

    def _summon_goblins(self, lord: Actor) -> list[Event]:
        from .stage import level_scale, make_rng
        live = self.alive(self.enemies)
        slots = data.MAX_ENEMIES - len(live)
        if slots <= 0:
            return [Event("special", lord, text="よぶ すきが ない!")]
        want = 2 if lord.summon_count == 0 else 1
        n = min(want, slots)
        species = [k for k in data.GOBLIN_SPECIES if data.MONSTERS[k]["tier"] <= self.stage]
        if not species:
            species = ["goblin"]
        ev = []
        for i in range(n):
            kind = self.rng.choice(species)
            uid = self._next_enemy_uid()
            srng = make_rng("goblin_spells", self.stage, "summon", lord.summon_count, i)
            a = make_enemy(uid, kind, level_scale(self.stage, 0), level=self.stage, spell_rng=srng, stage=self.stage)
            if self.enemy_spd_cap is not None:
                a.spd = min(a.spd, self.enemy_spd_cap)
            a.reset_gauge(); a.buffs = {}; a.guarding = False; a.slowed = False
            self.enemies.append(a)
            self._pick_intent(a)
            ev.append(Event("summon", lord, a, text=f"{a.name}が あらわれた!"))
        lord.summon_count += 1
        return ev

    def _dragon_turn(self, e: Actor) -> list[Event]:
        """1ターンに1行動。通常攻撃・ブレス3種・足払い・噛みつき。激昂中は地響き/竜牙魔撃が候補に入る(各1回)。
        ブレスの直後の1行動は噛みつきを選ばない。"""
        before = self._begin_turn(e)
        e.turns += 1
        live = [t for t in e.intent if t.alive] or (self.alive(self.party) or [None])
        target = live[0] if live else None
        pool: list[str] = ["attack"]
        for sid in self._affordable(e):
            if sid in data.DRAGON_ENRAGE_SPECIALS:
                continue
            if sid == "dragon_bite" and e.no_bite:
                continue
            pool.append(sid)
        if e.enraged:
            for sid in data.DRAGON_ENRAGE_SPECIALS:
                if sid not in e.enrage_specials_used and e.mp >= e.mp_cost(sid):
                    pool.append(sid)
        enrage_opts = [s for s in pool if s in data.DRAGON_ENRAGE_SPECIALS]
        if enrage_opts and self.rng.random() < 0.55:
            skill = self.rng.choice(enrage_opts)
        else:
            skill = self.rng.choice(pool)
        if skill == "attack" or target is None:
            events = self._perform(e, ATTACK, target, None) if target else []
        else:
            events = self._special(e, skill, target)
            if skill in data.DRAGON_ENRAGE_SPECIALS:
                e.enrage_specials_used.append(skill)
        e.no_bite = skill in data.DRAGON_BREATHS
        events += self._end_turn(e, before)
        return events + self._check_end()

    def _lord_turn(self, e: Actor) -> list[Event]:
        """1ターンに1とくしゅ(または通常)。鼓舞は効果が残っている間は選ばない。場が埋まっていれば仲間呼びしない。"""
        before = self._begin_turn(e)
        e.turns += 1
        live = [t for t in e.intent if t.alive] or self.alive(self.party)
        target = live[0] if live else None
        cover_tgts = self._eligible_cover_targets(e)
        if cover_tgts and self.rng.random() < data.COVER_SKILL_USE_RATE and "goblin_cover" in self._affordable(e):
            pick = min(cover_tgts, key=lambda a: (a.hp / max(1, a.max_hp), self.enemies.index(a)))
            events = self._special(e, "goblin_cover", pick)
        else:
            cands = [s for s in self._affordable(e) if s != "goblin_cover"]
            if "lord_rally" in cands and e.buffs.get("atk_up") and e.buffs.get("spd_up"):
                cands.remove("lord_rally")
            if "lord_summon" in cands and len(self.alive(self.enemies)) >= data.MAX_ENEMIES:
                cands.remove("lord_summon")
            if cands and self.rng.random() < 0.7:
                events = self._special(e, self.rng.choice(cands), target)
            else:
                events = self._perform(e, ATTACK, target, None) if target else []
        events += self._end_turn(e, before)
        return events + self._check_end()

