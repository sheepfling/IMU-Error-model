"""Check local source bytes or explicitly recover missing originals from reviewed links."""

import argparse
from collections.abc import Callable, Iterable, Sequence
from hashlib import file_digest, sha256
from html import unescape
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener

from imu_catalog.qualification import load_ledger
from . import captures
from .contracts import Edition

CACHE = {
    "pdf": "source-pdfs",
    "png": "source-images",
    "html": "source-pages",
    "txt": "source-files",
    "part": "source-prefixes",
}


def verified_path(filename: Path, digest: str) -> Path:
    """Resolve an original filename, a digest-named file or a recovered cache entry offline."""
    kind = filename.suffix.lower().lstrip(".")
    canonical = filename.with_name(f"{digest}.{kind}")
    for path in (filename, canonical, filename.parent / CACHE[kind] / canonical.name):
        if path.is_file():
            with path.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"Unexpected edition of {path}. Expected SHA-256 {digest}")
                ####
            ####
            return path
        ####
    ####
    raise FileNotFoundError(f"Missing {filename} ({digest}). See python -m research.recovery --help.")
####


def cache_copy(root: Path, digest: str, data: bytes, *, prefix_bytes: int | None = None) -> Path:
    """Cache only matching bytes, keeping partial responses outside the complete document directories."""
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Source bytes do not match SHA-256 {digest}")
    ####
    if prefix_bytes is not None:
        if len(data) != prefix_bytes:
            raise ValueError(f"Expected a prefix of {prefix_bytes} bytes for {digest}")
        ####
        kind = "part"
    elif b"%PDF-" in data[:1024]:
        kind = "pdf"
    elif data.startswith(b"\x89PNG"):
        kind = "png"
    elif b"<html" in data[:16384].lower():
        kind = "html"
    else:
        kind = "txt"
    ####
    path = root / CACHE[kind] / f"{digest}.{kind}"
    path.parent.mkdir(exist_ok=True, parents=True)
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent) as tmp:
            tmp.write(data)
            tmp.flush()
            try:
                path.hardlink_to(tmp.name)
            except FileExistsError:
                pass
            else:
                return path
            ####
        ####
    ####
    return verified_path(path, digest)
####


def retrieve(
    digest: str,
    urls: Iterable[str],
    label: str,
    *,
    opener: Callable[..., BinaryIO] | None = None,
    prefix_bytes: int | None = None,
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
                data = response.read() if prefix_bytes is None else response.read(prefix_bytes)
            ####
            if (prefix_bytes is None or len(data) == prefix_bytes) and sha256(data).hexdigest() == digest:
                return data
            ####
            # Some public proceedings require opening the meeting page before its attachment.
            # Follow only an already registered link on the same origin, with ephemeral cookies.
            if prefix_bytes is None and b"<html" in data[:4096].lower() and attempted:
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


def routes(documents: Sequence[Edition], device: str | None = None) -> dict[str, tuple[str, ...]]:
    """Map complete document hashes to distinct exact archives, live URLs and optional alternate URLs."""
    prefix = {
        record.sha256
        for file in captures.DATA.glob("*.json")
        for record in captures.book(file).records
        if record.extent == "prefix"
    }
    selected = {r.sha256 for r in documents if device is None or device in r.devices_or_editions.split(" | ")}
    result: dict[str, tuple[str, ...]] = {}
    for digest in sorted(selected - prefix):
        # A matching page rendering has its own digest. Keep it out of the byte recovery plan.
        links = []
        for doc in documents:
            if doc.sha256 == digest:
                links.extend(filter(None, doc.exact_archives.split(" | ")))
                if content := doc.content_archive:
                    links.append(content)
                ####
                links.append(doc.url)
                if doc.alternate_live:
                    links.append(doc.alternate_live)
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
    from .allan.ledger import assigned_editions

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", help="limit to an exact device ID in the source register")
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument(
        "--backups", action="store_true", help="check supplemental archive and mirror receipts by their own body hashes"
    )
    subset.add_argument(
        "--prefixes", action="store_true", help="check recorded partial responses separately, excluding full documents"
    )
    parser.add_argument("--local", type=Path, nargs="+", default=[], help="additional directories to check by digest")
    parser.add_argument(
        "--cache-local",
        action="store_true",
        help="copy verified local matches to the cache without requiring network access",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="fill the selected cache from local matches first, then retrieve missing sources",
    )
    args = parser.parse_args(argv)
    documents = () if args.backups else assigned_editions(load_ledger())
    prefixes = {
        row.sha256: row
        for row in documents
        if row.verified_prefix_archive
        and (args.device is None or args.device in row.devices_or_editions.split(" | "))
    }
    if args.backups:
        from .archives import backup_routes

        targets = backup_routes(args.device)
    elif args.prefixes:
        targets = {digest: (doc.verified_prefix_archive,) for digest, doc in prefixes.items() if doc.verified_prefix_archive}
    else:
        targets = routes(documents, args.device)
    ####
    if not targets:
        parser.error("No matching hashes for this selection. See python -m research --csv archive_register.")
    ####
    root = Path("artifacts")
    folders = [root / name for kind, name in CACHE.items() if (kind == "part") == args.prefixes]
    found = local_files([*folders, *args.local], set(targets))
    for digest, urls in targets.items():
        source = found.get(digest)
        if (source is not None and args.cache_local) or args.fetch:
            try:
                size = prefixes[digest].prefix_bytes if args.prefixes else None
                data = source.read_bytes() if source is not None else retrieve(digest, urls, digest, prefix_bytes=size)
                found[digest] = cache_copy(root, digest, data, prefix_bytes=size)
            except ValueError as exc:
                found.pop(digest, None)
                print(exc)
                continue
            ####
        ####
        print(digest, found.get(digest, "Missing"), urls[0])
    ####
    if args.backups:
        print(f"{len(found)} of {len(targets)} supplemental hashes matched locally. This does not check live availability.")
    elif args.prefixes:
        print(f"{len(found)} of {len(targets)} recorded prefixes matched locally. Only these bytes are verified.")
    else:
        print(f"{len(found)} of {len(targets)} complete sources matched locally. Partial captures are excluded.")
    ####
    return int(len(found) != len(targets))
####


if __name__ == "__main__":
    raise SystemExit(main())
####
