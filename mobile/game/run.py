"""1回のプレイ(ラン)の進行管理。純ロジック。ビューはこのクラスを操作するだけ。

フェーズ: battle → (skill)(drop…)(rest) → battle(次ステージ) … / victory / gameover(→ コンティニュー or タイトルへ)
 - skill: レベル5(以降5ごと)で特殊技を3つから1つえらぶ
 - drop : 倒した敵1体につき装備1個。1個ずつ比較画面でえらぶ
 - rest : 休憩所。4面クリア後(5面の前)と10・15・20・25面クリア後(ボスの後)。
          たたかう(追加のモンスター戦)/きゅうけい(HP回復)/アップグレード(必殺技+1)の3択
"""
from __future__ import annotations
import math
import random
from pathlib import Path
from . import boss_order, data, partner_drops, save, stage as stg
from .storage import meta_storage_for
from .battle import Battle
from .entities import make_party


REST_AFTER_STAGES = (4, 10, 15, 20, 25)   # この面をクリアして報酬処理が終わったら休憩所(5面前と10面以降のボス後)


class GameRun:
    auto_boon = True        # テスト用: False なら新サイクルでも開始ボーナスを作らない(旧テストの前提を保つ)

    def __init__(self, save_path: Path | None = None, storage=None, seed: int | None = None, meta=None):
        self.save_path, self.storage = save_path, storage   # storage: game.storage のバックエンド(省略時は自動)
        self.meta = meta if meta is not None else meta_storage_for(storage, save_path, save.default_meta_path())
        self.coins, self.upgrades, self.spent = save.load_and_migrate_meta(self.meta)
        self.job, self.jobs_unlocked, self.job_spent = save.load_jobs(self.meta)
        self.last_coins = 0
        self.last_passive = ""                         # いま発表するランパッシブ
        st = save.load(save_path, storage)             # 起動時ロード
        self.stage: int = st["stage"]
        self.equipment: dict = st["equipment"]
        # Lv/EXP/技を保存していない古いセーブは「ステージ番号=Lv」で再現
        cyc0 = st.get("cycle") if isinstance(st.get("cycle"), dict) else None
        run_job = (cyc0 or {}).get("job") or self.job
        self.party = make_party(self.stage, self.equipment, st.get("party"), job=run_job)
        self.cycle: dict = st.get("cycle")
        fresh_run = self.cycle is None and self.stage == 1 and not st.get("party")      # 新しいラン(ここでアップグレードを反映)
        fresh = fresh_run and self.auto_boon
        if self.cycle is None:
            self.cycle = self._new_cycle(seed) if fresh else self._empty_cycle(seed)   # 旧セーブの途中ランはボーナスなし
            if fresh_run:
                self._apply_upgrades_start()                      # HPアップ・はじめのズボン/ヘルメット(開始ボーナスの装備が上書きできる)
            if fresh:
                self._apply_grant()
            if fresh_run:
                self._apply_upgrade_accessory()                   # はじめのアクセ(開始ボーナスのアクセと同じ人にはつけない)
        for p in self.party:                                      # HPアップはそのランの間ずっと(サイクルに保存)
            p.hp_bonus = self.cycle.get("hp_bonus", 0)
            p.atk_bonus = self.cycle.get("atk_bonus", 0)
            p.df_bonus = self.cycle.get("df_bonus", 0)
            p.spd_bonus = self.cycle.get("spd_bonus", 0)
            p.apply_stats(p.uid, full_heal=True)
        self._apply_passive()
        self.inventory: dict[str, int] = {}            # スタブ: 実行中のみ・非セーブ
        self.drops: list[dict] = []                    # 未処理のドロップ(先頭を比較画面に出す)
        self.pending_replace: str | None = None        # 技のスロットが満杯のとき、習得しようとしている技(入れ替えをえらぶ画面)
        self._choices: dict = {}                       # (uid, 何個目) → 候補3つ(同じ画面で変わらないように固定)
        self.phase = "battle"
        self.last_exp = 0
        self.last_levelups: list[tuple[str, int]] = []
        self.after_rewards = "battle"
        self.battle: Battle | None = None
        self.start_battle()
        if fresh or (fresh_run and any(self.upgrades.values())):
            self.save()
        if not self.cycle["revealed"]:
            self.phase = "boon"                        # ラン開始ボーナスの発表(タップで次へ)
        elif self.cycle.get("bonus_stage"):
            self.start_bonus_battle()                  # 休憩所の追加戦の途中で止まっていたら、その戦闘から再開
        elif self.cycle.get("rest_pending") == self.stage and self.stage in REST_AFTER_STAGES:
            self.after_rewards = "advance"
            self.phase = "rest"                        # 休憩所で止まっていたら、選択画面から再開(二重に出さない)
        else:
            self._next_reward()                        # 古いセーブでLv5以上なら、まず技をえらぶ

    @property
    def midboss_pattern(self) -> str:
        return stg.midboss_pattern(self.cycle["seed"], self.stage)

    # ---------- 戦闘開始/終了 ----------
    def start_battle(self) -> None:
        self.phase = "battle"
        boss_id = boss_order.boss_for_stage(self.ensure_boss_order(), self.stage) if data.is_boss_stage(self.stage) else None
        self.battle = Battle(self.party, stg.generate_enemies(self.stage, self.midboss_pattern, boss_id=boss_id),
                             stg.battle_rng(self.stage), cycle=self.cycle, on_change=self.save, stage=self.stage)

    @property
    def in_bonus_battle(self) -> bool:
        return bool(self.cycle.get("bonus_stage"))

    def start_bonus_battle(self) -> None:
        """休憩所「たたかう」: 次の面相当の通常敵との追加戦。ステージ番号は進めない。"""
        bonus_stage = int(self.cycle.get("bonus_stage") or (self.stage + 1))
        self.cycle["bonus_stage"] = bonus_stage
        self.phase = "battle"
        self.battle = Battle(self.party,
                             stg.generate_bonus_enemies(bonus_stage, self.cycle.get("seed", 0)),
                             stg.make_rng("bonus_battle", self.cycle.get("seed", 0), bonus_stage),
                             cycle=self.cycle, on_change=self.save, stage=bonus_stage)

    def check_battle_end(self) -> str | None:
        """戦闘結果を見て進行を更新。ビューは毎フレーム(または結果イベント後)に呼ぶ。"""
        b = self.battle
        if b is None or b.result is None or self.phase != "battle":
            return None
        if b.result == "lose":
            self.phase = "gameover"      # セーブはまだ消さない(コンティニューできる)。タイトルへ戻ると new_run() で初期化
            return "lose"
        if self.in_bonus_battle:
            # 休憩所の追加戦: 経験値とドロップだけ。コイン・強いパッシブ・ボス記録は無し。
            # bonus_stage は advance() まで残す(報酬処理中の再ロードで休憩所が二重に出ないように)。
            bonus_stage = int(self.cycle["bonus_stage"])
            self.last_coins = 0
            self.last_exp = sum(e.exp_reward for e in b.enemies)
            self.last_levelups = []
            for p in self.party:
                if p.alive and p.gain_exp(self.last_exp):
                    self.last_levelups.append((p.name, p.level))
            self.drops = stg.generate_drops(bonus_stage, len(b.enemies),
                                           int(self.cycle.get("seed", 0)) + 999983,
                                           sources=["normal"] * len(b.enemies))
            self._stamp_partner_drop_names()
            self.after_rewards = "advance"
            self._next_reward()
            return "win"
        self.award_coins(b)
        self.last_exp = sum(e.exp_reward for e in b.enemies)       # 敵1体30(2体なら60。中ボス・大ボスは別)
        self.last_levelups = []
        for p in self.party:
            if p.alive and p.gain_exp(self.last_exp):
                self.last_levelups.append((p.name, p.level))
        if self.stage >= data.MAX_STAGE:
            self.phase = "victory"
            save.reset(self.save_path, self.storage)                 # クリア後も次のランは最初から
            return "win"
        granted = self._grant_run_passive() if self.stage in data.RUN_PASSIVE_STAGES else None
        if data.is_boss_stage(self.stage) and b.enemies:
            boss_order.record_defeat(self.cycle, b.enemies[0].monster_id)
        self.drops = stg.generate_drops(self.stage, len(b.enemies), self.cycle["seed"],
                                       [e.is_boss_class for e in b.enemies],
                                       sources=[e.drop_source for e in b.enemies])  # 1体につき1個
        self._stamp_partner_drop_names()
        self.after_rewards = "advance"
        if granted:
            self.last_passive = granted
            self.phase = "milestone"                 # 先に強いパッシブを発表。閉じたら技/ドロップへ
            self.save()
            return "win"
        self._next_reward()
        return "win"

    def award_coins(self, b) -> int:
        """中ボス(5/15/25)+1 / まおう(10/20/30)+1、最終戦ノーダウンならさらに+1。1ラン最大7。"""
        n = 0
        if data.is_midboss_stage(self.stage) and any(e.is_midboss for e in b.enemies):
            n += data.COIN_MIDBOSS
        if data.is_boss_stage(self.stage) and any(e.is_boss for e in b.enemies):
            n += data.COIN_BOSS
            if self.stage == data.MAX_STAGE and not b.ally_down:
                n += data.COIN_BOSS_FLAWLESS
        got = self.cycle.get("coins", 0)
        n = max(0, min(n, data.COIN_MAX_PER_RUN - got))
        self.last_coins = n
        if n:
            self.cycle["coins"] = got + n
            self.coins += n
            save.save_coins(self.meta, self.coins)
        return n

    def _next_reward(self) -> None:
        """技えらび → ドロップ(1個ずつ) → (休憩所) → 次へ。"""
        if self.pending_skill:
            self.phase = "skill"
        elif self.drops:
            self.phase = "drop"
        elif self.after_rewards == "advance":
            if (self.stage in REST_AFTER_STAGES and not self.in_bonus_battle
                    and self.stage not in (self.cycle.get("rest_done") or [])):
                self.cycle["rest_pending"] = self.stage
                self.phase = "rest"
                self.save()
            else:
                self.advance()
        else:
            self.phase = "battle"

    # ---------- 休憩所 ----------
    @property
    def rest_next_stage(self) -> int:
        return self.stage + 1

    def _finish_rest(self) -> None:
        done = list(self.cycle.get("rest_done") or [])
        if self.stage not in done:
            done.append(self.stage)
        self.cycle["rest_done"] = done
        self.cycle["rest_pending"] = 0

    def choose_rest_fight(self) -> bool:
        """たたかう: 次の面相当の通常敵と追加戦。勝てば経験値・ドロップを得て次の面へ。"""
        if self.phase != "rest":
            return False
        self._finish_rest()
        self.cycle["bonus_stage"] = self.stage + 1
        self.save()
        self.start_bonus_battle()
        return True

    def choose_rest_heal(self) -> bool:
        """きゅうけい: 生存中の味方は最大HPの60%回復、倒れている味方はHP30%で復帰。"""
        if self.phase != "rest":
            return False
        for p in self.party:
            if p.alive:
                p.hp = min(p.max_hp, p.hp + math.ceil(p.max_hp * 0.6))
            else:
                p.hp = max(1, math.ceil(p.max_hp * 0.3))
        self._finish_rest()
        self.advance()
        return True

    def rest_upgradable(self) -> list:
        """休憩所アップグレードで強化できる (味方, 技ID) の一覧(味方順・スロット順)。"""
        return [(p, s) for p in self.party for s in self.upgradable_skills(p)]

    def choose_rest_upgrade(self, member_uid: str, skill_id: str) -> bool:
        """アップグレード: 必殺技を1つ+1段階強化(既存のスキル強化と同じ上限)。技えらび回数は消費しない。"""
        if self.phase != "rest":
            return False
        who = next((p for p in self.party if p.uid == member_uid), None)
        if who is None or skill_id not in self.upgradable_skills(who):
            return False
        who.skill_grades[skill_id] = who.skill_grades.get(skill_id, 0) + 1
        self._finish_rest()
        self.advance()
        return True

    def dismiss_milestone(self) -> None:
        """強いパッシブの発表を閉じる → 技えらび/ドロップ/次のステージへ。"""
        if self.phase != "milestone":
            return
        self._next_reward()

    def _grant_run_passive(self) -> str | None:
        """ステージ10/20クリア時: まだ持っていない強いパッシブを1つ(シード固定)。"""
        have = list(self.cycle.get("run_passives") or [])
        pool = [k for k in data.RUN_PASSIVES if k not in have]
        if not pool:
            return None
        pid = stg.make_rng("run_passive", self.cycle["seed"], self.stage).choice(pool)
        have.append(pid)
        self.cycle["run_passives"] = have
        for p in self.party:
            p.run_passives = tuple(have)
        if pid == "rp_levels":
            self._apply_level_bonus(3)
        return pid

    def _apply_level_bonus(self, n: int) -> None:
        """急成長: 味方全員のレベルを+n(最大99)。増えた最大HPだけ現在HPに足す。"""
        for p in self.party:
            for _ in range(n):
                if p.level >= data.MAX_LEVEL:
                    break
                old_hp, old_max = p.hp, p.max_hp
                p.level += 1
                p.apply_stats(p.uid, full_heal=False)
                p.hp = min(p.max_hp, old_hp + max(0, p.max_hp - old_max))
                p.mp = min(p.max_mp, p.mp)

    def advance(self) -> None:
        """ステージクリア確定: HP/MPを最大値の40%ずつ回復(上限まで) → 次ステージへ → オートセーブ → 次の戦闘。
        (全回復はレベルアップ時だけ。倒れていた味方も40%で起き上がる)"""
        for p in self.party:
            p.hp = min(p.max_hp, p.hp + math.ceil(p.max_hp * data.STAGE_CLEAR_HEAL))
            p.mp = min(p.max_mp, p.mp + math.ceil(p.max_mp * data.STAGE_CLEAR_HEAL))
        self.stage += 1
        self.drops = []
        self.cycle["bonus_stage"] = 0
        self.cycle["rest_pending"] = 0
        self.after_rewards = "battle"
        self.save()
        self.start_battle()

    def progress(self) -> dict:
        return {p.uid: {"level": p.level, "exp": p.exp, "skills": list(p.skills), "picks": p.skill_picks,
                         "grades": {k: v for k, v in p.skill_grades.items() if v and k in p.skills}} for p in self.party}

    def save(self) -> None:
        save.save(self.stage, self.equipment, self.save_path, self.storage, self.progress(), self.cycle)

    # ---------- アップグレード(コインの使い道。ラン開始時に反映) ----------
    def upgrade_level(self, uid: str) -> int:
        return self.upgrades.get(uid, 0)

    def upgrade_cost(self, uid: str):
        """次の段階を買うコイン(最大まで買っていれば None)。"""
        return data.upgrade_next_cost(data.upgrade_def(uid), self.upgrade_level(uid))

    def buy_upgrade(self, uid: str) -> bool:
        cost = self.upgrade_cost(uid)
        if cost is None or self.coins < cost:
            return False
        self.coins -= cost
        self.upgrades[uid] = self.upgrade_level(uid) + 1
        self.spent.setdefault(uid, []).append(cost)          # 払った額を記録(あとからねだんが変わっても返金が正確)
        save.save_meta(self.meta, self.coins, self.upgrades, self.spent, initial_grant=True)
        return True

    def reset_upgrades(self) -> bool:
        """買ったアップグレードと職業解放を全部取り消して、払ったコインをそのまま返す(初期25は足し直さない)。
        職業の選択は初期のまほうつかいに戻す。"""
        spent = save.spent_or_default(self.spent, self.upgrades)
        refund = save.spent_total(spent) + sum(int(v) for v in self.job_spent.values())
        if refund == 0 and not any(self.upgrades.values()) and not self.jobs_unlocked:
            return False
        self.coins += refund
        self.upgrades, self.spent = {}, {}
        self.jobs_unlocked, self.job_spent = [], {}
        self.job = data.DEFAULT_JOB
        save.save_meta(self.meta, self.coins, {}, {}, initial_grant=True,
                       job=self.job, jobs=[], job_spent={})
        return True

    def buy_job(self, jid: str) -> bool:
        """職業を20コインで解放する(まだ選べない準備中でも払える)。"""
        spec = data.JOBS.get(jid)
        if not spec or spec["cost"] <= 0 or jid in self.jobs_unlocked or self.coins < spec["cost"]:
            return False
        self.coins -= spec["cost"]
        self.jobs_unlocked.append(jid)
        self.job_spent[jid] = spec["cost"]
        save.save_meta(self.meta, self.coins, self.upgrades, self.spent, initial_grant=True,
                       job=self.job, jobs=self.jobs_unlocked, job_spent=self.job_spent)
        return True

    def select_job(self, jid: str) -> bool:
        """相方の職業を選ぶ。準備中・未解放は選べない。未開始のランにすぐ反映。"""
        spec = data.JOBS.get(jid)
        if not spec or not spec["ready"]:
            return False
        if spec["cost"] > 0 and jid not in self.jobs_unlocked:
            return False
        self.job = jid
        save.save_meta(self.meta, self.coins, self.upgrades, self.spent, initial_grant=True,
                       job=self.job, jobs=self.jobs_unlocked, job_spent=self.job_spent)
        return True

    @property
    def party_ids(self) -> list:
        return data.party_ids(self.cycle.get("job") if self.cycle else self.job)

    def refresh_fresh_run(self) -> None:
        """タイトルで買ったアップグレードを、まだ始まっていない新しいラン(ステージ1)に反映する(開始ボーナスの抽選は同じシード)。"""
        if self.stage == 1 and self.phase in ("boon", "battle"):
            self.new_run(self.cycle["seed"])

    def _apply_upgrades_start(self) -> None:
        hp = self.upgrade_level("hp")
        self.cycle["hp_bonus"] = data.UPGRADE_HP_VALUES[hp - 1] if hp else 0
        st = self.upgrade_level("start")
        self.cycle["start_bonus"] = data.UPGRADE_START_VALUES[st - 1] if st else 0
        for uid, key in (("up_atk", "atk_bonus"), ("up_def", "df_bonus"), ("up_spd", "spd_bonus")):   # 全員の基礎ステ +1/段階
            lv = self.upgrade_level(uid)
            self.cycle[key] = data.UPGRADE_STAT_VALUES[lv - 1] if lv else 0
        self.cycle["first_strike"] = bool(self.upgrade_level("first_strike"))      # 中ボス戦: ゆうしゃが先に行動
        self.cycle["start_shield"] = bool(self.upgrade_level("start_shield"))      # 中ボス・大ボス戦: 味方2人にシールド
        for u in data.UPGRADES:
            g = u.get("grant") or {}
            if self.upgrade_level(u["id"]) and "slot" in g:       # 全員がはじめの装備を持つ(ドロップより弱い・ボーナスで上書きされうる)
                for m in self.party:
                    if data.can_equip(m.uid, g["item"]):
                        self.set_equipment(m.uid, g["slot"], data.starter_item(g["item"]))

    def _apply_upgrade_accessory(self) -> None:
        """はじめのアクセ(仮の解釈): ふつうのゆびわ(いやし/はやがけ/けんじゃ)から1つを、アクセがあいているランダムな1人に。"""
        if not self.upgrade_level("acc"):
            return
        rng = stg.make_rng("starter_acc", self.cycle["seed"])
        free = [m for m in self.party if not m.equipment.get("accessory")]
        if not free:
            return
        ring = rng.choice(data.acc_drop_pool())
        who = rng.choice(free)
        self.set_equipment(who.uid, "accessory", {"id": ring, "stats": {}})

    # ---------- サイクル開始ボーナス(自動・ランダム) ----------
    def _shuffle_boss_ids(self, rng=None) -> list:
        return boss_order.shuffled(rng)

    def _empty_cycle(self, seed=None) -> dict:
        seed = random.SystemRandom().randrange(2 ** 31) if seed is None else seed
        return {"seed": seed, "kind": None, "grant": {}, "options": [], "revealed": True, "phoenix_used": False,
                "coins": 0, "hp_bonus": 0, "start_bonus": 0, "atk_bonus": 0, "df_bonus": 0, "spd_bonus": 0,
                "first_strike": False, "start_shield": False, "passive_revive_used": [],
                "job": getattr(self, "job", data.DEFAULT_JOB) or data.DEFAULT_JOB,
                "run_passives": [], "wipe_used": False, "boss_order": [], "fought_bosses": [],
                "rest_pending": 0, "rest_done": [], "bonus_stage": 0}

    def ensure_boss_order(self, rng=None) -> list:
        """ラン開始時(または初回必要時)にボス3種を重複なしで並べる。非シード乱数。セーブに残す。
        旧セーブで欠ける場合はここで作る。fought_bosses があれば既に倒したボスを前の枠へ残し、残りを後ろへ。"""
        self.cycle = self.cycle or {}
        return boss_order.ensure(self.cycle, rng)

    def _stamp_partner_drop_names(self) -> None:
        """モンク相方のとき、相方スロットのドロップ表示名を4種から1つ選んで個体に固定。別シードでドロップ内容は変えない。"""
        job = (self.cycle or {}).get("job") or self.job or data.DEFAULT_JOB
        partner_drops.stamp_names(self.drops, job, self.stage, (self.cycle or {}).get("seed", 0))

    def _new_cycle(self, seed=None) -> dict:
        """4カテゴリから1つを均等ランダム → 候補を作り、1つを自動で付与(スキルだけはプレイヤーが3つから1つ)。"""
        c = self._empty_cycle(seed)
        c["boss_order"] = self._shuffle_boss_ids()
        rng = random.Random(c["seed"])
        kind = rng.choice(data.BOON_KINDS)
        c.update(kind=kind, revealed=False)
        if kind == "weapon":                           # 候補2本(ゆうしゃ1・まほうつかい1)→ プレイヤーが1本えらぶ(choose_weapon)
            c["options"] = [data.boon_item(rng.choice(data.BOON_WEAPONS[m])) for m in self.party_ids]
        elif kind == "armor":                          # 候補3つ(あたま/からだ/あし/アクセ、アクセは最大1)→ 1つを装備できるキャラに
            opts, pool = [], data.BOON_ARMOR_POOL + data.BOON_ACCESSORIES
            while len(opts) < data.BOON_ARMOR_CHOICES:
                k = rng.choice(pool)
                pool = [x for x in pool if x != k]
                if k in data.BOON_ACCESSORIES:
                    pool = [x for x in pool if x not in data.BOON_ACCESSORIES]   # アクセは最大1つ
                opts.append(data.boon_item(k))
            pick = rng.choice(opts)
            who = rng.choice([m for m in self.party_ids if data.can_equip(m, pick)])
            c["options"], c["grant"] = opts, {"member": who, "item": pick}
        elif kind == "skill":                          # ゆうしゃ か まほうつかい(ランダム)が Lv1 で技を1つ(3つから えらぶ)
            c["grant"] = {"member": rng.choice(self.party_ids)}
        else:                                          # パッシブ3つ → 1つ
            c["options"] = list(data.PASSIVES)
            c["grant"] = {"id": rng.choice(c["options"])}
        return c

    def _apply_grant(self) -> None:
        g = self.cycle.get("grant") or {}
        if self.cycle.get("kind") in ("weapon", "armor") and g:
            item = dict(g["item"], stats=dict(g["item"]["stats"]))
            self.set_equipment(g["member"], data.EQUIPMENT[item["id"]]["slot"], item)
            self.member(g["member"]).hp = self.member(g["member"]).max_hp
            self.member(g["member"]).mp = self.member(g["member"]).max_mp

    def _apply_passive(self) -> None:
        pid = (self.cycle.get("grant") or {}).get("id", "") if self.cycle.get("kind") == "passive" else ""
        for p in self.party:
            p.passive = pid

    @property
    def weapon_pick_pending(self) -> bool:
        return self.phase == "boon" and self.cycle.get("kind") == "weapon" and not self.cycle.get("grant")

    def choose_weapon(self, index: int) -> bool:
        """開始ボーナス(ぶき): 2本(ゆうしゃ用/まほうつかい用)から1本えらぶ → 持ち主が装備 → 戦闘へ。"""
        opts = self.cycle.get("options") or []
        if not self.weapon_pick_pending or not 0 <= index < len(opts):
            return False
        item = opts[index]
        self.cycle["grant"] = {"member": data.EQUIPMENT[item["id"]]["users"][0], "item": item}
        self._apply_grant()
        self.phase = "boon"
        self.reveal_done()
        return True

    def reveal_done(self) -> None:
        """開始ボーナスの発表を閉じる → (スキルなら技えらび) → 戦闘。ぶきは えらぶまで閉じない。"""
        if self.phase != "boon" or (self.cycle.get("kind") == "weapon" and not self.cycle.get("grant")):
            return
        self.cycle["revealed"] = True
        self.save()
        self.after_rewards = "battle"
        self._next_reward()

    # ---------- 特殊技えらび ----------
    @property
    def pending_skill(self):
        """(味方, [新しい技のID…]) か None。Lv5で1回目、Lv10から5レベルごとに1回(最大3回)+開始ボーナス。
        新しい技の候補は未習得から3つ。新しい技がもう無くても、強化できる技があれば (味方, []) を返す(強化だけをえらぶ)。
        強化できる技は pending_upgrades。"""
        for p in self.party:
            if p.skill_picks < save.skill_cap(p.uid, p.level, self.cycle):
                rest = [s for s in data.SKILL_POOLS[p.uid] if s not in p.skills]
                if not rest and not self.upgradable_skills(p):
                    continue
                key = (p.uid, p.skill_picks)
                if key not in self._choices:
                    rng = stg.make_rng("skill", p.uid, p.skill_picks, self.stage)
                    self._choices[key] = rng.sample(rest, min(3, len(rest)))
                return p, [s for s in self._choices[key] if s in rest]
        return None

    @staticmethod
    def upgradable_skills(who) -> list:
        """持っている技のうち、まだ最大強化段階でないもの(スロット順)。"""
        return [s for s in who.skills if who.skill_grades.get(s, 0) < data.max_grade(s)]

    @property
    def pending_upgrades(self) -> list:
        """技えらびの味方が「スキル強化」でえらべる技(強化できる持ち技)。"""
        pend = self.pending_skill
        return self.upgradable_skills(pend[0]) if pend else []

    def choose_upgrade(self, skill_id: str) -> bool:
        """技えらびで「スキル強化」: 持ち技を1つえらんで強化段階を+1。えらびを1回ぶん使う(スロットは変わらない)。"""
        pend = self.pending_skill
        if self.phase != "skill" or not pend or self.pending_replace or skill_id not in self.pending_upgrades:
            return False
        who = pend[0]
        who.skill_grades[skill_id] = who.skill_grades.get(skill_id, 0) + 1
        who.skill_picks += 1
        self.save()
        self._next_reward()
        return True

    def choose_skill(self, skill_id: str) -> bool:
        """候補をえらぶ。空きスロットがあれば入る(習得)。満杯なら入れ替え選択へ(pending_replace)。"""
        pend = self.pending_skill
        if self.phase != "skill" or not pend or self.pending_replace or skill_id not in pend[1]:
            return False
        who = pend[0]
        if len(who.skills) < data.MAX_SKILLS:
            who.skills.append(skill_id)
            who.skill_picks += 1
            self.save()
            self._next_reward()
        else:
            self.pending_replace = skill_id
        return True

    def replace_skill(self, slot: int | None) -> bool:
        """満杯のとき: slot(0〜2)の技を忘れて新しい技を入れる。None=覚えない(今のままで、えらびは1回ぶん使う)。"""
        pend = self.pending_skill
        if self.phase != "skill" or not pend or not self.pending_replace:
            return False
        who = pend[0]
        if slot is not None:
            if not 0 <= slot < len(who.skills):
                return False
            who.skill_grades.pop(who.skills[slot], None)       # 忘れた技の強化段階は消える(おぼえ直しは強化段階0から)
            who.skills[slot] = self.pending_replace
        self.pending_replace = None
        who.skill_picks += 1
        self.save()
        self._next_reward()
        return True

    def cancel_replace(self) -> None:
        """入れ替え選択からもどる(候補3つの画面へ)。"""
        self.pending_replace = None

    # ---------- 装備(ドロップ) ----------
    @property
    def drop(self):
        return self.drops[0] if self.phase == "drop" and self.drops else None

    def member(self, uid: str):
        return next(p for p in self.party if p.uid == uid)

    def eligible(self, item=None) -> list:
        item = item or self.drop
        return [p for p in self.party if item and data.can_equip(p.uid, item)]

    def drop_candidate(self, item=None):
        """比較画面で最初に比べる味方。装備できる味方がいなければ None。
        武器はクラス専用なので1人。だれでも装備できる防具は、いまの同部位の合計値が低い方(同じなら先頭)。"""
        item = item or self.drop
        ok = self.eligible(item)
        if not ok:
            return None
        slot = data.EQUIPMENT[item["id"]]["slot"]
        return min(ok, key=lambda p: sum(data.item_stats(p.equipment.get(slot)).values()))

    def resolve_drop(self, equip: bool, member_uid: str | None = None) -> bool:
        """装備する(同部位の旧装備は廃棄) or 廃棄。member_uid で装備するキャラを指定(できないキャラは不可)。"""
        item = self.drop
        if item is None:
            return False
        if equip:
            who = self.member(member_uid) if member_uid else self.drop_candidate(item)
            if who is None or not data.can_equip(who.uid, item):
                return False
            self.set_equipment(who.uid, data.EQUIPMENT[item["id"]]["slot"], item)
        self.drops.pop(0)
        self._next_reward()
        return True

    def set_equipment(self, member_id: str, slot: str, item) -> None:
        if item is not None and not data.can_equip(member_id, item):
            raise ValueError(f"{member_id} は {item} を装備できない")
        self.equipment.setdefault(member_id, {})[slot] = item
        self.member(member_id).set_item(slot, item)

    # ---------- ゲームオーバー → コンティニュー ----------
    def continue_stage(self) -> None:
        """同じステージをやり直す。味方は全回復(レベル・EXP・装備・技はそのまま)。"""
        if self.phase != "gameover":
            return
        for p in self.party:
            p.hp, p.mp = p.max_hp, p.max_mp
        self.drops = []
        if self.in_bonus_battle:
            self.start_bonus_battle()
        else:
            self.start_battle()

    # ---------- アイテム(スタブ) ----------
    def add_item(self, item_id: str, n: int = 1) -> None:
        self.inventory[item_id] = self.inventory.get(item_id, 0) + n

    # ---------- 新規ラン ----------
    def new_run(self, seed: int | None = None) -> None:
        """タイトルへ/クリア → 新しいサイクル(開始ボーナスも引き直し)。"""
        save.reset(self.save_path, self.storage)
        self.__init__(self.save_path, self.storage, seed, self.meta)
