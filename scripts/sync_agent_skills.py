#!/usr/bin/env python3
"""Validate AGENTS.md, .agents/skills, .cursor rules/agents, and sync skills to .cursor/skills."""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS_MD_FILES = (
    ROOT / "AGENTS.md",
    ROOT / "apps" / "backend" / "AGENTS.md",
    ROOT / "apps" / "extension" / "AGENTS.md",
)
AGENTS_MD_MAX_BYTES = 24_000
SKILL_MD_MAX_LINES = 500
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

SRC_SKILLS_DIR = ROOT / ".agents" / "skills"
DST_SKILLS_DIR = ROOT / ".cursor" / "skills"
CURSOR_RULES_DIR = ROOT / ".cursor" / "rules"
CURSOR_AGENTS_DIR = ROOT / ".cursor" / "agents"


def parse_frontmatter(text: str, path: Path) -> tuple[dict[str, str], list[str]]:
    """Parse flat YAML frontmatter (supporting folded/literal block scalars) using stdlib only."""
    errors: list[str] = []
    if not text.startswith("---\n"):
        return {}, [f"{path.relative_to(ROOT)}: missing opening YAML frontmatter delimiter '---'"]
    lines = text.splitlines()
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, [f"{path.relative_to(ROOT)}: missing closing YAML frontmatter delimiter '---'"]

    data: dict[str, str] = {}
    idx = 1
    while idx < end_idx:
        line = lines[idx]
        if not line.strip() or line.lstrip().startswith("#"):
            idx += 1
            continue
        if ":" not in line:
            errors.append(f"{path.relative_to(ROOT)}:{idx + 1}: invalid frontmatter line: {line!r}")
            idx += 1
            continue
        key, raw_val = line.split(":", 1)
        key = key.strip()
        val = raw_val.strip()
        if val in (">-", ">", "|-", "|"):
            block_lines: list[str] = []
            idx += 1
            while idx < end_idx and (lines[idx].startswith("  ") or lines[idx].startswith("\t") or not lines[idx].strip()):
                block_lines.append(lines[idx].strip())
                idx += 1
            data[key] = " ".join(part for part in block_lines if part).strip()
            continue
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        data[key] = val
        idx += 1
    return data, errors


def validate_agents_md() -> list[str]:
    errors: list[str] = []
    for path in AGENTS_MD_FILES:
        if not path.is_file():
            errors.append(f"Missing required file: {path.relative_to(ROOT)}")
            continue
        size = path.stat().st_size
        if size > AGENTS_MD_MAX_BYTES:
            errors.append(
                f"{path.relative_to(ROOT)}: size {size} bytes exceeds {AGENTS_MD_MAX_BYTES}-byte limit"
            )
    return errors


def validate_skills() -> tuple[list[str], int]:
    errors: list[str] = []
    if not SRC_SKILLS_DIR.is_dir():
        return [f"Missing directory: {SRC_SKILLS_DIR.relative_to(ROOT)}"], 0

    skill_dirs = sorted(p for p in SRC_SKILLS_DIR.iterdir() if p.is_dir())
    if not skill_dirs:
        return [f"No skills found in {SRC_SKILLS_DIR.relative_to(ROOT)}"], 0

    for skill_dir in skill_dirs:
        skill_file = skill_dir / "SKILL.md"
        if not skill_file.is_file():
            errors.append(f"Missing SKILL.md in {skill_dir.relative_to(ROOT)}")
            continue
        content = skill_file.read_text(encoding="utf-8")
        line_count = len(content.splitlines())
        if line_count > SKILL_MD_MAX_LINES:
            errors.append(
                f"{skill_file.relative_to(ROOT)}: {line_count} lines exceeds {SKILL_MD_MAX_LINES}-line limit"
            )
        fm, fm_errors = parse_frontmatter(content, skill_file)
        errors.extend(fm_errors)
        name = fm.get("name", "")
        description = fm.get("description", "")
        if not NAME_RE.match(name):
            errors.append(f"{skill_file.relative_to(ROOT)}: invalid skill name {name!r}")
        elif name != skill_dir.name:
            errors.append(
                f"{skill_file.relative_to(ROOT)}: name {name!r} does not match folder {skill_dir.name!r}"
            )
        if not description:
            errors.append(f"{skill_file.relative_to(ROOT)}: empty or missing 'description'")
    return errors, len(skill_dirs)


