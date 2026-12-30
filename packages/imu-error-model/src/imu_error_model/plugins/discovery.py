"""Read metadata without importing providers until the caller chooses one."""

from collections.abc import Callable
from importlib.metadata import entry_points


def names(group: str) -> tuple[str, ...]:
    """Return entry names in sorted order, including duplicates for diagnosis."""
    return tuple(sorted(ep.name for ep in entry_points(group=group)))
####


def resolve(group: str, name: str) -> Callable[..., object]:
    """Resolve a raw callable without assuming a particular entry point group.

    Each group checks its own call and return contract. Only measurement
    plugins produce an ImuFactoryProtocol through load_model_factory().
    """
    matches = list(entry_points(group=group, name=name))
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one {group} entry named {name!r}, found {len(matches)}")
    ####
    factory = matches[0].load()
    if not callable(factory):
        raise TypeError(f"{group} entry {name!r} must be callable")
    ####
    return factory
####
