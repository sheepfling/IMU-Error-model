"""Keep the original offline Trimble entry point on the common catalog UI."""

from pathlib import Path

if __package__:
    from .catalog_explorer import build_page as build_catalog
else:
    from catalog_explorer import build_page as build_catalog
####


def build_page() -> str:
    """Open the shared analytical catalog at the GS520 device page."""
    return build_catalog().replace('data-start="/catalog"', 'data-start="/device/trimble_gs520"')
####


if __name__ == "__main__":
    path = Path("artifacts/trimble.html")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_page(), encoding="utf-8")
    print(path.resolve())
####
