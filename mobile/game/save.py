"""セーブ/ロード。保存するのは「ステージ番号」「キャラごとの装備」「キャラごとのLv・EXP・習得した特殊技」。

属性マップ・個体モンスター・所持品・HPは保存しない(マップは固定シード、
個体はステージ由来シードから毎回再生成、未装備品は即廃棄)。
古いセーブ(v1/v2)も読み込める: 装備IDは基本値の個体に変換、Lvが無ければ「ステージ番号=Lv」。

保存先は game/storage.py のバックエンド:
  ブラウザ(Pygbag)= localStorage / それ以外 = ファイル。 `storage=` で明示指定も可。
"""
from __future__ import annotations
import json
import os
from pathlib import Path
from . import boss_order, data
from .storage import FileStorage, auto_storage


def default_path() -> Path:
    """COMMAND_RPG_SAVE があればそれ。なければユーザーデータ領域(ネイティブアプリならアプリ内領域)。"""
    if os.environ.get("COMMAND_RPG_SAVE"):
        return Path(os.environ["COMMAND_RPG_SAVE"])
    base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
    return Path(base) / "command_rpg" / "save.json"


def _backend(path, storage):
    if storage is not None:
        return storage
    if path is not None:
        return FileStorage(Path(path))
    return auto_storage(default_path())


VERSION = 4


def new_state(job: str | None = None) -> dict:
    """初期状態: ステージ1・初期装備(各キャラ からだ+ぶき)・Lv/EXP/技は未設定(=Lv1から)。"""
    from .entities import starting_equipment
    return {"version": VERSION, "stage": 1, "equipment": starting_equipment(job), "party": {}, "cycle": None}


def _int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def _sanitize_item(mid: str, slot: str, raw):
    """装備1つを検証。旧形式(IDの文字列)は基本値の個体に変換。不正なら INVALID。"""
    if isinstance(raw, str):
        raw = {"id": raw, "stats": dict(data.EQUIPMENT[raw]["base"])} if raw in data.EQUIPMENT else None
        if raw is None:
            return INVALID
    if not isinstance(raw, dict):
        return INVALID
    item_id = raw.get("id")
    t = data.EQUIPMENT.get(item_id) if isinstance(item_id, str) else None
    if t is None or t["slot"] != slot or not data.can_equip(mid, item_id):
        return INVALID
    stats = raw.get("stats") if isinstance(raw.get("stats"), dict) else {}
    clean = {k: _int(v, 0, 999, 0) for k, v in stats.items() if k in data.STATS}
    item = {"id": item_id, "stats": clean or dict(t["base"])}
    if raw.get("display_name") in data.MONK_DROP_NAMES:
        item["display_name"] = raw["display_name"]
    rar = raw.get("rarity")
    if rar in (data.RARITY_RARE, data.RARITY_GREAT, data.RARITY_LEGEND):
        item["rarity"] = rar
    el = raw.get("element")
    if el in data.RARE_ELEMENT_WEIGHTS:
        item["element"] = el
    bonus = raw.get("great_bonus")
    if bonus in data.GREAT_BONUS_KEYS:
        item["great_bonus"] = bonus
        item[bonus] = data.GREAT_BONUS_HALF[bonus]
    # weakness など負のフィールドは保存しない
    return item


INVALID = object()


