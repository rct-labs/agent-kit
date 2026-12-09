#!/usr/bin/env python3
"""Synchronize or verify the Plugins & Skills catalog table in README.md."""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

START_MARKER = "<!-- catalog:start -->"
END_MARKER = "<!-- catalog:end -->"
_YAML_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):(.*)$")


def _clean_cell(text: str) -> str:
    collapsed = " ".join(text.split())
    return collapsed.replace("|", "\\|")


def _strip_quotes(text: str) -> str:
    s = text.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return s[1:-1]
    return s


def parse_skill_frontmatter(skill_md: Path) -> tuple[str, str]:
    """Extract (name, description) from a SKILL.md YAML frontmatter block."""
    lines = skill_md.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"Missing YAML frontmatter start in {skill_md}")
    try:
        end_idx = lines[1:].index("---") + 1
    except ValueError as exc:
        raise ValueError(f"Missing YAML frontmatter end in {skill_md}") from exc

    fm_lines = lines[1:end_idx]
    fields: dict[str, str] = {}
    i = 0
    while i < len(fm_lines):
        match = _YAML_KEY_RE.match(fm_lines[i])
        if not match:
            i += 1
            continue
        key = match.group(1)
        rest = match.group(2).strip()
        if rest in (">", ">-", "|", "|-"):
            block_lines: list[str] = []
            i += 1
            while i < len(fm_lines):
                nxt = fm_lines[i]
                if _YAML_KEY_RE.match(nxt) and not nxt.startswith((" ", "\t")):
                    break
                if nxt.startswith((" ", "\t")) or not nxt.strip():
                    block_lines.append(nxt.strip())
                    i += 1
                else:
                    break
            fields[key] = " ".join(part for part in block_lines if part)
        else:
            fields[key] = _strip_quotes(rest)
            i += 1

    name = fields.get("name", "").strip() or skill_md.parent.name
    desc = fields.get("description", "").strip()
    if not desc:
        raise ValueError(f"Frontmatter missing description in {skill_md}")
    return name, desc


def _plural(count: int, singular: str) -> str:
    return f"{count} {singular}" if count == 1 else f"{count} {singular}s"


def _count_plugin_components(plugin_dir: Path) -> str:
    skills_count = len(list((plugin_dir / "skills").glob("*/SKILL.md")))
    rules_count = len(list((plugin_dir / "rules").glob("*.md")))
    hooks_count = 0
    hooks_file = plugin_dir / "hooks.json"
    if hooks_file.is_file():
        data = json.loads(hooks_file.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            hooks_count = len(data)

    parts: list[str] = []
    if skills_count:
        parts.append(_plural(skills_count, "skill"))
    if rules_count:
        parts.append(_plural(rules_count, "rule"))
    if hooks_count:
        parts.append(_plural(hooks_count, "hook"))
    return ", ".join(parts) if parts else "—"


def generate_catalog(repo_root: Path) -> str:
    """Build the Markdown catalog block for plugins/ and skills/."""
    lines: list[str] = ["### Plugins (`plugins/`)", ""]
    plugins_dir = repo_root / "plugins"
    plugin_dirs = (
        sorted(
            p for p in plugins_dir.iterdir()
            if p.is_dir() and (p / "plugin.json").is_file()
        )
        if plugins_dir.is_dir()
        else []
    )

    if plugin_dirs:
        lines.extend(
            [
                "| Name | Version | Components | Description |",
                "| :--- | :--- | :--- | :--- |",
            ]
        )
        for pdir in plugin_dirs:
            manifest = json.loads((pdir / "plugin.json").read_text(encoding="utf-8"))
            name = _clean_cell(str(manifest.get("name") or pdir.name))
            version = _clean_cell(str(manifest.get("version") or "0.1.0"))
            desc = _clean_cell(str(manifest.get("description") or ""))
            components = _clean_cell(_count_plugin_components(pdir))
            lines.append(
                f"| [`{name}`](plugins/{pdir.name}/) | `{version}` | `{components}` | {desc} |"
            )
    else:
        lines.append("*No plugins registered yet.*")

    lines.extend(["", "### Skills (`skills/`)", ""])
    skills_dir = repo_root / "skills"
    skill_dirs = (
        sorted(
            s for s in skills_dir.iterdir()
            if s.is_dir() and (s / "SKILL.md").is_file()
        )
        if skills_dir.is_dir()
        else []
    )

    if skill_dirs:
        lines.extend(
            [
                "| Name | Description |",
                "| :--- | :--- |",
            ]
        )
        for sdir in skill_dirs:
            name, desc = parse_skill_frontmatter(sdir / "SKILL.md")
            lines.append(
                f"| [`{_clean_cell(name)}`](skills/{sdir.name}/) | {_clean_cell(desc)} |"
            )
    else:
        lines.append("*Reserved for future standalone cross-project skills.*")

    return "\n".join(lines)


def render_readme(readme_text: str, catalog_md: str) -> str:
    """Replace content between catalog markers in README.md."""
    start_idx = readme_text.find(START_MARKER)
    end_idx = readme_text.find(END_MARKER)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise ValueError(
            f"README.md must contain both {START_MARKER} and {END_MARKER} in order."
        )
    before = readme_text[: start_idx + len(START_MARKER)]
    after = readme_text[end_idx:]
    return f"{before}\n\n{catalog_md}\n\n{after}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync or check README.md catalog.")
    parser.add_argument(
        "--repo-root",
        default=str(Path(__file__).resolve().parent.parent),
        help="Path to agent-kit repository root.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify README.md matches generated catalog without modifying it.",
    )
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    readme_path = repo_root / "README.md"
    current = readme_path.read_text(encoding="utf-8")
    catalog = generate_catalog(repo_root)
    expected = render_readme(current, catalog)

    if args.check:
        if current == expected:
            print("ok: README.md catalog is up to date.")
            return 0
        diff = "".join(
            difflib.unified_diff(
                current.splitlines(keepends=True),
                expected.splitlines(keepends=True),
                fromfile="README.md (current)",
                tofile="README.md (expected)",
            )
        )
        print("FAIL: README.md catalog is out of sync. Run `python3 ./scripts/sync_readme.py`.", file=sys.stderr)
        print(diff, file=sys.stderr)
        return 1

    if current != expected:
        readme_path.write_text(expected, encoding="utf-8")
        print(f"updated: {readme_path}")
    else:
        print("ok: README.md catalog already up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
