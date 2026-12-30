#!/usr/bin/env python3
"""Thin, cross-platform task runner used locally and by GitHub Actions."""

from __future__ import annotations

import argparse
import os
from shlex import join as shell_join
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
PROJECTS = (
    ROOT / "packages/imu-error-model",
)
SOURCES = tuple(str(project / "src") for project in PROJECTS)
TESTS = ('packages/imu-error-model/tests',)


def run(*args: str) -> None:
    command = [sys.executable, *args]
    print("+", shell_join(command), flush=True)
    environment = os.environ.copy()
    source_path = os.pathsep.join(SOURCES)
    environment["PYTHONPATH"] = source_path + os.pathsep + environment.get("PYTHONPATH", "")
    subprocess.run(command, cwd=ROOT, check=True, env=environment)
####

def run_isolated(
        *args: str,
        pythonpath: Path | None = None,
        extra_environment: dict[str, str] | None = None,
) -> None:
    """Run a command without the repository source tree on its import path."""
    command = [sys.executable, *args]
    print("+", shell_join(command), flush=True)
    environment = os.environ.copy()
    if pythonpath is None:
        environment.pop("PYTHONPATH", None)
    else:
        environment["PYTHONPATH"] = str(pythonpath)
    ####
    if extra_environment is not None:
        environment.update(extra_environment)
    ####
    subprocess.run(command, cwd=ROOT, check=True, env=environment)
####

def test() -> None:
    run("-m", "pytest", "-q")
####

def verify() -> None:
    """Run source-backed profile and Allan-model regression checks."""
    run("-m", "pytest", "-q", "packages/imu-error-model/tests/test_profile_verification.py", "packages/imu-error-model/tests/test_allan_parity.py")
####

def allan(duration: float, points: int) -> None:
    """Regenerate the standard Allan-deviation analysis artifacts."""
    run(
        "-m", "examples.allan_variance",
        "--duration",
        str(duration),
        "--points",
        str(points),
        "--profile",
        "tests/profiles/test/short-correlation.json",
        "--profile",
        "tests/profiles/test/flicker-band.json",
    )
####

def showcase(allan_duration: float, reconstruction_duration: float, temperature_points: int) -> None:
    """Regenerate polished storefront-oriented showcase plots."""
    run(
        "-m", "examples.showcase",
        "--allan-duration",
        str(allan_duration),
        "--reconstruction-duration",
        str(reconstruction_duration),
        "--temperature-points",
        str(temperature_points),
    )
####

def analysis(
        duration: float,
        points: int,
        reconstruction_duration: float,
        temperature_points: int,
) -> None:
    """Regenerate the complete analysis and showcase artifacts."""
    allan(duration, points)
    showcase(duration, reconstruction_duration, temperature_points)
####

def coverage() -> None:
    run("-m", "coverage", "run", "-m", "pytest", "-q")
    run("-m", "coverage", "report", "--fail-under=85")
    run("-m", "coverage", "xml", "-o", "coverage.xml")
####

def lint() -> None:
    run("-m", "ruff", "check", *SOURCES, *TESTS, "scripts", "examples")
    run("scripts/check_scope_markers.py", *SOURCES, *TESTS, "scripts", "examples")
####

def format_sources() -> None:
    run("scripts/format.py")
####

def markdown() -> None:
    run("scripts/check_markdown.py")
####

def typecheck() -> None:
    run("-m", "pyright", *SOURCES, "examples")
    run("-m", "pyright", "-p", "pyright-testsconfig.json")
####

def build() -> None:
    """Build each independently versioned project into the shared artifact directory."""
    for project in PROJECTS:
        run("-m", "build", "--no-isolation", "--sdist", "--wheel", "--outdir", str(ROOT / "dist"), str(project))
    ####
####


def build_wheel(project: Path, temporary_root: Path) -> Path:
    """Verify that the wheel contains the declared project's complete resources."""
    target = temporary_root / project.name
    run("-m", "build", "--no-isolation", "--wheel", "--outdir", str(target), str(project))
    wheel, = target.glob("*.whl")
    package = project.name.replace("-", "_")
    src = project / "src"
    expected = {
        path.relative_to(src).as_posix() for path in (src / package).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }
    with ZipFile(wheel) as archive:
        installed = {path for path in archive.namelist() if ".dist-info/" not in path}
    ####
    if installed != expected:
        raise RuntimeError(f"{package} wheel differs from source: {sorted(installed ^ expected)}")
    ####
    return wheel
####


