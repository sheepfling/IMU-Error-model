"""Check local source bytes or explicitly recover missing originals from reviewed links."""

import argparse
from collections.abc import Callable, Iterable, Sequence
from hashlib import file_digest, sha256
from html import unescape
from http.client import HTTPException
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener

from imu_error_model.qualification import load_ledger
from . import captures


def retrieve(
    digest: str,
    urls: Iterable[str],
    label: str,
    *,
    opener: Callable[..., BinaryIO] | None = None,
) -> bytes:
    """Accept only exact bytes. Never return a changed edition, calendar or landing page as a substitute."""
    failures = []
    session = opener or build_opener(HTTPCookieProcessor()).open
    attempted: list[str] = []
    for url in dict.fromkeys(urls):
        if not url.startswith(("https://", "http://")) or "/web/*/" in url or "/save/" in url:
            continue
        ####
        try:
            with session(url, timeout=60) as response:
                data = response.read()
            ####
            if sha256(data).hexdigest() == digest:
                return data
            ####
            # Some public proceedings require opening the meeting page before its attachment.
            # Follow only an already registered link on the same origin, with ephemeral cookies.
            if b"<html" in data[:4096].lower() and attempted:
                page = unescape(data.decode("utf-8", errors="replace"))
                for link in attempted:
                    if urlsplit(link)[:2] == urlsplit(url)[:2] and link in page:
                        with session(Request(link, headers={"Referer": url}), timeout=60) as attachment:
                            candidate = attachment.read()
                        ####
                        if sha256(candidate).hexdigest() == digest:
                            return candidate
                        ####
                    ####
                ####
            ####
            failures.append(f"{url} (different bytes)")
        except (OSError, HTTPException) as exc:
            failures.append(f"{url} ({exc})")
        ####
        attempted.append(url)
    ####
    raise ValueError(f"No matching source for {label}. " + ", ".join(failures))
####


def routes(documents: list[dict], device: str | None = None) -> dict[str, tuple[str, ...]]:
    """Map complete document hashes to distinct exact archives, live URLs and optional alternate URLs."""
    prefix = {
        record.sha256
        for file in captures.DATA.glob("*.json")
        for record in captures.book(file).records
        if record.extent == "prefix"
    }
    selected = {r["sha256"] for r in documents if device is None or device in r["devices_or_editions"].split(" | ")}
    result: dict[str, tuple[str, ...]] = {}
    for digest in sorted(selected - prefix):
        # A matching page rendering has its own digest. Keep it out of the byte recovery plan.
        links = []
        for doc in documents:
            if doc["sha256"] == digest:
                links.extend(filter(None, doc["exact_archives"].split(" | ")))
                links.append(doc["url"])
                if doc["alternate_live"]:
                    links.append(doc["alternate_live"])
                ####
            ####
        ####
        result[digest] = tuple(dict.fromkeys(links))
    ####
    return result
####


def local_files(directories: Sequence[Path], wanted: set[str]) -> dict[str, Path]:
    """Index matching files by actual bytes, even when the download name differs from the document ID."""
    paths: dict[str, Path] = {}
    for root in directories:
        if not root.is_dir():
            continue
        ####
        for p in root.iterdir():
            if not p.is_file():
                continue
            ####
            with p.open("rb") as stream:
                digest = file_digest(stream, "sha256").hexdigest()
            ####
            if digest in wanted:
                paths.setdefault(digest, p)
            ####
        ####
    ####
    return paths
####


def main(argv: Sequence[str] | None = None) -> int:
    from .allan.ledger import source_rows

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", help="limit to an exact device ID in the source register")
    parser.add_argument("--local", type=Path, nargs="+", default=[], help="additional directories to check by digest")
    parser.add_argument(
        "--fetch", action="store_true", help="retrieve absent complete sources into the ignored local cache"
    )
    args = parser.parse_args(argv)
    documents = source_rows(load_ledger())
    targets = routes(documents, args.device)
    if not targets:
        parser.error("No pinned complete sources for this ID. See python -m research --csv sources.")
    ####
    root = Path("artifacts")
    folders = {
        "pdf": root / "source-pdfs",
        "png": root / "source-images",
        "html": root / "source-pages",
        "txt": root / "source-files",
    }
    found = local_files([*folders.values(), *args.local], set(targets))
    for digest, urls in targets.items():
        if digest not in found and args.fetch:
            try:
                data = retrieve(digest, urls, digest)
            except ValueError as exc:
                print(exc)
                continue
            ####
            kind = (
                "pdf"
                if data.startswith(b"%PDF")
                else "png"
                if data.startswith(b"\x89PNG")
                else "html"
                if b"<html" in data[:4096].lower()
                else "txt"
            )
            path = folders[kind] / f"{digest}.{kind}"
            path.parent.mkdir(exist_ok=True, parents=True)
            # Never overwrite an unexpected file at a digest-named path.
            try:
                with path.open("xb") as output:
                    output.write(data)
                ####
            except FileExistsError:
                print(f"Different file already at {path}. Check the cached edition before retrying.")
                continue
            ####
            found[digest] = path
        ####
        print(digest, found.get(digest, "Missing"), urls[0])
    ####
    print(f"{len(found)} of {len(targets)} complete sources matched locally. Partial captures are excluded.")
    return int(len(found) != len(targets))
####


if __name__ == "__main__":
    raise SystemExit(main())
####
