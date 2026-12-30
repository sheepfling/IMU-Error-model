"""Inspect and validate explicit measurement and catalog extensions."""

from argparse import ArgumentParser
import json
from pathlib import Path

from ..catalogs import catalog
from imu_error_model.plugins import installed_model_plugins, validate_model_plugin
from .packages import CatalogPackage
from .profiles import installed_plugins, validate_catalog


def main() -> None:
    """Inspect installed names without importing plugins, or validate a selected set."""

    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="List entry point names without executing plugins")
    listing.add_argument("--models", action="store_true", help="List measurement factories instead of profile providers")
    commands.add_parser("schema", help="Print the package manifest JSON Schema")
    check = commands.add_parser("validate", help="Validate installed plugins and local packages")
    check.add_argument("names", nargs="*", help="Trusted provider names")
    check.add_argument("--include", type=Path, action="append", default=[])
    check.add_argument("--model", action="append", default=[], help="Trusted measurement factory to exercise")
    check.add_argument("--website", action="store_true", help="Check identifiers and lossless profile export for offline catalogs")
    args = parser.parse_args()
    if args.command == "list":
        for name in (installed_model_plugins() if args.models else installed_plugins()):
            print(name)
        ####
    elif args.command == "schema":
        print(json.dumps(CatalogPackage.model_json_schema(), indent=2))
    else:
        if not (args.names or args.include or args.model):
            check.error("select a provider, --include package, or --model factory")
        ####
        try:
            if args.model and args.website:
                parser.error("Only standard profiles support website predictions. Validate model factories separately.")
            ####
            for name in args.model:
                validate_model_plugin(name)
                print(f"{name}: measurement interface smoke test passed")
            ####
            if args.model and not (args.include or args.names):
                return
            ####
            selected = catalog
            for path in args.include:
                selected = selected.with_package(path)
            ####
            selected = selected.with_plugins(*args.names)
            validate_catalog(selected, website=args.website)
            print(f"Validated {len(selected)} devices and references, {len(selected.offerings())} profiles")
        except (TypeError, ValueError, ImportError, AttributeError) as error:
            parser.error(str(error))
        ####
    ####
####


if __name__ == "__main__":
    main()
####