def _sanitize(raw: dict) -> dict:
    """壊れた/改ざんされた/古いデータでも安全に正規化。
    キー: version, stage, equipment({キャラ: {スロット: 個体}}), party({キャラ: {level, exp, skills}})。
    旧形式(全員共通の装備・IDだけの装備・party なし)は読める範囲で変換し、ダメなところは初期値。"""
    if not isinstance(raw, dict):
        return new_state()
    cycle = _sanitize_cycle(raw.get("cycle"))
    job = (cycle or {}).get("job")
    st = new_state(job)
    st["stage"] = _int(raw.get("stage", 1), 1, data.MAX_STAGE, 1)
    eq = raw.get("equipment") if isinstance(raw.get("equipment"), dict) else {}
    for mid in st["equipment"]:
        mine = eq.get(mid)
        if not isinstance(mine, dict):
            continue                                    # 旧形式(全員共通)/欠損 → 初期装備のまま
        for slot in data.SLOTS:
            if slot not in mine:
                continue
            if mine[slot] is None:
                st["equipment"][mid][slot] = None
                continue
            item = _sanitize_item(mid, slot, mine[slot])
            if item is not INVALID:
                st["equipment"][mid][slot] = item
    st["cycle"] = cycle
    party = raw.get("party") if isinstance(raw.get("party"), dict) else {}
    for mid in data.party_ids(job):
        pr = party.get(mid)
        if not isinstance(pr, dict):
            continue                                    # 無い → ロード時に「ステージ番号=Lv」(旧ルール)
        lv = _int(pr.get("level", 1), 1, data.MAX_LEVEL, 1)
        skills = []
        for s in pr.get("skills", []) if isinstance(pr.get("skills"), list) else []:
            ok = (s in data.SKILL_POOLS[mid] or s == data.PARTY_TEMPLATES[mid]["special"] or s in data.LEGACY_SPECIALS.get(mid, ()))
            if ok and s not in skills and len(skills) < data.MAX_SKILLS:
                skills.append(s)
        learned = len([s for s in skills if s in data.SKILL_POOLS[mid]])
        picks = _int(pr.get("picks", learned), 0, skill_cap(mid, lv, st["cycle"]), learned)   # 旧セーブ: 習得した数
        grades = {}                                      # 技の強化段階。旧セーブ(キー無し)は全部強化段階0。持っていない技・範囲外の値は捨てる
        raw_g = pr.get("grades") if isinstance(pr.get("grades"), dict) else {}
        for sk_id in skills:
            g = data.clamp_grade(sk_id, raw_g.get(sk_id, 0))
            if g:
                grades[sk_id] = g
        st["party"][mid] = {"level": lv, "exp": _int(pr.get("exp", 0), 0, data.EXP_MAX - 1, 0), "skills": skills, "picks": picks}
        if grades:
            st["party"][mid]["grades"] = grades          # 強化段階0だけなら書かない(旧セーブと同じ形)
    return st


def skill_cap(mid: str, level: int, cycle) -> int:
    """技えらびができる回数: Lvぶん(最大3) + サイクル開始ボーナス(スキル)の1つ。スロット数(3)の上限とは別
    (スロットが満杯なら、新しい技は「どれを忘れるか」をえらぶ)。"""
    bonus = 1 if cycle and cycle.get("kind") == "skill" and (cycle.get("grant") or {}).get("member") == mid else 0
    return data.skill_picks_due(level) + bonus


