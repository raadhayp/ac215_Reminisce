"""Markdown table of test results and line coverage for the CI run page ($GITHUB_STEP_SUMMARY).

    python3 scripts/ci_summary.py results/

Each subfolder of results/ is one suite (named after the folder, minus a `results-` prefix) and
holds any JUnit XML files (pytest --junitxml, Vitest, Playwright) and at most one Cobertura
coverage XML (pytest-cov, Vitest). Files are told apart by their root tag. Standard library only.
"""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

GATE = 50  # % line coverage each Python service must reach (M4); CI enforces it in pytest
TARGET = 70  # % line coverage aimed for by Milestone 5


def junit_counts(root: ET.Element) -> dict[str, int]:
    """passed / failed / skipped from a <testsuites> or <testsuite> root."""
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    total = sum(int(s.get("tests", 0)) for s in suites)
    failed = sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in suites)
    skipped = sum(int(s.get("skipped", 0)) for s in suites)
    return {"passed": total - failed - skipped, "failed": failed, "skipped": skipped}


def suite_row(folder: Path) -> dict:
    """Test counts and line coverage (or None) of one suite's folder."""
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    coverage = None
    for path in sorted(folder.rglob("*.xml")):
        try:
            root = ET.parse(path).getroot()  # noqa: S314 (our own CI's reports, not user input)
        except ET.ParseError:
            continue
        if root.tag in ("testsuites", "testsuite"):
            for key, n in junit_counts(root).items():
                counts[key] += n
        elif root.tag == "coverage" and root.get("line-rate") is not None:
            coverage = 100 * float(root.get("line-rate"))
    return {"name": folder.name.removeprefix("results-"), "coverage": coverage, **counts}


def table(rows: list[dict]) -> str:
    """The markdown summary."""
    lines = [
        "## Tests and coverage",
        "",
        f"Line coverage gate: **{GATE}%** per Python service (Milestone 4). "
        f"Target for Milestone 5: **{TARGET}%**.",
        "",
        "| Suite | Passed | Failed | Skipped | Line coverage | vs. M5 target |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for r in rows:
        if r["coverage"] is None:
            cov, mark = "n/a", ""
        else:
            cov = f"{r['coverage']:.1f}%"
            short = TARGET - r["coverage"]
            mark = f"meets {TARGET}%" if short <= 0 else f"{short:.1f} pts short"
        name = r["name"] + (" (FAILED)" if r["failed"] else "")
        counts = f"{r['passed']} | {r['failed']} | {r['skipped']}"
        lines.append(f"| {name} | {counts} | {cov} | {mark} |")
    if not rows:
        lines.append("| (no results found) | | | | | |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    base = Path(argv[1] if len(argv) > 1 else "results")
    folders = sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
    print(table([suite_row(f) for f in folders]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
