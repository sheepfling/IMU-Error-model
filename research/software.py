"""Check independent Git deposits. Only the explicit command contacts Software Heritage."""

from datetime import datetime
from functools import cache
import json
import re
from urllib.request import Request, urlopen

BASE = "https://archive.softwareheritage.org/api/1/"
RAW = re.compile(r"https://raw\.githubusercontent\.com/([^/]+/[^/]+)/([0-9a-f]{40})/(.+)")


def check_binding(url: str, digest: str, content: str | None, visit: str | None, date: str | None) -> None:
    """Distinguish recovering bytes from placing a pinned path in a dated repository snapshot."""
    if content is None and visit is None and date is None:
        return
    ####
    match = RAW.fullmatch(url)
    if not match or content != f"{BASE}content/sha256:{digest}/raw/":
        raise ValueError(f"Incorrect Software Heritage binding for {url}")
    ####
    if visit is None and date is None:
        return
    ####
    prefix = f"{BASE}origin/https://github.com/{match[1]}/visit/"
    if not visit or not re.fullmatch(re.escape(prefix) + r"[1-9][0-9]*/", visit):
        raise ValueError(f"Unrelated Git origin for {url}")
    ####
    if not date or datetime.fromisoformat(date).tzinfo is None:
        raise ValueError(f"Missing dated Git visit for {url}")
    ####
####


@cache
def _get(url: str):
    with urlopen(Request(url, headers={"Accept": "application/json"}), timeout=60) as response:
        return json.load(response)
    ####
####


def _verify_path(url: str, digest: str, receipt: dict) -> None:
    """Follow the saved origin visit through the branch history, revision tree and file."""
    match = RAW.fullmatch(url)
    if not match:
        raise ValueError(f"Expected a pinned file at {url}")
    ####
    repo, commit, path = match.groups()
    visit = _get(receipt["origin_visit"])
    if (visit["status"], visit["origin"], visit["date"], visit["snapshot"]) != (
        "full",
        f"https://github.com/{repo}",
        receipt["date"],
        receipt["snapshot"],
    ):
        raise ValueError(f"Different origin visit for {url}")
    ####
    branches = _get(f"{BASE}snapshot/{visit['snapshot']}/")["branches"]
    branch = branches[receipt["ref"]]
    head = receipt["head"]
    if branch["target_type"] != "revision" or branch["target"] != head:
        raise ValueError(f"Different snapshot for {url}")
    ####
    if head != commit:
        history = _get(f"{BASE}revision/{head}/log/?limit=1000")
        if not any(item["id"] == commit for item in history):
            raise ValueError(f"Cannot confirm revision in recorded history for {url}")
        ####
    ####
    tree = _get(f"{BASE}revision/{commit}/")["directory"]
    if tree != receipt["tree"]:
        raise ValueError(f"Revision tree mismatch for {url}")
    ####
    entry = _get(f"{BASE}directory/{tree}/{path}/")
    if entry["type"] != "file" or entry["name"] != path or entry["checksums"]["sha256"] != digest:
        raise ValueError(f"Incorrect archived file for {url}")
    ####
####


def replay() -> None:
    """Recheck the registered independent bytes without consulting either live source."""
    from imu_catalog.qualification import load_ledger
    from .allan import ledger
    from .recovery import retrieve

    visits = ledger.read(ledger.RECOVERY)["software_visits"]
    _get.cache_clear()
    recovered = dated = 0
    for doc in ledger.source_inventory(load_ledger()):
        if not doc.content_archive:
            continue
        ####
        url, digest = doc.url, doc.sha256
        retrieve(digest, [doc.content_archive], url)
        recovered += 1
        if doc.origin_visit:
            _verify_path(url, digest, visits[url.split("/")[5]])
            dated += 1
        ####
    ####
    print(f"Software Heritage · {recovered} byte matches · {dated} paths in dated snapshots")
####


if __name__ == "__main__":
    replay()
####
