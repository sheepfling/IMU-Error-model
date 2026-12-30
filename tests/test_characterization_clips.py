"""Check crop inventory against the model audit without requiring source downloads."""

from pathlib import Path

import pytest

from research.allan.capture import figure_paths
from research import captures
from research.tables import read_table

ROOT = Path(__file__).resolve().parents[1] / "research" / "allan"


def test_characterization_sources() -> None:
    manifest = captures.read(ROOT / "data/clips.json")
    clips = manifest["clips"]
    assert len({c["file"] for c in clips}) == len(clips)
    assert {c["source"] for c in clips} == set(manifest["sources"])
    missing = {str(r["device"]) for r in read_table("coverage") if r["profile"] == "nominal" and r["missing_dynamics"]}
    tables = {d for c in clips if c["kind"] == "specification_table" for d in c["devices"] if d.startswith("hg")}
    assert tables == {d for d in missing if d.startswith("hg")}
    native = [c for c in clips if "crop_px" in c]
    assert len(native) == 6
    for device in missing:
        if device.startswith("sbg_"):
            assert sorted(c["sensor"] for c in native if device in c["devices"]) == ["accel", "gyro"]
        ####
    ####
    for c in native:
        left, top, right, bottom = c["frame_px"]
        ticks = c["log_ticks"]
        assert all(left < x < right and t > 0 for x, t in ticks["x_px_seconds"])
        assert all(top < y < bottom and v > 0 for y, v in ticks["y_px_value"])
    ####
    for row in figure_paths.points():
        (clip,) = [c for c in clips if c["source"] == row["sha256"] and c["figure"] == row["figure"]]
        assert clip["frame_pt"] == row["frame_pt"]
        assert clip["page"] == row["page"]
    ####
####


def test_replay_reads_source_geometry_instead_of_copying_saved_vertices() -> None:
    pdf = pytest.importorskip("pymupdf")
    from research.allan.capture.digitize import read_panel

    panel = next(p for p in figure_paths.load_paths() if p.devices == ["ADIS16470"])
    frame = pdf.Rect(*panel.frame_pt)
    x, y = frame.x0 + 10, frame.y0 + 20
    points = [(x + 25 * i, y + 8 * i) for i in range(5)]
    lines = [("l", a, b) for a, b in zip(points[:-1], points[1:], strict=True)]
    source = dict(rect=pdf.Rect(*points[0], *points[-1]), color=(0, 0, 0), width=1, dashes="[]", items=lines)
    drawings = [dict(rect=frame, color=None), source, dict(source, dashes="[2 3]")]
    replayed = read_panel(panel, drawings)
    assert replayed.frame_pt == panel.frame_pt
    assert replayed.strokes == {"unspecified": [lines]}
    assert replayed != panel
    assert replayed.grids() != panel.grids()
####


def test_clip_rendering(tmp_path: Path) -> None:
    pdf = pytest.importorskip("pymupdf")
    from research.allan.capture.clip import render, source_path

    path = tmp_path / "source-pdfs" / "bad.pdf"
    path.parent.mkdir()
    with pdf.open() as doc:
        doc.new_page(width=100, height=90)
        doc.save(path)
    ####
    with pytest.raises(ValueError, match="Unexpected source"):
        source_path(tmp_path, "bad", {"format": "pdf"}, False)
    ####
    c = dict(file="crop.png", page=1, page_size_pt=[100, 90], crop_pt=[5, 10, 55, 50])
    pix = pdf.Pixmap(render(path, c))
    assert (pix.width, pix.height) == (150, 120)
    with pytest.raises(ValueError, match="Invalid page or crop"):
        render(path, dict(c, crop_pt=[5, 10, 101, 50]))
    ####
####