def _sanitize_cycle(raw):
    """サイクル(ラン開始ボーナス)。無い/壊れている → None(旧セーブ)。"""
    if not isinstance(raw, dict):
        return None
    kind = raw.get("kind") if raw.get("kind") in data.BOON_KINDS else None
    grant = raw.get("grant") if isinstance(raw.get("grant"), dict) else {}
    g = {}
    if kind in ("weapon", "armor"):
        mid, item = grant.get("member"), grant.get("item")
        if mid in data.MEMBER_IDS and isinstance(item, dict) and item.get("id") in data.EQUIPMENT:
            clean = _sanitize_item(mid, data.EQUIPMENT[item["id"]]["slot"], item)
            if clean is not INVALID:
                g = {"member": mid, "item": clean}
    elif kind == "skill" and grant.get("member") in data.MEMBER_IDS:
        g = {"member": grant["member"]}
    elif kind == "passive" and grant.get("id") in data.PASSIVES:
        g = {"id": grant["id"]}
    if kind and not g and not (kind == "weapon" and not raw.get("revealed", True)):   # ぶきは「えらぶ前」もあり
        kind = None
    options = []
    for o in raw.get("options", []) if isinstance(raw.get("options"), list) else []:
        if isinstance(o, str) and o in data.PASSIVES:
            options.append(o)
        elif isinstance(o, dict) and o.get("id") in data.EQUIPMENT:
            options.append({"id": o["id"], "stats": {k: _int(v, 0, 999, 0) for k, v in (o.get("stats") or {}).items()
                                                      if k in data.STATS}})
    job = raw.get("job") if raw.get("job") in data.JOBS and data.JOBS[raw.get("job")]["ready"] else data.DEFAULT_JOB
    rps, seen = [], set()
    for k in raw.get("run_passives") or []:
        if k in data.RUN_PASSIVES and k not in seen:
            rps.append(k); seen.add(k)
    order = boss_order.sanitize(raw.get("boss_order"))   # 重複なしで3体そろっていれば採用。欠けていればロード側で作り直す
    fought = boss_order.unique_fought(raw.get("fought_bosses"))
    return {"seed": _int(raw.get("seed", 0), 0, 2 ** 31 - 1, 0), "kind": kind, "grant": g, "options": options[:3],
            "revealed": bool(raw.get("revealed", True)), "phoenix_used": bool(raw.get("phoenix_used", False)),
            "coins": _int(raw.get("coins", 0), 0, data.COIN_MAX_PER_RUN, 0),
            "hp_bonus": _int(raw.get("hp_bonus", 0), 0, 99, 0),
            "start_bonus": _int(raw.get("start_bonus", 0), 0, 99, 0),
            "atk_bonus": _int(raw.get("atk_bonus", 0), 0, 99, 0),
            "df_bonus": _int(raw.get("df_bonus", 0), 0, 99, 0),
            "spd_bonus": _int(raw.get("spd_bonus", 0), 0, 99, 0),
            "first_strike": bool(raw.get("first_strike", False)),
            "start_shield": bool(raw.get("start_shield", False)),
            "passive_revive_used": [u for u in (raw.get("passive_revive_used") or []) if u in data.MEMBER_IDS],
            "job": job,
            "run_passives": rps,
            "wipe_used": bool(raw.get("wipe_used", False)),
            "boss_order": order,
            "fought_bosses": fought,
            "rest_pending": _int(raw.get("rest_pending", 0), 0, data.MAX_STAGE, 0),
            "rest_done": sorted({int(x) for x in (raw.get("rest_done") or [])
                                 if isinstance(x, int) and 1 <= x <= data.MAX_STAGE}),
            "bonus_stage": _int(raw.get("bonus_stage", 0), 0, data.MAX_STAGE, 0)}


def save(stage: int, equipment: dict, path: Path | None = None, storage=None, party: dict | None = None,
         cycle: dict | None = None):
    payload = _sanitize({"stage": stage, "equipment": equipment, "party": party or {}, "cycle": cycle})
    backend = _backend(path, storage)
    backend.write(json.dumps(payload, ensure_ascii=False))
    return getattr(backend, "path", backend)


def load(path: Path | None = None, storage=None) -> dict:
    try:
        text = _backend(path, storage).read()
        return _sanitize(json.loads(text)) if text else new_state()
    except (json.JSONDecodeError, OSError, AttributeError, TypeError):
        return new_state()


def reset(path: Path | None = None, storage=None):
    """タイトルへ戻る/クリア時: ステージ1・初期装備へ戻す(ローグライク)。"""
    st = new_state()
    return save(1, st["equipment"], path, storage, st["party"])


# ---- 第4弾: コイン(ランをまたいで残る) ----
def default_meta_path() -> Path:
    return default_path().with_name("meta.json")


def _load_meta_raw(meta) -> dict:
    try:
        raw = json.loads(meta.read() or "{}")
        return raw if isinstance(raw, dict) else {}
    except (json.JSONDecodeError, OSError, AttributeError, TypeError):
        return {}


def load_coins(meta) -> int:
    """互換用。通常は load_and_migrate_meta を使う。"""
    return load_and_migrate_meta(meta)[0]


def _parse_upgrades(raw: dict) -> dict:
    raw_u = raw.get("upgrades") if isinstance(raw.get("upgrades"), dict) else {}
    return {u["id"]: _int(raw_u.get(u["id"], 0), 0, data.upgrade_max_level(u), 0) for u in data.UPGRADES}


def load_upgrades(meta) -> dict:
    """{アップグレードID: 買った段階(0〜最大)}。知らないID・不正な値は捨てる。"""
    return _parse_upgrades(_load_meta_raw(meta))


def _parse_spent(raw: dict) -> dict:
    """{id: [実際に払ったコイン, …]}。段階ごとに記録するので、あとからねだんが変わっても返金額が正確。"""
    raw_s = raw.get("spent") if isinstance(raw.get("spent"), dict) else {}
    out = {}
    for u in data.UPGRADES:
        v = raw_s.get(u["id"], [])
        if not isinstance(v, list):
            continue
        nums = [max(0, int(x)) for x in v if isinstance(x, (int, float))][: data.upgrade_max_level(u)]
        if nums:
            out[u["id"]] = nums
    return out


