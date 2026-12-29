#!/usr/bin/env python3
"""Check Markdown links, ownership, and ignored-source cleanliness."""

from __future__ import annotations

from collections.abc import Iterator
import json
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

def register_fields(raw: object, prefix: str = "") -> Iterator[tuple[str, str, str]]:
    """Yield the JSON location, field and text independently of whitespace and member order."""
    if isinstance(raw, dict):
        for key, value in raw.items():
            location = f"{prefix}/{key}"
            yield location, key, value if isinstance(value, str) else ""
            if isinstance(value, (dict, list)):
                yield from register_fields(value, location)
            ####
        ####
    elif isinstance(raw, list):
        for index, item in enumerate(raw):
            yield from register_fields(item, f"{prefix}/{index}")
        ####
    elif isinstance(raw, str):
        # Bare strings in arrays have no named-field exemption.
        yield prefix, "", raw
    ####
####


def source_text(relative: Path, text: str) -> Iterator[tuple[str, str]]:
    """Keep citation exceptions local to the specific register field, even for compact JSON."""
    lidar = relative == Path("research/lidar/data/register.json")
    receipt = relative == Path("research/evidence/data/backups.json")
    if not lidar and not receipt and relative != Path("research/evidence/data/register.json"):
        for line_number, line in enumerate(text.splitlines(), start=1):
            yield str(line_number), line
        ####
        return
    ####
    for location, key, value in register_fields(json.loads(text)):
        if receipt:
            if key in {"url", "archive_url"} and value.startswith("https://"):
                value = re.sub("(?i)manual", "", value)
            elif key == "note":
                value = re.sub(r"(?i)(?<![\w./\\])manual(?=\s|[.,](?:\s|$)|$)", "", value)
            ####
        elif lidar:
            if key in {"url", "archive_url", "revision", "locator", "condition", "source_id", "filename"}:
                value = re.sub("(?i)manual", "", value)
            ####
            if key == "xsens_manual":
                key = ""
            ####
        elif key in {"url", "retrieval_url", "archive_url"} and value.startswith("https://"):
            value = re.sub("(?i)manual", "", value)
        elif key in {"title", "condition", "issue"}:
            value = re.sub(r'(?i)(?<![\w./\\])manual(?=[\s;"]|$)', "", value)
        ####
        yield location, key + " " + value
    ####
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
        for location, line in source_text(relative, text):
            if FORBIDDEN.search(PUBLIC_GUIDE.sub("", line)):
                errors.append(f"{relative}:{location}: forbidden ignored-source or document reference")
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
