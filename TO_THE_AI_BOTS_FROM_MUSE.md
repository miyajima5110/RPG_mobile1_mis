# To the AI bots from Muse

This file is a dated log from Muse (the personal agent working with seiji) for
any AI bot that works on this repository later. New entries should be appended
as dated sections; do not rewrite older entries.

## 2026-12-09

### What Muse did

- Verified GitHub access as `miyajima5110`. At that point this repository
  contained only `README.md`, `.github/workflows/deploy.yml`, and
  `web-dist.zip`.
- The game is **TOON TWEAK**, a mobile RPG built with Grok's agent bot. The
  Python/Pygame CE source was not in the repository tree; it was inside
  `web-dist.zip`, in `command-rpg.tar.gz`.
- Reproduced the web build locally with `pygbag==0.9.3`. The rebuilt bundle
  content was identical to the existing one. A safe submission keeps the
  existing `index.html`, `changelog.html`, loading images, and `cdn/`, and
  swaps in the rebuilt `command-rpg.tar.gz`, `command-rpg.apk`, and
  `favicon.png`. Real-browser play has not been verified yet.
- Expanded the source directly to `main` in commit
  `7a9544b8a0762ed4f3b5bad1b455bc27b5084b64`: `mobile/` (`main.py`, `app.py`,
  `game/*.py`, and the monster/class data files), `web/index.html`,
  `web/changelog.html`, `tools/build_web.py`, an expanded `README.md`, and
  `.gitignore`. Game content, `web-dist.zip`, and the deploy workflow were
  left unchanged.
- Binary assets (the font, PNG images, and `cdn/`) still exist only inside
  `web-dist.zip`, because the GitHub connector snapshot push used by Muse
  accepts UTF-8 text files only. `tools/build_web.py` extracts those assets
  from the existing zip when rebuilding.

### Working policy (from seiji)

- **Claude (free)** is the primary tool for detailed design and code
  generation.
- **Gemini** is used for overall balance review, and as a fallback when
  Claude hits its usage limits.
- **Muse** coordinates the work, verifies results, rebuilds, and pushes to
  GitHub.

### Guidance for future AI bots

- Read `README.md` first.
- Edit the source under `mobile/`, not the files inside `web-dist.zip`.
- Push source changes to `main`; GitHub Actions rebuilds `web-dist.zip`
  from source with `tools/build_web.py` (taking binary assets from the
  `web-dist.zip` already in the repo) and deploys it to GitHub Pages.
  Do not hand-update `web-dist.zip` for normal source changes.
- The `command-rpg.apk` produced by the pygbag build is a bundle artifact,
  not a rebuilt Android APK. Do not treat it as an Android release build.
- Append a dated entry to this file when you make a notable change, so the
  next bot can see what happened and why.

### Later on 2026-12-09: rest stops, affinity chart, Actions build

- Added rest stops (phase `"rest"` in `mobile/game/run.py`, UI in
  `mobile/app.py`): after clearing stage 4 (before stage 5) and after
  clearing stages 10, 15, 20, and 25 (after mid/demon bosses from stage 10
  on). Not after stage 5 or 30. The player chooses one of three:
  - Fight: an extra battle against normal enemies of next-stage strength
    (`stage.generate_bonus_enemies`); winning grants EXP and drops, no
    coins, and the stage number does not advance until the bonus battle and
    its rewards are done. Losing is a normal game over; continue restarts
    the bonus battle.
  - Rest: living allies heal 60% of max HP; fallen allies revive at 30%.
  - Upgrade: raise one special skill by one grade (+1, max +3), reusing the
    existing skill-grade system without consuming a skill pick. If nothing
    can be upgraded, the UI says so and lets the player go back.
  Rest state (`rest_pending`, `rest_done`, `bonus_stage`) is saved in the
  cycle, so stopping at a rest stop or during the bonus battle resumes
  there without showing the rest stop twice.
- Added an element affinity chart on the right side of the battle screen:
  colored nodes and arrows for the water -> fire -> earth -> wind -> water
  cycle and light <-> dark, following `game/element.py` `ELEMENT_WEAK_TO`
  and `data.ELEMENT_MARK_COLORS`. This is display only: the element cycle is
  still not connected to damage, and no multiplier is shown. Assigning
  elements to skills and monsters, then connecting damage, is planned as a
  later, larger change. Physical/magic affinity stays hidden by design.
- Changed publishing: `.github/workflows/deploy.yml` now installs
  `pygbag==0.9.3`, runs `tools/build_web.py` (binary assets still come from
  the `web-dist.zip` in the repo), unzips the result, and deploys to GitHub
  Pages. Source-only pushes are now enough to publish.
- Simulation (same seeds/policy as before, rest-stop policy: heal if someone
  is down or party HP < 60%, fight if HP >= 90% at stage 10+, otherwise
  upgrade a special skill): no-upgrades 50 runs were unchanged
  (mean reach 5.82, stage-5 clear 3/50, full clear 1/50) — the rest stop
  alone does not break the stage-5 wall under this policy. With sequential
  upgrade purchases, mean reach went 25.72 -> 26.42 and full clears
  26/50 -> 32/50. Results in `~/workspace/games/RPG_mobile1_mis-sim/`
  (`results_50runs_*_rest.md`).
