"""List installed measurement factories or probe a selected factory."""

from argparse import ArgumentParser

from .models import installed_model_plugins, validate_model_plugin


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="Read installed measurement entry points")
    validate = commands.add_parser("validate", help="Exercise a trusted measurement factory")
    validate.add_argument("name")
    args = parser.parse_args()
    if args.command == "list":
        for name in installed_model_plugins():
            print(name)
        ####
        return
    ####
    try:
        validate_model_plugin(args.name)
    except (TypeError, ValueError, ImportError, AttributeError) as error:
        parser.error(str(error))
    ####
    print(f"{args.name} passed the measurement interface smoke test")
####


if __name__ == "__main__":
    main()
####