def package_smoke() -> None:
    """Exercise installed wheels and actual entry points without source-path fallbacks."""
    with TemporaryDirectory(prefix="imu-wheels-") as temporary:
        root = Path(temporary)
        target = root / "installed"
        wheels = [build_wheel(project, root) for project in PROJECTS]
        demos = []
        for plugin in ("model_plugin", "catalog_plugin"):
            example = ROOT / "examples" / plugin
            if example.is_dir():
                demos.append(shutil.copytree(example, root / plugin, ignore=shutil.ignore_patterns(
                    "build", "*.egg-info", "__pycache__")))
            ####
        ####
        run_isolated("-m", "pip", "install", "--no-deps", "--no-index", "--no-build-isolation",
                     "--target", str(target), *map(str, wheels), *map(str, demos))
        run_isolated("-m", "examples.noiseless_model", pythonpath=target)
        run_isolated("-m", "imu_error_model.plugins", "validate", "lab_ideal", pythonpath=target)
        run_isolated("-m", "imu_error_model.plugins", "list", "--provider", "lab_family", pythonpath=target)
        for member in ("lab_quiet", "lab_noisy"):
            run_isolated("-m", "imu_error_model.plugins", "validate", f"lab_family:{member}", pythonpath=target)
        ####
        run_isolated("-m", "pytest", "-q", "-o", "pythonpath=", *TESTS, pythonpath=target,
                     extra_environment={"IMU_ERROR_MODEL_EXPECTED_PACKAGE_ROOT": str(target)})
    ####
####


def docs(build_pdf: bool) -> None:
    sources = [
        ROOT / "docs" / "imu_error_model.tex",
        ROOT / "docs" / "imu_profile_showcase.tex",
    ]
    missing = [source for source in sources if not source.exists()]
    if missing:
        raise FileNotFoundError(missing[0])
    ####
    if not build_pdf:
        for source in sources:
            print(f"Documentation source present: {source}")
        ####
        return
    ####
    latex = shutil.which("latexmk") or shutil.which("pdflatex")
    if latex is None:
        raise RuntimeError("LaTeX builder not found; install latexmk/pdflatex or run docs without --build")
    ####
    output = ROOT / "docs" / "artifacts"
    output.mkdir(parents=True, exist_ok=True)
    for source in sources:
        # Compile from the source directory so sibling inputs such as the
        # shared style fragment and bibliography resolve for direct users too.
        source_directory = source.parent
        for bibliography in source_directory.glob("*.bib"):
            shutil.copy2(bibliography, output / bibliography.name)
        ####
        if Path(latex).name == "latexmk":
            command = [latex, "-pdf", "-interaction=nonstopmode", "-halt-on-error", "-outdir=" + str(output),
                       source.name]
        else:
            command = [latex, "-interaction=nonstopmode", "-halt-on-error", "-output-directory=" + str(output),
                       source.name]
        ####
        print("+", shell_join(command), flush=True)
        subprocess.run(command, cwd=source_directory, check=True)
    ####
####

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="task", required=True)
    for name in ("test", "verify", "coverage", "lint", "format", "markdown", "typecheck", "build", "package", "allan", "showcase",
                 "analysis", "all"):
        subparsers.add_parser(name)
    ####
    allan_parser = subparsers.choices["allan"]
    allan_parser.add_argument("--duration", type=float, default=120.0, help="all-profile record duration in seconds")
    allan_parser.add_argument("--points", type=int, default=24, help="number of logarithmic Allan points")
    showcase_parser = subparsers.choices["showcase"]
    showcase_parser.add_argument("--allan-duration", type=float, default=240.0)
    showcase_parser.add_argument("--reconstruction-duration", type=float, default=60.0)
    showcase_parser.add_argument("--temperature-points", type=int, default=120)
    analysis_parser = subparsers.choices["analysis"]
    analysis_parser.add_argument("--duration", type=float, default=240.0,
                                 help="Allan and showcase record duration in seconds")
    analysis_parser.add_argument("--points", type=int, default=24, help="number of logarithmic Allan points")
    analysis_parser.add_argument("--reconstruction-duration", type=float, default=60.0)
    analysis_parser.add_argument("--temperature-points", type=int, default=120)
    docs_parser = subparsers.add_parser("docs")
    docs_parser.add_argument("--build", action="store_true", help="compile the LaTeX PDF")
    args = parser.parse_args()
    if args.task == "test":
        test()
    elif args.task == "verify":
        verify()
    elif args.task == "allan":
        if args.duration <= 0 or args.points < 2:
            raise ValueError("Allan durations must be positive and points must be at least two")
        ####
        allan(args.duration, args.points)
    elif args.task == "showcase":
        if args.allan_duration <= 0 or args.reconstruction_duration <= 0 or args.temperature_points < 2:
            raise ValueError("showcase durations must be positive and temperature-points must be at least two")
        ####
        showcase(args.allan_duration, args.reconstruction_duration, args.temperature_points)
    elif args.task == "analysis":
        if (
                args.duration <= 0
                or args.points < 2
                or args.reconstruction_duration <= 0
                or args.temperature_points < 2
        ):
            raise ValueError(
                "analysis durations must be positive, points must be at least two, and temperature-points must be at least two"
            )
        ####
        analysis(
            args.duration,
            args.points,
            args.reconstruction_duration,
            args.temperature_points,
        )
    elif args.task == "coverage":
        coverage()
    elif args.task == "lint":
        lint()
    elif args.task == "format":
        format_sources()
    elif args.task == "markdown":
        markdown()
    elif args.task == "typecheck":
        typecheck()
    elif args.task == "build":
        build()
    elif args.task == "package":
        package_smoke()
    elif args.task == "docs":
        docs(args.build)
    else:
        lint()
        markdown()
        typecheck()
        verify()
        coverage()
        build()
        package_smoke()
    ####
    return 0
####

if __name__ == "__main__":
    raise SystemExit(main())
####
