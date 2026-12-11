#!/usr/bin/env python
#MISE description="Show an overview of the dev folder (plans, studies, issues, backlog, principles)"
#MISE raw_args=true
"""Summarize the dev folder or list items per category with an optional item limit."""

import argparse
from collections import Counter
from dataclasses import dataclass
import os
from pathlib import Path
import re
from typing import Optional, Sequence

CATEGORIES = ("plans", "studies", "issues", "backlog", "principles")
DEFAULT_LIMIT = 5

STEP_FILE_PATTERN = re.compile(r"^\d+-.*\.md$", re.IGNORECASE)
FRONT_MATTER_LINE = re.compile(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$")

ISSUE_SEVERITY_ORDER = ("critical", "major", "minor", "trivial")
BACKLOG_VALUE_ORDER = ("Critical", "High", "Medium", "Low")
ISSUE_DETAIL_FIELDS = ("severity", "status", "kind", "complexity")
BACKLOG_DETAIL_FIELDS = ("value", "effort", "complexity")


@dataclass(frozen=True)
class DevItem:
    """Single item discovered inside a dev category directory."""

    name: str
    title: str
    is_dir: bool
    metadata: dict[str, str]
    steps: int = 0
    has_open_questions: bool = False


@dataclass(frozen=True)
class CategoryReport:
    """Scan result for one category under dev/."""

    name: str
    exists: bool
    items: tuple[DevItem, ...]


def project_root() -> Path:
    """Resolve the target project root from MISE_PROJECT_ROOT or cwd."""
    env_root = os.environ.get("MISE_PROJECT_ROOT", "").strip()
    return Path(env_root) if env_root else Path.cwd()


def parse_markdown_info(text: str, fallback_title: str) -> tuple[dict[str, str], str]:
    """Extract simple YAML front matter pairs and the first H1 heading."""
    lines = text.lstrip("\ufeff").splitlines()
    metadata: dict[str, str] = {}
    index = 0

    if lines and lines[0].strip() == "---":
        for end in range(1, len(lines)):
            stripped = lines[end].strip()
            if stripped in ("---", "..."):
                for raw in lines[1:end]:
                    entry = raw.strip()
                    if not entry or entry.startswith("#"):
                        continue
                    match = FRONT_MATTER_LINE.match(entry)
                    if match:
                        key = match.group(1).lower()
                        value = _unquote(match.group(2).strip())
                        if value:
                            metadata[key] = value
                index = end + 1
                break

    in_fence = False
    for raw in lines[index:]:
        stripped = raw.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if not in_fence and stripped.startswith("# "):
            heading = stripped[2:].strip()
            if heading:
                return metadata, heading

    return metadata, fallback_title


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1].strip()
    return value


def _scan_item(category: str, entry: Path) -> DevItem:
    if entry.is_dir():
        readme = entry / "README.md"
        if readme.is_file():
            metadata, title = parse_markdown_info(readme.read_text(encoding="utf-8"), entry.name)
        else:
            metadata, title = {}, entry.name
        steps = 0
        has_open_questions = False
        if category == "plans":
            steps = sum(
                1 for child in entry.iterdir()
                if child.is_file() and STEP_FILE_PATTERN.match(child.name)
            )
        elif category == "studies":
            open_questions = entry / "open-questions.md"
            has_open_questions = (
                open_questions.is_file()
                and bool(open_questions.read_text(encoding="utf-8").strip())
            )
        return DevItem(
            name=entry.name,
            title=title,
            is_dir=True,
            metadata=metadata,
            steps=steps,
            has_open_questions=has_open_questions,
        )

    metadata, title = parse_markdown_info(entry.read_text(encoding="utf-8"), entry.stem)
    return DevItem(name=entry.stem, title=title, is_dir=False, metadata=metadata)


def scan_dev(root: Path) -> list[CategoryReport]:
    """Scan dev/ categories under root and return deterministic reports."""
    dev_dir = root / "dev"
    if not dev_dir.is_dir():
        raise FileNotFoundError(f"dev directory not found: {dev_dir}")

    reports: list[CategoryReport] = []
    for category in CATEGORIES:
        category_dir = dev_dir / category
        if not category_dir.is_dir():
            reports.append(CategoryReport(name=category, exists=False, items=()))
            continue

        entries = sorted(category_dir.iterdir(), key=lambda path: path.name.lower())
        items: list[DevItem] = []
        for entry in entries:
            if entry.name.startswith(".") or entry.name.lower() == "readme.md":
                continue
            if entry.is_dir() or (entry.is_file() and entry.suffix.lower() == ".md"):
                items.append(_scan_item(category, entry))
        reports.append(CategoryReport(name=category, exists=True, items=tuple(items)))

    return reports


