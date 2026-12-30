"""List installed measurement factories or probe a selected factory."""

from argparse import ArgumentParser

from .models import ImuRegistry, installed_model_plugins, installed_model_providers, validate_model_plugin


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="Read standalone names or inspect providers")
    selection = listing.add_mutually_exclusive_group()
    selection.add_argument("--providers", action="store_true", help="List installed providers without importing them")
    selection.add_argument("--provider", help="Execute one trusted provider and list its factories")
    validate = commands.add_parser("validate", help="Exercise a trusted measurement factory")
    validate.add_argument("name", help="Standalone name or provider:member")
    args = parser.parse_args()
    try:
        if args.command == "list":
            if args.provider is not None:
                entries = ImuRegistry.from_plugins(args.provider).names()
            elif args.providers:
                entries = installed_model_providers()
            else:
                entries = installed_model_plugins()
            ####
            for name in entries:
                print(name)
            ####
            return
        ####
        validate_model_plugin(args.name)
    except (TypeError, ValueError, ImportError, AttributeError) as error:
        parser.error(str(error))
    ####
    print(f"{args.name} passed the measurement interface smoke test")
####


if __name__ == "__main__":
    main()
####