def validate_cursor_rules() -> tuple[list[str], int]:
    errors: list[str] = []
    if not CURSOR_RULES_DIR.is_dir():
        return [f"Missing directory: {CURSOR_RULES_DIR.relative_to(ROOT)}"], 0

    rule_files = sorted(CURSOR_RULES_DIR.glob("*.mdc"))
    if not rule_files:
        return [f"No .mdc rules found in {CURSOR_RULES_DIR.relative_to(ROOT)}"], 0

    for rule_file in rule_files:
        content = rule_file.read_text(encoding="utf-8")
        fm, fm_errors = parse_frontmatter(content, rule_file)
        errors.extend(fm_errors)
        if not fm.get("description", ""):
            errors.append(f"{rule_file.relative_to(ROOT)}: empty or missing 'description'")
        always_apply = fm.get("alwaysApply", "")
        if always_apply not in ("true", "false"):
            errors.append(
                f"{rule_file.relative_to(ROOT)}: 'alwaysApply' must be boolean true/false (got {always_apply!r})"
            )
    return errors, len(rule_files)


def validate_cursor_agents() -> tuple[list[str], int]:
    errors: list[str] = []
    if not CURSOR_AGENTS_DIR.is_dir():
        return [f"Missing directory: {CURSOR_AGENTS_DIR.relative_to(ROOT)}"], 0

    agent_files = sorted(CURSOR_AGENTS_DIR.glob("*.md"))
    if not agent_files:
        return [f"No agent definitions found in {CURSOR_AGENTS_DIR.relative_to(ROOT)}"], 0

    for agent_file in agent_files:
        content = agent_file.read_text(encoding="utf-8")
        fm, fm_errors = parse_frontmatter(content, agent_file)
        errors.extend(fm_errors)
        name = fm.get("name", "")
        if not NAME_RE.match(name):
            errors.append(f"{agent_file.relative_to(ROOT)}: invalid agent name {name!r}")
        elif name != agent_file.stem:
            errors.append(
                f"{agent_file.relative_to(ROOT)}: name {name!r} does not match filename stem {agent_file.stem!r}"
            )
        if not fm.get("description", ""):
            errors.append(f"{agent_file.relative_to(ROOT)}: empty or missing 'description'")
    return errors, len(agent_files)


def collect_files(base: Path) -> dict[str, bytes]:
    if not base.is_dir():
        return {}
    return {
        str(p.relative_to(base)): p.read_bytes()
        for p in sorted(base.rglob("*"))
        if p.is_file()
    }


def check_mirror() -> list[str]:
    src = collect_files(SRC_SKILLS_DIR)
    dst = collect_files(DST_SKILLS_DIR)
    errors: list[str] = []
    for rel in sorted(set(src) - set(dst)):
        errors.append(f"Missing in .cursor/skills: {rel}")
    for rel in sorted(set(dst) - set(src)):
        errors.append(f"Extra file in .cursor/skills: {rel}")
    for rel in sorted(set(src) & set(dst)):
        if src[rel] != dst[rel]:
            errors.append(f"Out of sync in .cursor/skills: {rel}")
    return errors


def sync_mirror() -> int:
    if DST_SKILLS_DIR.exists():
        shutil.rmtree(DST_SKILLS_DIR)
    shutil.copytree(SRC_SKILLS_DIR, DST_SKILLS_DIR)
    return len(collect_files(DST_SKILLS_DIR))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate configs and verify .cursor/skills matches .agents/skills without writing.",
    )
    args = parser.parse_args()

    errors: list[str] = []
    errors.extend(validate_agents_md())
    skill_errors, skill_count = validate_skills()
    errors.extend(skill_errors)
    rule_errors, rule_count = validate_cursor_rules()
    errors.extend(rule_errors)
    agent_errors, agent_count = validate_cursor_agents()
    errors.extend(agent_errors)

    if errors:
        print("Agent configuration validation FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if args.check:
        mirror_errors = check_mirror()
        if mirror_errors:
            print(".cursor/skills is out of sync with .agents/skills:", file=sys.stderr)
            for err in mirror_errors:
                print(f"  - {err}", file=sys.stderr)
            print("Run 'make sync-agents' to synchronize.", file=sys.stderr)
            return 1
        print(
            f"OK: validated {len(AGENTS_MD_FILES)} AGENTS.md, {skill_count} skills (in sync), "
            f"{rule_count} Cursor rules, and {agent_count} Cursor agents."
        )
        return 0

    copied = sync_mirror()
    print(
        f"OK: synced {copied} file(s) from .agents/skills to .cursor/skills; "
        f"validated {len(AGENTS_MD_FILES)} AGENTS.md, {skill_count} skills, "
        f"{rule_count} Cursor rules, and {agent_count} Cursor agents."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
