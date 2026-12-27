"""Validate GA4 content-group coverage for the wright docs site.

Every built docs page must resolve to a content group (never "other") and
every group declared in mkdocs.yml must be reachable by at least one page,
so new pages never silently report as "other" in GA4.

Run after a build:

    uv run zensical build
    uv run python scripts/validate_ga_content_groups.py

Exit code 0: full two-directional coverage. Exit code 1: coverage gaps or
undeclared groups. The matching semantics here must mirror the Jinja logic
in overrides/main.html (prefix rule: path equals the prefix or falls under
it with a trailing "/"; index.md maps to "home").
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
MKDOCS_YML = REPO_ROOT / "mkdocs.yml"
SITEMAP = REPO_ROOT / "site" / "sitemap.xml"
HOME = "docs-home"
FALLBACK = "other"


def resolve_group(src_path: str, rules: list[dict]) -> str:
    """Map a page source path (no .md) to a content group."""
    if src_path == "index":
        return HOME
    for rule in rules:
        prefix = rule["prefix"]
        if src_path == prefix or src_path.startswith(f"{prefix}/"):
            return rule["group"]
    return FALLBACK


def page_paths(sitemap: Path) -> list[str]:
    """Built page paths from the sitemap, as source paths without .md."""
    root = ET.parse(sitemap).getroot()
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    site_url = yaml.safe_load(MKDOCS_YML.read_text())["site_url"].rstrip("/")
    paths = []
    for loc in root.findall("sm:url/sm:loc", ns):
        path = loc.text.strip().removeprefix(site_url).strip("/")
        path = path.removesuffix("index.html").removesuffix(".html")
        path = path.strip("/")
        paths.append(path or "index")
    return paths


def main() -> int:
    """Check sitemap pages against declared groups, both directions."""
    config = yaml.safe_load(MKDOCS_YML.read_text())
    rules = (config.get("extra", {}).get("ga", {}) or {}).get("content_groups", [])
    if not SITEMAP.exists():
        print("site/sitemap.xml not found; run: uv run zensical build")
        return 1
    if not rules:
        print("no extra.ga.content_groups declared in mkdocs.yml")
        return 1

    pages = [p for p in page_paths(SITEMAP) if p != "404"]
    declared = {rule["group"] for rule in rules}
    resolved: dict[str, str] = {path: resolve_group(path, rules) for path in pages}

    failures: list[str] = []
    uncovered = [
        path
        for path, group in resolved.items()
        if path != "index" and (group == FALLBACK or group not in declared)
    ]
    if uncovered:
        failures.append(f"pages with no group: {sorted(uncovered)}")
    unused = declared - set(resolved.values())
    if unused:
        failures.append(f"groups no page resolves to: {sorted(unused)}")
    if HOME not in resolved.values():
        failures.append("no homepage resolved to 'docs-home'")

    if failures:
        print("GA4 content-group coverage FAILED:")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    summary: dict[str, int] = {}
    for group in resolved.values():
        summary[group] = summary.get(group, 0) + 1
    print(f"GA4 content-group coverage OK: {len(pages)} pages")
    for group in sorted(summary):
        print(f"  {group}: {summary[group]} page(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