def _format_counts(counts: Counter[str], preferred_order: tuple[str, ...]) -> str:
    by_lower: dict[str, tuple[str, int]] = {}
    for label, count in counts.items():
        key = label.lower()
        if key in by_lower:
            existing_label, existing_count = by_lower[key]
            by_lower[key] = (existing_label, existing_count + count)
        else:
            by_lower[key] = (label, count)

    parts: list[str] = []
    seen: set[str] = set()
    for preferred in preferred_order:
        key = preferred.lower()
        if key in by_lower:
            parts.append(f"{preferred}: {by_lower[key][1]}")
            seen.add(key)

    for key in sorted(by_lower):
        if key not in seen and key != "unspecified":
            label, count = by_lower[key]
            parts.append(f"{label}: {count}")
    if "unspecified" in by_lower and "unspecified" not in seen:
        parts.append(f"unspecified: {by_lower['unspecified'][1]}")
    return ", ".join(parts)


def summarize_items(category: str, items: tuple[DevItem, ...]) -> str:
    """Build a concise breakdown for a category when items are not listed individually."""
    if not items:
        return ""
    if category == "issues":
        counts = Counter(item.metadata.get("severity") or "unspecified" for item in items)
        return _format_counts(counts, ISSUE_SEVERITY_ORDER)
    if category == "backlog":
        counts = Counter(item.metadata.get("value") or "unspecified" for item in items)
        return _format_counts(counts, BACKLOG_VALUE_ORDER)
    if category == "plans":
        total_steps = sum(item.steps for item in items)
        if total_steps:
            noun = "step" if total_steps == 1 else "steps"
            return f"{total_steps} {noun} total"
        return ""
    if category == "studies":
        with_questions = sum(1 for item in items if item.has_open_questions)
        if with_questions:
            return f"{with_questions} with open-questions.md"
        return ""
    return ""


def _format_detailed_item(category: str, item: DevItem) -> str:
    if item.title.lower() != item.name.lower():
        line = f"  - {item.name}: {item.title}"
    else:
        line = f"  - {item.name}"

    if category == "plans" and item.steps:
        noun = "step" if item.steps == 1 else "steps"
        line = f"{line} ({item.steps} {noun})"
    elif category == "studies" and item.has_open_questions:
        line = f"{line} [open-questions.md]"
    elif category == "issues":
        fields = [
            f"{field}={item.metadata[field]}"
            for field in ISSUE_DETAIL_FIELDS
            if field in item.metadata
        ]
        if fields:
            line = f"{line} [{', '.join(fields)}]"
    elif category == "backlog":
        fields = [
            f"{field}={item.metadata[field]}"
            for field in BACKLOG_DETAIL_FIELDS
            if field in item.metadata
        ]
        if fields:
            line = f"{line} [{', '.join(fields)}]"
    return line


def format_overview(
    reports: list[CategoryReport],
    *,
    detailed: bool = False,
    limit: int = DEFAULT_LIMIT,
) -> str:
    """Format scanned dev/ reports in summarized or detailed view."""
    if not detailed:
        lines = ["dev overview (summary)"]
        name_width = max(len(report.name) for report in reports)
        for report in reports:
            label = report.name.ljust(name_width)
            if not report.exists:
                lines.append(f"  {label}  missing")
                continue
            count = len(report.items)
            if count == 0:
                lines.append(f"  {label}  {count:2d}")
                continue
            if limit == 0 or count <= limit:
                names = ", ".join(item.name for item in report.items)
                lines.append(f"  {label}  {count:2d}  ({names})")
            else:
                breakdown = summarize_items(report.name, report.items)
                noun = "item" if limit == 1 else "items"
                detail = breakdown if breakdown else f">{limit} {noun}"
                lines.append(f"  {label}  {count:2d}  ({detail})")
        return "\n".join(lines)

    lines = ["dev overview (detailed)"]
    for report in reports:
        lines.append("")
        if not report.exists:
            lines.append(f"{report.name} (missing)")
            continue
        count = len(report.items)
        lines.append(f"{report.name} ({count})")
        if count == 0:
            lines.append("  (none)")
            continue
        if limit > 0 and count > limit:
            breakdown = summarize_items(report.name, report.items)
            if breakdown:
                lines.append(f"  summarized (exceeds limit of {limit}): {breakdown}")
            else:
                lines.append(f"  summarized (exceeds limit of {limit})")
            lines.append("  use --detailed --limit 0 to list all items")
            continue
        for item in report.items:
            lines.append(_format_detailed_item(report.name, item))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for the dev overview task."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "-s", "--summary",
        action="store_true",
        help="show summarized view for all categories (default)",
    )
    mode.add_argument(
        "-d", "--detailed",
        action="store_true",
        help="show detailed view listing items per category (summarizes categories exceeding --limit)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=(
            f"max items to list per category before summarizing "
            f"(default: {DEFAULT_LIMIT}; 0 disables the limit)"
        ),
    )
    return parser


def main(argv: Optional[Sequence[str]] = None, root: Optional[Path] = None) -> int:
    """Parse arguments, scan dev/, and print the formatted overview."""
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.limit < 0:
        parser.error("--limit must be 0 or greater")
    base = root if root is not None else project_root()
    try:
        reports = scan_dev(base)
    except OSError as error:
        parser.exit(1, f"dev: {error}\n")
    print(format_overview(reports, detailed=arguments.detailed, limit=arguments.limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
