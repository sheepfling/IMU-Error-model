#!/usr/bin/env python3
"""Check Markdown links, ownership, and ignored-source cleanliness."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit


try:
    from format_markdown import format_markdown_text
except ModuleNotFoundError:
    from scripts.format_markdown import format_markdown_text
####

ROOT = Path(__file__).resolve().parents[1]
TOP_LEVEL_ALLOWLIST = {Path("README.md"), Path("CHANGELOG.md")}
# Public documentation URLs may contain the word "manual" in their paths.
# Exact public LiDAR guide paths also appear in the profile and citation indexes.
PUBLIC_GUIDE = re.compile(
    r"https://(?:robu-prod-media[.]s3[.]ap-south-1[.]amazonaws[.]com/uploads/2025/02/Livox_Mid-360_User_Manual_EN[.]pdf"
    r"|www[.]sachtleben-technology[.]com/assets/downloads/livox-avia-user-manual[.]pdf"
    r"|www[.]livoxtech[.]com/[a-f0-9]+/assets/horizon/Livox%20Horizon%20user%20manual%20v1[.]0[.]pdf)"
    "|"
    r"https://support\.sbg-systems\.com/sc/imu/[\w.-]+/[\w-]+-user-manual(?=/|\")"
    r"|(?i:https://media\.digikey\.com/pdf/data%20sheets/honeywell%20pdfs/hg(?:1120|4930)_perfandenvriomanual_jul2017\.pdf)"
)
FORBIDDEN = re.compile(r"INBOX/|research/sources/|manual|source document", re.IGNORECASE)
LINK = re.compile(r"(?<!!)\[[^]]*]\(([^)]+)\)")
MALFORMED_LINK = re.compile(r"(?<!!)\[[^]\n]+]\([^)\n]*$")
SOURCE_SUFFIXES = {".c", ".cfg", ".cpp", ".h", ".json", ".jsonl", ".py", ".tex", ".toml", ".yaml", ".yml"}

def markdown_files() -> list[Path]:
    return sorted(
        path.relative_to(ROOT)
        for path in ROOT.rglob("*.md")
        if ".git" not in path.parts and ".pytest_cache" not in path.parts and ".venv" not in path.parts
        and not is_gitignored(path.relative_to(ROOT).as_posix())
    )
####

def link_target(raw: str) -> str:
    target = raw.strip().strip("<>").split(" ", 1)[0]
    return target
####


def link_target_error(target: str, *, evidence: bool = False) -> str | None:
    """Allow public HTTPS references in profile research notes."""
    if "\\" in target:
        return "link uses platform-specific backslash separators"
    ####
    parsed = urlsplit(target)
    if evidence and parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password:
        return None
    ####
    if parsed.scheme or target.startswith(("/", "//")):
        return "link is not relative"
    ####
    return None
####


def is_gitignored(relative: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--quiet", "--", relative],
        cwd=ROOT,
        check=False,
    )
    return result.returncode == 0
####

def source_files() -> list[Path]:
    return sorted(
        path.relative_to(ROOT)
        for path in ROOT.rglob("*")
        if path.is_file()
        and path.suffix.lower() in SOURCE_SUFFIXES
        and ".git" not in path.parts
        and ".pytest_cache" not in path.parts
        and ".venv" not in path.parts
        and path.relative_to(ROOT) != Path("scripts/check_markdown.py")
        and path.relative_to(ROOT) != Path(".gitignore")
        and ".github" not in path.parts
        and not is_gitignored(path.relative_to(ROOT).as_posix())
    )
####

def check() -> list[str]:
    files = markdown_files()
    errors: list[str] = []
    linked: set[Path] = set()

    for relative in files:
        path = ROOT / relative
        text = path.read_text(encoding="utf-8")
        if format_markdown_text(text) != text:
            errors.append(f"{relative}: Markdown whitespace or block spacing is not normalized")
        ####
        for line_number, line in enumerate(text.splitlines(), start=1):
            if FORBIDDEN.search(line):
                errors.append(f"{relative}:{line_number}: forbidden source-document reference")
            ####
            if MALFORMED_LINK.search(line):
                errors.append(f"{relative}:{line_number}: malformed Markdown link")
            ####
            for match in LINK.finditer(line):
                target = link_target(match.group(1))
                target_error = link_target_error(target, evidence=relative.parent == Path("examples/imu_profiles"))
                if target_error:
                    errors.append(f"{relative}:{line_number}: {target_error}: {target}")
                    continue
                ####
                target_path = target.split("#", 1)[0]
                if not target_path or urlsplit(target).scheme == "https":
                    continue
                ####
                resolved = (path.parent / target_path).resolve()
                try:
                    resolved.relative_to(ROOT)
                except ValueError:
                    errors.append(f"{relative}:{line_number}: link escapes repository: {target}")
                    continue
                ####
                if not resolved.exists():
                    errors.append(f"{relative}:{line_number}: link target does not exist: {target}")
                    continue
                ####
                ignored = resolved.relative_to(ROOT).as_posix()
                if is_gitignored(ignored):
                    errors.append(f"{relative}:{line_number}: link target is gitignored: {target}")
                    continue
                ####
                resolved_relative = resolved.relative_to(ROOT)
                if resolved_relative.suffix.lower() == ".md":
                    linked.add(resolved_relative)
                ####
            ####
        ####
    ####

    for relative in source_files():
        path = ROOT / relative
        text = path.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), start=1):
            # The research register quotes public guide titles and HTTPS addresses.
            if relative == Path("research/lidar/data/register.json"):
                # Keep source titles, filenames and identifiers verbatim in the evidence register.
                if re.match(r'\s*"(?:url|archive_url|revision|locator|condition|source_id|filename|xsens_manual)":', line):
                    line = re.sub("(?i)manual", "", line)
                ####
            ####
            if relative == Path("research/evidence/data/register.json"):
                if re.match(r'\s*"(?:url|retrieval_url|archive_url)": "https://', line):
                    line = re.sub(r"(?i)manual", "", line)
                elif re.match(r'\s*"(?:title|condition|issue)": ', line):
                    line = re.sub(r'(?i)(?<![\w./\\])manual(?=[\s;"])', "", line)
                ####
            ####
            if FORBIDDEN.search(PUBLIC_GUIDE.sub("", line)):
                errors.append(f"{relative}:{line_number}: forbidden ignored-source or document reference")
            ####
        ####
    ####

    for relative in files:
        if relative not in TOP_LEVEL_ALLOWLIST and relative not in linked:
            errors.append(f"{relative}: orphan Markdown file")
        ####
    ####
    return errors
####

def main() -> int:
    errors = check()
    if errors:
        print("Markdown cleanliness check failed:", file=sys.stderr)
        print("\n".join(errors), file=sys.stderr)
        return 1
    ####
    print(f"Markdown cleanliness check passed ({len(markdown_files())} files).")
    return 0
####

if __name__ == "__main__":
    raise SystemExit(main())
####
