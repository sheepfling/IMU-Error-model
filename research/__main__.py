"""Locate the model and evidence for one reviewed IMU, or export a review spreadsheet."""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
import sys

from imu_catalog.qualification import load_ledger
from .index import Entry, lookup
from .reports import csv_names, csv_report, export
from .stages import STAGES, checkpoint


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
    mode.add_argument(
        "--check",
        action="store_true",
        help="check all families, sources, readings, SI inputs and models before publication",
    )
    mode.add_argument(
        "--bundle",
        action="store_true",
        help="write the reviewed models, schemas and evidence to artifacts/catalog-review/model-evidence.zip",
    )
    mode.add_argument("--intake-status", action="store_true", help="show changes to the accepted stage records")
    mode.add_argument("--propose-intake", action="store_true", help="write a separate intake lock for review")
    parser.add_argument("--family", help="limit intake status to a family ID")
    mode.add_argument("--through", choices=STAGES, help="verify intake through this stage and emit a JSON checkpoint")
    parser.add_argument("--against", type=Path, help="require a saved checkpoint to match before continuing")
    parser.add_argument("--candidate", action="store_true", help="inspect proposed evidence without accepting changes")
    mode.add_argument("--list", action="store_true", help="list device IDs and reviewed profiles")
    mode.add_argument(
        "--export",
        action="store_true",
        help="replay the fits and generate the research reports under artifacts/research (requires SciPy)",
    )
    mode.add_argument("--csv", choices=csv_names(), help="write the complete UTF-8 table to stdout")
    parser.add_argument(
        "--flow", action="store_true", help="emit a complete source-to-model record as JSON, including both sensors"
    )
    parser.add_argument(
        "--pair", action="store_true", help="export the configured model and its optional long-run comparison with sources"
    )
    parser.add_argument("--profile", help="reviewed profile ID (default nominal)")
    parser.add_argument("--sensor", choices=("gyro", "accel"), help="filter channel-specific references")
    parser.add_argument(
        "--json", action="store_true", help="write machine-readable locations for the selected offering"
    )
    args = parser.parse_args(argv)
    if args.pair and (args.flow or args.sensor or args.json or not args.device):
        parser.error("use --pair with a device and optional --profile")
    ####
    if args.flow and (args.sensor or args.json or not args.device):
        parser.error("use --flow with a device and optional --profile")
    ####
    if not args.device and (args.profile or args.sensor or args.json):
        parser.error("select a device to use --profile, --sensor or --json")
    ####
    if (args.against or args.candidate) and not args.through:
        parser.error("use --through with --against or --candidate")
    ####
    if args.family and not args.intake_status:
        parser.error("--family requires --intake-status")
    ####
    if args.intake_status or args.propose_intake:
        from . import acceptance
        from .ingestion import candidate_review

        try:
            result = candidate_review()
            proposed = acceptance.snapshot(result)
            if args.propose_intake:
                acceptance.PROPOSAL.parent.mkdir(parents=True, exist_ok=True)
                acceptance.PROPOSAL.write_bytes(acceptance.encode(proposed))
                print(acceptance.PROPOSAL)
            else:
                prior = acceptance.read()
                rows = list(acceptance.status(proposed, prior, args.family))
                if args.family and not rows:
                    parser.error(f"Unknown family {args.family}")
                ####
                print(json.dumps(dict(
                    catalog_matches=proposed == prior,
                    catalog_changed_inputs=acceptance.changed_inputs(proposed, prior),
                    offerings=rows,
                ), indent=2))
            ####
        except (ValueError, KeyError, AssertionError, OSError) as exc:
            parser.error(f"Intake incomplete. {exc}")
        ####
    elif args.through:
        from .bundle import json_bytes

        try:
            result_json = checkpoint(args.through, against=args.against, candidate=args.candidate)
        except (ValueError, KeyError, AssertionError, OSError) as exc:
            parser.error(f"Intake incomplete. {exc}")
        ####
        sys.stdout.buffer.write(json_bytes(result_json.model_dump(mode="json")))
    elif args.export:
        paths = export()
        print(f"Rebuilt {len(paths)} reports under artifacts/research")
    elif args.check or args.flow or args.pair or args.bundle:
        from .archives import inventory
        from .bundle import json_bytes, model_pair, write_bundle
        from .ingestion import review

        try:
            result = review()
            links = inventory(result)
        except (ValueError, KeyError, AssertionError, OSError) as exc:
            parser.error(f"Research review incomplete. {exc}")
        ####
        if args.flow or args.pair:
            try:
                key = args.device, args.profile or "nominal"
                record = model_pair(result.profiles[key], links) if args.pair else result.describe(*key)
            except KeyError as exc:
                parser.error(f"Unknown device or profile {exc}. See --list for available IDs.")
            ####
            sys.stdout.buffer.write(json_bytes(record))
        elif args.bundle:
            print(write_bundle(result))
        else:
            hardware = [row for row in result.evidence.reviews if row.decision != "reference"]
            names = {row.device for row in hardware}
            docs = result.editions
            print(
                f"Archive register · {len(links.targets)} source records · "
                f"{len(links.rows(pending=True))} outstanding · python -m research --csv archive_needed"
            )
            print(
                f"Research · {len(names)} hardware identities · {len(result.profiles) - len(hardware)} reference profiles"
            )
            print(
                f"Sources · {len(docs)} editions · {sum(bool(d.exact_archives) for d in docs)} Wayback byte matches · "
                f"{sum(bool(d.content_archive) for d in docs)} Software Heritage byte matches "
                f"({sum(bool(d.origin_visit) for d in docs)} in dated snapshots) · "
                f"{sum(bool(d.rendered_matches) and not d.exact_archives for d in docs)} with matching renderings only · "
                f"{sum(bool(d.retrieval_exception) for d in docs)} dated archive gaps"
            )
            observations = [
                o for register in result.registers.values() for group in register.devices.values() for o in group
            ]
            print(
                f"Observations · {result.observations} digitized records · {len(observations)} register readings · {sum(o.normalized.status == 'converted' for o in observations)} converted"
            )
            print(
                f"SI inputs · {sum(row.source_device is not None for row in hardware)} hardware profiles tied to printed readings, including donors"
            )
            print(
                f"Models · {len(result.profiles)} checked · {sum(row.draw_seed is not None for row in hardware)} seeded parameter draws"
            )
            from collections import Counter
            from .run_review import audit

            runs = audit(result)
            counts = Counter(r.long_use for r in runs.decisions)
            print("Run use · " + " · ".join(f"{n} {use}" for use, n in sorted(counts.items())))
            for r in runs.decisions:
                if r.long_use == "incomplete dynamics":
                    for role, missing in r.gaps.items():
                        if missing:
                            print(f"{'/'.join(r.key)} · {role} · missing time-dependent bias · {', '.join(missing)}")
                        ####
                    ####
                ####
            ####
            limits = sum(
                r.record.comparison.horizon.physical_run_limit_s is not None
                for r in runs.decisions if r.record.comparison.decision != "reference"
            )
            print(f"Physical run duration qualified · {limits} of {len(hardware)} hardware profiles")
        ####
    elif args.list:
        profiles: dict[str, list[str]] = {}
        for row in load_ledger().reviews:
            profiles.setdefault(row.device, []).append(row.profile)
        ####
        for name in sorted(profiles, key=str.casefold):
            print(name, ", ".join(profiles[name]), sep="\t")
        ####
    elif args.csv:
        sys.stdout.buffer.write(csv_report(args.csv))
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
