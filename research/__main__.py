"""Locate the model and evidence for one reviewed IMU, or export a review spreadsheet."""

import argparse
from collections.abc import Sequence
import sys

from imu_error_model.qualification import load_ledger
from .index import Entry, lookup
from .records import manifest
from .tables import csv_export


def describe(entry: Entry) -> str:
    """Separate profile-specific decisions from device-level research references."""
    scope = f"{entry.device}/{entry.profile}"
    if entry.draw_seed is not None:
        scope += f" · seed {entry.draw_seed}"
    ####
    lines = [
        f"{scope} · {entry.decision}",
        entry.reason,
        "Noise input · " + entry.input_kind + (f" ({entry.input_device})" if entry.input_device else ""),
        "Curve review · " + ", ".join(f"{k} {v}" for k, v in entry.coverage.items()),
        "",
        "Files to check",
    ]
    for item in entry.locations:
        fragment = "#" + item.pointer if item.pointer else ""
        lines.append(f"  {item.role} · {item.path}{fragment}")
        if item.shared_with:
            lines.append("    Shared with " + ", ".join(item.shared_with))
        ####
    ####
    if entry.consumers:
        lines.extend(["", "Other profiles using this device as a proxy", *("  " + p for p in entry.consumers)])
    ####
    return "\n".join(lines)
####


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("device", nargs="?", help="catalog ID from --list")
    mode.add_argument("--list", action="store_true", help="list device IDs and reviewed profiles")
    mode.add_argument("--csv", choices=manifest().tables, help="write the complete UTF-8 table to stdout")
    parser.add_argument("--profile", help="reviewed profile ID (default nominal)")
    parser.add_argument("--sensor", choices=("gyro", "accel"), help="filter channel-specific references")
    parser.add_argument(
        "--json", action="store_true", help="write machine-readable locations for the selected offering"
    )
    args = parser.parse_args(argv)
    if not args.device and (args.profile or args.sensor or args.json):
        parser.error("select a device to use --profile, --sensor or --json")
    ####
    if args.list:
        profiles: dict[str, list[str]] = {}
        for row in load_ledger().reviews:
            profiles.setdefault(row.device, []).append(row.profile)
        ####
        for name in sorted(profiles, key=str.casefold):
            print(name, ", ".join(profiles[name]), sep="\t")
        ####
    elif args.csv:
        sys.stdout.buffer.write(csv_export(args.csv))
    else:
        try:
            entry = lookup(args.device, args.profile or "nominal", sensor=args.sensor)
        except KeyError as exc:
            parser.error(f"Unknown device or profile {exc}. See --list for available IDs.")
        ####
        print(entry.model_dump_json(indent=2) if args.json else describe(entry))
    ####
    return 0
####


if __name__ == "__main__":
    raise SystemExit(main())
####
