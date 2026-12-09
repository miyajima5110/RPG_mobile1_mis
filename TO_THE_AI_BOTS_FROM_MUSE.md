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
- Rebuild with `tools/build_web.py` and keep the existing submission flow:
  replace `web-dist.zip`, push to `main`, and GitHub Actions deploys it to
  GitHub Pages.
- The `command-rpg.apk` produced by the pygbag build is a bundle artifact,
  not a rebuilt Android APK. Do not treat it as an Android release build.
- Append a dated entry to this file when you make a notable change, so the
  next bot can see what happened and why.
