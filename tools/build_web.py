#!/usr/bin/env python3
"""Rebuild web-dist.zip for TOON TWEAK with Pygbag.

The game source lives in mobile/. Binary assets that are not kept as loose
files in this repository (the font, favicon, loading images and the Pygbag
cdn/ tree) are taken from the existing web-dist.zip, so that zip must exist
before building. The customized web/index.html and web/changelog.html from
this repository are preserved in the output.

Usage (from the repository root, inside a venv with pygbag==0.9.3):

    python tools/build_web.py

By default this rewrites ./web-dist.zip in place. Use --output to write the
rebuilt zip somewhere else (for example when testing).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

TITLE = "TOON TWEAK"
WIDTH = 540
HEIGHT = 960
FONT_REL = Path("assets/fonts/DotGothic16-Regular.ttf")
# Path of the font inside command-rpg.tar.gz in the existing web-dist.zip.
FONT_IN_TARBALL = "assets/assets/fonts/DotGothic16-Regular.ttf"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rebuild web-dist.zip from mobile/ using Pygbag 0.9.3."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="repository root containing mobile/ and web/ (default: parent of tools/)",
    )
    parser.add_argument(
        "--web-dist",
        type=Path,
        default=None,
        help="existing web-dist.zip to take binary assets from "
        "(default: <repo-root>/web-dist.zip)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="where to write the rebuilt zip (default: same as --web-dist)",
    )
    return parser.parse_args()


def run_pygbag(project: Path, icon: Path, extra: list[str]) -> None:
    cmd = [
        sys.executable,
        "-m",
        "pygbag",
        "--build",
        "--width",
        str(WIDTH),
        "--height",
        str(HEIGHT),
        "--title",
        TITLE,
        *extra,
        "--icon",
        str(icon),
        str(project),
    ]
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def main() -> int:
    args = parse_args()
    repo = args.repo_root.resolve()
    web_dist = (args.web_dist or repo / "web-dist.zip").resolve()
    output = (args.output or web_dist).resolve()

    mobile = repo / "mobile"
    if not (mobile / "main.py").is_file():
        raise SystemExit(f"mobile/main.py not found under {repo}")
    if not web_dist.is_file():
        raise SystemExit(
            f"existing web-dist.zip not found: {web_dist}\n"
            "Binary assets (font, favicon, loading images, cdn/) are taken "
            "from it, so it must exist before building."
        )

    with tempfile.TemporaryDirectory(prefix="toon-tweak-build-") as tmp:
        work = Path(tmp)
        orig = work / "orig"
        orig.mkdir()
        with zipfile.ZipFile(web_dist) as zf:
            zf.extractall(orig)

        for name in ("favicon.png", "loading_1.png", "loading_2.png",
                     "loading_3.png", "command-rpg.tar.gz"):
            if not (orig / name).is_file():
                raise SystemExit(f"{name} missing from {web_dist}")
        if not (orig / "cdn").is_dir():
            raise SystemExit(f"cdn/ missing from {web_dist}")

        # Assemble the Pygbag project: mobile/ becomes the project root, so
        # command-rpg/main.py is the entry point. The font goes to
        # command-rpg/assets/fonts/. Do NOT put favicon.png in the project
        # root: it would be packed into the bundle, unlike the original.
        project = work / "command-rpg"
        shutil.copytree(mobile, project)
        font_dest = project / FONT_REL
        font_dest.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(orig / "command-rpg.tar.gz", "r:gz") as tf:
            member = tf.extractfile(FONT_IN_TARBALL)
            if member is None:
                raise SystemExit(f"{FONT_IN_TARBALL} missing from command-rpg.tar.gz")
            font_dest.write_bytes(member.read())

        icon = orig / "favicon.png"

        # First build: fetches the default template into build/web-cache.
        run_pygbag(project, icon, [])

        # Second build, closer to the original submission: local CDN path
        # and ume_block 0, reusing the cached template.
        templates = sorted((project / "build" / "web-cache").glob("*.tmpl"))
        extra = ["--ume_block", "0", "--cdn", "cdn/0.9.3/"]
        if templates:
            extra += ["--template", str(templates[0])]
        run_pygbag(project, icon, extra)

        built = project / "build" / "web"
        for name in ("command-rpg.tar.gz", "command-rpg.apk", "favicon.png"):
            if not (built / name).is_file():
                raise SystemExit(f"build output missing: {built / name}")

        # Reassemble the submission zip: keep the existing cdn/ and loading
        # images, use web/index.html and web/changelog.html from this repo
        # (falling back to the ones in the old zip), and swap in the newly
        # built bundle files.
        def pick(repo_rel: str, orig_name: str) -> Path:
            candidate = repo / repo_rel
            return candidate if candidate.is_file() else orig / orig_name

        entries: list[tuple[Path, str]] = []
        for path in sorted((orig / "cdn").rglob("*")):
            if path.is_file():
                entries.append((path, path.relative_to(orig).as_posix()))
        entries += [
            (pick("web/changelog.html", "changelog.html"), "changelog.html"),
            (built / "command-rpg.apk", "command-rpg.apk"),
            (built / "command-rpg.tar.gz", "command-rpg.tar.gz"),
            (built / "favicon.png", "favicon.png"),
            (pick("web/index.html", "index.html"), "index.html"),
            (orig / "loading_1.png", "loading_1.png"),
            (orig / "loading_2.png", "loading_2.png"),
            (orig / "loading_3.png", "loading_3.png"),
        ]

        output.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = output.with_suffix(output.suffix + ".tmp")
        with zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED) as zf:
            for path, arcname in entries:
                zf.write(path, arcname)
        tmp_out.replace(output)

    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
