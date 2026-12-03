"""Check that relative links in Markdown files resolve (files and #anchors). Stdlib only.

    python3 scripts/check_links.py README.md docs/*.md docs/*/*.md

With no arguments (run from the repo root) it checks README.md and every tracked Markdown
file under docs/. External links (http, https, mailto) are not fetched. Exits 1 and lists
every broken link.
"""

import re
import subprocess
import sys
from pathlib import Path

LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
FENCE = re.compile(r"^(```|~~~)")


def slug(heading: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces to hyphens.

    >>> slug(" 1. Problem and one story")
    '1-problem-and-one-story'
    >>> slug(" Photo and voice check (Milestone 4)")
    'photo-and-voice-check-milestone-4'
    >>> slug(" Recall attempts: `start_hint_level`")
    'recall-attempts-start_hint_level'
    """
    text = re.sub(r"[`*]|<[^>]+>", "", heading.strip().lower())
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(path: Path) -> set[str]:
    """Every heading anchor in a Markdown file (duplicates get -1, -2 like GitHub)."""
    seen: dict[str, int] = {}
    out, fenced = set(), False
    for line in path.read_text().splitlines():
        if FENCE.match(line):
            fenced = not fenced
        if fenced or not line.startswith("#"):
            continue
        base = slug(line.lstrip("#"))
        n = seen.get(base, 0)
        seen[base] = n + 1
        out.add(base if n == 0 else f"{base}-{n}")
    return out


def broken_links(path: Path) -> list[str]:
    """Relative links in one file whose target file or anchor does not exist."""
    problems, fenced = [], False
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        if FENCE.match(line):
            fenced = not fenced
        if fenced:
            continue
        for target in LINK.findall(re.sub(r"`[^`]*`", "", line)):
            if re.match(r"^[a-z]+:", target):
                continue
            file_part, _, anchor = target.partition("#")
            dest = (path.parent / file_part).resolve() if file_part else path.resolve()
            if not dest.exists():
                problems.append(f"{path}:{number}: missing {target}")
            elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
                problems.append(f"{path}:{number}: no anchor #{anchor} in {dest.name}")
    return problems


def main(paths: list[str]) -> int:
    if not paths:  # git's "*" also matches "/", so this covers docs/ at every depth
        cmd = ["git", "ls-files", "README.md", "docs/*.md"]
        paths = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.split()  # noqa: S603, S607
    problems = [p for name in paths for p in broken_links(Path(name))]
    print("\n".join(problems) or f"all relative links resolve ({len(paths)} files)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
