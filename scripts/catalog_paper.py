"""Refresh the offline reading guide from Pandoc's LaTeX document tree."""

import hashlib
import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
# Take only opening paragraphs that stand on their own. Resolve numbered
# examples against LaTeX's labels, including multi-line derivations.
EXCERPTS = {
    "rotation-convention": ("frame-map",),
    "reference-curves": ("allan-white", "allan-rw"),
    "addition-of-independent-allan-variances": ("allan-addition",),
    "constant-bias-approximations": ("accel-bias-growth", "gyro-bias-position"),
    "white-noise-covariance-growth": ("accel-white-growth", "gyro-white-growth"),
    "thermal-state": ("thermal-bias", "thermal-scale"),
    "scale-factor-and-radial-nonlinearity": ("deterministic-map",),
    "saturation-and-quantization": ("clip", "quantization"),
    "turn-on-bias": ("turn-on-bias",),
    "white-rate-noise-and-sample-time-scaling": ("white-continuous", "increment-noise-scaling"),
    "stationary-first-order-gaussmarkov-bias": ("ou-sde", "ou-autocov"),
    "estimator-used-by-the-analysis-examples": ("allan-estimator",),
    "bias-instability-naming": (),
}


def pandoc(*args: str, text: str | None = None) -> str:
    return subprocess.run(
        ["pandoc", "--fail-if-warnings", *args], cwd=DOCS, input=text, text=True, stdout=subprocess.PIPE, check=True
    ).stdout


####


def main() -> None:
    aux = (DOCS / "artifacts/imu_error_model.aux").read_text(encoding="utf-8")
    document = json.loads(pandoc("-f", "latex", "-t", "json", "imu_error_model.tex"))
    blocks = document["blocks"]
    selected = []
    for index, header in enumerate(blocks):
        if header["t"] != "Header" or header["c"][1][0] not in EXCERPTS:
            continue
        ####
        slug = header["c"][1][0]
        paragraph = blocks[index + 1]
        if paragraph["t"] != "Para":
            raise ValueError(f"Review changed paper section {slug}")
        ####
        if slug == "thermal-state":
            # Stop at the response equations. Pandoc drops the reciprocal in siunitx per-degree units.
            inlines = paragraph["c"]
            (end,) = [i for i, item in enumerate(inlines) if item["t"] == "Math" and "eq:thermal-scale" in item["c"][1]]
            paragraph["c"] = inlines[: end + 1]
        ####
        if slug == "addition-of-independent-allan-variances":
            # The subsequent cross-reference points outside this excerpt.
            inlines = paragraph["c"]
            (end,) = [i for i, item in enumerate(inlines) if item["t"] == "Math" and "eq:allan-addition" in item["c"][1]]
            paragraph["c"] = inlines[: end + 1]
        ####
        numbers = []
        for label in EXCERPTS[slug]:
            prefix = r"\newlabel{eq:" + label + "}{{"
            (entry,) = [line for line in aux.splitlines() if line.startswith(prefix)]
            numbers.append(entry[len(prefix) :].split("}", 1)[0])
        ####
        if numbers:
            header["c"][1][2].append(["data-equations", "–".join(numbers)])
        ####
        selected.extend([header, paragraph])
    ####
    if len(selected) != 2 * len(EXCERPTS):
        raise ValueError("Check the selected section identifiers against the current paper")
    ####
    document["blocks"] = selected
    document["meta"] = {}
    html = pandoc(
        "-f",
        "json",
        "-t",
        "html5",
        "--mathml",
        "--citeproc",
        "--bibliography=imu_error_model_references.bib",
        "--metadata=reference-section-title:References",
        "--wrap=none",
        text=json.dumps(document),
    )
    digest = hashlib.sha256()
    for name in ("imu_error_model.tex", "imu_style.tex", "imu_error_model_references.bib"):
        digest.update((DOCS / name).read_bytes().replace(b"\r\n", b"\n"))
    ####
    (ROOT / "examples/catalog/web/paper.html").write_text(
        f"<!-- Paper SHA256 {digest.hexdigest()} -->\n{html}", encoding="utf-8"
    )


####


if __name__ == "__main__":
    main()
####
