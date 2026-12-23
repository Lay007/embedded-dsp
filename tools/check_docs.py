"""Check required documentation, language pairs and local Markdown links."""

from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "README.md", "LICENSE", "CONTRIBUTING.md",
    "docs/architecture.md", "docs/methodology.md", "docs/roadmap.md",
    "platforms/stm32f767zi/README.md", "platforms/stm32f767zi/bringup.md",
    "experiments/000_bringup/README.md", "experiments/000_bringup/results/README.md",
)


def repository_markdown():
    # Git excludes the CMake work trees, including third-party Markdown files.
    output = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "*.md"],
        cwd=ROOT,
    )
    return sorted({ROOT / name for name in output.decode("utf-8").split("\0") if name})


def translation(path):
    stem = path.stem
    stem = stem[:-3] if stem.endswith("_RU") else stem + "_RU"
    return path.with_name(stem + path.suffix)


def main():
    errors = [f"Missing required file: {p}" for p in REQUIRED if not (ROOT / p).is_file()]
    count = 0
    for path in repository_markdown():
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        links = re.findall(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8"))
        if path.name not in ("AGENTS.md", "CLAUDE.md") and relative.parts[0] != ".github":
            counterpart = translation(path)
            if not counterpart.is_file():
                errors.append(f"{relative}: missing translation {counterpart.name}")
            elif counterpart.name not in links:
                errors.append(f"{relative}: missing link to {counterpart.name}")
        for target in links:
            link = target.split("#", 1)[0]
            if not link or "://" in link or link.startswith("mailto:"):
                continue
            count += 1
            if not (path.parent / link).exists():
                errors.append(f"{relative}: missing link {link}")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Documentation checks passed: {len(REQUIRED)} required files, {count} local links.")


if __name__ == "__main__":
    main()
