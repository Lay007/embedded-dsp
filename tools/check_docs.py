"""Check required foundation files and local Markdown links."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "README.md", "README_RU.md", "LICENSE", "CONTRIBUTING.md",
    "docs/architecture.md", "docs/methodology.md", "docs/roadmap.md",
    "platforms/stm32f767zi/README.md",
)


def main():
    errors = [f"Missing required file: {p}" for p in REQUIRED
              if not (ROOT / p).is_file()]
    count = 0
    for path in sorted(ROOT.rglob("*.md")):
        if ".git" in path.parts:
            continue
        for match in re.finditer(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8")):
            link = match.group(1).split("#", 1)[0]
            if not link or "://" in link or link.startswith("mailto:"):
                continue
            count += 1
            if not (path.parent / link).exists():
                errors.append(f"{path.relative_to(ROOT)}: missing link {link}")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Documentation checks passed: {len(REQUIRED)} required files, {count} local links.")


if __name__ == "__main__":
    main()