def load_spent(meta) -> dict:
    return _parse_spent(_load_meta_raw(meta))


def spent_or_default(spent: dict, upgrades: dict) -> dict:
    """古いセーブ(spentが無い)は、いまのねだん表で足りない分を補う。"""
    out = {k: list(v) for k, v in spent.items()}
    for uid, lv in (upgrades or {}).items():
        if not lv:
            continue
        u = data.upgrade_def(uid)
        default = list(u["costs"][:lv]) if u["kind"] == "tier" else [u["cost"]] * lv
        have = out.get(uid, [])
        if len(have) < lv:
            out[uid] = have + default[len(have):lv]
        else:
            out[uid] = have[:lv]
    return out


def spent_total(spent: dict) -> int:
    return sum(sum(v) for v in spent.values())


def _parse_jobs(raw: dict) -> list:
    return [j for j in (raw.get("jobs") or []) if j in data.JOBS and j != data.DEFAULT_JOB]


def _parse_job_spent(raw: dict) -> dict:
    sp = raw.get("job_spent") if isinstance(raw.get("job_spent"), dict) else {}
    return {j: _int(sp.get(j, 0), 0, 99999, 0) for j in data.JOBS if _int(sp.get(j, 0), 0, 99999, 0) > 0}


def load_jobs(meta) -> tuple:
    """(選択中の職業, 解放済み, 職業に払った額) 。準備中や未解放は初期職に戻す。"""
    raw = _load_meta_raw(meta)
    jobs = _parse_jobs(raw)
    spent = _parse_job_spent(raw)
    j = raw.get("job")
    if not (j in data.JOBS and data.JOBS[j]["ready"] and (data.JOBS[j]["cost"] == 0 or j in jobs)):
        j = data.DEFAULT_JOB
    return j, jobs, spent


def save_meta(meta, coins: int, upgrades: dict | None = None, spent: dict | None = None,
              initial_grant: bool | None = None, job=None, jobs=None, job_spent=None) -> None:
    """コイン・アップグレード・支払い記録・初期付与フラグ・職業を同じ入れ物に保存。"""
    try:
        raw = _load_meta_raw(meta)
        ups = _parse_upgrades(raw) if upgrades is None else upgrades
        sp = _parse_spent(raw) if spent is None else spent
        grant = bool(raw.get(data.INITIAL_GRANT_KEY, True)) if initial_grant is None else bool(initial_grant)
        if jobs is None:
            jobs = _parse_jobs(raw)
        if job_spent is None:
            job_spent = _parse_job_spent(raw)
        if job is None:
            job = raw.get("job") if raw.get("job") in data.JOBS else data.DEFAULT_JOB
        if not (job in data.JOBS and data.JOBS[job]["ready"] and (data.JOBS[job]["cost"] == 0 or job in jobs)):
            job = data.DEFAULT_JOB
        meta.write(json.dumps({
            "version": 2,
            "coins": max(0, int(coins)),
            "upgrades": {k: int(v) for k, v in ups.items() if v},
            "spent": {k: [int(x) for x in v] for k, v in (sp or {}).items() if v},
            data.INITIAL_GRANT_KEY: grant,
            "job": job,
            "jobs": list(jobs),
            "job_spent": {k: int(v) for k, v in (job_spent or {}).items() if v},
        }))
    except (OSError, AttributeError, TypeError):
        pass


def load_and_migrate_meta(meta) -> tuple:
    """(coins, upgrades, spent) を返す。initial_grant が無い既存/新規メタは 1 回だけ INITIAL_COINS を足して旗を立てる。
    新規(コイン0・旗なし) → 25。既存(所持あり・旗なし) → 所持+25。旗が立っていれば二度と足さない。"""
    raw = _load_meta_raw(meta)
    ups = _parse_upgrades(raw)
    sp = _parse_spent(raw)
    coins = _int(raw.get("coins", 0), 0, 999999, 0)
    if not raw.get(data.INITIAL_GRANT_KEY):
        coins += data.INITIAL_COINS
        save_meta(meta, coins, ups, sp, initial_grant=True)
    return coins, ups, sp


def save_coins(meta, coins: int) -> None:
    save_meta(meta, coins)

