"""Write the per-challenge GITHUB_URL.txt once the public repo URL is known.

The platform asks for the link **to this challenge's work**, not to the repo root,
so each bundle gets its own subdirectory URL. Doing that by hand for ten challenges
is how stale links happen, so it is generated from one table.

    python tools/make_github_url.py --base https://github.com/USER/bohrium-skills
    python tools/make_github_url.py --base https://github.com/USER/bohrium-skills --write

Without --write it only prints what each file would contain.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

# project directory on this machine -> (skill directory in the repo, challenge id, title, attempt)
SKILLS = [
    ("pdf-paper-parse", "pdflit", "product-arena-08-3027d350", "阅读01｜文献文档解析", 122103),
    ("litrans", "litrans", "product-arena-01-5a9928c1", "阅读03｜文献翻译", 122105),
    ("kgbuild", "kgbuild", "product-arena-10-760d1a0b", "阅读15｜文献知识图谱构建", 122106),
    ("mwrite", "mwrite", "product-arena-05-64faa4a2", "写作09｜方法与实验章节写作", 122140),
    ("notecard", "notecard", "product-arena-06-6d8cf72b", "阅读10｜文献总结与结构化笔记", 122170),
    ("nanopub", "nanopub", "product-arena-09-0e8befd4", "阅读14｜Nanopublication", 122298),
    ("polish", "polish", "product-arena-02-7051d92d", "写作02｜学术语言润色", 122324),
    ("cite", "cite", "product-arena-03-429cc14d", "写作04｜参考文献与引用管理", 122386),
    ("intro", "intro", "product-arena-04-4b82ad21", "写作08｜引言与相关工作写作", 122473),
    ("latex", "latex", "product-arena-07-865de7e4", "写作13｜LaTeX 写作与编译", 122546),
]


def content_for(base: str, branch: str, skill: str) -> str:
    base = base.rstrip("/")
    # A directory link, so the reviewer lands on this challenge's work directly.
    return f"{base}/tree/{branch}/skills/{skill}\nSKILL.md\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True,
                    help="public repo URL, e.g. https://github.com/USER/bohrium-skills")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--deliverables-root", default=str(Path.home() / "dsh work" / "build"),
                    help="directory holding <project>/deliverables")
    ap.add_argument("--write", action="store_true", help="actually write the files")
    args = ap.parse_args()

    root = Path(args.deliverables_root)
    written = []
    for project, skill, challenge, title, attempt in SKILLS:
        target_dir = root / project / "deliverables"
        text = content_for(args.base, args.branch, skill)
        if args.write:
            if not target_dir.is_dir():
                print(f"SKIP {project}: {target_dir} not found")
                continue
            (target_dir / "GITHUB_URL.txt").write_text(text, encoding="utf-8")
            written.append(str(target_dir / "GITHUB_URL.txt"))
        print(f"{attempt:>7}  {skill:<10} {challenge:<28} -> {text.splitlines()[0]}")

    if args.write:
        print(f"\nwrote {len(written)} file(s)")
        print(json.dumps({"written": written}, indent=2))
    else:
        print("\n(dry run: pass --write to create the files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
